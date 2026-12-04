#!/usr/bin/env python3
"""EXPERIMENT (2026-11-24, not wired into the app): a finished reel's HyperFrames page rebuilt as a NATIVE After Effects project.

    python ae_project.py <project> sample        -> 06_render/after_effects/_work/samples.json (+ sprites/)
    python ae_project.py <project> jsx           -> 06_render/after_effects/build_ae.jsx
    python ae_project.py <project> run           -> runs AfterFX.exe -r build_ae.jsx -> <name>_AE.aep (+ compare frames)

How it works
1. SAMPLE  the main page (05_build/hf/index.html) is played in Chrome frame by frame (30 fps). Every element that paints something
           (a box with a colour / gradient / border / shadow, an image, the speaker video, an svg shape, a text) is measured:
           its 4 corners ON SCREEN (4 zero-size marker children: Chrome itself projects them through every CSS 2D / 3D transform and
           perspective), its opacity (all parents + the clip window), blur, colour, text content, svg dash offsets.
2. BUILD   a JSX makes one AE comp per scene (precomp) + the main comp:
             text            -> AE text layer (font, size, colour, tracking, shadows as Drop Shadow), Source Text keys when it changes
             plain box       -> shape layer (rectangle, roundness, fill, border stroke)
             svg path        -> shape layer path (trim paths for line draws, dashes for dashed lines)
             gradient / img  -> an image layer (the element's own look rendered once by Chrome as a PNG); the motion is AE keys
             speaker         -> the graded talk video
           The motion = keyframes on Position / Scale / Rotation / Opacity (flat 2D), or Corner Pin / path keys when the element is
           in CSS 3D perspective. Blur -> Gaussian Blur keys. mix-blend-mode -> AE blending mode. overflow clipping -> masks.
"""
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time

from _common import H, W, die, load, proj_paths

FPS = 30
DPR = 2          # sprites are rendered at 2x (they are scaled up on screen in many scenes)

