#!/usr/bin/env python3
"""Runtime safe-margin check: opens the built composition, seeks to the check times and measures every
visible piece of text / prop / image against the platform safe box (Instagram/TikTok UI covers the top
250 px and the bottom 420 px; 60 px left, 150 px right for the buttons).

    python safe_check.py <project> [--times 1.2 3.4 ...] [--slack 10]

Skipped on purpose: anything marked data-bleed (backgrounds, shapes, bleed:true items), the speaker video,
things that are (almost) transparent, the captions' own lane is checked against the same box.
Needs python `playwright` (pip install playwright --break-system-packages) and a Chrome:
HYPERFRAMES_BROWSER_PATH, or `npx hyperframes browser path`, or playwright's own. If none is available the
check says so and returns nothing (it never blocks the pipeline).
Exit code 0 always; the report lists violations as  time  what  edge  px-over. Writes 05_build/safe_report.json every run
(ran_at, ran, reason, sampler, rows; patch 120): build_all.py / check_summary.py count its rows.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

from _common import hf_cmd, H, W, load, proj_paths
from _hf import SAFE_BOTTOM, SAFE_LEFT, SAFE_RIGHT, SAFE_TOP

JS = r"""
([t, box]) => {
  const tl = window.__timelines && window.__timelines.main;
  if (!tl) return {error: "no timeline"};
  tl.pause(); tl.time(t, false);
  if (window.__hf && window.__hf.seek) { try { window.__hf.seek(t); } catch (e) {} }
  const out = [];
  const opac = (el) => {
    // the runtime hides a clip outside [data-start, data-start+data-duration]; without it we do the same here
    const c = el.closest(".clip[data-start]");
    if (c) {
      const a = parseFloat(c.dataset.start), d = (c.dataset.heldFrom ? parseFloat(c.dataset.heldFrom) - parseFloat(c.dataset.start) : parseFloat(c.dataset.duration || "0"));
      if (t < a + 0.04 || (d > 0 && t > a + d - 0.04)) return 0;
      if (c.classList.contains("scene") && t < a + 0.4) return 0;   // items are still flying in: judged when they have landed
    }
    let o = 1, n = el;
    while (n && n.nodeType === 1) {
      const cs = getComputedStyle(n);
      if (cs.display === "none" || cs.visibility === "hidden") return 0;
      o *= parseFloat(cs.opacity);
      if (n.hasAttribute && n.hasAttribute("data-bleed")) return -1;
      if (n.id === "aroll" || n.id === "swin" || n.classList.contains("sfr") || n.classList.contains("grain") || n.classList.contains("bmedia")) return -1;
      n = n.parentElement;
    }
    return o;
  };
  const test = (label, r, el) => {
    if (r.width < 2 || r.height < 2) return;
    const o = opac(el);
    if (o < 0.35) return;
    const L = r.left, T = r.top, R = r.right, B = r.bottom;
    // wholly outside the frame = nobody sees it (a card parked off screen before it slides in): Client G 2026-10-12 failed QA
    // on 'خصم' 'left +827px' while that card was still waiting outside the frame
    if (R <= 0 || L >= %W% || B <= 0 || T >= %H%) return;
    const over = {left: box.l - L, top: box.t - T, right: R - box.r, bottom: B - box.b};
    for (const k in over) if (over[k] > 0) out.push({what: label, edge: k, px: Math.round(over[k]), rect: [Math.round(L), Math.round(T), Math.round(R), Math.round(B)]});
  };
  // text nodes
  const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = tw.nextNode())) {
    const s = n.textContent.trim();
    if (!s) continue;
    const p = n.parentElement;
    if (!p || p.closest("script,style,audio,video,title")) continue;
    const rg = document.createRange(); rg.selectNodeContents(n);
    const r = rg.getBoundingClientRect();
    test(s.slice(0, 24), r, p);
  }
  // props / images / panels inside scene items
  document.querySelectorAll(".it:not([data-bleed]) svg, .it:not([data-bleed]) .imgwrap, .it:not([data-bleed]) .panel").forEach(el => {
    if (el.closest(".dimwrap") && false) return;
    test("[" + (el.className && el.className.baseVal !== undefined ? "svg" : el.className) + "] " + (el.closest(".it") || {}).id, el.getBoundingClientRect(), el);
  });
  return {rows: out};
}
""".replace("%W%", str(W)).replace("%H%", str(H))


def find_chrome():
    p = os.environ.get("HYPERFRAMES_BROWSER_PATH")
    if p and os.path.exists(p):
        return p
    npx = shutil.which("npx") or shutil.which("npx.cmd")
    if npx:
        try:
            r = subprocess.run([*hf_cmd(), "browser", "path"], capture_output=True, text=True, timeout=90)
            for line in (r.stdout or "").splitlines():
                line = line.strip()
                if line and os.path.exists(line):
                    return line
        except Exception:
            pass
    return None


def _save(P, rows, err, times, given):
    """patch 120: the report is ALWAYS written (with ran_at), also when clean or when the check could not run: a clean run used to leave
    the previous build's rows behind (Client I: safe_report 11:13 older than size_report 11:26), so nobody could trust the file."""
    if not os.path.isdir(P["build"]):
        return
    try:
        rep = {"ran_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "ran": err is None, "reason": err,
               "sampler": "given times" if given else "dense (landings, beats, seams, 1.5 s grid; up to 60)",
               "times": len(times or []), "rows": list(rows or [])}
        with open(os.path.join(P["build"], "safe_report.json"), "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=1)
    except OSError:
        pass


def run(project, times=None, slack=10, quiet=False, save=True):
    """Exit-0 check. Without `times` it uses its own dense sampler (render.py --check and qa.py both call it that way since patch 120).
    Writes 05_build/safe_report.json {ran_at, ran, reason, sampler, times, rows} every time (save=False: a probe that must not)."""
    P = proj_paths(project)
    given = bool(times)
    used = []
    rows, err = _run(P, times, slack, used)
    if save:
        _save(P, rows, err, used, given)
    return rows, err


def _run(P, times, slack, used):
    idx = os.path.join(P["build"], "hf", "index.html")
    if not os.path.exists(idx):
        return None, "build first"
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return None, "python playwright not installed (pip install playwright --break-system-packages); safe check skipped"
    if not times:
        # scene-item landings + the middle of every beat + every cut + a 1.5 s grid: check_times.json alone is EMPTY on a talk-led
        # reel (no scene items), so QA said "OK" while checking nothing (Client A metro P1: a title 15 px out of the safe area passed)
        ct = os.path.join(P["build"], "check_times.json")
        times = load(ct) if os.path.exists(ct) else []
        rp = os.path.join(P["build"], "plan_resolved.json")
        cj = os.path.join(P["build"], "cuts.json")
        D = 0.0
        if os.path.exists(cj):
            c = load(cj)
            D = float(c.get("duration", 0))
            times += [s + 0.25 for s in c.get("seams", [])]
        if os.path.exists(rp):
            for b in load(rp).get("beats", []):
                try:
                    times.append(float(b["t"]) + min(0.9, float(b.get("dur", 2)) * 0.5))
                except (KeyError, TypeError, ValueError):
                    pass
        times += [0.5 + 1.5 * k for k in range(int(D / 1.5))]
        times = sorted({round(t, 2) for t in times if isinstance(t, (int, float)) and (not D or t < D - 0.05)})
        if len(times) > 60:
            times = [times[int(i * (len(times) - 1) / 59)] for i in range(60)]
        if not times:
            return None, "no check times (no cuts.json / plan): safe check skipped"
    used[:] = list(times)
    box = {"l": SAFE_LEFT - slack, "t": SAFE_TOP - slack, "r": SAFE_RIGHT + slack, "b": SAFE_BOTTOM + slack}
    exe = find_chrome()
    rows = []
    try:
        with sync_playwright() as pw:
            kw = {"executable_path": exe} if exe else {}
            br = pw.chromium.launch(headless=True, args=["--no-sandbox", "--autoplay-policy=no-user-gesture-required"], **kw)
            pg = br.new_page(viewport={"width": W, "height": H})
            pg.add_init_script("window.__timelines = window.__timelines || {};")
            pg.goto("file://" + os.path.abspath(idx))
            pg.wait_for_timeout(1500)
            for t in sorted(set(round(x, 3) for x in times)):
                res = pg.evaluate(JS, [t, box])
                if res.get("error"):
                    br.close()
                    return None, "safe check: " + res["error"]
                seen = set()
                later = None
                for r in res["rows"]:
                    key = (r["what"], r["edge"])
                    if key in seen:
                        continue
                    seen.add(key)
                    # an item in the middle of its entrance (a slam that starts bigger than the frame and shrinks into place) is not a
                    # layout error: QA failed Locanda CUTS1 on 'استنى' at 0.35 s / 0.5 s while it was still landing. Judge it 0.12 s later:
                    # if its box changed size by > 8 % it is still animating, so this sample is skipped (the landed frame is checked anyway)
                    if later is None:
                        later = pg.evaluate(JS, [t + 0.12, box]).get("rows", [])
                    def size(rc):
                        return (rc[2] - rc[0]) * (rc[3] - rc[1])
                    nxt = [x for x in later if x["what"] == r["what"]]
                    a0 = size(r["rect"])
                    if a0 > 0 and (not nxt or abs(size(nxt[0]["rect"]) - a0) / a0 > 0.08):
                        continue
                    # same for a slide: a box that moved > 30 px in those 0.12 s (250 px/s) is still flying in or out
                    rc, rn = r["rect"], nxt[0]["rect"]
                    if abs((rc[0] + rc[2]) - (rn[0] + rn[2])) / 2 > 30 or abs((rc[1] + rc[3]) - (rn[1] + rn[3])) / 2 > 30:
                        continue
                    rows.append({"t": t, **r})
            br.close()
    except Exception as e:  # never block the pipeline
        return None, f"safe check skipped ({str(e).splitlines()[0][:120]})"
    return rows, None


def report(rows, err):
    if err:
        return [f"! {err}"]
    if not rows:
        return ["safe margins: OK (every visible text/prop/image inside the safe box at all check times)"]
    out = [f"! SAFE MARGINS: {len(rows)} item(s) leave the safe box "
           f"(L{SAFE_LEFT} T{SAFE_TOP} R{SAFE_RIGHT} B{SAFE_BOTTOM}); fix the position/size or set bleed:true if it is meant to bleed"]
    out += [f"  {r['t']:7.2f}s  {r['what']:<34s} {r['edge']:<6s} +{r['px']}px  rect {r['rect']}" for r in rows[:30]]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--times", nargs="*", type=float)
    ap.add_argument("--slack", type=int, default=10)
    a = ap.parse_args()
    rows, err = run(a.project, a.times, a.slack)     # writes 05_build/safe_report.json (always, with ran_at)
    print("\n".join(report(rows, err)))


if __name__ == "__main__":
    main()
