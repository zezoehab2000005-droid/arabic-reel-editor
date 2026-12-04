#!/usr/bin/env python3
"""Editable text for Premiere: every on-screen text block of the reel becomes a Motion Graphics template (.mogrt) built by After Effects.

    python mogrt.py <project> [--sample-only] [--keep-ae-open]

Ziad (2026-10-06): "the project should come out with the graphics and the text as MOGRT templates I can edit inside Premiere".
1. SAMPLE  the overlay page (05_build/hf_overlay, built by `build.py --overlay`) is played in Chrome every 0.05 s; every text block
           (a scene item, or the nearest element with an id; captions are left out: they come as an SRT) is measured: its words, font,
           weight, colour, size on screen, landed position, when it appears / lands / leaves, and HOW it enters (slam from big, pop from
           small, rise / drop / slide, typewriter, fade) -> 06_render/premiere/mogrt/blocks.json
2. BUILD   a JSX is written and After Effects runs it (AfterFX.exe -r, it opens by itself and quits): one 1080x1920 comp per block with
           the text at the same place and size, the entrance / exit as expressions driven by two sliders, exported as
           06_render/premiere/mogrt/<nn>_<words>.mogrt. Controls in Premiere (Essential Graphics): النص (text + font), اللون, الحجم,
           المكان, مدة الدخول, مدة الخروج (and الظل when the text had a shadow).
3. premiere.py uses blocks.json: the scenes go on V2 WITHOUT their text, the text on V3 as one clip per block named like its .mogrt;
           to edit one, drag its .mogrt onto V4 at the same time and switch that V3 clip off.
Needs After Effects (any version with app.fonts, 2024+). If it is missing or already open, the step is skipped with a note.
Fonts: AE and Premiere can only use INSTALLED fonts; a web font of the kit (woff2) is converted to .ttf into mogrt/fonts_to_install/.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import time

from _common import H, W, die, load, proj_paths

STEP = 0.05
AE_GLOBS = [r"C:\Program Files\Adobe", r"D:\Program Files\Adobe", r"E:\Program Files\adobr", r"E:\Program Files\Adobe"]

JS = r"""
(t) => {
  const tl = window.__timelines && window.__timelines.main;
  if (!tl) return {error: "no timeline"};
  tl.pause(); tl.time(t, false);
  if (window.__hf && window.__hf.seek) { try { window.__hf.seek(t); } catch (e) {} }
  const opac = (el) => {
    const c = el.closest(".clip[data-start]");
    if (c) { const a = parseFloat(c.dataset.start), d = parseFloat(c.dataset.duration || "0"); if (t < a || (d > 0 && t > a + d)) return 0; }
    let o = 1, n = el;
    while (n && n.nodeType === 1) { const cs = getComputedStyle(n); if (cs.display === "none" || cs.visibility === "hidden") return 0; o *= parseFloat(cs.opacity); n = n.parentElement; }
    return o;
  };
  const cssPath = (el) => {
    const parts = [];
    while (el && el.nodeType === 1 && !el.id) {
      const par = el.parentElement; if (!par) break;
      parts.unshift(`${el.tagName.toLowerCase()}:nth-child(${[...par.children].indexOf(el) + 1})`);
      el = par;
    }
    return (el && el.id ? "#" + CSS.escape(el.id) + " > " : "") + parts.join(" > ");
  };
  const G = {};
  const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = tw.nextNode())) {
    const s = n.textContent.replace(/\s+/g, " ").trim();
    if (!s || !/[\p{L}\p{N}]/u.test(s)) continue;
    const p = n.parentElement;
    if (!p || p.closest("script,style,audio,video,title,.capline")) continue;
    const g = p.closest(".it") || p.closest("[id]") || p;
    const key = g.id ? "#" + CSS.escape(g.id) : cssPath(g);   // a stable CSS selector: the text is hidden by it in the no-text graphics layer
    const rg = document.createRange(); rg.selectNodeContents(n);
    const r0 = rg.getBoundingClientRect();
    // 2026-10-07 (prproj): what an overflow:hidden ancestor cuts away is not on screen (odometer digit reels, masked reveals)
    let L_ = r0.left, T_ = r0.top, R_ = r0.right, B_ = r0.bottom, cut = false;
    for (let a = p; a && a.nodeType === 1 && a !== document.body; a = a.parentElement) {
      const ca = getComputedStyle(a);
      if (a.hasAttribute("data-composition-id")) break;   // the page root (its CSS box is 0 high in a plain browser)
      if (ca.overflowX !== "visible" || ca.overflowY !== "visible") {
        const q = a.getBoundingClientRect();
        if (q.width < 2 || q.height < 2) continue;
        if (q.left > L_ || q.top > T_ || q.right < R_ || q.bottom < B_) cut = true;
        L_ = Math.max(L_, q.left); T_ = Math.max(T_, q.top); R_ = Math.min(R_, q.right); B_ = Math.min(B_, q.bottom);
      }
    }
    const r = {left: L_, top: T_, right: R_, bottom: B_, width: R_ - L_, height: B_ - T_};
    if (r.width < 2 || r.height < 2) continue;
    const o = opac(p);
    // patch 183: the text's on-screen tilt (every ancestor's transform). Labels on a spinning wheel all have their own, changing tilt:
    // as one native text they came out as a vertical list. sample() keeps such texts in the scene picture.
    let rot = 0;
    for (let a = p; a && a.nodeType === 1 && a !== document.body; a = a.parentElement) {
      const tr = getComputedStyle(a).transform;
      if (tr && tr !== "none") { try { const m = new DOMMatrix(tr); rot += Math.atan2(m.b, m.a) * 180 / Math.PI; } catch (er) {} }
    }
    const e = G[key] || (G[key] = {o: 0, l: 1e9, t: 1e9, r: -1e9, b: -1e9, vis: [], own: [], st: null, g, cut: false, rmin: 1e9, rmax: -1e9});
    e.own.push(s);
    if (o > 0.05) { e.rmin = Math.min(e.rmin, rot); e.rmax = Math.max(e.rmax, rot); }
    e.cut = e.cut || cut;
    e.o = Math.max(e.o, o);
    if (o > 0.05) { e.vis.push(s); e.l = Math.min(e.l, r.left); e.t = Math.min(e.t, r.top); e.r = Math.max(e.r, r.right); e.b = Math.max(e.b, r.bottom); }
    if (!e.st) {
      const cs = getComputedStyle(p);
      e.st = {ff: cs.fontFamily, fw: cs.fontWeight, fs: parseFloat(cs.fontSize), col: cs.color, fill: cs.webkitTextFillColor,
              clip: cs.backgroundClip || cs.webkitBackgroundClip, bg: cs.backgroundImage, sh: cs.textShadow, ls: cs.letterSpacing,
              dir: cs.direction, al: cs.textAlign, stroke: cs.webkitTextStrokeWidth, strokeCol: cs.webkitTextStrokeColor};
    }
  }
  const out = {};
  for (const id in G) {
    const e = G[id], gb = e.g.getBoundingClientRect(), ow = e.g.offsetWidth || 0;
    // patch 183: a group that holds other groups (a phone with its own wheel inside) gets only ITS OWN words: innerText also took the
    // wheel's labels, so they came out as one native text (a vertical list) on top of the picture
    const nested = [...e.g.querySelectorAll("[id], .it")].some((d) => d.textContent.trim());
    out[id] = {o: e.o, box: e.vis.length ? [e.l, e.t, e.r, e.b] : null, vis: e.vis.join(" "),
               full: nested ? e.own.join("\n") : (e.g.innerText || "").trim(),
               sx: ow ? gb.width / ow : 1, st: e.st, cut: e.cut, rmin: e.rmin, rmax: e.rmax};
  }
  return {g: out};
}
"""


def sample(P):
    """Play the overlay page and measure every text block (see the module doc). Returns the list of blocks."""
    from playwright.sync_api import sync_playwright
    import safe_check
    idx = os.path.join(P["build"], "hf_overlay", "index.html")
    if not os.path.exists(idx):
        die("build the overlay first: build.py <project> --overlay")
    m = re.search(r'data-duration="([\d.]+)"', open(idx, encoding="utf-8").read())
    D = float(m.group(1)) if m else 0
    ts = [round(i * STEP, 3) for i in range(int(D / STEP) + 1)]
    hist = {}
    exe = safe_check.find_chrome()
    with sync_playwright() as pw:
        br = pw.chromium.launch(headless=True, args=["--no-sandbox"], **({"executable_path": exe} if exe else {}))
        pg = br.new_page(viewport={"width": W, "height": H})
        pg.add_init_script("window.__timelines = window.__timelines || {};")
        pg.goto("file://" + os.path.abspath(idx))
        pg.wait_for_timeout(1500)
        for t in ts:
            res = pg.evaluate(JS, t)
            if res.get("error"):
                die("mogrt sample: " + res["error"])
            for gid, g in res["g"].items():
                if g["box"] and g["o"] > 0.05:
                    hist.setdefault(gid, []).append((t, g))
        br.close()
    blocks = []
    for gid, ss in hist.items():
        full = max((g["full"] for _, g in ss), key=len)
        if not re.search(r"\w", full):
            continue
        # patch 183: texts that turn (a spinning wheel's labels) or tilt differently inside one group cannot be one native text: they stay
        # in the scene picture (graphics_notext keeps them, because they are not in blocks). A steady tilt is kept as Rotation.
        rs = [(g.get("rmin", 0), g.get("rmax", 0)) for _, g in ss if g.get("rmin", 1e9) < 1e8]
        if rs and (max(b for _, b in rs) - min(a for a, _ in rs) > 2.0):
            continue
        tilt = round(sum(a + b for a, b in rs) / (2 * len(rs)), 2) if rs else 0.0
        # 2026-10-15: a text that ghost-fades (a swap: "العرض حقك" -> "معقد") stays above the 0.05 threshold for 0.2-0.5 s while it is already nearly
        # gone, and the native text, fading only over its last 0.2 s, sat fully opaque on top of the next one. The block ends where it drops under 0.25
        # and fades over the stretch it really took to leave.
        solid = [i for i, (_, g) in enumerate(ss) if g["o"] >= 0.25]
        if solid:
            ss = ss[:solid[-1] + 1]
        t0, t1 = ss[0][0], ss[-1][0] + STEP
        last_full = max((t for t, g in ss if g["o"] >= 0.95), default=ss[-1][0])
        fade_out = round(min(0.6, max(0.15, t1 - last_full)), 3)
        cx = lambda g: ((g["box"][0] + g["box"][2]) / 2, (g["box"][1] + g["box"][3]) / 2, g["box"][2] - g["box"][0], g["box"][3] - g["box"][1])  # noqa: E731
        land = None
        for i in range(len(ss) - 2):
            (ta, a), (_, b) = ss[i], ss[i + 2]
            if a["o"] >= 0.85 and len(a["vis"]) >= 0.9 * len(full.replace("\n", " ")):
                xa, ya, wa, _ = cx(a)
                xb, yb, wb, _ = cx(b)
                if abs(xa - xb) + abs(ya - yb) < 8 and abs(wa - wb) <= 0.03 * max(wa, 1):
                    land = i
                    break
        if land is None:
            land = max(range(len(ss)), key=lambda i: (ss[i][1]["o"], len(ss[i][1]["vis"])))
        tl, L = ss[land]
        if tl - t0 > 1.2:      # appeared, then held still only much later: the move before it was its own animation; start at the land
            t0 = round(tl - 0.4, 3)
        F = ss[0][1]
        x, y, w, h = cx(L)
        fx, fy, fw, _ = cx(F)
        r = fw / max(w, 1)
        typed = len(F["vis"]) < 0.6 * len(L["vis"])
        kind = ("type" if typed else "slam" if r > 1.25 else "pop" if r < 0.75 else "rise" if fy - y > 30 else "drop" if y - fy > 30
                else "slide" if abs(fx - x) > 30 else "fade")
        E = ss[-1][1]
        ex, ey, ew, _ = cx(E)
        out_kind = "zoom" if ew / max(w, 1) > 1.15 else "shrink" if ew / max(w, 1) < 0.85 else "slide" if abs(ex - x) + abs(ey - y) > 30 else "fade"
        st = L["st"] or F["st"]
        blocks.append({"id": gid, "text": full, "t0": round(t0, 3), "land": round(tl, 3), "t1": round(t1, 3), "x": round(x, 1), "y": round(y, 1),
                       "w": round(w, 1), "h": round(h, 1), "in": kind, "in_dur": round(min(0.9, max(0.12, tl - t0)), 3),
                       "in_from": {"scale": round(r, 3), "dx": round(fx - x, 1), "dy": round(fy - y, 1)},
                       "out": out_kind, "out_dur": round(min(0.6, max(0.1, t1 - ss[max(0, len(ss) - 6)][0])), 3) if out_kind != "fade" else fade_out,
                       "font": st, "size": round((st or {}).get("fs", 60) * (L.get("sx") or 1), 1)})
        # patch 183: after it lands a text can still MOVE (a word-by-word line re-centres each time a new word appears: «إذا» lands at
        # x 542 and ends at ~915). Premiere showed every word at its landing place, all on top of each other. `path` = its centre over
        # time after the land, [[t from t0, x, y]], only the samples around a move (prproj.py turns it into Position keys).
        path, prev, moving = [], (x, y), False
        rest = ss[land + 1:]
        for k, (tk, g) in enumerate(rest):
            gx, gy, _, _ = cx(g)
            if abs(gx - prev[0]) + abs(gy - prev[1]) > 1.5:
                if not moving:     # it was still here just before this move started
                    tp = rest[k - 1][0] if k else tl
                    path.append([round(tp - t0, 3), round(prev[0], 1), round(prev[1], 1)])
                path.append([round(tk - t0, 3), round(gx, 1), round(gy, 1)])
                prev, moving = (gx, gy), True
            else:
                moving = False
        if path and abs(path[-1][1] - x) + abs(path[-1][2] - y) > 4:
            blocks[-1]["path"] = path
        if abs(tilt) > 1.0:
            blocks[-1]["rot"] = tilt
        if any(g.get("cut") for _, g in ss):
            # part of the text is cut by an overflow window (odometer digits): what is on screen at the end is the real text
            blocks[-1]["shown"] = E["vis"]
    blocks.sort(key=lambda b: (b["t0"], b["y"]))
    for i, b in enumerate(blocks, 1):
        words = re.sub(r"[^\w\u0600-\u06FF ]+", "", b["text"].replace("\n", " "))[:24].strip().replace(" ", "_") or "text"
        b["name"] = f"{i:02d}_{words}"
    return blocks


CAP_JS = r"""
([id, t]) => {
  const tl = window.__timelines && window.__timelines.main;
  if (!tl) return {error: "no timeline"};
  tl.pause(); tl.time(t, false);
  const c = document.getElementById(id);
  if (!c) return null;
  const box = c.querySelector(".capbox") || c;
  const tr = getComputedStyle(box).transform;
  const m = (tr && tr !== "none") ? new DOMMatrix(tr) : new DOMMatrix();
  const sc = Math.sqrt(m.a * m.a + m.b * m.b) || 1, rot = Math.atan2(m.b, m.a) * 180 / Math.PI;
  const br = box.getBoundingClientRect();
  const W = [...c.querySelectorAll(".cw")].map((w) => {
    const x = w.querySelector(".cwt") || w, cs = getComputedStyle(x), r = x.getBoundingClientRect();
    return {text: (x.textContent || "").trim(), top: r.top, bottom: r.bottom, cy: (r.top + r.bottom) / 2,
            st: {ff: cs.fontFamily, fw: cs.fontWeight, fs: parseFloat(cs.fontSize), col: cs.color, fill: cs.webkitTextFillColor,
                 clip: cs.backgroundClip || cs.webkitBackgroundClip, bg: cs.backgroundImage, sh: cs.textShadow, dir: cs.direction,
                 stroke: cs.webkitTextStrokeWidth, strokeCol: cs.webkitTextStrokeColor}};
  }).filter((w) => w.text);
  return {x: (br.left + br.right) / 2, y: (br.top + br.bottom) / 2, w: br.width, h: br.height, rot, sc, words: W};
}
"""


def sample_captions(P):
    """2026-10-07 (prproj): every caption line of the overlay page measured once it is fully on screen: words in order, the line breaks,
    each word's font / weight / size / colour, the line's centre and tilt. prproj.py makes one native Premiere text per line from it."""
    from playwright.sync_api import sync_playwright
    import safe_check
    idx = os.path.join(P["build"], "hf_overlay", "index.html")
    if not os.path.exists(idx):
        die("build the overlay first: build.py <project> --overlay")
    src = open(idx, encoding="utf-8").read()
    lines = [(m.group(1), float(m.group(2)), float(m.group(3)))
             for m in re.finditer(r'<div id="(cp\d+)" class="clip capline[^"]*" data-start="([\d.]+)" data-duration="([\d.]+)"', src)]
    out = []
    if not lines:
        return out
    exe = safe_check.find_chrome()
    with sync_playwright() as pw:
        br = pw.chromium.launch(headless=True, args=["--no-sandbox"], **({"executable_path": exe} if exe else {}))
        pg = br.new_page(viewport={"width": W, "height": H})
        pg.add_init_script("window.__timelines = window.__timelines || {};")
        pg.goto("file://" + os.path.abspath(idx))
        pg.wait_for_timeout(1500)
        for cid, a, d in lines:
            r = pg.evaluate(CAP_JS, [cid, round(a + max(0.05, d - 0.1), 3)])
            if not r or not r.get("words"):
                continue
            rows = []
            for w in r["words"]:
                fs = (w["st"] or {}).get("fs", 60) * r["sc"]
                if rows and abs(w["cy"] - rows[-1][-1]["cy"]) < fs * 0.45:
                    rows[-1].append(w)
                else:
                    rows.append([w])
            out.append({"id": cid, "t0": a, "t1": round(a + d, 3), "x": round(r["x"], 1), "y": round(r["y"], 1), "w": round(r["w"], 1),
                        "h": round(r["h"], 1), "rot": round(r["rot"], 2), "scale": round(r["sc"], 4),
                        "lines": [[{"text": w["text"], "font": w["st"], "size": round(w["st"]["fs"] * r["sc"], 1)} for w in row] for row in rows]})
        br.close()
    return out


def rgb(css):
    m = re.search(r"rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?", css or "")
    return [round(float(m.group(k)) / 255, 4) for k in (1, 2, 3)] if m else None


def colour(st):
    """The colour the eye sees: a gradient text (background-clip:text) takes its first stop; else the fill / colour."""
    if not st:
        return [1, 1, 1]
    if "text" in (st.get("clip") or "") and "gradient" in (st.get("bg") or ""):
        c = rgb(st["bg"])
        if c:
            return c
    f = st.get("fill") or ""
    if f and "rgba(0, 0, 0, 0)" not in f:
        c = rgb(f)
        if c:
            return c
    return rgb(st.get("col")) or [1, 1, 1]


STYLE = {100: "Thin", 200: "ExtraLight", 300: "Light", 400: "Regular", 500: "Medium", 600: "SemiBold", 700: "Bold", 800: "ExtraBold", 900: "Black"}

EXPR_FN = ("function ez(t,a,b){if(b<=a)return 1;var x=Math.min(1,Math.max(0,(t-a)/(b-a)));return 1-Math.pow(1-x,3);}"
           "function bk(x){var c=1.7;return 1+(c+1)*Math.pow(x-1,3)+c*Math.pow(x-1,2);}"
           "var I=effect('IN')(1),O=effect('OUT')(1),D=thisComp.duration;")


PPRO_BODY = r"""
(function(){var R=[];try{
 var X=__X__, PJ=__PJ__, SEQ=__SEQ__, NV=__NV__, WT=__WT__, NT=__NT__, B=__B__;
 var f=new File(PJ); if(f.exists){f.remove();}
 var ok=app.openFCPXML(X, PJ); R.push('open '+ok);
 var proj=app.project, seq=null;
 for(var i=0;i<proj.sequences.numSequences;i++){if(proj.sequences[i].name==SEQ){seq=proj.sequences[i];}}
 if(!seq&&proj.sequences.numSequences){seq=proj.sequences[proj.sequences.numSequences-1];}
 if(!seq){return 'ERR no sequence';}
 proj.openSequence(seq.sequenceID);
 var K=0; for(var b=0;b<B.length;b++){K=Math.max(K,B[b].track+1);}
 try{app.enableQE(); qe.project.getActiveSequence().addTracks(K, seq.videoTracks.numTracks, 0);}catch(e){R.push('addTracks '+e);}
 if(NT>=0&&WT>=0){try{var c=seq.videoTracks[NT].clips;for(var j=0;j<c.numItems;j++){c[j].disabled=false;}seq.videoTracks[WT].setMute(1);}catch(e){R.push('swap '+e);}}
 var n=0; for(var b2=0;b2<B.length;b2++){try{var it=seq.importMGT(B[b2].path, String(Math.round(B[b2].t*254016000000)), NV+B[b2].track, 0); if(it){n++;}}catch(e){R.push('mgt '+B[b2].path+' '+e);}}
 R.push('placed '+n+'/'+B.length); proj.save(); R.push('saved');
}catch(e){R.push('ERR '+e);} return R.join(' | ');})()
"""


def ppro_body(ppro, blocks, out_dir):
    items = [{"path": os.path.join(out_dir, b["name"] + ".mogrt").replace(os.sep, "/"), "t": b["t0"], "track": b.get("track", 0)} for b in blocks]
    body = PPRO_BODY
    for k, v in (("__X__", ppro["xml"].replace(os.sep, "/")), ("__PJ__", ppro["prproj"].replace(os.sep, "/")), ("__SEQ__", ppro["seq"]),
                 ("__NV__", ppro["n_video"]), ("__WT__", ppro["with_text"]), ("__NT__", ppro["no_text"]), ("__B__", items)):
        body = body.replace(k, json.dumps(v, ensure_ascii=False))
    return body


def jsx(blocks, out_dir, done_flag, manual=True, ppro=None):
    """The After Effects script: one comp per block, expressions for the motion, Essential Graphics controls, .mogrt export.
    manual=True: safe inside Ziad's OPEN After Effects (File > Scripts > Run Script File): the comps are built in a temporary folder of
    his current project and removed again after the export, nothing is closed or saved, and a message says where the templates are.
    manual=False: the app's own run (AfterFX.exe -r): same, then it closes the empty project and quits."""
    def js(v):
        return json.dumps(v, ensure_ascii=False)
    lines = [
        "var LOG = new File(" + js(done_flag + ".log") + ");",
        "function L(s){LOG.open('a');LOG.encoding='UTF-8';LOG.writeln(s);LOG.close();}",
        "function ps(fam, sty){try{var r=app.fonts.getFontsByFamilyNameAndStyleName(fam, sty);if(r.length)return r[0].postScriptName;}catch(e){}"
        "try{var a=app.fonts.allFonts;for(var i=0;i<a.length;i++){for(var j=0;j<a[i].length;j++){if(a[i][j].familyName.toLowerCase()==fam.toLowerCase())return a[i][j].postScriptName;}}}catch(e){}return null;}",
        "function slider(l, nm, v){var f=l.property('ADBE Effect Parade').addProperty('ADBE Slider Control');f.name=nm;f.property(1).setValue(v);return f;}",
        "app.beginSuppressDialogs();",
        "var MISSING={}, NOK=0, TMP=[];",
        "var FOLD=app.project.items.addFolder('Locanda MOGRT (temporary)');",
        "try {",
    ]
    for b in blocks:
        st = b.get("font") or {}
        fam = (st.get("ff") or "").split(",")[0].strip().strip('"').strip("'")
        weight = int(float(st.get("fw") or 400)) // 100 * 100
        sty = STYLE.get(weight, "Regular")
        dur = max(0.5, round(b["t1"] - b["t0"], 3))
        land = max(0.0, b["land"] - b["t0"])
        f0 = b["in_from"]
        k = b["in"]
        scale_expr = {"slam": f"var s=linear(ez(time,0,I),0,1,{max(1.3, f0['scale']) * 100:.0f},100);",
                      "pop": "var x=Math.min(1,Math.max(0,time/Math.max(I,0.01)));var s=100*bk(x);"}.get(k, "var s=100;")
        scale_expr += {"zoom": "s*=linear(ez(time,D-O,D),0,1,1,1.3);", "shrink": "s*=linear(ez(time,D-O,D),0,1,1,0.6);"}.get(b["out"], "")
        dx, dy = (0, 0)
        if k in ("rise", "drop", "slide"):
            dx, dy = f0["dx"], f0["dy"]
        pos_expr = f"value+[{dx:.1f},{dy:.1f}]*(1-ez(time,0,I));"
        op_expr = ("var a=" + ("1" if k == "type" else "ez(time,0,Math.max(I*0.5,0.05))") + ";var b=1-ez(time,D-O,D);100*a*b;")
        lines += [
            f"// {b['name']}",
            "try {",
            f"var c=app.project.items.addComp({js(b['name'])},1080,1920,1,{dur},30);c.parentFolder=FOLD;TMP.push(c);",
            f"c.motionGraphicsTemplateName={js(b['name'])};",
            f"var l=c.layers.addText({js(b['text'].replace(chr(10), chr(13)))});",
            "var st=l.property('ADBE Text Properties').property('ADBE Text Document');var td=st.value;",
            f"var p=ps({js(fam)},{js(sty)});if(p){{td.font=p;}}else{{MISSING[{js(fam)}]=1;}}",
            f"td.fontSize={max(8.0, b['size']):.1f};td.applyFill=true;td.fillColor={js(colour(st))};td.applyStroke=false;",
            "td.justification=ParagraphJustification.CENTER_JUSTIFY;",
            "try{td.direction=ParagraphDirection.DIRECTION_RIGHT_TO_LEFT;}catch(e){}" if st.get("dir") == "rtl" or re.search(r"[\u0600-\u06FF]", b["text"]) else "",
            "st.setValue(td);",
            "var R=l.sourceRectAtTime(0,false);",
            "l.property('ADBE Transform Group').property('ADBE Anchor Point').setValue([R.left+R.width/2,R.top+R.height/2]);",
            f"l.property('ADBE Transform Group').property('ADBE Position').setValue([{b['x']:.1f},{b['y']:.1f}]);",
            f"var fit=Math.max(0.4,Math.min(2.5,{b['w']:.1f}/Math.max(R.width,1)));",
            "l.property('ADBE Transform Group').property('ADBE Scale').setValue([100*fit,100*fit]);",
            f"slider(l,'IN',{b['in_dur']});slider(l,'OUT',{b['out_dur']});",
            "var fl=l.property('ADBE Effect Parade').addProperty('ADBE Fill');"
            f"fl.property('ADBE Fill-0002').setValue({js(colour(st))});",
            "var sh=null;" + ("sh=l.property('ADBE Effect Parade').addProperty('ADBE Drop Shadow');sh.property('ADBE Drop Shadow-0002').setValue(60);"
                              if st.get("sh") and st.get("sh") != "none" else ""),
            f"l.property('ADBE Transform Group').property('ADBE Scale').expression={js(EXPR_FN + scale_expr + '[value[0]*s/100,value[1]*s/100];')};",
            f"l.property('ADBE Transform Group').property('ADBE Position').expression={js(EXPR_FN + pos_expr)};",
            f"l.property('ADBE Transform Group').property('ADBE Opacity').expression={js(EXPR_FN + op_expr)};",
        ]
        if k == "type":
            lines += [
                "var an=l.property('ADBE Text Properties').property('ADBE Text Animators').addProperty('ADBE Text Animator');",
                "an.property('ADBE Text Animator Properties').addProperty('ADBE Text Opacity').setValue(0);",
                "var se=an.property('ADBE Text Selectors').addProperty('ADBE Text Selector');",
                f"se.property('ADBE Text Percent Start').expression={js(EXPR_FN + 'linear(time,0,I,0,100);')};",
            ]
        lines += [
            "st.addToMotionGraphicsTemplateAs(c,'النص');",
            "fl.property('ADBE Fill-0002').addToMotionGraphicsTemplateAs(c,'اللون');",
            "l.property('ADBE Transform Group').property('ADBE Scale').addToMotionGraphicsTemplateAs(c,'الحجم');",
            "l.property('ADBE Transform Group').property('ADBE Position').addToMotionGraphicsTemplateAs(c,'المكان');",
            "l.property('ADBE Effect Parade').property('IN').property(1).addToMotionGraphicsTemplateAs(c,'مدة الدخول (ثانية)');",
            "l.property('ADBE Effect Parade').property('OUT').property(1).addToMotionGraphicsTemplateAs(c,'مدة الخروج (ثانية)');",
            "if(sh){sh.property('ADBE Drop Shadow-0002').addToMotionGraphicsTemplateAs(c,'الظل');}",
            f"var ok=c.exportAsMotionGraphicsTemplate(true,{js(out_dir.replace(os.sep, '/'))});",
            f"L('OK '+{js(b['name'])}+' '+ok);if(ok)NOK++;",
            f"}} catch(e) {{ L('ERR '+{js(b['name'])}+' '+e.toString()+' line '+e.line); }}",
        ]
    lines += [
        "} catch(e) { L('FATAL '+e.toString()+' line '+e.line); }",
        "var m=[];for(var f in MISSING)m.push(f);L('MISSING '+m.join(' | '));",
        "for(var q=TMP.length-1;q>=0;q--){try{TMP[q].remove();}catch(e){}}try{FOLD.remove();}catch(e){}",
        # Premiere: open the XML as a project and place the templates (BridgeTalk; Premiere is started if it is closed)
        ("try{var SP=BridgeTalk.getSpecifier('premierepro');if(!SP){L('PPRO not installed');}else{"
         "if(!BridgeTalk.isRunning(SP)){BridgeTalk.launch(SP);var w=0;while(!BridgeTalk.isRunning(SP)&&w<240){$.sleep(1000);w++;}$.sleep(20000);}"
         "var bt=new BridgeTalk();bt.target=SP;bt.body=" + json.dumps(ppro_body(ppro, blocks, out_dir), ensure_ascii=False) + ";"
         "var RES='no answer';bt.onResult=function(r){RES=r.body;};bt.onError=function(r){RES='BTERR '+r.body;};bt.send(900);"
         "var w2=0;while(RES=='no answer'&&w2<900){BridgeTalk.pump();$.sleep(500);w2++;}L('PPRO '+RES);}}catch(e){L('PPRO ERR '+e);}")
        if ppro else "",
        "L('DONE '+NOK);",
        "app.endSuppressDialogs(false);",
    ]
    if manual:
        lines.append("alert('Locanda: '+NOK+' MOGRT templates -> '+" + js(out_dir.replace(os.sep, "/")) + ");")
    else:
        lines += ["app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);", "app.quit();"]
    return "\n".join(x for x in lines if x)


