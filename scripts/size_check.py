#!/usr/bin/env python3
"""Size check: does every scene have something BIG, is every text readable on a phone, and does the spoken caption word keep
its space?
Client G 2026-10-12: several moments were made only of small pills and a stock icon («العرض الأساسي», the PDF icon, the dashed box),
and the popped caption word glued to its neighbour ("تصيغالعرض"). No check measured any of it.

    python size_check.py <project> [--step 0.25] [--hero-text 60] [--hero-gfx 300] [--min-text 32] [--min-gap 6]

(1) NO HERO: a scene / card (>= 1 s) whose biggest text never reaches --hero-text px and whose biggest graphic (picture, svg, card;
    its longer side) never reaches --hero-gfx px, with no picture world behind it: a moment made only of small things. Calibrated on
    Ziad's reels (2026-10-14): Client G 2026-10-12 had 3 such moments; Client A metro P1, Locanda CUTS / CUTS1 and فاطمة IMG_1515 none.
(2) SMALL TEXT: a text block (not the captions, not pass-through texture, not bleed decoration) whose rendered size (CSS font size x
    every scale on the way, SVG included) stays under --min-text px: about 11 pt on a phone, hard to read.
(3) CAPTION GLUE: the spoken caption word, lit and popped, less than --min-gap px of ink from its neighbour.
Exit 0 always (it never blocks the pipeline).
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
  const W = %W%, H = %H%;
  const vis = (el) => {
    const c = el.closest(".clip[data-start]");
    if (c) { const a = parseFloat(c.dataset.start), d = (c.dataset.heldFrom ? parseFloat(c.dataset.heldFrom) - parseFloat(c.dataset.start) : parseFloat(c.dataset.duration || "0")); if (t < a || (d > 0 && t > a + d)) return 0; }
    let o = 1, n = el;
    while (n && n.nodeType === 1) {
      const cs = getComputedStyle(n);
      if (cs.display === "none" || cs.visibility === "hidden") return 0;
      o *= parseFloat(cs.opacity);
      if (n.id === "aroll" || n.id === "swin" || (n.classList && (n.classList.contains("grain") || n.classList.contains("sfr") || n.classList.contains("bmedia")))) return -1;
      n = n.parentElement;
    }
    return o;
  };
  const scaleOf = (el) => {
    if (el instanceof SVGElement) { const m = el.getScreenCTM && el.getScreenCTM(); return m ? Math.hypot(m.a, m.b) : 1; }
    const r = el.getBoundingClientRect();
    if (!el.offsetWidth || !el.offsetHeight) return 1;
    return Math.min(r.width / el.offsetWidth, r.height / el.offsetHeight);
  };
  const on = (r) => r.right > 0 && r.left < W && r.bottom > 0 && r.top < H;
  const alpha = (c) => { const m = (c || "").match(/rgba?\(([^)]+)\)/); if (!m) return 0; const v = m[1].split(",").map(parseFloat); return v.length > 3 ? v[3] : 1; };
  // decoration only: the build's background blobs / grain / vignette / sweep / halftone (a custom scene may name its CONTENT .world)
  const SKIP = "script,style,audio,video,title,.capline,[data-pass],.pass,[data-bleed],.blob,.grain,.vig,.sweep,.ht";
  const texts = [], secs = {};
  document.querySelectorAll("section.clip[data-start]").forEach(sec => {
    const a = parseFloat(sec.dataset.start), d = (sec.dataset.heldFrom ? parseFloat(sec.dataset.heldFrom) - parseFloat(sec.dataset.start) : parseFloat(sec.dataset.duration || "0"));
    if (t < a + 0.3 || t > a + d) return;          // items are still flying in during the first 0.3 s
    const e = {txt: 0, gfx: 0, world: false, a, d};
    const tw = document.createTreeWalker(sec, NodeFilter.SHOW_TEXT);
    let n, k = 0;
    while ((n = tw.nextNode())) {
      const s = n.textContent.replace(/\s+/g, " ").trim();
      const p = n.parentElement;
      if (!s || !/[\p{L}\p{N}]/u.test(s) || !p || p.closest(SKIP) || vis(p) < 0.6) continue;
      const rg = document.createRange(); rg.selectNodeContents(n);
      const r = rg.getBoundingClientRect();
      if (r.width < 2 || r.height < 2 || !on(r)) continue;
      const px = parseFloat(getComputedStyle(p).fontSize) * scaleOf(p);
      e.txt = Math.max(e.txt, px);
      const g = p.closest(".it") || p.closest("[id]") || p;
      texts.push({g: g.id || (sec.id + "-t" + (k++)), s: s.slice(0, 40), px: Math.round(px * 10) / 10});
    }
    sec.querySelectorAll("*").forEach(el => {
      const tag = el.tagName.toLowerCase();
      if (el instanceof SVGElement && tag !== "svg") return;          // an svg counts once, by its root
      const cs = getComputedStyle(el);
      const media = tag === "img" || tag === "video" || tag === "canvas" || /url\(/.test(cs.backgroundImage || "");
      if (media && !e.world && !el.closest("#aroll,#swin")) {          // a picture / map / B-roll world (also inside .world / .bmedia)
        const r = el.getBoundingClientRect();
        let o = 1, n = el;
        while (n && n.nodeType === 1) { const c2 = getComputedStyle(n); if (c2.display === "none" || c2.visibility === "hidden") { o = 0; break; } o *= parseFloat(c2.opacity); n = n.parentElement; }
        if (o >= 0.5 && r.width * r.height >= 0.5 * W * H && on(r)) { e.world = true; return; }
      }
      if (el.closest(SKIP) || vis(el) < 0.5) return;
      const r = el.getBoundingClientRect();
      if (r.width < 4 || r.height < 4 || !on(r)) return;
      if (r.width * r.height >= 0.7 * W * H) return;                   // the scene's own background or a wrapper
      if (media || tag === "svg" || (cs.backgroundImage && cs.backgroundImage !== "none") || alpha(cs.backgroundColor) > 0.15 || parseFloat(cs.borderTopWidth) > 1)
        e.gfx = Math.max(e.gfx, Math.min(Math.max(r.width, r.height), H));   // the longer side: a tall product card or hair strand counts
    });
    secs[sec.id] = e;
  });
  return {texts, secs};
}
""".replace("%W%", str(W)).replace("%H%", str(H))

