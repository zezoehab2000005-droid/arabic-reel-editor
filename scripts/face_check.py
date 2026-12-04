#!/usr/bin/env python3
"""Face check: does any graphic, caption or behind item cover the speaker's face while he is on screen?

    python face_check.py <project> [--step 0.25]

The 2026-10-06 editing audit found graphics over the face in Locanda CUTS (0.3 s) and CUTS1 (16.5 s) and no script that looked.
Patch 118 (review 2026-11-04, finding 4): the face is where it really is at each moment, not one median box for the whole reel.
- 02_analysis/face.json samples (source seconds of talk.mp4, 2 a second) are mapped to edit seconds through cuts.json "takes"
  (cut.take_map / edit_to_src) and interpolated (face_track.box_at).
- At each check time the hidden probe `#faceprobe` inside `#punch` (build.py FACE_PROBE; injected into older pages) is sized to that
  box and the browser says where it lands: seam zoom (#stage), drift, punch-ins, the speaker card (#sfit + the #swin clip) and
  transitions (#whip) all move it like the video.
- Checked: every painted thing (own text, image / svg / video, a filled background) of the beats AND the captions (.capline) AND
  behind items (inside #swin) whose speaker cut-out is missing (without it the text is drawn over him). Skipped: the speaker hidden
  (a full scene, speaker mode "hidden", the card faded out), no face detected near that moment, decoration (data-bleed, glows,
  particles, veils, grain), `data-face-ok` (an element made to sit on the face, e.g. a mask; say why in reel.json).
Rows: `! FACE` (graphics), `! FACE CAPTION` (caption lines), `! FACE BEHIND` (behind items with no cut-out yet).
When it cannot look it says `! FACE CHECK DID NOT RUN: <why>` (never a silent "skipped"). Writes 05_build/face_report.json. Exit 0 always;
its `! FACE` graphic rows make build_all.py exit 4 (patch 120, check_summary.py); FACE CAPTION / FACE BEHIND are notes.
"""
import argparse
import json
import os
import time

from _common import H, W, load, proj_paths

