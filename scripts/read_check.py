#!/usr/bin/env python3
"""Reading-time check: is every line of on-screen text (scene titles, labels, numbers; not the captions) on screen, complete and
still, long enough to be READ? Ziad on Locanda CUTS (2026-10-06): "the pace was fast, the motion scenes don't give you time to read
the words, and it shows it is AI". The build cannot see this (custom scenes animate their own text), so it is measured in the page.

    python read_check.py <project> [--step 0.1] [--wps 3.3]

Samples the built composition every `step` s. Per text block (a scene item `.it`, else the nearest element with an id) it keeps the
longest stretch where the block's FULL text is visible (opacity >= 0.85) and moving slower than 60 px/s (slow drifts read fine).
Needed time = 0.6 s + words / wps (default 3.3 words/s, ~0.9 s for one word, ~2.4 s for six).
Prints the blocks that are too short + the reel's overall text pace.
Pass-through text (item `"pass": true`, or `data-pass` / class `pass` in a custom scene) may fly by fast (Ziad: "or let them pass
quickly but SMOOTH"): it is not timed, it is checked for smoothness instead (no opacity cut in/out, no jump > 300 px in 0.1 s).
WORD ORDER (patch 117): English words / numbers inside an Arabic line laid out reversed, or a number split in two. Exit 0 always; its `! READING TIME` rows make build_all.py exit 4 (patch 120, check_summary.py).
"""
import argparse
import json
import os
import re
import time

from _common import H, W, load, proj_paths

JS = r"""
(t) => {
  const tl = window.__timelines && window.__timelines.main;
  if (!tl) return {error: "no timeline"};
  tl.pause(); tl.time(t, false);
  if (window.__hf && window.__hf.seek) { try { window.__hf.seek(t); } catch (e) {} }
  const opac = (el) => {
    const c = el.closest(".clip[data-start]");
    if (c) {
      const a = parseFloat(c.dataset.start), d = (c.dataset.heldFrom ? parseFloat(c.dataset.heldFrom) - parseFloat(c.dataset.start) : parseFloat(c.dataset.duration || "0"));
      if (t < a || (d > 0 && t > a + d)) return 0;
    }
    let o = 1, n = el;
    while (n && n.nodeType === 1) {
      const cs = getComputedStyle(n);
      if (cs.display === "none" || cs.visibility === "hidden") return 0;
      o *= parseFloat(cs.opacity);
      n = n.parentElement;
    }
    return o;
  };
  const groups = {};
  const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n, k = 0;
  while ((n = tw.nextNode())) {
    const s = n.textContent.replace(/\s+/g, " ").trim();
    if (!s || !/[\p{L}\p{N}]/u.test(s)) continue;
    const p = n.parentElement;
    if (!p || p.closest("script,style,audio,video,title,.capline")) continue;
    const g = p.closest(".it") || p.closest("[id]") || p;
    const id = g.id || ("anon" + (k++));
    const rg = document.createRange(); rg.selectNodeContents(n);
    const r = rg.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) continue;
    if (r.right < 0 || r.left > %W% || r.bottom < 0 || r.top > %H%) continue;
    const e = groups[id] || (groups[id] = {all: [], vis: [], x: 0, y: 0, w: 0, c: 0, h: 0, o: 0, pass: false});
    e.all.push(s); e.h = Math.max(e.h, r.height);
    const op = opac(p); e.o = Math.max(e.o, op); if (p.closest("[data-pass], .pass")) e.pass = true;
    if (!e.c) { e.x0 = r.left + r.width / 2; e.y0 = r.top + r.height / 2; }
    if (op >= 0.85) { e.vis.push(s); e.x += r.left + r.width / 2; e.y += r.top + r.height / 2; e.w += r.width; e.c++; }
  }
  // patch 117: word order of English / numbers inside an Arabic line. Two DOM-neighbour word spans that both read left to right
  // and sit on one line must be laid out left to right; a lone fraction span (".4") means a split number.
  const bidi = [];
  const AR = /[ء-يٮ-ۓۺ-ۿݐ-ݿ]/, LT = /[A-Za-z0-9À-ɏ]/;
  const ltr = (s) => LT.test(s) && !AR.test(s);
  document.querySelectorAll(".capbox, .txt, .hook, .stack, .line, .chiptitle, .clabel, .bcap, [class*='k-']").forEach((box) => {
    if (opac(box) < 0.5) return;
    const ws = [...box.querySelectorAll(".cw, .w")].filter((e) => !e.querySelector(".cw, .w"));
    for (let i = 0; i + 1 < ws.length; i++) {
      const a = ws[i], b = ws[i + 1], ta = a.textContent.trim(), tb = b.textContent.trim();
      if (/^[.,٫]\d+$/.test(tb) && /^\d+$/.test(ta)) bidi.push(ta + " | " + tb + "  (split number)");
      if (!ltr(ta) || !ltr(tb)) continue;
      // layout boxes (offset*), not the animated rects: an entering word is scaled / shifted; a kinetic line break between them = 2 lines
      let brk = false;
      for (let n = a.nextSibling; n && n !== b; n = n.nextSibling) if (n.nodeType === 1 && n.matches(".ckbr, br")) brk = true;
      if (brk || a.offsetParent !== b.offsetParent || !a.offsetWidth || !b.offsetWidth) continue;
      if (Math.abs(a.offsetTop + a.offsetHeight - b.offsetTop - b.offsetHeight) > Math.min(a.offsetHeight, b.offsetHeight) / 2) continue;
      if (a.offsetLeft > b.offsetLeft) bidi.push(ta + " " + tb + "  (shows as \"" + tb + " " + ta + "\")");
    }
  });
  const out = {};
  for (const id in groups) {
    const e = groups[id];
    out[id] = {full: e.all.join(" "), vis: e.vis.join(" "), x: e.c ? e.x / e.c : 0, y: e.c ? e.y / e.c : 0, w: e.w, h: e.h, o: e.o, pass: e.pass, x0: e.x0, y0: e.y0};
  }
  return {g: out, bidi: bidi};
}
""".replace("%W%", str(W)).replace("%H%", str(H))


