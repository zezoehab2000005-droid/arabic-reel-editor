#!/usr/bin/env python3
"""Contrast check: text that does not stand out from what is behind it (patch 132, review 2026-11-04 finding 17, CRIT-2).

    python contrast_check.py <project> [--grid 4] [--max 60] [--keep]

Ziad's notes it answers: «hook words white on his white thobe», «ghost words dim white on a white wall (unreadable)», «end arrow
invisible on the thobe» (Client D), the Client G hook headline the colour of the wall, red key words on the anatomy (Client J),
«ف كلام مش باين» (Client E). Every other check measures boxes; nothing looked at the pixels behind the text.

How: the real frames of the built page at the board's moments (storyboard.moments() of every beat, the same 3 per beat, reused
from 05_build/hf/snapshots when they are newer than the page) plus a grid every 4 s for the captions (at most 60 moments), each twice: as built ("on")
and with every glyph made transparent ("off": a copy of the page in 05_build/.contrast/off that shares hf/assets through a
junction, removed again at the end). The browser gives each visible text (opacity >= 0.85) its line boxes and fill colour.
For each text, in the "on" frame: the glyph pixels (fill-coloured pixels the text itself changed) and the ring of pixels right
around them (its outline, shadow, plate or the bare background). Contrast = WCAG ratio of the fill colour against the median of
that ring. An outline or a dark shadow raises it; white on a white thobe without one stays near 1:1. A text that changed no pixel
and matches its background is measured against the background alone.

Rows (exit 0 always; advisory: check_summary lists them as notes, the storyboard shows them to Ziad, they never block):
- `! LOW CONTRAST`  under 3:1 (display text: 56 px and up, or a caption) / 4.5:1 (smaller text) AND a colour difference (CIE76
   delta E) under 45 against that ring (a strong hue difference still reads: Client D's lavender #9B95EF on the grey wall), for at
   least one moment.
   Grouped per element with its first-last time and the worst ratio. The fix: an outline / a dark shadow / a plate, or a colour
   that differs from the footage there (ziad-rules 3: readable in time is useless if it cannot be seen).
Not measured (counted in stats): gradient text (background-clip: text), text with a transparent fill and no outline, text whose
glyphs are smaller than 14 px. `data-pass` texture text and `.k-grain` / decoration are skipped.
Writes 05_build/contrast_report.json (ran_at, ran, reason, stats, rows) and, when there are rows, 05_build/contrast_rows.jpg (a crop
of each row's worst moment). REEL_CONTRAST=0 skips it in build_all.py --board. Prints `! CONTRAST CHECK DID NOT RUN: <why>`.
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

from _common import H, W, hf_cmd, load, proj_paths

LIM_BIG, LIM_SMALL, BIG_PX = 3.0, 4.5, 56
DE_MIN = 45          # ... and a colour difference (CIE76) under this: a hue that differs strongly still reads (lavender on grey)

HIDE = ("<style id=\"__contrast_off\">*,*::before,*::after{color:transparent!important;-webkit-text-fill-color:transparent!important;"
        "-webkit-text-stroke-color:transparent!important;text-shadow:none!important;text-decoration-color:transparent!important;"
        "caret-color:transparent!important}svg text,svg tspan,svg textPath{fill:transparent!important;stroke:transparent!important}</style>")

JS = r"""
([t]) => {
  const tl = window.__timelines && window.__timelines.main;
  if (!tl) return {error: "no timeline on the page"};
  tl.pause(); tl.time(t, false);
  const cache = new Map();
  const chain = (n) => {
    if (!n || n.nodeType !== 1) return 1;
    if (cache.has(n)) return cache.get(n);
    const cs = getComputedStyle(n);
    let o = (cs.display === "none" || cs.visibility === "hidden") ? 0 : parseFloat(cs.opacity);
    if (n.matches(".clip[data-start]")) { const a = parseFloat(n.dataset.start), d = (n.dataset.heldFrom ? parseFloat(n.dataset.heldFrom) - parseFloat(n.dataset.start) : parseFloat(n.dataset.duration || "0")); if (t < a || (d > 0 && t > a + d)) o = 0; }
    if (o > 0) o *= chain(n.parentElement);
    cache.set(n, o); return o;
  };
  const SKIP = "#faceprobe,[data-probe],[data-pass],.pass,.k-grain,.grain,.veil,script,style,audio,video,title";
  const DECO = /glow|-i$|-p$|blob|pt\d|grain|veil|shine|spark|particle|confetti/i;
  const groups = new Map();
  const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let nd, k = 0;
  while ((nd = tw.nextNode())) {
    const s = nd.nodeValue.replace(/\s+/g, " ").trim();
    if (!s || !/[\p{L}\p{N}]/u.test(s)) continue;
    const p = nd.parentElement;
    if (!p || p.closest(SKIP)) continue;
    const cap = p.closest(".capline"), sec = p.closest("section.clip");
    if (!cap && !sec) continue;
    let host = cap || p.closest(".it") || p.closest("[id]");
    if (!host || (sec && !sec.contains(host))) host = sec || p;
    if (!cap && DECO.test(host.id || "")) continue;
    const o = chain(p);
    if (o < 0.85) continue;
    const cs = getComputedStyle(p);
    const svg = p instanceof SVGElement;
    const fill = svg ? cs.fill : (cs.webkitTextFillColor && !/currentcolor/i.test(cs.webkitTextFillColor) ? cs.webkitTextFillColor : cs.color);
    const rg = document.createRange(); rg.selectNodeContents(nd);
    const rects = [];
    for (const q of rg.getClientRects()) {
      if (q.width < 2 || q.height < 2 || q.right <= 0 || q.left >= innerWidth || q.bottom <= 0 || q.top >= innerHeight) continue;
      rects.push([Math.max(0, q.left), Math.max(0, q.top), Math.min(innerWidth, q.right), Math.min(innerHeight, q.bottom)]);
    }
    if (!rects.length) continue;
    const key = (cap ? "cap:" : "t:") + (host.id || ("n" + (k++))) + "|" + fill;
    let g = groups.get(key);
    if (!g) { g = {key, id: cap ? (cap.id || "caption") : (host.id || ""), sec: sec ? sec.id : "", cap: !!cap, txt: "", fill,
                   stroke: [parseFloat(cs.webkitTextStrokeWidth) || 0, cs.webkitTextStrokeColor], shadow: cs.textShadow || "none",
                   fs: parseFloat(cs.fontSize) || 0, clipText: /text/.test(cs.webkitBackgroundClip || cs.backgroundClip || ""), rects: []};
              groups.set(key, g); }
    g.txt += (g.txt ? " " : "") + s;
    g.rects.push(...rects);
  }
  return {items: [...groups.values()]};
}
"""


# ---------------------------------------------------------------- colour maths
def _rgba(s):
    m = re.match(r"rgba?\(([^)]*)\)", str(s or "").strip())
    if not m:
        return None
    v = [float(x) for x in re.split(r"[,\s/]+", m.group(1).strip()) if x]
    if len(v) < 3:
        return None
    return v[:3] + [v[3] if len(v) > 3 else 1.0]


def _lin(c):
    import numpy as np
    c = np.asarray(c, dtype=np.float64) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def lum(rgb):
    """WCAG relative luminance of sRGB 0-255 (one colour or an array of them, last axis = 3)."""
    li = _lin(rgb)
    return 0.2126 * li[..., 0] + 0.7152 * li[..., 1] + 0.0722 * li[..., 2]


def lab(rgb):
    """CIE L*a*b* (D65) of sRGB 0-255."""
    import numpy as np
    li = _lin(rgb)
    M = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = li @ M.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def de(a, b):
    """CIE76 colour difference of two sRGB colours: a lavender word on a grey wall differs in hue even at the same brightness."""
    import numpy as np
    return float(np.linalg.norm(lab(np.asarray(a, float)) - lab(np.asarray(b, float))))


def ratio(a, b):
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def _hex(c):
    return "#%02x%02x%02x" % tuple(int(round(x)) for x in c[:3])


# ---------------------------------------------------------------- moments + frames
def moments(P, grid, cap):
    """The board's moments of every beat (storyboard.moments) + a grid for the captions; at most `cap` in all."""
    from storyboard import moments as sb_moments
    rp = os.path.join(P["build"], "plan_resolved.json")
    plan = load(rp) if os.path.exists(rp) else {}
    beats = [b for b in plan.get("beats", []) if "t" in b]
    cj = os.path.join(P["build"], "cuts.json")
    D = max([float(b["t"]) + float(b.get("dur", 0)) for b in beats] + [float((load(cj) if os.path.exists(cj) else {}).get("duration", 0))])
    ts = sorted({x for b in beats for x in sb_moments(float(b["t"]), float(b.get("dur", 2))) if 0 <= x < D - 0.05})
    if len(ts) > cap:
        ts = [ts[int(i * len(ts) / cap)] for i in range(cap)]
    extra = [round(x, 2) for x in [grid * (i + 0.5) for i in range(int(D / grid))] if x < D - 0.1 and all(abs(x - y) > 0.5 for y in ts)]
    room = max(0, cap - len(ts))
    if len(extra) > room:
        extra = [extra[int(i * len(extra) / room)] for i in range(room)] if room else []
    return sorted(ts + extra), D