# ------------------------------------------------------------------------------------------------ the sampler (page side)
INIT_JS = r"""
(D) => {
  const root = document.getElementById('root');
  const tl = window.__timelines && window.__timelines.main;
  if (!tl) return {error: 'no timeline'};
  tl.pause();
  const SKIP = new Set(['SCRIPT','STYLE','AUDIO','SOURCE','BR','TITLE','META','LINK','TEMPLATE']);
  const SVGSH = new Set(['path','line','circle','rect','polyline','polygon','ellipse']);
  const al = (c) => { const m = /rgba?\(([^)]+)\)/.exec(c || ''); if (!m) return 0; const p = m[1].split(',').map(parseFloat); return p.length > 3 ? p[3] : 1; };
  const all = [root, ...root.querySelectorAll('*')];
  const own = new Map();
  const flags = (e) => {
    const cs = getComputedStyle(e), tag = e.tagName;
    const f = own.get(e) || {};
    if (e instanceof SVGElement) {
      if (e instanceof SVGSVGElement) f.svgroot = 1;
      else if (SVGSH.has(tag.toLowerCase()) && !e.closest('defs,clipPath,mask,pattern,marker,symbol')) f.svgsh = 1;
      else if (tag.toLowerCase() === 'text' || tag.toLowerCase() === 'tspan') f.svgtext = 1;
      own.set(e, f); return;
    }
    if (al(cs.backgroundColor) > 0) f.bg = 1;
    if (cs.backgroundImage && cs.backgroundImage !== 'none') f.bgi = 1;
    const bw = ['Top','Right','Bottom','Left'].some((s) => parseFloat(cs['border' + s + 'Width']) > 0 && al(cs['border' + s + 'Color']) > 0);
    if (bw) f.bd = 1;
    if (cs.boxShadow && cs.boxShadow !== 'none') f.sh = 1;
    if (tag === 'IMG' || tag === 'VIDEO' || tag === 'CANVAS') f.media = 1;
    if ([...e.childNodes].some((n) => n.nodeType === 3 && /\S/.test(n.textContent))) f.text = 1;
    own.set(e, f);
  };
  for (let t = 0; t <= D + 1e-6; t += 0.25) {
    tl.time(t, false);
    for (const e of all) { if (!SKIP.has(e.tagName)) flags(e); }
  }
  tl.time(0, false);
  // selectors whose structural pseudo (:last-child...) would change if a marker child were appended: their parents get no markers
  const POS = [];
  for (const sh of document.styleSheets) { let rules; try { rules = sh.cssRules; } catch (er) { continue; }
    for (const ru of rules) { for (const sel of (ru.selectorText || '').split(',')) {
      if (!/:(last-child|first-child|nth-|only-child|last-of-type|empty)/.test(sel)) continue;
      const parts = sel.trim().split(/\s*[ >+~]\s*/); parts.pop(); if (parts.length) POS.push(parts.join(' ')); } } }
  const R = [];          // registry
  const idx = new Map();
  const isRepl = (e) => ['IMG','VIDEO','CANVAS','IFRAME'].includes(e.tagName) || e instanceof SVGSVGElement;
  const cb = (a) => { const c = getComputedStyle(a); return c.position !== 'static' || c.transform !== 'none' || c.perspective !== 'none' || c.filter !== 'none' || (c.willChange || '').includes('transform'); };
  const safe = (e) => {     // can e become the containing block of its absolute children without moving any of them?
    for (const d of e.querySelectorAll('*')) {
      const c = getComputedStyle(d);
      if (c.position !== 'absolute' && c.position !== 'fixed') continue;
      let a = d.parentElement;
      while (a && a !== e && !cb(a)) a = a.parentElement;
      if (a === e) continue;     // its containing block is at or below e: fine
      return false;
    }
    return true;
  };
  const reg = (e, role) => {
    if (idx.has(e)) { const r = R[idx.get(e)]; if (role === 'layer') r.layer = 1; return idx.get(e); }
    const k = R.length;
    const r = {e, k, layer: role === 'layer' ? 1 : 0, mk: null, mode: 'bbox', host: -1};
    R.push(r); idx.set(e, k);
    return k;
  };
  const addMarkers = (r) => {
    const e = r.e, cs = getComputedStyle(e);
    if (isRepl(e) || e instanceof SVGElement) return false;
    if (cs.display === 'inline' || cs.display === 'contents') return false;
    if (e.children.length && POS.some((q) => { try { return !!e.closest(q); } catch (er) { return false; } })) return false;   // :last-child rules
    if (!cb(e)) { if (!safe(e)) return false; e.style.position = 'relative'; }
    const bl = parseFloat(cs.borderLeftWidth) || 0, bt = parseFloat(cs.borderTopWidth) || 0;
    const br = parseFloat(cs.borderRightWidth) || 0, bb = parseFloat(cs.borderBottomWidth) || 0;
    // a fixed 100 px square from the border-box corner: works for 0x0 tracking points too; the size is measured on its own
    const P = [[`${-bl}px`, `${-bt}px`], [`${100 - bl}px`, `${-bt}px`], [`${100 - bl}px`, `${100 - bt}px`], [`${-bl}px`, `${100 - bt}px`]];
    r.mk = P.map(([x, y]) => {
      const m = document.createElement('ae-mk');
      m.setAttribute('data-aemk', '1');
      m.style.cssText = `position:absolute;left:${x};top:${y};width:0;height:0;margin:0;padding:0;border:0;display:block;pointer-events:none;transform:none;opacity:1;`;
      e.appendChild(m);
      return m;
    });
    r.mode = 'mk';
    return true;
  };
  // 1. layers
  for (const e of all) {
    const f = own.get(e); if (!f) continue;
    if (f.bg || f.bgi || f.bd || f.sh || f.media || f.text || f.svgsh || f.svgtext) reg(e, 'layer');
  }
  // 2. hosts: what gives each layer its corners
  const nearestMk = (e) => { for (let a = e.parentElement; a && a !== document.body; a = a.parentElement) {
      if (isRepl(a) || a instanceof SVGElement) continue;
      const c = getComputedStyle(a); if (c.display === 'inline' || c.display === 'contents') continue;
      return a; } return null; };
  const snapshot = R.slice();
  for (const r of snapshot) {
    const e = r.e;
    if (e instanceof SVGElement && !(e instanceof SVGSVGElement)) {      // svg shape: lives in its svg root's box
      const s = e.ownerSVGElement; if (!s) continue;
      r.mode = 'svg'; r.host = reg(s, 'host');
      continue;
    }
    if (!isRepl(e) && addMarkers(r)) continue;
    const h = isRepl(e) ? (e instanceof SVGSVGElement ? null : e.offsetParent) : null;
    const a = h || nearestMk(e);
    if (a) { r.host = reg(a, 'host'); r.mode = isRepl(e) ? 'repl' : 'inherit'; }
  }
  // svg roots registered as hosts need a host too (they are replaced elements)
  for (let i = 0; i < R.length; i++) {
    const r = R[i];
    if (r.mode !== 'bbox' || r.mk) continue;
    if (r.e instanceof SVGSVGElement) {
      let a = r.e.parentElement; while (a && !cb(a)) a = a.parentElement;
      if (a) { r.host = reg(a, 'host'); r.mode = 'repl'; }
    }
  }
  for (const r of R) { if (r.mode === 'bbox' && !r.mk && !isRepl(r.e) && !(r.e instanceof SVGElement)) addMarkers(r); }
  // clippers (overflow != visible ancestors, below #root)
  for (const r of R.slice()) {
    if (!r.layer) continue;
    for (let a = r.e.parentElement; a && a !== root; a = a.parentElement) {
      if (a instanceof SVGElement) continue;
      const c = getComputedStyle(a);
      if (c.overflowX !== 'visible' || c.overflowY !== 'visible') {
        const k = reg(a, 'host');
        if (!R[k].mk && R[k].mode === 'bbox') addMarkers(R[k]);
        r.clip = k; break;
      }
    }
  }
  window.__AE = R;
  // static description of every registry entry
  const sec = (e) => { const s = e.closest('section.clip, .clip[data-start]'); return s ? s.id : null; };
  const out = R.map((r) => {
    const e = r.e, cs = getComputedStyle(e), tag = e.tagName.toLowerCase();
    const d = {k: r.k, tag, id: e.id || '', cls: (e.getAttribute('class') || ''), layer: r.layer, mode: r.mode, host: r.host,
               clip: r.clip === undefined ? -1 : r.clip, sec: sec(e), f: own.get(e) || {}};
    let p = e.parentElement, path = [];
    while (p && p !== root) { if (p.id) { path.unshift('#' + p.id); break; } path.unshift(p.tagName.toLowerCase() + (p.classList[0] ? '.' + p.classList[0] : '')); p = p.parentElement; }
    d.path = path.join(' > ');
    if (r.mode === 'svg') {
      d.geom = {path: e.getAttribute('d'), points: e.getAttribute('points'), cx: e.getAttribute('cx'), cy: e.getAttribute('cy'), r: e.getAttribute('r'),
                rx: e.getAttribute('rx'), ry: e.getAttribute('ry'), x: e.getAttribute('x'), y: e.getAttribute('y'), width: e.getAttribute('width'),
                height: e.getAttribute('height'), x1: e.getAttribute('x1'), y1: e.getAttribute('y1'), x2: e.getAttribute('x2'), y2: e.getAttribute('y2')};
      try { d.len = e.getTotalLength(); } catch (er) { d.len = 0; }
      d.plen = parseFloat(e.getAttribute('pathLength') || '0') || 0;
    }
    let bl = 'normal'; for (let a = e; a && a !== document.body; a = a.parentElement) { const m = getComputedStyle(a).mixBlendMode; if (m && m !== 'normal') { bl = m; break; } }
    d.blend = bl;
    // paint order: the z-index of the top-most positioned ancestor-or-self that sets one (the reel's sections set none)
    let zz = 0; for (let a = e; a && a !== root; a = a.parentElement) { if (a instanceof SVGElement) continue; const c = getComputedStyle(a);
      if (c.position !== 'static' && c.zIndex !== 'auto') zz = parseInt(c.zIndex) || 0; }
    d.z = zz;
    d.bdf = (cs.backdropFilter && cs.backdropFilter !== 'none') ? cs.backdropFilter : '';
    if (r.mode === 'svg') {
      const stop = (v) => { const m = /url\(["']?#([^"')]+)/.exec(v || ''); if (!m) return null; const g = document.getElementById(m[1]); if (!g) return null;
        return [...g.querySelectorAll('stop')].map((s) => [parseFloat(s.getAttribute('offset')) || 0, getComputedStyle(s).stopColor, parseFloat(getComputedStyle(s).stopOpacity)]); };
      d.fillGrad = stop(cs.fill); d.strokeGrad = stop(cs.stroke);
      d.cap = cs.strokeLinecap; d.join = cs.strokeLinejoin;
    }
    if (e.tagName === 'IMG') d.src = e.getAttribute('src');
    if (e.tagName === 'VIDEO') d.src = e.getAttribute('src');
    return d;
  });
  return {n: R.length, R: out};
}
"""