GAP_JS = r"""
([id, t]) => {
  const tl = window.__timelines.main; tl.pause(); tl.time(t, false);
  const el = document.getElementById(id);
  if (!el) return null;
  const box = el.closest(".capbox"), r = el.getBoundingClientRect(), gaps = [];
  for (const nb of [el.previousElementSibling, el.nextElementSibling]) {
    if (!nb || !nb.classList.contains("cw")) continue;
    const q = nb.getBoundingClientRect();
    if (Math.min(r.bottom, q.bottom) - Math.max(r.top, q.top) < 0.5 * Math.min(r.height, q.height)) continue;   // another line
    gaps.push(Math.max(q.left - r.right, r.left - q.right));
  }
  return {gaps, stroke: box ? parseFloat(getComputedStyle(box).webkitTextStrokeWidth || "0") : 0, text: el.innerText};
}
"""


def beats_by_section(P):
    """{"b03": (t, dur, idea)} from plan_resolved.json (the build numbers its sections b00, b01 ... in beat order)."""
    rp = os.path.join(P["build"], "plan_resolved.json")
    out, D = {}, 0.0
    for i, b in enumerate(load(rp).get("beats", []) if os.path.exists(rp) else []):
        try:
            t, d = float(b["t"]), float(b.get("dur", 0))
        except (KeyError, TypeError, ValueError):
            continue
        D = max(D, t + d)
        out[f"b{i:02d}"] = (t, d, str(b.get("id") or ""), str(b.get("idea") or b.get("move") or "")[:60])
    cj = os.path.join(P["build"], "cuts.json")
    if os.path.exists(cj):
        D = max(D, float(load(cj).get("duration", 0)))
    return out, D