JS = r"""
([t, F, LIM]) => {
  const tl = window.__timelines && window.__timelines.main;
  if (!tl) return {error: "no timeline on the page"};
  tl.pause(); tl.time(t, false);
  const punch = document.getElementById("punch");
  if (!punch) return {nostage: true};
  if (!F) return {noface: true};
  let pr = document.getElementById("faceprobe");
  if (!pr) { pr = document.createElement("div"); pr.id = "faceprobe"; pr.setAttribute("data-probe", "");
    pr.style.cssText = "position:absolute;left:0;top:0;width:0;height:0;visibility:hidden;pointer-events:none;"; punch.appendChild(pr); }
  pr.style.left = F.l + "px"; pr.style.top = F.t + "px"; pr.style.width = (F.r - F.l) + "px"; pr.style.height = (F.b - F.t) + "px";
  const cache = new Map();
  const chain = (n) => {           // opacity of n and its ancestors; 0 when hidden
    if (!n || n.nodeType !== 1) return 1;
    if (cache.has(n)) return cache.get(n);
    const cs = getComputedStyle(n);
    let o = (cs.display === "none") ? 0 : parseFloat(cs.opacity);
    const c = n.matches(".clip[data-start]") ? n : null;
    if (c) { const a = parseFloat(c.dataset.start), d = (c.dataset.heldFrom ? parseFloat(c.dataset.heldFrom) - parseFloat(c.dataset.start) : parseFloat(c.dataset.duration || "0")); if (t < a || (d > 0 && t > a + d)) o = 0; }
    if (o > 0) o *= chain(n.parentElement);
    cache.set(n, o); return o;
  };
  // the speaker: the video's own chain (speaker "hidden", the card faded out, a cut / transition layer at 0)
  const ar = document.getElementById("aroll");
  if (!ar || chain(ar) < 0.35 || getComputedStyle(ar).visibility === "hidden") return {hidden: true};
  { const a0 = parseFloat(ar.dataset.start || "0"), d0 = parseFloat(ar.dataset.duration || "0");   // outro_hold past the footage
    if (t < a0 || (d0 > 0 && t >= a0 + d0)) return {hidden: true}; }
  const r = pr.getBoundingClientRect();
  let L = Math.max(0, r.left), T = Math.max(0, r.top), R = Math.min(innerWidth, r.right), B = Math.min(innerHeight, r.bottom);
  const sw = document.getElementById("swin");
  if (sw) {                        // the speaker card: only the part of the face inside the window is on screen
    const m = /inset\(\s*([-\d.]+)px\s+([-\d.]+)px\s+([-\d.]+)px\s+([-\d.]+)px/.exec(getComputedStyle(sw).clipPath || "");
    if (m) { const sr = sw.getBoundingClientRect(), [ct, cr, cb, cl] = m.slice(1, 5).map(parseFloat);
      L = Math.max(L, sr.left + cl); T = Math.max(T, sr.top + ct); R = Math.min(R, sr.right - cr); B = Math.min(B, sr.bottom - cb); }
  }
  const fa = Math.max(0, R - L) * Math.max(0, B - T), full = Math.max(1, r.width * r.height);
  if (fa < 0.25 * full) return {offscreen: true};
  const face = {l: Math.round(L), t: Math.round(T), r: Math.round(R), b: Math.round(B)};
  const G = 24, gw = (R - L) / G, gh = (B - T) / G, grids = new Map(), info = new Map();
  const mark = (key, q, c) => {
    if (q.width < 2 || q.height < 2 || q.width * q.height > 0.6 * innerWidth * innerHeight) return;
    const rc = {left: Math.max(q.left, c.l), top: Math.max(q.top, c.t), right: Math.min(q.right, c.r), bottom: Math.min(q.bottom, c.b)};
    if (rc.right - rc.left < 2 || rc.bottom - rc.top < 2) return;
    if (rc.right <= L || rc.left >= R || rc.bottom <= T || rc.top >= B) return;
    let g = grids.get(key); if (!g) { g = new Uint8Array(G * G); grids.set(key, g); }
    for (let j = 0; j < G; j++) { const y = T + (j + .5) * gh; if (y < rc.top || y > rc.bottom) continue;
      for (let i = 0; i < G; i++) { const x = L + (i + .5) * gw; if (x >= rc.left && x <= rc.right) g[j * G + i] = 1; } }
  };
  // paint order against the speaker: build.py lifts #whip (the speaker layer) to z-index 40 while he is in a card window, so a
  // beat under it (a full scene behind the card) is hidden by him. z of an element = the z-index of its outermost stacking
  // context below #root (0 when auto); equal z: DOM order of the #root children decides.
  const whip = document.getElementById("whip"), root = whip ? whip.parentElement : null;
  const zOf = (n) => { const v = parseInt(getComputedStyle(n).zIndex, 10); return isNaN(v) ? 0 : v; };
  const sctx = (n) => { const c = getComputedStyle(n); return (c.position !== "static" && c.zIndex !== "auto") || parseFloat(c.opacity) < 1 ||
    c.transform !== "none" || c.filter !== "none" || c.isolation === "isolate"; };
  const wz = whip ? zOf(whip) : 0, kids = root ? [...root.children] : [], wi = kids.indexOf(whip);
  const under = (el) => {
    if (!whip || whip.contains(el)) return false;
    let n = el, top = null, z = null;
    while (n && n.parentElement && n !== root) { if (sctx(n)) z = zOf(n); top = n; n = n.parentElement; }
    if (n !== root) return false;
    z = z === null ? 0 : z;
    return z < wz || (z === wz && kids.indexOf(top) < wi);
  };
  // what is really drawn: a clip-path inset (reveal masks start at inset(100%)) or an overflow-hidden parent cuts the box
  const clips = new Map();
  const clipOf = (n) => {
    // #root / body: the frame itself (outside the HyperFrames runtime #root has no height, its overflow would clip everything)
    if (!n || n.nodeType !== 1 || n === document.body || n.id === "root" || n.hasAttribute("data-composition-id")) return {l: 0, t: 0, r: innerWidth, b: innerHeight};
    if (clips.has(n)) return clips.get(n);
    let c = {...clipOf(n.parentElement)};
    const cs = getComputedStyle(n), m = /^inset\(([^)]*)\)/.exec(cs.clipPath || "");
    const ovf = cs.overflow !== "visible" || cs.overflowX !== "visible" || cs.overflowY !== "visible";
    const b0 = n.getBoundingClientRect();
    if (m || (ovf && b0.width > 0 && b0.height > 0)) {
      const b = b0, sx = b.width / (n.offsetWidth || b.width || 1), sy = b.height / (n.offsetHeight || b.height || 1);
      let ins = [0, 0, 0, 0];
      if (m) { const v = m[1].split(/\s+round\s+/)[0].trim().split(/\s+/); while (v.length < 4) v.push(v[v.length === 3 ? 1 : v.length === 2 ? 0 : 0]);
        ins = v.slice(0, 4).map((x, i) => x.endsWith("%") ? parseFloat(x) / 100 * (i % 2 ? b.width : b.height) : parseFloat(x) * (i % 2 ? sx : sy) || 0); }
      c = {l: Math.max(c.l, b.left + ins[3]), t: Math.max(c.t, b.top + ins[0]), r: Math.min(c.r, b.right - ins[1]), b: Math.min(c.b, b.bottom - ins[2])};
    }
    clips.set(n, c); return c;
  };
  const SKIP = "#faceprobe,[data-probe],#aroll,.cutv,.sfr,.grain,.veil,.k-grain,[data-bleed],[data-face-ok],script,style,audio,title";
  const DECO = /glow|-i$|-p$|blob|pt\d/;
  const els = document.querySelectorAll("section.clip *, .capline *, .it");
  let cover = false;                                         // the speaker is under an opaque layer: not on screen
  for (const el of els) {
    if (el.closest(SKIP) || DECO.test(el.id || "")) continue;
    const cl = el.closest(".capline");
    let kind = cl ? "caption" : "graphic", host = cl;
    if (!cl) {
      const sec = el.closest("section.clip");
      if (sec && sec.closest("#swin")) {                    // behind:true: under the speaker cut-out when there is one
        if (document.getElementById("cut-" + sec.id)) continue;
        kind = "behind";
      }
      host = el.closest("[id]");
      if (!host || (sec && !sec.contains(host))) host = sec || el;     // an id outside the beat (#whip, #root) names nothing
      if (host.id && DECO.test(host.id)) continue;
    }
    if (chain(el) < 0.35 || under(el)) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === "hidden") continue;
    const key = kind + "|" + (host.id || host.className || el.tagName);
    const rects = [];
    for (const n of el.childNodes) {
      if (n.nodeType === 3 && /\S/.test(n.nodeValue)) { const rg = document.createRange(); rg.selectNodeContents(n); for (const q of rg.getClientRects()) rects.push(q); }
    }
    const tag = el.tagName.toLowerCase();
    const media = tag === "img" || tag === "video" || tag === "canvas" || (tag === "svg" && !el.parentElement.closest("svg"));
    const bc = cs.backgroundColor.match(/[\d.]+/g) || [];
    const bg = cs.backgroundImage !== "none" || (bc.length >= 3 && (bc.length < 4 || parseFloat(bc[3]) > 0.05));
    // only an opaque background COLOUR counts: a full-frame PNG / gradient can be transparent (Client G v2: a 1080x1920 layer png)
    if (!cover && kind !== "caption" && chain(el) > 0.9 && bc.length >= 3 && (bc.length < 4 || parseFloat(bc[3]) > 0.9)) {
      const q = el.getBoundingClientRect(), c = clipOf(el);   // an opaque backdrop (>= 60 % of the frame, a custom scene's own
      // world) over the whole face = the speaker is not on screen; a smaller opaque card on the face is a row like any graphic
      if (q.width * q.height >= 0.6 * innerWidth * innerHeight && Math.max(q.left, c.l) <= L + 2 && Math.min(q.right, c.r) >= R - 2 && Math.max(q.top, c.t) <= T + 2 && Math.min(q.bottom, c.b) >= B - 2) { cover = true; continue; }
    }
    if ((media || bg) && !el.closest("svg *")) rects.push(el.getBoundingClientRect());
    if (!rects.length) continue;
    if (!info.has(key)) info.set(key, {id: host.id || String(host.className || el.tagName), kind,
      text: (host.innerText || el.innerText || "").replace(/\s+/g, " ").trim().slice(0, 24)});
    const c = clipOf(el);
    for (const q of rects) mark(key, q, c);
  }
  if (cover) return {hidden: true};
  // the core = the detector's own box (face_track adds 0.35 h of hair above, 0.18 h of chin below and 0.12 w a side): a word
  // across the eyes is a small share of a close-up's whole box (Shahd 56 s: 8 %), so the core has its own, lower bar
  const cL = r.left + 0.097 * r.width, cR = r.left + 0.903 * r.width, cT = r.top + 0.229 * r.height, cB = r.top + 0.882 * r.height;
  const inCore = [];
  for (let j = 0; j < G; j++) for (let i = 0; i < G; i++) { const x = L + (i + .5) * gw, y = T + (j + .5) * gh; if (x >= cL && x <= cR && y >= cT && y <= cB) inCore.push(j * G + i); }
  const out = [];
  grids.forEach((g, key) => { let n = 0; for (const v of g) n += v; const pct = Math.round(100 * n / (G * G));
    let k = 0; for (const c of inCore) k += g[c]; const core = inCore.length ? Math.round(100 * k / inCore.length) : 0;
    if (pct > LIM.box || core > LIM.core) out.push({...info.get(key), pct, core}); });
  return {rows: out, face};
}
"""