SAMPLE_JS = r"""
(t) => {
  const tl = window.__timelines.main; tl.pause(); tl.time(t, false);
  const R = window.__AE;
  const win = (e) => { for (let c = e.closest('.clip[data-start]'); c; c = c.parentElement && c.parentElement.closest('.clip[data-start]')) {
      const a = parseFloat(c.dataset.start), d = parseFloat(c.dataset.duration || '0'); if (t < a - 1e-6 || (d > 0 && t >= a + d - 1e-6)) return 0; } return 1; };
  const out = {};
  const mat = (cs) => { const tr = cs.transform; if (!tr || tr === 'none') return null; try { return new DOMMatrix(tr); } catch (er) { return null; } };
  for (const r of R) {
    const e = r.e;
    let o = win(e), blur = 0, n = e, vis = true;
    if (o > 0) {
      while (n && n.nodeType === 1) {
        const cs = getComputedStyle(n);
        if (cs.display === 'none' || (n === e && cs.visibility === 'hidden')) { vis = false; break; }
        o *= parseFloat(cs.opacity);
        const fm = /blur\(([\d.]+)px\)/.exec(cs.filter || ''); if (fm) blur += parseFloat(fm[1]);
        if (n === document.body) break;
        n = n.parentElement || (n.parentNode && n.parentNode.host);
      }
    }
    if (!vis) o = 0;
    const cs = getComputedStyle(e);
    const rec = {o: Math.round(o * 10000) / 10000};
    if (blur > 0.01) rec.bl = Math.round(blur * 100) / 100;
    if (r.mk) {
      rec.q = r.mk.flatMap((m) => { const b = m.getBoundingClientRect(); return [Math.round(b.left * 100) / 100, Math.round(b.top * 100) / 100]; });
      rec.w = e.offsetWidth; rec.h = e.offsetHeight;
    } else if (r.mode === 'repl') {
      // offset box inside the host + the element's own transform (2D part) about its origin
      let x0, y0, w, h;
      if (e instanceof SVGSVGElement) { x0 = parseFloat(cs.left) || 0; y0 = parseFloat(cs.top) || 0; w = parseFloat(cs.width) || 0; h = parseFloat(cs.height) || 0; }
      else { x0 = e.offsetLeft; y0 = e.offsetTop; w = e.offsetWidth; h = e.offsetHeight; }
      const hc = getComputedStyle(R[r.host].e); x0 += parseFloat(hc.borderLeftWidth) || 0; y0 += parseFloat(hc.borderTopWidth) || 0;
      const M = mat(cs);
      const og = (cs.transformOrigin || '0 0').split(' ').map(parseFloat);
      const pt = (x, y) => { if (!M) return [x0 + x, y0 + y]; const px = x - og[0], py = y - og[1];
        return [x0 + og[0] + M.a * px + M.c * py + M.e, y0 + og[1] + M.b * px + M.d * py + M.f]; };
      rec.lq = [...pt(0, 0), ...pt(w, 0), ...pt(w, h), ...pt(0, h)].map((v) => Math.round(v * 100) / 100);   // in the host's local px
      rec.w = w; rec.h = h;
    } else if (r.mode !== 'svg') {
      const b = e.getBoundingClientRect(); rec.bb = [b.left, b.top, b.right, b.bottom].map((v) => Math.round(v * 100) / 100);
      rec.w = e.offsetWidth || b.width; rec.h = e.offsetHeight || b.height;
    }
    if (r.mode === 'svg') {
      try { const m = e.getCTM(); rec.ctm = [m.a, m.b, m.c, m.d, m.e, m.f].map((v) => Math.round(v * 10000) / 10000); } catch (er) {}
      rec.dsh = [cs.strokeDasharray, cs.strokeDashoffset, cs.fillOpacity, cs.strokeOpacity, cs.fill, cs.stroke, cs.strokeWidth].join('|');
      const g = e.getAttribute('d') || [e.getAttribute('cx'), e.getAttribute('cy'), e.getAttribute('r'), e.getAttribute('x1'), e.getAttribute('y1'),
                e.getAttribute('x2'), e.getAttribute('y2'), e.getAttribute('points'), e.getAttribute('x'), e.getAttribute('y'), e.getAttribute('width'), e.getAttribute('height')].join(',');
      rec.g = g;
    }
    if (r.layer && o > 0.001 && !(e instanceof SVGElement)) {
      rec.st = [cs.backgroundColor, cs.color, cs.webkitTextFillColor, cs.borderTopColor].join('|');
      if (e.tagName !== 'IMG' && e.tagName !== 'VIDEO') {
        const T = [];
        for (const nd of e.childNodes) {
          if (nd.nodeType !== 3 || !/\S/.test(nd.textContent)) continue;
          const rg = document.createRange(); rg.selectNodeContents(nd);
          const rs = [...rg.getClientRects()].filter((q) => q.width > 0.5);
          if (!rs.length) continue;
          let L = 1e9, Tt = 1e9, Rr = -1e9, B = -1e9; for (const q of rs) { L = Math.min(L, q.left); Tt = Math.min(Tt, q.top); Rr = Math.max(Rr, q.right); B = Math.max(B, q.bottom); }
          T.push([nd.textContent.replace(/\s+/g, ' ').trim(), Math.round((L + Rr) * 50) / 100, Math.round((Tt + B) * 50) / 100, Math.round((Rr - L) * 100) / 100, Math.round((B - Tt) * 100) / 100, rs.length]);
        }
        if (T.length) rec.tx = T;
      }
    }
    if (rec.o > 0 || !r.layer) out[r.k] = rec;
  }
  return out;
}
"""