def run(project, step=0.25, hero_text=60.0, hero_gfx=300.0, min_text=32.0, min_gap=6.0):
    """Writes 05_build/size_report.json every run (patch 120: with ran_at, ran, reason; an error used to leave the old file)."""
    P = proj_paths(project)
    res, err = _run(P, step, hero_text, hero_gfx, min_text, min_gap)
    if os.path.isdir(P["build"]):
        rep = dict(res or {})
        rep.update({"ran_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "ran": err is None, "reason": err})
        try:      # review.py hands it to the critic with read_report.json
            with open(os.path.join(P["build"], "size_report.json"), "w", encoding="utf-8") as f:
                json.dump(rep, f, ensure_ascii=False, indent=1)
        except OSError:
            pass
    return res, err


def _run(P, step, hero_text, hero_gfx, min_text, min_gap):
    idx = os.path.join(P["build"], "hf", "index.html")
    if not os.path.exists(idx):
        return None, "build first"
    try:
        from playwright.sync_api import sync_playwright
        import safe_check
    except Exception:
        return None, "playwright not installed: size check skipped"
    beats, D = beats_by_section(P)
    if D <= 0:
        return None, "no duration (plan / cuts.json): size check skipped"
    html = open(idx, encoding="utf-8").read()
    lit = sorted({(m.group(1), float(m.group(2))) for m in re.finditer(r'tl\.set\("#(cp\d+-\d+)",\{color:"var\(--accent\)"\},([\d.]+)\)', html)}
                 | {(m.group(1), float(m.group(2))) for m in re.finditer(r'tl\.fromTo\("#(cp\d+-\d+)-bg",[^;]*?,([\d.]+)\);', html)})
    groups, secs, glue = {}, {}, []
    try:
        exe = safe_check.find_chrome()
        with sync_playwright() as pw:
            br = pw.chromium.launch(headless=True, args=["--no-sandbox"], **({"executable_path": exe} if exe else {}))
            pg = br.new_page(viewport={"width": W, "height": H})
            pg.add_init_script("window.__timelines = window.__timelines || {};")
            pg.goto("file://" + os.path.abspath(idx))
            pg.wait_for_timeout(1500)
            t = 0.0
            while t < D:
                res = pg.evaluate(JS, round(t, 3))
                if res.get("error"):
                    br.close()
                    return None, "size check: " + res["error"]
                for x in res["texts"]:
                    g = groups.setdefault(x["g"], {"text": x["s"], "px": 0.0, "t": round(t, 2), "n": 0})
                    g["n"] += 1
                    if x["px"] > g["px"]:
                        g["px"], g["text"] = x["px"], x["s"]
                for sid, e in res["secs"].items():
                    s = secs.setdefault(sid, {"txt": 0.0, "gfx": 0.0, "world": False, "a": e["a"], "d": e["d"]})
                    s["txt"], s["gfx"], s["world"] = max(s["txt"], e["txt"]), max(s["gfx"], e["gfx"]), s["world"] or e["world"]
                t += step
            for wid, ws in lit:
                g = pg.evaluate(GAP_JS, [wid, ws + 0.12])
                if g and g["gaps"]:
                    ink = min(g["gaps"]) - g["stroke"]
                    if ink < min_gap:
                        glue.append({"t": round(ws, 2), "id": wid, "text": g["text"], "ink": round(ink, 1)})
            br.close()
    except Exception as e:  # noqa: BLE001  (never block the pipeline)
        return None, f"size check skipped ({str(e).splitlines()[0][:140] if str(e) else type(e).__name__})"
    nohero = []
    for sid, s in secs.items():
        t0, d = s["a"], s["d"]                        # the section's own times; the plan only names it (when the times agree)
        bt, _, bid, idea = beats.get(sid, (None, 0.0, "", ""))
        if bt is None or abs(bt - t0) > 0.05:
            bid, idea = "", ""
        if d >= 1.0 and not s["world"] and s["txt"] < hero_text and s["gfx"] < hero_gfx and (s["txt"] or s["gfx"]):
            nohero.append({"id": bid or sid, "sec": sid, "t": round(t0, 2), "dur": round(d, 1), "txt": round(s["txt"], 1),
                           "gfx": round(s["gfx"]), "idea": idea})
    small = sorted(({"id": k, **v} for k, v in groups.items() if v["px"] < min_text and v["n"] >= 2), key=lambda r: r["t"])
    res = {"nohero": sorted(nohero, key=lambda r: r["t"]), "small": small, "glue": glue, "hero_text": hero_text, "hero_gfx": hero_gfx,
           "min_text": min_text, "words": len(lit), "texts": len(groups), "scenes": len(secs)}
    return res, None


def report(res, err):
    if err:
        return [f"! {err}"]
    out = []
    if res["nohero"]:
        out.append(f"! NO HERO: {len(res['nohero'])} moment(s) made only of small things (biggest text < {res['hero_text']:.0f} px, biggest graphic "
                   f"< {res['hero_gfx']:.0f} px, no picture behind): give each ONE big element that carries the idea (a word at 90 px+, "
                   "a cut-out photo / screen / product, data that fills half the frame), or cut the moment; pills and icons are accents only")
        out += [f"  {r['t']:6.2f}s +{r['dur']:.1f}s  text {r['txt']:5.1f}px  graphic {r['gfx']:4d}px  [{r['id']}] {r['idea']}" for r in res["nohero"][:12]]
    if res["small"]:
        out.append(f"! SMALL TEXT: {len(res['small'])} text block(s) under {res['min_text']:.0f} px (about 11 pt on a phone): make anything that "
                   "must be read 36 px+, or remove it; texture text that is not read: pass:true")
        out += [f"  {r['t']:6.2f}s  {r['px']:5.1f}px  [{r['id']}] {r['text']}" for r in res["small"][:15]]
    if res["glue"]:
        out.append(f"! CAPTION GLUE: {len(res['glue'])} of {res['words']} spoken caption words touch their neighbour when lit: more word "
                   "spacing (captions css) or a smaller pop")
        out += [f"  {r['t']:6.2f}s  {r['ink']:5.1f}px  [{r['id']}] {r['text']}" for r in res["glue"][:12]]
    if not out:
        out.append(f"size: OK (every scene has a big element, {res['texts']} text blocks readable, {res['words']} lit caption words clear "
                   "of their neighbours)")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--step", type=float, default=0.25)
    ap.add_argument("--hero-text", type=float, default=60.0)
    ap.add_argument("--hero-gfx", type=float, default=300.0)
    ap.add_argument("--min-text", type=float, default=32.0)
    ap.add_argument("--min-gap", type=float, default=6.0)
    a = ap.parse_args()
    print("\n".join(report(*run(a.project, a.step, a.hero_text, a.hero_gfx, a.min_text, a.min_gap))))


if __name__ == "__main__":
    main()