def find_ae():
    for root in AE_GLOBS:
        if not os.path.isdir(root):
            continue
        for d in sorted(os.listdir(root), reverse=True):
            exe = os.path.join(root, d, "Support Files", "AfterFX.exe")
            if d.startswith("Adobe After Effects") and os.path.exists(exe):
                return exe
    return None


def ae_running():
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq AfterFX.exe"], capture_output=True, text=True)
    return "AfterFX.exe" in (r.stdout or "")


def fonts_to_install(P, blocks, out_dir):
    """Kit web fonts (woff2) are not installed on the PC, so AE / Premiere cannot use them: convert them to .ttf for Ziad to install."""
    fams = {((b.get("font") or {}).get("ff") or "").split(",")[0].strip().strip('"\'') for b in blocks}
    fdir = os.path.join(P["build"], "hf_overlay", "assets", "fonts")
    made = []
    if not os.path.isdir(fdir):
        return made
    dst = os.path.join(out_dir, "fonts_to_install")
    for f in os.listdir(fdir):
        base = os.path.splitext(f)[0].lower()
        if not any(x and x.split()[0].lower() in base for x in fams):
            continue
        os.makedirs(dst, exist_ok=True)
        src = os.path.join(fdir, f)
        if f.lower().endswith((".ttf", ".otf")):
            shutil.copy2(src, os.path.join(dst, f))
            made.append(f)
            continue
        try:
            from fontTools.ttLib import TTFont
            ft = TTFont(src)
            ft.flavor = None
            out = os.path.join(dst, os.path.splitext(f)[0] + ".ttf")
            ft.save(out)
            made.append(os.path.basename(out))
        except Exception as e:  # noqa: BLE001
            print(f"  font {f}: not converted ({e})")
    return merge_subsets(dst, made)