LIMITS = {"box": 15, "core": 8}   # a row above: % of the whole face box (old bar) OR % of the detector core (eyes-mouth), tuned by eye on Shahd (patch 118)


def speaker_hidden_windows(beats, speaker=(), D=0.0):
    """Beats that hide the speaker (the build's solid windows): a full scene / B-roll / kinetic, custom full or solid.
    Not hidden: scene bg:"none" (floats over him), behind:true (sits under his cut-out), and any moment the speaker is in a
    card window (build.py lifts #whip to z-index 40 over the full scenes): the page decides those (Client I's card layout)."""
    spk = sorted(speaker or [], key=lambda e: float(e["t"]))
    win = [(float(e["t"]), float(spk[k + 1]["t"]) if k + 1 < len(spk) else D) for k, e in enumerate(spk) if e.get("mode") == "window"]
    out = []
    for b in beats:
        typ, t = b.get("type"), float(b["t"])
        if b.get("behind"):
            continue
        if (typ in ("kinetic", "broll") or (typ == "scene" and b.get("bg", "gradient") != "none")
                or b.get("full") or (typ == "custom" and b.get("solid"))):
            out.append((t, t + float(b.get("dur", 0))))
    cut_out = []
    for a, b in out:           # take the card-window moments out of each hidden window
        segs = [(a, b)]
        for wa, wb in win:
            segs = [x for s0, s1 in segs for x in ((s0, min(s1, wa)), (max(s0, wb), s1)) if x[1] - x[0] > 1e-3]
        cut_out += segs
    return cut_out