MIN_H = 44   # px line height on the 1080x1920 canvas: smaller text is decoration


def words(s):
    return len(re.findall(r"[^\W_]+", s))


def run(project, step=0.1, wps=3.3, save=True):
    """Writes 05_build/read_report.json every run (patch 120: ran_at, ran, reason + the result; it was written only when the check ran,
    so an error left the previous build's file behind)."""
    P = proj_paths(project)
    res, err = _run(P, step, wps)
    if save and os.path.isdir(P["build"]):
        rep = dict(res or {"rows": []})
        rep.update({"ran_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "ran": err is None, "reason": err})
        try:
            with open(os.path.join(P["build"], "read_report.json"), "w", encoding="utf-8") as f:
                json.dump(rep, f, ensure_ascii=False, indent=1)
        except OSError:
            pass
    return res, err


def _run(P, step, wps):
    idx = os.path.join(P["build"], "hf", "index.html")
    if not os.path.exists(idx):
        return None, "build first"
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return None, "python playwright not installed: reading check skipped"
    import safe_check
    cj, rp = os.path.join(P["build"], "cuts.json"), os.path.join(P["build"], "plan_resolved.json")
    D = float(load(cj).get("duration", 0)) if os.path.exists(cj) else 0.0
    edges = []   # beat starts / ends: a block leaving with its whole scene is the scene's transition, not a text pop
    if os.path.exists(rp):
        for b in load(rp).get("beats", []):
            try:
                D = max(D, float(b["t"]) + float(b.get("dur", 0)))
                edges += [float(b["t"]), float(b["t"]) + float(b.get("dur", 0))]
            except (KeyError, TypeError, ValueError):
                pass
    if D <= 0:
        return None, "no duration (cuts.json / plan): reading check skipped"
    ts = [round(i * step, 3) for i in range(int(D / step) + 1)]
    track = {}   # id -> {"text", "best", "run", "start", "best_at", "prev"}
    bidi = {}    # reversed / split words -> first time seen (patch 117)
    exe = safe_check.find_chrome()
    try:
        with sync_playwright() as pw:
            br = pw.chromium.launch(headless=True, args=["--no-sandbox"], **({"executable_path": exe} if exe else {}))
            pg = br.new_page(viewport={"width": W, "height": H})
            pg.add_init_script("window.__timelines = window.__timelines || {};")
            pg.goto("file://" + os.path.abspath(idx))
            pg.wait_for_timeout(1500)
            for t in ts:
                res = pg.evaluate(JS, t)
                if res.get("error"):
                    br.close()
                    return None, "reading check: " + res["error"]
                for x in res.get("bidi", []):
                    bidi.setdefault(x, t)
                seen = set()
                for gid, g in res["g"].items():
                    seen.add(gid)
                    full = g["full"]
                    if words(full) == 0:
                        continue
                    e = track.setdefault(gid, {"text": full, "best": 0.0, "run": 0.0, "start": t, "best_at": t, "prev": None, "first": t, "h": 0, "pass": False, "snaps": [], "po": 0.0, "pp": None})
                    e["h"] = max(e["h"], g.get("h", 0))
                    e["pass"] = e["pass"] or g.get("pass", False)
                    # smoothness (what "fast but smooth" needs): no cut-in / cut-out of the opacity, no teleport between two samples
                    if abs(g["o"] - e["po"]) > 0.6:
                        e["snaps"].append((t, "cut in" if g["o"] > e["po"] else "cut out"))
                    pos = (g.get("x0") or 0, g.get("y0") or 0)
                    if e["pp"] and g["o"] > 0.3 and e["po"] > 0.3 and ((pos[0] - e["pp"][0]) ** 2 + (pos[1] - e["pp"][1]) ** 2) ** 0.5 > 300:
                        e["snaps"].append((t, "jump"))
                    e["po"], e["pp"] = g["o"], pos
                    if len(full) > len(e["text"]):
                        e["text"] = full
                    ok = bool(g["vis"]) and g["vis"] == full and g["w"] > 0
                    if ok and e["prev"]:
                        px, py, pw_ = e["prev"]
                        moved = ((g["x"] - px) ** 2 + (g["y"] - py) ** 2) ** 0.5 / step
                        ok = moved <= 60 and abs(g["w"] - pw_) <= 0.04 * max(pw_, 1)
                    if ok:
                        if e["run"] == 0:
                            e["start"] = t
                        e["run"] += step
                        if e["run"] > e["best"]:
                            e["best"], e["best_at"] = e["run"], e["start"]
                    else:
                        e["run"] = 0.0
                    e["prev"] = (g["x"], g["y"], g["w"]) if g["vis"] else None
                for gid, e in track.items():
                    if gid not in seen:
                        if e["po"] > 0.6:
                            e["snaps"].append((t, "cut out"))
                        e["run"], e["prev"], e["po"], e["pp"] = 0.0, None, 0.0, None
            br.close()
    except Exception as e:  # never block the pipeline
        return None, f"reading check skipped ({str(e).splitlines()[0][:120]})"
    rows = []
    for gid, e in track.items():
        if e["h"] < MIN_H:      # small UI chrome (v1, timers, tiny labels): decoration, nobody needs to read it
            continue
        n = words(e["text"])
        need = 0.6 + n / wps
        rows.append({"id": gid, "text": e["text"][:48], "words": n, "have": round(e["best"], 2), "need": round(need, 2),
                     "at": round(e["best_at"] if e["best"] else e["first"], 2), "pass": e["pass"], "snaps": e["snaps"][:3],
                     "short": (not e["pass"]) and e["best"] + 1e-6 < need})
        rows[-1]["snaps"] = [x for x in e["snaps"] if all(abs(x[0] - g) > 0.15 for g in edges)][:3]
    rows.sort(key=lambda r: r["at"])
    return {"rows": rows, "dur": D, "words": sum(r["words"] for r in rows if not r["pass"]),
            "bidi": [{"at": round(v, 2), "words": k} for k, v in sorted(bidi.items(), key=lambda kv: kv[1])]}, None


def report(res, err):
    if err:
        return [f"! {err}"]
    rows = res["rows"]
    short = [r for r in rows if r["short"]]
    pace = res["words"] / max(res["dur"], 0.1)
    out = [f"on-screen text: {len(rows)} blocks, {res['words']} words in {res['dur']:.1f}s ({pace:.1f} words/s besides the captions)"]
    if pace > 1.6:
        out.append(f"! TEXT PACE {pace:.1f} words/s on screen besides the captions: too much to read; cut words or give scenes more time")
    if res.get("bidi"):
        out.append(f"! WORD ORDER: {len(res['bidi'])} English / number pair(s) show reversed or split (rebuild with build.py >= patch 117; "
                   "a custom scene: wrap the run in <span class=\"brun\" dir=\"ltr\">, write a number as one word)")
        out += [f"  {b['at']:6.2f}s  {b['words']}" for b in res["bidi"][:15]]
    rough = [r for r in rows if r["pass"] and r["snaps"]]
    if rough:
        out.append(f"! NOT SMOOTH: {len(rough)} pass-through text block(s) (pass:true, allowed to fly by fast) cut in / out or jump instead of "
                   "flowing: give them an eased entrance and exit (slide / blur / scale, >= 0.2 s) and a continuous move")
        out += [f"  {r['at']:6.2f}s  {', '.join(f'{k} @{x:.1f}s' for x, k in r['snaps'])}  [{r['id']}] {r['text']}" for r in rough[:15]]
    if not short:
        out.append("reading time: OK (every text block that carries the message is complete and still long enough to read)")
        return out
    out.append(f"! READING TIME: {len(short)} text block(s) are not on screen, complete and still long enough to read "
               "(Ziad: 'no time to read the words, it looks AI'). Fix each one: land the text earlier, hold it still longer, "
               "make the scene longer, or cut words; or, if it is only texture and not the message, mark it pass:true (`data-pass` in a custom scene) and make it fly by SMOOTHLY. Never just speed the animation up.")
    out += [f"  {r['at']:6.2f}s  {r['have']:.1f}s of {r['need']:.1f}s needed  {r['words']:2d} words  [{r['id']}] {r['text']}" for r in short[:25]]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--step", type=float, default=0.1)
    ap.add_argument("--wps", type=float, default=3.3)
    a = ap.parse_args()
    res, err = run(a.project, a.step, a.wps)      # writes 05_build/read_report.json (always, with ran_at)
    print("\n".join(report(res, err)))


if __name__ == "__main__":
    main()