_WT_NAMES = {100: "Thin", 200: "ExtraLight", 300: "Light", 400: "Regular", 500: "Medium", 600: "SemiBold", 700: "Bold",
             800: "ExtraBold", 900: "Black"}


def merge_subsets(dst, made):
    """Kits split one weight into subset files (almarai-arabic-700-normal, almarai-latin-700-normal) that share ONE PostScript name.
    Installed side by side, Premiere and Media Encoder each pick one of them: the Arabic text falls back to another font in the
    export only. Merge every weight into one file with both scripts and a unique name (family X, sub-family Bold)."""
    groups = {}
    for f in made:
        m = re.match(r"(.+?)-([a-z\-]+?)-(\d{3})-(normal|italic)\.(ttf|otf)$", f.lower())
        if m:
            groups.setdefault((m.group(1), int(m.group(3)), m.group(4)), []).append(f)
    if not groups:
        return made
    from fontTools import merge
    from fontTools.ttLib import TTFont
    out = [f for f in made if not any(f in g for g in groups.values())]
    for (fam, wt, style), files in sorted(groups.items()):
        files.sort(key=lambda f: "latin" in f.lower())   # the Arabic subset first: its metrics and names lead
        paths = [os.path.join(dst, f) for f in files]
        try:
            ft = merge.Merger().merge(paths) if len(paths) > 1 else TTFont(paths[0])
        except Exception as e:  # noqa: BLE001
            print(f"  font {fam} {wt}: subsets not merged ({e})")
            out += files
            continue
        family = TTFont(paths[0])["name"].getDebugName(16) or fam.replace("-", " ").title()
        family = re.sub(r"\s+(" + "|".join(_WT_NAMES.values()) + r")$", "", family)
        sub = _WT_NAMES.get(wt, str(wt)) + (" Italic" if style == "italic" else "")
        ribbi = sub in ("Regular", "Bold", "Italic", "Bold Italic")
        ps = (family + "-" + sub).replace(" ", "")
        nm = ft["name"]
        for i in (1, 2, 3, 4, 6, 16, 17):
            nm.removeNames(nameID=i)
        for i, v in ((1, family if ribbi else f"{family} {sub}"), (2, sub if ribbi else "Regular"), (3, ps), (4, f"{family} {sub}"),
                     (6, ps), (16, family), (17, sub)):
            nm.setName(v, i, 3, 1, 0x409)
            nm.setName(v, i, 1, 0, 0)
        ft["OS/2"].usWeightClass = wt
        name = ps + ".ttf"
        ft.save(os.path.join(dst, name))
        for p in paths:
            if os.path.basename(p) != name:
                os.remove(p)
        out.append(name)
    return out