class Result(list):
    stats = {}


def _save(P, res, err):
    try:
        rep = {"ran_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "ran": err is None, "reason": err,
               "stats": getattr(res, "stats", {}), "rows": list(res or [])}
        with open(os.path.join(P["build"], "face_report.json"), "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=1)
    except OSError:
        pass


def run(project, step=0.25):
    P = proj_paths(project)
    res, err = _run(P, step)
    if os.path.isdir(P["build"]):
        _save(P, res, err)
    return res, err


def _run(P, step):
    idx = os.path.join(P["build"], "hf", "index.html")
    fj = os.path.join(P["analysis"], "face.json")
    if not os.path.exists(idx):
        return None, "no built page (05_build/hf/index.html): build first"
    rp = os.path.join(P["build"], "plan_resolved.json")
    plan = load(rp) if os.path.exists(rp) else {}
    beats = plan.get("beats", [])
    if plan.get("mode") == "motion" and not plan.get("speaker"):
        r = Result()
        r.stats = {"nothing": "motion reel without the speaker on screen"}
        return r, None
    if not os.path.exists(fj):
        return None, "no 02_analysis/face.json (run analyze.py / face_track.py)"
    face = load(fj)
    if face.get("no_face") or not any(len(s) > 1 and s[1] is not None for s in face.get("samples", [])):
        return None, "no face was detected in the speaker video (02_analysis/face.json no_face: placeholder / no talking head); check by eye"
    import cut
    import face_track
    cj = os.path.join(P["build"], "cuts.json")
    tm = cut.take_map(load(cj)) if os.path.exists(cj) else []
    note = "" if tm else "cuts.json has no take map (old cut): source time = edit time"
    fw, fh = float(face.get("w") or W), float(face.get("h") or H)
    sc = max(W / fw, H / fh)                      # object-fit: cover (prep.py makes 1080x1920, so normally 1)
    ox, oy = (W - fw * sc) / 2, (H - fh * sc) / 2

    def F_at(te):
        ts = cut.edit_to_src(tm, te) if tm else te
        bx = face_track.box_at(face, ts)
        if not bx:
            return None
        top, bottom, left, right = bx
        return {"l": round(ox + left * sc, 1), "r": round(ox + right * sc, 1), "t": round(oy + top * sc, 1), "b": round(oy + bottom * sc, 1)}

    cdur = float((load(cj) if os.path.exists(cj) else {}).get("duration", 0))
    D = max([float(b["t"]) + float(b.get("dur", 0)) for b in beats] + [cdur + float(plan.get("outro_hold", 0) or 0), 0])
    hidden = speaker_hidden_windows(beats, plan.get("speaker"), D)
    try:
        from playwright.sync_api import sync_playwright
        import safe_check
    except Exception:
        return None, "playwright is not installed"
    groups, st = {}, {"moments": 0, "checked": 0, "speaker_hidden": 0, "no_face": 0, "face_off_frame": 0}
    if note:
        st["note"] = note
    try:      # no Chrome / a browser that will not start must not stop build_all --board (same as read_check)
        exe = safe_check.find_chrome()
        with sync_playwright() as pw:
            br = pw.chromium.launch(headless=True, args=["--no-sandbox"], **({"executable_path": exe} if exe else {}))
            pg = br.new_page(viewport={"width": W, "height": H})
            pg.add_init_script("window.__timelines = window.__timelines || {};")
            pg.goto("file://" + os.path.abspath(idx))
            pg.wait_for_timeout(1500)
            t = 0.0
            while t < D:
                st["moments"] += 1
                if any(a <= t < b for a, b in hidden):
                    st["speaker_hidden"] += 1
                else:
                    res = pg.evaluate(JS, [t, F_at(t), LIMITS])
                    if res.get("error"):
                        br.close()
                        return None, res["error"]
                    if res.get("nostage"):
                        br.close()
                        r = Result()
                        r.stats = {"nothing": "no speaker video on this page"}
                        return r, None
                    if res.get("noface"):
                        st["no_face"] += 1
                    elif res.get("hidden"):
                        st["speaker_hidden"] += 1
                    elif res.get("offscreen"):
                        st["face_off_frame"] += 1
                    else:
                        st["checked"] += 1
                        for r in res.get("rows", []):
                            k = (r["kind"], r["id"])
                            g = groups.get(k)
                            if not g:
                                groups[k] = {"t": round(t, 2), "t1": round(t, 2), "n": 1, "kind": r["kind"], "id": r["id"],
                                             "pct": r["pct"], "core": r.get("core", 0), "text": r["text"], "face": res.get("face")}
                            else:
                                g["t1"], g["n"] = round(t, 2), g["n"] + 1
                                if (r.get("core", 0), r["pct"]) > (g["core"], g["pct"]):
                                    g["pct"], g["core"], g["face"] = r["pct"], r.get("core", 0), res.get("face")
                t = round(t + step, 4)
            br.close()
    except Exception as e:  # noqa: BLE001
        return None, f"{str(e).splitlines()[0][:160] if str(e) else type(e).__name__}"
    out = Result(sorted(groups.values(), key=lambda g: g["t"]))
    out.stats = st
    return out, None


def report(rows, err):
    if err:
        return [f"! FACE CHECK DID NOT RUN: {err}"]
    st = getattr(rows, "stats", {}) or {}
    if st.get("nothing"):
        return [f"face: nothing to check ({st['nothing']})"]
    seen = (f"{st.get('checked', 0)} of {st.get('moments', 0)} moments with the face on screen checked; "
            f"speaker hidden {st.get('speaker_hidden', 0)}, no reliable face box {st.get('no_face', 0)} (none detected, or it jumped between samples), face out of the frame / card "
            f"{st.get('face_off_frame', 0)}" + (f"; {st['note']}" if st.get("note") else ""))
    if not rows:
        return [f"face: OK (nothing covers the face, real position per moment: {seen})"]
    out = [f"# face: {seen}"]
    heads = {"graphic": "! FACE: {n} graphic(s) cover the speaker's face: move them off the face (the box follows zoom / punch / card) "
                        "or make the scene full (speaker hidden)",
             "caption": "! FACE CAPTION: {n} caption line(s) sit on the face: move the caption zone for that take (captions.y) "
                        "or a smaller punch there",
             "behind": "! FACE BEHIND: {n} behind item(s) drawn OVER the face: no speaker cut-out yet (run cutout.py <project>) "
                       "or move the text off the face"}
    for kind in ("graphic", "caption", "behind"):
        rs = [r for r in rows if r["kind"] == kind]
        if not rs:
            continue
        out.append(heads[kind].format(n=len(rs)))
        for r in rs[:20]:
            span = f"{r['t']:6.2f}s" + (f"-{r['t1']:.2f}s" if r["t1"] > r["t"] else "")
            out.append(f"  {span:16s} {r['pct']:3d}% of the face box, {r.get('core', 0):3d}% of eyes-mouth  [{r['id']}] {r['text']}")
        if len(rs) > 20:
            out.append(f"  ... {len(rs) - 20} more in 05_build/face_report.json")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--step", type=float, default=0.25)
    a = ap.parse_args()
    print("\n".join(report(*run(a.project, a.step))))


if __name__ == "__main__":
    main()