STYLE_JS = r"""
(k) => {    // the element's full computed style + text lines, at the current time (for sprites / text layers)
  const r = window.__AE[k], e = r.e, cs = getComputedStyle(e);
  const st = {};
  for (let i = 0; i < cs.length; i++) { const p = cs[i]; st[p] = cs.getPropertyValue(p); }
  const lines = [];
  for (const nd of e.childNodes) {
    if (nd.nodeType !== 3 || !/\S/.test(nd.textContent)) continue;
    const s = nd.textContent; const rows = [];
    const re = /\S+/g; let m;
    while ((m = re.exec(s))) {
      const rg = document.createRange(); rg.setStart(nd, m.index); rg.setEnd(nd, m.index + m[0].length);
      const q = rg.getBoundingClientRect(); if (q.width < 0.5) continue;
      const cy = (q.top + q.bottom) / 2;
      let row = rows.find((w) => Math.abs(w.cy - cy) < q.height * 0.4);
      if (!row) { row = {cy, words: []}; rows.push(row); }
      row.words.push([m[0], q.left]);
    }
    rows.sort((a, b) => a.cy - b.cy);
    lines.push(rows.map((w) => ({cy: w.cy, words: w.words.map((x) => x[0])})));
  }
  return {st, lines};
}
"""


def chrome_page(pw, idx, dpr=1):
    import safe_check
    exe = safe_check.find_chrome()
    br = pw.chromium.launch(headless=True, args=["--no-sandbox", "--autoplay-policy=no-user-gesture-required"],
                            **({"executable_path": exe} if exe else {}))
    ctx = br.new_context(viewport={"width": W, "height": H}, device_scale_factor=dpr)
    pg = ctx.new_page()
    pg.add_init_script("window.__timelines = window.__timelines || {};")
    pg.goto("file:///" + os.path.abspath(idx).replace(os.sep, "/"))
    pg.wait_for_timeout(2000)
    return br, pg