MANUAL = ("Run it yourself: open After Effects (signed in), File > Scripts > Run Script File... > {js}. It builds every template "
          "in one go without closing or changing your project, and says when it is done.")


def build(P, blocks, out_dir, timeout=1500, start_timeout=240, ppro=None):
    """Writes build_mogrt.jsx (for Ziad to run inside his open After Effects) and, when AE is installed and closed, runs it by itself.
    A start that never reaches the script (a licence / sign-in window, a crash-recovery prompt) is stopped after `start_timeout`."""
    for f in os.listdir(out_dir):
        if f.endswith(".mogrt"):
            os.remove(os.path.join(out_dir, f))
    flag = os.path.join(out_dir, "_ae")
    log = flag + ".log"
    if os.path.exists(log):
        os.remove(log)
    fl = flag.replace(os.sep, "/")
    js_path = os.path.join(out_dir, "build_mogrt.jsx")
    with open(js_path, "w", encoding="utf-8-sig") as f:
        f.write(jsx(blocks, out_dir, fl, manual=True, ppro=ppro))
    auto = os.path.join(out_dir, "_auto_build.jsx")
    with open(auto, "w", encoding="utf-8-sig") as f:
        f.write(jsx(blocks, out_dir, fl, manual=False, ppro=ppro))
    exe = find_ae()
    if not exe:
        return "After Effects not found on this PC: templates not built. " + MANUAL.format(js=js_path)
    if ae_running():
        return "After Effects is open, so it was not started automatically. " + MANUAL.format(js=js_path)
    print(f"After Effects: building {len(blocks)} templates (it opens by itself and closes when done)", flush=True)
    pr = subprocess.Popen([exe, "-r", auto])
    t0 = time.time()
    stuck = False
    while time.time() - t0 < timeout:
        time.sleep(3)
        txt = open(log, encoding="utf-8", errors="replace").read() if os.path.exists(log) else ""
        if "DONE" in txt or "FATAL" in txt:
            break
        if not txt and time.time() - t0 > start_timeout:
            stuck = True       # never reached the script: a window is waiting for Ziad (licence, sign-in, recovery)
            break
        if pr.poll() is not None and time.time() - t0 > 20:
            break
    try:
        pr.wait(timeout=60 if not stuck else 1)
    except subprocess.TimeoutExpired:
        subprocess.run(["taskkill", "/PID", str(pr.pid), "/T", "/F"], capture_output=True)
    if stuck:
        return ("After Effects opened but never reached the script (probably an Adobe licence / sign-in window waiting for you): it was "
                "closed again. " + MANUAL.format(js=js_path))
    txt = open(log, encoding="utf-8", errors="replace").read() if os.path.exists(log) else ""
    for line in txt.splitlines():
        if line.startswith(("ERR", "FATAL")) or (line.startswith("MISSING") and line.strip() != "MISSING"):
            print("  " + line)
    got = [f for f in os.listdir(out_dir) if f.endswith(".mogrt")]
    pp = next((x[5:] for x in txt.splitlines() if x.startswith("PPRO ")), "")
    if pp:
        print("  Premiere: " + pp)
    return f"{len(got)} of {len(blocks)} templates made" + (f"; Premiere project: {ppro['prproj']}" if ppro and "saved" in pp else "") + ("" if "DONE" in txt else " (After Effects stopped early: see _ae.log). " + MANUAL.format(js=js_path))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--sample-only", action="store_true")
    a = ap.parse_args()
    P = proj_paths(a.project)
    out_dir = os.path.join(P["out"], "premiere", "mogrt")
    os.makedirs(out_dir, exist_ok=True)
    blocks = sample(P)
    with open(os.path.join(out_dir, "blocks.json"), "w", encoding="utf-8") as f:
        json.dump(blocks, f, ensure_ascii=False, indent=1)
    print(f"{len(blocks)} text blocks: " + ", ".join(f"{b['name']} ({b['in']})" for b in blocks[:40]))
    if a.sample_only:
        caps = sample_captions(P)
        with open(os.path.join(out_dir, "captions.json"), "w", encoding="utf-8") as f:
            json.dump(caps, f, ensure_ascii=False, indent=1)
        print(f"{len(caps)} caption lines")
        return
    fonts = fonts_to_install(P, blocks, out_dir)
    if fonts:
        print(f"fonts to install (double-click > Install, then AE / Premiere use them): {', '.join(fonts)}")
    print(build(P, blocks, out_dir))


if __name__ == "__main__":
    main()