def _shots(d, page_t=0):
    out = {}
    for f in glob.glob(os.path.join(d, "**", "frame-*-at-*.png"), recursive=True):
        m = re.search(r"-at-([\d.]+)s\.png$", f)
        if m and os.path.getmtime(f) >= page_t - 1:
            out[round(float(m.group(1)), 3)] = f
    return out


def _pick(shots, t):
    if not shots:
        return None
    k = min(shots, key=lambda x: abs(x - t))
    return shots[k] if abs(k - t) < 0.006 else None


def snap(hfdir, ts, outdir, par=None, keep_old=False):
    """hyperframes snapshot of `ts` in parallel runs (REEL_SNAP_PARALLEL, default 3, like the board) -> {t: png}."""
    if not ts:
        return {}
    par = par or int(os.environ.get("REEL_SNAP_PARALLEL", "3") or 3)
    if not keep_old:
        for f in glob.glob(os.path.join(outdir, "**", "*.png"), recursive=True):
            try:
                os.remove(f)
            except OSError:
                pass
    n = max(1, min(par, len(ts)))
    tag = time.strftime("%H%M%S")
    procs = [subprocess.Popen([*hf_cmd(), "snapshot", "--at", ",".join(f"{x:.3f}" for x in ts[k::n]), "--no-end", "--describe", "false",
                               "-o", os.path.join(outdir, f"p{k}_{tag}")], cwd=hfdir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
             for k in range(n)]
    for pr in procs:
        try:
            pr.wait(timeout=1200)
        except subprocess.TimeoutExpired:
            pr.kill()
    return _shots(outdir)


def _junction(src, dst):
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(src, dst)
    else:
        os.symlink(src, dst, target_is_directory=True)


def _unlink_dir(p):
    """Remove a junction / symlink itself (never what it points to)."""
    try:
        if os.path.islink(p) or (hasattr(os.path, "isjunction") and os.path.isjunction(p)):
            os.unlink(p) if os.path.islink(p) else os.rmdir(p)
        elif os.name == "nt" and os.path.isdir(p) and os.stat(p, follow_symlinks=False).st_file_attributes & 0x400:
            os.rmdir(p)      # FILE_ATTRIBUTE_REPARSE_POINT (Python < 3.12 has no isjunction)
    except OSError:
        pass


def off_page(P, work):
    """05_build/.contrast/off: the page with every glyph transparent; hf's folders (assets ...) shared by junctions."""
    hf = os.path.join(P["build"], "hf")
    off = os.path.join(work, "off")
    os.makedirs(off, exist_ok=True)
    links = []
    for n in os.listdir(hf):
        s, d = os.path.join(hf, n), os.path.join(off, n)
        if n in ("snapshots",) or n.startswith("."):
            continue
        if os.path.isdir(s):
            _unlink_dir(d)
            if not os.path.exists(d):
                _junction(s, d)
                links.append(d)
        elif n != "index.html":
            shutil.copy2(s, d)
    doc = open(os.path.join(hf, "index.html"), encoding="utf-8").read()
    i = doc.lower().find("</head>")
    doc = doc[:i] + HIDE + doc[i:] if i >= 0 else HIDE + doc
    with open(os.path.join(off, "index.html"), "w", encoding="utf-8") as f:
        f.write(doc)
    return off, links


# ---------------------------------------------------------------- per text
def measure(it, on, off):
    """{ratio, bare, fill, bg, how} of one text in one moment, or {skip: why}."""
    import numpy as np
    from scipy import ndimage as ndi
    if it.get("clipText"):
        return {"skip": "gradient text"}
    f = _rgba(it.get("fill"))
    sw, sc = it.get("stroke") or [0, None]
    if not f or f[3] < 0.05:
        s = _rgba(sc)
        if sw and sw >= 1 and s and s[3] > 0.05:
            f = s                       # outlined text with a hollow fill: its outline is what reads
        else:
            return {"skip": "transparent fill"}
    rs = np.array(it["rects"], dtype=float)
    l, t, r, b = rs[:, 0].min(), rs[:, 1].min(), rs[:, 2].max(), rs[:, 3].max()
    if b - t < 14:
        return {"skip": "tiny"}
    pad = int(max(4, 0.12 * float(it.get("fs") or 40)))
    x0, y0, x1, y1 = int(max(0, l - pad)), int(max(0, t - pad)), int(min(W, r + pad)), int(min(H, b + pad))
    if x1 - x0 < 4 or y1 - y0 < 4:
        return {"skip": "tiny"}
    A, B = on[y0:y1, x0:x1].astype(np.float32), off[y0:y1, x0:x1].astype(np.float32)
    inside = np.zeros(A.shape[:2], bool)       # the line boxes themselves (not the padding)
    for q in rs:
        inside[max(0, int(q[1]) - y0):max(0, int(q[3]) - y0), max(0, int(q[0]) - x0):max(0, int(q[2]) - x0)] = True
    bgm = np.median(B[inside], axis=0) if inside.any() else np.median(B.reshape(-1, 3), axis=0)
    fill = np.array(f[:3], np.float32) * f[3] + bgm * (1 - f[3])
    Lf, Lb = float(lum(fill)), float(lum(bgm))
    bare = ratio(Lf, Lb)
    dbare = de(fill, bgm)
    D = np.abs(A - B).max(axis=2) > 24
    N = np.abs(A - fill).max(axis=2) < 40
    G = N & ndi.binary_dilation(D, iterations=2) & ndi.binary_dilation(inside, iterations=2)
    area = float(inside.sum())
    if G.sum() < max(12, 0.03 * area):
        if D[inside].mean() < 0.004:
            if bare >= 2.0:
                return {"skip": "not drawn (hidden here)"}
            return {"ratio": bare, "bare": bare, "de": dbare, "fill": _hex(fill), "bg": _hex(bgm), "how": "same as the background"}
        return {"ratio": bare, "bare": bare, "de": dbare, "fill": _hex(fill), "bg": _hex(bgm), "how": "background (thin glyphs)"}
    fs = float(it.get("fs") or 40)
    gap, rad = max(1, int(round(0.02 * fs))), max(3, int(round(0.08 * fs)))
    # the ring right around the glyphs, past their anti-aliased edge: an outline / a shadow / a plate / the bare background
    ring = ndi.binary_dilation(G, iterations=gap + rad) & ~ndi.binary_dilation(G, iterations=gap) & ~N
    if ring.sum() < 8:
        ring = ~N
    if ring.sum() < 8:
        return {"ratio": bare, "bare": bare, "de": dbare, "fill": _hex(fill), "bg": _hex(bgm), "how": "no surround"}
    rc = np.median(A[ring], axis=0)
    best = (ratio(Lf, float(np.median(lum(A[ring])))), de(fill, rc), rc, "glyph ring")
    # the edge right at the glyphs: a thin outline (Client D's ink words with a 3 px white edge) reads even on a busy background
    near = ndi.binary_dilation(G, iterations=max(2, int(round(0.035 * fs)))) & ~G & ~N
    if near.sum() >= 8:
        nc = np.median(A[near], axis=0)
        nr = ratio(Lf, float(np.median(lum(A[near]))))
        if nr > best[0]:
            best = (nr, de(fill, nc), nc, "outline / edge")
    return {"ratio": best[0], "bare": bare, "de": best[1], "fill": _hex(fill), "bg": _hex(bgm), "ring": _hex(best[2]), "how": best[3]}


def run(project, grid=4.0, cap=60, keep=False):
    P = proj_paths(project)
    res, err = _run(P, grid, cap, keep)
    if os.path.isdir(P["build"]):
        try:
            rep = {"ran_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "ran": err is None, "reason": err,
                   "stats": (res or {}).get("stats", {}), "rows": (res or {}).get("rows", [])}
            with open(os.path.join(P["build"], "contrast_report.json"), "w", encoding="utf-8") as f:
                json.dump(rep, f, ensure_ascii=False, indent=1)
        except OSError:
            pass
    return res, err


def _run(P, grid, cap, keep):
    idx = os.path.join(P["build"], "hf", "index.html")
    if not os.path.exists(idx):
        return None, "no built page (05_build/hf/index.html): build first"
    try:
        import numpy as np
        from PIL import Image
        from playwright.sync_api import sync_playwright
        from scipy import ndimage  # noqa: F401
        import safe_check
    except Exception as e:  # noqa: BLE001
        return None, f"missing module ({e})"
    page_t = os.path.getmtime(idx)
    ts, D = moments(P, grid, cap)
    if not ts:
        return None, "no moments (plan_resolved.json has no beats)"
    hf = os.path.dirname(idx)
    work = os.path.join(P["build"], ".contrast")
    os.makedirs(work, exist_ok=True)
    have = _shots(os.path.join(hf, "snapshots"), page_t)     # the storyboard's frames of THIS build
    if keep:      # --keep: frames kept by an earlier --keep run of THIS build are used again (tuning without new snapshots)
        have.update(_shots(os.path.join(work, "on"), page_t))
    on = {t: _pick(have, t) for t in ts}
    miss = [t for t in ts if not on[t]]
    t0 = time.time()
    if miss:
        got = snap(hf, miss, os.path.join(work, "on"), keep_old=keep)
        for t in miss:
            on[t] = _pick(got, t)
    old = _shots(os.path.join(work, "offshots"), page_t) if keep else {}
    need_off = [t for t in ts if not _pick(old, t)]
    links = []
    try:
        offs = dict(old)
        if need_off:
            offdir, links = off_page(P, work)
            offs.update(snap(offdir, need_off, os.path.join(work, "offshots"), keep_old=keep))
            lost = [t for t in need_off if not _pick(offs, t) and on.get(t)]
            if lost:          # parallel Chrome runs drop frames under load (like the board): one more single run for those
                offs.update(snap(offdir, lost, os.path.join(work, "offshots"), par=1, keep_old=True))
        lost_on = [t for t in ts if not on.get(t)]
        if lost_on:
            got = snap(hf, lost_on, os.path.join(work, "on"), par=1, keep_old=True)
            for t in lost_on:
                on[t] = _pick(got, t)
    finally:
        for d in links:
            _unlink_dir(d)
    st = {"moments": len(ts), "reused_board_frames": len(ts) - len(miss), "snap_s": round(time.time() - t0, 1), "measured": 0,
          "skipped": {}, "grid_s": grid}
    pairs = [(t, on.get(t), _pick(offs, t)) for t in ts]
    pairs = [x for x in pairs if x[1] and x[2]]
    if not pairs:
        return None, "hyperframes snapshot gave no frames (run render.py --check to see the lint output)"
    st["frames"] = len(pairs)
    runs, done = {}, []
    try:
        exe = safe_check.find_chrome()
        with sync_playwright() as pw:
            br = pw.chromium.launch(headless=True, args=["--no-sandbox"], **({"executable_path": exe} if exe else {}))
            pg = br.new_page(viewport={"width": W, "height": H})
            pg.add_init_script("window.__timelines = window.__timelines || {};")
            pg.goto("file://" + os.path.abspath(idx))
            pg.wait_for_timeout(1500)
            for t, fon, foff in pairs:
                r = pg.evaluate(JS, [t])
                if r.get("error"):
                    br.close()
                    return None, r["error"]
                A = np.asarray(Image.open(fon).convert("RGB").resize((W, H)))
                B = np.asarray(Image.open(foff).convert("RGB").resize((W, H)))
                for it in r["items"]:
                    m = measure(it, A, B)
                    if "skip" in m:
                        st["skipped"][m["skip"]] = st["skipped"].get(m["skip"], 0) + 1
                        continue
                    st["measured"] += 1
                    big = it["cap"] or float(it.get("fs") or 0) >= BIG_PX
                    need = LIM_BIG if big else LIM_SMALL
                    key = it["key"]
                    g = runs.get(key)
                    if m["ratio"] < need and m["de"] < DE_MIN:
                        row = {"kind": "LOW CONTRAST", "t": round(t, 2), "t1": round(t, 2), "id": it["id"], "sec": it["sec"], "text": it["txt"][:60],
                               "ratio": round(m["ratio"], 2), "need": need, "bare": round(m["bare"], 2), "de": round(m["de"]), "fill": m["fill"],
                               "behind": m.get("ring", m["bg"]), "how": m["how"], "fs": round(float(it.get("fs") or 0)), "n": 1,
                               "box": [int(min(q[0] for q in it["rects"])), int(min(q[1] for q in it["rects"])),
                                       int(max(q[2] for q in it["rects"])), int(max(q[3] for q in it["rects"]))], "frame": fon}
                        if g and t - g["t1"] <= grid + 0.6:
                            g["t1"], g["n"] = round(t, 2), g["n"] + 1
                            if row["ratio"] < g["ratio"]:
                                g.update({k: row[k] for k in ("ratio", "bare", "de", "fill", "behind", "how", "box", "frame", "text")})
                                g["worst_t"] = round(t, 2)
                        else:
                            if g:
                                done.append(g)
                            row["worst_t"] = round(t, 2)
                            runs[key] = row
                    elif g and t - g["t1"] > grid + 0.6:
                        done.append(runs.pop(key))
            br.close()
        rows = sorted(done + list(runs.values()), key=lambda x: x["t"])
        st["rows"] = len(rows)
        cr = os.path.join(P["build"], "contrast_rows.jpg")
        if os.path.exists(cr):
            os.remove(cr)       # never leave the crops of an older build next to this report
        if rows:
            try:
                crops(P, rows)      # before the frames are cleaned up
            except Exception as e:  # noqa: BLE001
                st["crops_error"] = str(e)[:120]
    except Exception as e:  # noqa: BLE001
        return None, f"browser failed ({str(e)[:160]})"
    finally:
        if not keep:
            for sub in ("on", "offshots"):
                shutil.rmtree(os.path.join(work, sub), ignore_errors=True)
    for r in rows:
        r.pop("frame", None)
    return {"stats": st, "rows": rows}, None


def crops(P, rows):
    """05_build/contrast_rows.jpg: the worst moment of each row (the text box + a margin), labelled."""
    from PIL import Image, ImageDraw
    ims = []
    for r in rows[:24]:
        f = r.get("frame")
        if not f or not os.path.exists(f):
            continue
        im = Image.open(f).convert("RGB").resize((W, H))
        x0, y0, x1, y1 = r["box"]
        m = 60
        c = im.crop((max(0, x0 - m), max(0, y0 - m), min(W, x1 + m), min(H, y1 + m)))
        c.thumbnail((520, 300))
        tile = Image.new("RGB", (540, 340), (24, 24, 24))
        tile.paste(c, (10, 34))
        ImageDraw.Draw(tile).text((10, 8), f"{r['worst_t']:.2f}s {r['ratio']:.1f}:1 (needs {r['need']:g}:1) {r['sec']}:{r['id']}"[:70],
                                  fill=(255, 200, 90))
        ims.append(tile)
    if not ims:
        return
    cols = 3
    S = Image.new("RGB", (cols * 540, ((len(ims) + cols - 1) // cols) * 340), (16, 16, 16))
    for i, t in enumerate(ims):
        S.paste(t, ((i % cols) * 540, (i // cols) * 340))
    S.save(os.path.join(P["build"], "contrast_rows.jpg"), quality=86)


def report(res, err):
    if err:
        return [f"! CONTRAST CHECK DID NOT RUN: {err}"]
    st, rows = res["stats"], res["rows"]
    out = [f"contrast: {st['frames']} of {st['moments']} moment(s) ({st['reused_board_frames']} board frames reused, {st['snap_s']} s of snapshots), "
           f"{st['measured']} text measurement(s), {len(rows)} low"
           + (f"; not measured: {', '.join(f'{k} {v}' for k, v in st['skipped'].items())}" if st["skipped"] else "")]
    for r in rows[:30]:
        span = f"{r['t']:6.2f}s" + (f"-{r['t1']:.2f}s" if r["t1"] > r["t"] else "")
        out.append(f"  ! LOW CONTRAST {span:16s} {r['ratio']:.1f}:1 (needs {r['need']:g}:1) [{r['sec']}:{r['id']}] {r['text'][:36]}  "
                   f"fill {r['fill']} on {r['behind']} (colour difference {r['de']}; {r['how']}; {r['fs']} px): add an outline / a dark shadow / a plate, or change the colour")
    if len(rows) > 30:
        out.append(f"  ... {len(rows) - 30} more in 05_build/contrast_report.json")
    if rows:
        out.append("  crops of each row: 05_build/contrast_rows.jpg (advisory: never blocks; Ziad sees them on the board)")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--grid", type=float, default=4.0, help="extra moments every N s for the captions (default 4)")
    ap.add_argument("--max", type=int, default=60, help="at most this many moments (default 60: ~2-4 min of snapshots)")
    ap.add_argument("--keep", action="store_true", help="keep the on / off frames in 05_build/.contrast and reuse the ones an earlier --keep run of this build left (tuning)")
    a = ap.parse_args()
    try:
        print("\n".join(report(*run(a.project, a.grid, a.max, a.keep))))
    except Exception as e:  # noqa: BLE001  (advisory: never stops the board)
        print(f"! CONTRAST CHECK DID NOT RUN: {str(e)[:200]}")


if __name__ == "__main__":
    sys.exit(main())