def sample(P, work, step=1):
    from playwright.sync_api import sync_playwright
    idx = os.path.join(P["build"], "hf", "index.html")
    src = open(idx, encoding="utf-8").read()
    D = float(re.search(r'data-composition-id="main"[^>]*data-duration="([\d.]+)"', src).group(1))
    n = int(round(D * FPS))
    t0 = time.time()
    with sync_playwright() as pw:
        br, pg = chrome_page(pw, idx)
        init = pg.evaluate(INIT_JS, D)
        if init.get("error"):
            die(init["error"])
        print(f"registry: {init['n']} entries ({sum(1 for r in init['R'] if r['layer'])} layers) in {time.time() - t0:.1f}s", flush=True)
        frames = []
        for i in range(0, n, step):
            t = round(i / FPS, 5)
            frames.append([i, pg.evaluate(SAMPLE_JS, t)])
            if i % 150 == 0:
                print(f"  frame {i}/{n}  {time.time() - t0:.0f}s", flush=True)
        # styles of every layer at its most visible frame
        best = {}
        for i, fr in frames:
            for k, rec in fr.items():
                k = int(k)
                if rec.get("o", 0) > best.get(k, (-1, 0))[0] + 1e-4:
                    best[k] = (rec["o"], i)
        styles = {}
        for r in init["R"]:
            if not r["layer"] or r["k"] not in best:
                continue
            i = best[r["k"]][1]
            pg.evaluate("(t)=>{window.__timelines.main.time(t,false);}", i / FPS)
            styles[r["k"]] = {"frame": i, **pg.evaluate(STYLE_JS, r["k"])}
        br.close()
    data = {"D": D, "fps": FPS, "step": step, "R": init["R"], "frames": frames, "styles": styles}
    with open(os.path.join(work, "samples.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    print(f"sampled {len(frames)} frames in {time.time() - t0:.0f}s", flush=True)
    return data


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        die(__doc__)
    P = proj_paths(a[0])
    out = os.path.join(P["out"], "after_effects")
    work = os.path.join(out, "_work")
    os.makedirs(work, exist_ok=True)
    if a[1] == "sample":
        sample(P, work, step=int(a[2]) if len(a) > 2 else 1)
    elif a[1] == "jsx":
        make_jsx(P, out, work)
    elif a[1] == "run":
        run_ae(P, out)
    elif a[1] == "prproj":
        print(make_prproj(P, out))


def make_prproj(P, out):
    """Our own Premiere project (never the reel's 06_render/premiere one): V1 = the AE main comp by Dynamic Link, V2 = the HyperFrames
    final switched off (to compare: switch it on), A1/A2 = the final's sound."""
    import prproj as PP
    name = os.path.basename(P["root"].rstrip("/\\"))
    txt = open(os.path.join(out, "_ae_build.log"), encoding="utf-8", errors="replace").read()
    m = re.search(r"^COMP (\d+) (.+)$", txt, re.M)
    if not m:
        die("no COMP line in _ae_build.log: build the AE project first")
    cid, cname = int(m.group(1)), m.group(2).strip()
    aep = os.path.join(out, f"{name}_AE_native.aep")
    final = os.path.join(P["out"], f"{name}.mp4")
    data = load(os.path.join(out, "_work", "samples.json"))
    total = int(round(data["D"] * FPS))
    pj_path = os.path.join(out, f"{name}_AE_native.prproj")
    PJ = PP.Project(pj_path, f"{name} AE native")
    med = PJ.add_ae_comp(aep, cname, total / FPS, cid, name="After Effects (native)")
    PJ.track(True, [PJ.item(PP.PR_ITEM["v"], med, 0, total, 0, name="After Effects (native)")[0]], "After Effects")
    fm = PJ.add_media(final, "HyperFrames final")
    PJ.track(True, [PJ.item(PP.PR_ITEM["v"], fm, 0, total, 0, name="HyperFrames final (compare)", muted=True)[0]], "HyperFrames (off)")
    for ch, lab in ((0, "Sound L"), (1, "Sound R")):
        top, els = PJ.item(PP.PR_ITEM["a"], fm, 0, total, 0, name="final sound")
        PP._audio_fix(els, ch, {"in": 0})
        PJ.track(False, [top], lab)
    PJ.build(total)
    rep = PP.check(pj_path)
    return f"{pj_path}  self-check {'OK' if rep['ok'] else 'BROKEN'}"


def dialogs(pid):
    """Visible dialog boxes of the After Effects process: [(hwnd, [texts], {button text: hwnd})]."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    found = []
    PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def txt(h):
        b = ctypes.create_unicode_buffer(1024)
        u.GetWindowTextW(h, b, 1024)
        return b.value

    def cls(h):
        b = ctypes.create_unicode_buffer(128)
        u.GetClassNameW(h, b, 128)
        return b.value

    @PROC
    def top(h, _l):
        p = wintypes.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and u.IsWindowVisible(h) and cls(h) == "#32770":
            texts, buttons = [], {}

            @PROC
            def ch(c, _l2):
                t = txt(c)
                if cls(c) == "Button":
                    buttons[t] = c
                elif t:
                    texts.append(t)
                return True
            u.EnumChildWindows(h, ch, 0)
            found.append((h, texts, buttons))
        return True
    u.EnumWindows(top, 0)
    return found


def dismiss_survey(pid, log=print):
    """Adobe's "How likely are you to recommend" survey blocks every script: Cancel it (nothing is sent). Other boxes are only logged."""
    import ctypes
    n = 0
    for h, texts, buttons in dialogs(pid):
        if any("recommend After Effects" in t or "Help improve Adobe" in t for t in texts) and "Cancel" in buttons:
            ctypes.windll.user32.SendMessageW(buttons["Cancel"], 0x00F5, 0, 0)
            log("  survey box cancelled")
            n += 1
        else:
            log("  dialog: " + " / ".join(texts)[:300] + "  buttons: " + ", ".join(buttons))
    return n


def run_ae(P, out):
    """Start our own After Effects (only when none is running), run build_ae.jsx in it, time it, end it."""
    import ae_scene
    exe, com, rnd = ae_scene.find_ae()
    jsx = os.path.join(out, "build_ae.jsx")
    log = os.path.join(out, "_ae_build.log")
    times = {}
    w0 = time.time()
    while ae_scene.ae_pids():
        if time.time() - w0 > 3600:
            die("After Effects stayed busy for an hour (another job): not started")
        time.sleep(10)
    times["waited_s"] = round(time.time() - w0)
    if os.path.exists(log):
        os.remove(log)
    ae = ae_scene.AE(exe, com)
    t0 = time.time()
    why = ae.start()
    times["ae_start_s"] = round(time.time() - t0)
    print(f"AE start: {why or 'ok'} in {times['ae_start_s']} s", flush=True)
    if why:
        if ae.proc and ae.proc.poll() is None:
            dismiss_survey(ae.proc.pid)
        die("After Effects did not start: " + why)
    try:
        time.sleep(3)
        dismiss_survey(ae.proc.pid)
        t1 = time.time()
        sent = False
        for k in range(6):
            subprocess.Popen([com, "-r", jsx], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(40):
                time.sleep(1)
                if os.path.exists(log):
                    sent = True
                    break
                dismiss_survey(ae.proc.pid)
            if sent:
                break
            print("  no log yet, sending again", flush=True)
        if not sent:
            die("the script never started inside After Effects")
        last = ""
        while time.time() - t1 < 3600:
            time.sleep(3)
            txt = open(log, encoding="utf-8", errors="replace").read()
            if txt != last:
                print("  " + txt[len(last):].strip().replace(chr(10), chr(10) + "  "), flush=True)
                last = txt
            if "DONE" in txt:
                break
            if int(time.time() - t1) % 30 < 3:
                dismiss_survey(ae.proc.pid)
        times["jsx_s"] = round(time.time() - t1)
    finally:
        ae.stop()
    with open(os.path.join(out, "_work", "timings_ae.json"), "w", encoding="utf-8") as f:
        json.dump(times, f, indent=1)
    print(json.dumps(times))


COMPARE_T = [1.5, 5.5, 6.5, 9.8, 12.0, 15.5, 19.0, 21.9, 26.5, 32.0, 36.5, 39.5]


def make_jsx(P, out, work):
    import ae_native_jsx as J
    import ae_native_layers as NL
    t0 = time.time()
    data = load(os.path.join(work, "samples.json"))
    src_dir = os.path.join(P["build"], "hf")
    specs, rep = NL.plan_layers(data, src_dir)
    t1 = time.time()
    n = J.render_sprites(specs, src_dir, os.path.join(work, "sprites"))
    t2 = time.time()
    html = open(os.path.join(src_dir, "index.html"), encoding="utf-8").read()
    labels = {}
    plan = load(os.path.join(P["plan"], "reel.json"))
    for i, b in enumerate(sorted(plan.get("beats", []), key=lambda x: x["t"])):
        labels[f"b{i:02d}"] = b.get("id", "")
    secs = [(m.group(1), f"{m.group(1)} {labels.get(m.group(1), '')}".strip(), float(m.group(2)), float(m.group(3)))
            for m in re.finditer(r'<section id="(b\d+)" class="clip card[^"]*" data-start="([\d.]+)" data-duration="([\d.]+)"', html)]
    name = os.path.basename(P["root"].rstrip("/\\"))
    aep = os.path.join(out, f"{name}_AE_native.aep")
    fdir = os.path.join(out, "compare", "ae")
    os.makedirs(fdir, exist_ok=True)
    frames_out = [(t, os.path.join(fdir, f"ae_{t:05.2f}.png")) for t in COMPARE_T]
    mb = float(plan.get("motion_blur") or 0) or 0.5
    jsx = J.write_jsx(specs, secs, os.path.join(out, "build_ae.jsx"), aep, os.path.join(out, "_ae_build.log"),
                      os.path.join(work, "sprites"), f"{name} (After Effects native)", data["D"], round(mb * 360), frames_out)
    rep.update(layers=len(specs), sprites=n, plan_s=round(t1 - t0, 1), sprites_s=round(t2 - t1, 1), jsx_s=round(time.time() - t2, 1),
               jsx_kb=round(os.path.getsize(jsx) / 1024))
    with open(os.path.join(work, "plan_report.json"), "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    print(json.dumps(rep, ensure_ascii=False))


if __name__ == "__main__":
    main()
