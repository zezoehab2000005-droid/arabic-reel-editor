#!/usr/bin/env python3
"""«افتح في After Effects»: the reel as an After Effects project where every on-screen TEXT is a live AE text layer (patch 186).

    python ae_text.py <reel> [--no-render] [--no-open]

Ziad (2026-11-24): editors must change a graphic's TEXT and POSITION themselves in After Effects (not redesign it), and see it in
Premiere. The whole HyperFrames rebuild in AE is a separate experiment; this is the part that works on every reel today:

1. SAMPLE  every text block of the overlay page (mogrt.sample: words, font, weight, colour, size, landed place, entrance / exit).
2. RENDER  the MAIN page once with those texts hidden (premiere.notext_html: only each block's own glyphs; shapes, cards, icons,
           the speaker, captions and the sound stay) -> 06_render/after_effects_text/<reel>_notext.mp4. The frame cache (patch 165) is
           on and the quality is the final's, so every frame without scene text is reused from the version's own render.
3. BUILD   a JSX sent into an After Effects it starts (AfterFX.com -r): a new project with the no-text video in one 1080x1920 comp, and each text block
           as its own small comp («النص 03 ...») placed at its time, with the same entrance / exit as expressions driven by IN / OUT
           sliders (the mogrt.py recipe), saved as 06_render/after_effects_text/<reel>.aep. After Effects stays open on it.
           Edit a text: double-click its comp, change the words / font / colour, move it with Position. Premiere: import the .aep
           (File > Import) = the main comp by Dynamic Link, no render.
If After Effects is already open it is not restarted: the JSX is left for File > Scripts > Run Script File.
"""
import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from _common import FPS, H, W, die, duration, proj_paths  # noqa: E402

OUT = "after_effects_text"


def js(v):
    return json.dumps(v, ensure_ascii=False)


def shadow_jsx(css):
    """The reel's CSS text-shadow as AE Drop Shadows, one per shadow, with its own colour, opacity, direction, distance and
    softness. AE's defaults (5 px, softness 0) read as a hard second copy of the words in Premiere (596: «مسابح»)."""
    out = []
    for m in re.finditer(r"rgba?\(([^)]*)\)\s+(-?[\d.]+)px\s+(-?[\d.]+)px(?:\s+([\d.]+)px)?", css or ""):
        c = [float(v) for v in m.group(1).split(",")]
        a = c[3] if len(c) > 3 else 1.0
        x, y, blur = float(m.group(2)), float(m.group(3)), float(m.group(4) or 0)
        ang = (math.degrees(math.atan2(x, -y)) + 360) % 360      # AE: 0 = up, clockwise; CSS +y = down = 180
        out.append("var sh=l.property('ADBE Effect Parade').addProperty('ADBE Drop Shadow');"
                   f"sh.property(1).setValue([{c[0] / 255:.4f},{c[1] / 255:.4f},{c[2] / 255:.4f},1]);"
                   f"var so=sh.property(2);so.setValue(so.hasMax?so.maxValue*{a:.3f}:100*{a:.3f});"
                   f"sh.property(3).setValue({ang:.1f});sh.property(4).setValue({math.hypot(x, y):.2f});sh.property(5).setValue({blur:.1f});")
    return "try{" + "".join(out) + "}catch(e){L('SHADOW '+e.toString());}" if out else ""


def text_comp_jsx(b, k_no, trk=None):
    """One text block as its own comp (the mogrt.py recipe without the template export).
    trk (ae_track.tracks): the text's REAL per-frame motion from the reel -> keys (the approximated entrance / exit is not used)."""
    import mogrt
    st = b.get("font") or {}
    fam = (st.get("ff") or "").split(",")[0].strip().strip('"').strip("'")
    fam = re.sub(r"\s+(Latin|Arabic)$", "", fam)   # the page's split web subsets ("Alexandria Latin") = the installed family
    weight = int(float(st.get("fw") or 400)) // 100 * 100
    sty = mogrt.STYLE.get(weight, "Regular")
    dur = max(0.5, round(b["t1"] - b["t0"], 3))
    f0 = b.get("in_from") or {"scale": 1, "dx": 0, "dy": 0}
    k = b.get("in")
    scale_expr = {"slam": f"var s=linear(ez(time,0,I),0,1,{max(1.3, f0.get('scale', 1)) * 100:.0f},100);",
                  "pop": "var x=Math.min(1,Math.max(0,time/Math.max(I,0.01)));var s=100*bk(x);"}.get(k, "var s=100;")
    scale_expr += {"zoom": "s*=linear(ez(time,D-O,D),0,1,1,1.3);", "shrink": "s*=linear(ez(time,D-O,D),0,1,1,0.6);"}.get(b.get("out"), "")
    dx, dy = (f0.get("dx", 0), f0.get("dy", 0)) if k in ("rise", "drop", "slide") else (0, 0)
    pos_expr = f"value+[{dx:.1f},{dy:.1f}]*(1-ez(time,0,I));"
    op_expr = "var a=" + ("1" if k == "type" else "ez(time,0,Math.max(I*0.5,0.05))") + ";var b=1-ez(time,D-O,D);100*a*b;"
    label = re.sub(r"\s+", " ", b["text"]).strip()[:28]
    cname = f"النص {k_no:02d} · {label}"
    rtl = st.get("dir") == "rtl" or re.search(r"[؀-ۿ]", b["text"])
    # the words, lines and box as the reel shows them when fully on screen (ae_track.layout), else the sampled block
    lay = trk if trk and trk.get("text") else None
    size = max(8.0, float(b["size"]))
    base_rgb = mogrt.colour(st)
    pieces = []   # (words, rgb, size, weight, box): ONE text layer each
    if lay and lay.get("runs") and len({(tuple(r[2] or []), r[3], r[4]) for r in lay["runs"]}) > 1:
        # words of different colour / size / weight become their own layers: Premiere shows a MOGRT text field in the style of its
        # first letter only, so «متاح» (white) + «من استوديو لـ 3 غرف» (gold) are two fields there, each keeping its look
        css = float(lay.get("css_fs") or 0) or 1.0
        for (a, e, rgb, fs, fw), box in zip(lay["runs"], lay.get("rboxes") or []):
            pieces.append((lay["text"][a:e], rgb or base_rgb, size * float(fs or css) / css, int(fw or 400), box))
    elif lay:
        r0 = lay["runs"][0] if lay.get("runs") else None
        pieces.append((lay["text"], (r0[2] if r0 and r0[2] else base_rgb), size, int(r0[4]) if r0 else weight, lay["box"]))
    else:
        pieces.append((b["text"].replace(chr(10), chr(13)), base_rgb, size, weight, [b["x"], b["y"], b["w"], b["h"]]))
    out = [
        f"// {b['id']}",
        "try {",
        f"var c=app.project.items.addComp({js(cname)},{W},{H},1,{dur},{FPS});c.parentFolder=TF;",
    ]
    # split pieces: the browser box of a word run may hold the space next to it, so (a) ONE scale for all pieces, from the widest
    # (made first), and (b) each piece pinned by its outer edge in its line (first word right, last word left): the gap between
    # them stays where the reel has it (596: «متاح» touched «من»)
    edge = {}
    if len(pieces) > 1:
        for i, (_w, _c, _s, _f, (px, py, pw_, ph)) in enumerate(pieces):
            line = [q[4] for q in pieces if abs(q[4][1] - py) < 0.5 * min(q[4][3], ph)]
            x0 = min(q[0] - q[2] / 2 for q in line)
            x1 = max(q[0] + q[2] / 2 for q in line)
            edge[i] = ("R" if abs(px + pw_ / 2 - x1) < 2 else "L" if abs(px - pw_ / 2 - x0) < 2 else "C") if len(line) > 1 else "C"
    if len(pieces) > 1:
        out.append("var PL=[],PR=[];")
    order = sorted(range(len(pieces)), key=lambda i: -pieces[i][4][2]) if len(pieces) > 1 else [0]
    for i in order:
        j = i + 1
        words, rgb, psize, pw, (bx, by, bw, bh) = pieces[i]
        n_ln = words.count(chr(13)) + 1
        e_ = edge.get(i, "C")
        ax = {"R": "R.left+R.width", "L": "R.left"}.get(e_, "R.left+R.width/2")
        px_ = {"R": bx + bw / 2, "L": bx - bw / 2}.get(e_, bx)
        # split pieces: the scale is set once all are made, from the SMALLEST box / glyph ratio (a box that holds the space
        # beside its words gives a bigger ratio: 596 «بعد» touched «دفع»)
        fit_js = (f"var fit=Math.max(0.4,Math.min(2.5,{bw:.1f}/Math.max(R.width,1)));"
                  + (f"PL.push(l);PR.push({bw:.1f}/Math.max(R.width,1));" if len(pieces) > 1 else ""))
        p_sty = mogrt.STYLE.get(int(pw) // 100 * 100, "Regular")
        p_rtl = bool(re.search(r"[؀-ۿ]", words))
        out += [
            f"var l=c.layers.addText({js(words)});l.name={js(re.sub(r'\s+', ' ', words)[:28])};",
            "var st=l.property('ADBE Text Properties').property('ADBE Text Document');var td=st.value;",
            f"var p=ps({js(fam)},{js(p_sty)});if(p){{td.font=p;}}else{{MISSING[{js(fam)}]=1;}}",
            f"td.fontSize={max(6.0, psize):.1f};td.applyFill=true;td.fillColor={js(rgb)};td.applyStroke=false;",
            # a new text layer takes AE's sticky Character panel values (leading / tracking / faux styles): set them all, or a
            # two-line text opens with its lines far apart (596: «غرفة / وصالة», the name card)
            f"td.autoLeading=false;td.leading={max(psize, float(bh) / n_ln):.1f};",
            "try{td.tracking=0;td.baselineShift=0;td.fauxBold=false;td.fauxItalic=false;td.allCaps=false;td.smallCaps=false;}catch(e){}",
            "td.justification=ParagraphJustification.CENTER_JUSTIFY;",
            "try{td.direction=ParagraphDirection.DIRECTION_RIGHT_TO_LEFT;}catch(e){}" if p_rtl else "",
            "st.setValue(td);",
            "var R=l.sourceRectAtTime(0,false);",
            f"l.property('ADBE Transform Group').property('ADBE Anchor Point').setValue([{ax},R.top+R.height/2]);",
            f"l.property('ADBE Transform Group').property('ADBE Position').setValue([{px_:.1f},{by:.1f}]);",
            fit_js,
            "l.property('ADBE Transform Group').property('ADBE Scale').setValue([100*fit,100*fit]);",
            f"slider(l,'IN',{b.get('in_dur', 0.3)});slider(l,'OUT',{b.get('out_dur', 0.25)});",
            shadow_jsx(st.get("sh")) if st.get("sh") and st.get("sh") != "none" else "",
        ]
        if trk:
            import ae_track
            out += ae_track.jsx_keys(trk, float(b["t0"]), js, counter=len(pieces) == 1)   # times from the layer's own start
        else:
            out += [
                f"l.property('ADBE Transform Group').property('ADBE Scale').expression={js(mogrt.EXPR_FN + scale_expr + '[value[0]*s/100,value[1]*s/100];')};",
                f"l.property('ADBE Transform Group').property('ADBE Position').expression={js(mogrt.EXPR_FN + pos_expr)};",
                f"l.property('ADBE Transform Group').property('ADBE Opacity').expression={js(mogrt.EXPR_FN + op_expr)};",
            ]
            if k == "type":
                out += [
                    "var an=l.property('ADBE Text Properties').property('ADBE Text Animators').addProperty('ADBE Text Animator');",
                    "an.property('ADBE Text Animator Properties').addProperty('ADBE Text Opacity').setValue(0);",
                    "var se=an.property('ADBE Text Selectors').addProperty('ADBE Text Selector');",
                    f"se.property('ADBE Text Percent Start').expression={js(mogrt.EXPR_FN + 'linear(time,0,I,0,100);')};",
                ]
        out.append(f"//LAYER_END {j if len(pieces) > 1 else ''}".rstrip())   # ae_mogrt.py puts this layer's timing + MOGRT fields here
    if len(pieces) > 1:
        out.append("var FM=Math.max(0.4,Math.min(2.5,Math.min.apply(null,PR)));for(var q=0;q<PL.length;q++)"
                   "PL[q].property('ADBE Transform Group').property('ADBE Scale').setValue([100*FM,100*FM]);")
    out += [
        f"var L2=MAIN.layers.add(c);L2.startTime={float(b['t0']):.3f};L2.name={js(cname)};",
        f"N++;}} catch(e) {{ L('ERR '+{js(b['id'])}+' '+e.toString()+' line '+e.line); }}",
    ]
    return out


def close_warnings(pids, stop):
    """A startup «Warning» box in OUR After Effects (seen 2026-11-24: "disk cache folder is on a drive that does not have
    enough space", C: under the 14 GB cache size) blocks every script until someone presses OK. Press OK (Enter) on it; only
    windows of the instance this run started, only ones titled Warning. AE prefs are never changed."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    while not stop.wait(2):
        hits, ours = [], set(pids())

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(h, _l):
            p = wintypes.DWORD()
            u.GetWindowThreadProcessId(h, ctypes.byref(p))
            if p.value in ours and u.IsWindowVisible(h):
                buf = ctypes.create_unicode_buffer(128)
                u.GetWindowTextW(h, buf, 128)
                if buf.value == "Warning":
                    hits.append(h)
            return True
        u.EnumWindows(cb, 0)
        for h in hits:
            u.PostMessageW(h, 0x100, 0x0D, 0)
            u.PostMessageW(h, 0x101, 0x0D, 0)
            print("  After Effects showed a Warning box at startup (often: C: too full for its disk cache): pressed OK", flush=True)


def build_jsx(blocks, video, aep, log, total, token="", comp="REEL", T=None):
    """log = a .aepx: on this PC scripts may not write files (that AE pref stays off, memory ae-bridge-2026-11-11), so the log
    rows are folder names «LOG nnn ...» in the project saved as .aepx (read back by ae_scene.read_log); then they are removed
    and the clean .aep is saved. token: a second send of the same run (AfterFX.com -r is sent again when AE was not ready) is a no-op."""
    head = [
        "(function(){",
        f"if($.global.LOCANDA_AE_TEXT=={js(token)})return;$.global.LOCANDA_AE_TEXT={js(token)};",
        "var LOGS=[];function L(s){LOGS.push(String(s));}",
        "function ps(fam, sty){try{var r=app.fonts.getFontsByFamilyNameAndStyleName(fam, sty);if(r.length)return r[0].postScriptName;}catch(e){}"
        "try{var a=app.fonts.allFonts;for(var i=0;i<a.length;i++){for(var j=0;j<a[i].length;j++){if(a[i][j].familyName.toLowerCase()==fam.toLowerCase())return a[i][j].postScriptName;}}}catch(e){}return null;}",
        "function slider(l, nm, v){var f=l.property('ADBE Effect Parade').addProperty('ADBE Slider Control');f.name=nm;f.property(1).setValue(v);return f;}",
        "app.beginSuppressDialogs();",
        "var MISSING={}, N=0;",
        "try {",
        "try{if(app.project&&app.project.file===null&&app.project.numItems===0)app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);}catch(e0){}",   # 2026-11-26: see ae_mogrt.py (empty untitled project marked changed)
        "app.newProject();",
        f"var io=new ImportOptions(new File({js(video)}));var V=app.project.importFile(io);",
        f"var MAIN=app.project.items.addComp({js(comp)},{W},{H},1,{total:.3f},{FPS});",
        "var VL=MAIN.layers.add(V);VL.name='the reel without its scene texts';VL.audioEnabled=false;",   # Premiere keeps the sound on its own tracks (no double audio)
        "var TF=app.project.items.addFolder('النصوص');",
    ]
    body = []
    for i, b in enumerate(sorted(blocks, key=lambda x: x["t0"]), 1):
        body += text_comp_jsx(b, i, trk=(T or {}).get(b["id"]))
    tail = [
        "MAIN.openInViewer();",
        "} catch(e) { L('FATAL '+e.toString()+' line '+e.line); }",
        "var m=[];for(var f in MISSING)m.push(f);L('MISSING '+m.join(' | '));",
        "L('DONE '+N);",
        "var LF=[];for(var i=0;i<LOGS.length;i++)LF.push(app.project.items.addFolder('LOG '+('00'+i).slice(-3)+' '+LOGS[i].replace(/[<>&\"]/g,' ')));",
        f"try{{app.project.save(new File({js(log)}));}}catch(e){{}}",
        "for(var i=0;i<LF.length;i++)LF[i].remove();",
        f"try{{app.project.save(new File({js(aep)}));}}catch(e){{}}",
        "app.endSuppressDialogs(false);",
        "})();",
    ]
    return "\n".join(x for x in head + body + tail if x)


def render_notext(P, blocks, dst):
    """The main page with the scene texts hidden, rendered at the final's quality with the frame cache."""
    import premiere
    import render
    src_dir = os.path.join(P["build"], "hf")
    idx = os.path.join(src_dir, "index.html")
    if not os.path.exists(idx):
        die("build the reel first (05_build/hf/index.html)")
    d = os.path.join(P["build"], "hf_ae_notext")
    if os.path.isdir(d):
        shutil.rmtree(d)
    shutil.copytree(src_dir, d, ignore=shutil.ignore_patterns("snapshots"))
    s = open(idx, encoding="utf-8").read()
    with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as f:
        f.write(s.replace("</head>", premiere.notext_html([b["id"] for b in blocks]) + "</head>", 1))
    t0 = time.time()
    code, out = render.hf_render(["-q", "delivery", "--gpu", "--browser-gpu"], d, dst, P=P)
    shutil.rmtree(d, ignore_errors=True)
    if code != 0 or not os.path.exists(dst):
        print(out[-1500:])
        die("the no-text render failed")
    print(f"no-text video: {time.time() - t0:.0f} s -> {dst}", flush=True)


def graphics_layer(P, blocks, out_dir, name, reuse=False):
    """--layers: the overlay page's scenes with their texts hidden, transparent (premiere.py's graphics_notext layer). The one the
    Premiere full project already rendered is reused while it is newer than the overlay page (596: 9 min saved)."""
    import premiere
    pr = os.path.join(P["out"], "premiere", "graphics_notext.mov")
    ov = os.path.join(P["build"], "hf_overlay", "index.html")
    own = os.path.join(out_dir, "graphics_notext.mov")
    for f in (own, pr):
        if os.path.exists(f) and (reuse or premiere.fresh(f, P)):
            print(f"graphics layer (no text, transparent): reusing {f}", flush=True)
            return f
    t = time.time()
    made, _ = premiere.render_layers(P, out_dir, layers=[("graphics_notext", ".clip.card", "scenes without their text, transparent")],
                                     extra={"graphics_notext": premiere.notext_html([b["id"] for b in blocks])})
    if "graphics_notext" not in made:
        die("this reel has no motion scenes: use ae_text.py without --layers")
    premiere.mark(made["graphics_notext"], P)
    print(f"graphics layer: {time.time() - t:.0f} s -> {made['graphics_notext']}", flush=True)
    return made["graphics_notext"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--no-render", action="store_true", help="reuse the no-text video already in 06_render/after_effects_text")
    ap.add_argument("--no-open", action="store_true", help="build the project and close After Effects")
    ap.add_argument("--layers", action="store_true",
                    help="for Premiere: the scenes WITHOUT the speaker (transparent ProRes 4444 graphics, no text) + the live texts, "
                         "comp GRAPHICS in <reel>_graphics.aep; in Premiere it sits over the takes, so cuts stay editable there")
    ap.add_argument("--rebuild", action="store_true", help="build it again even when the .aep is newer than the version")
    a = ap.parse_args()
    P = proj_paths(a.project)
    name = os.path.basename(P["root"].rstrip("/\\"))
    out_dir = os.path.join(P["out"], OUT)
    os.makedirs(out_dir, exist_ok=True)
    t_all = time.time()
    tag, comp = ("_graphics", "GRAPHICS") if a.layers else ("", "REEL")
    aep_now = os.path.join(out_dir, f"{name}{tag}.aep")
    newest = max([os.path.getmtime(f) for f in (os.path.join(P["out"], f"{name}.mp4"), os.path.join(P["out"], f"{name}_preview.mp4"),
                                               os.path.join(P["build"], "hf", "index.html")) if os.path.exists(f)] or [0])
    if not a.rebuild and not a.no_open and os.path.exists(aep_now) and os.path.getmtime(aep_now) > newest:
        # the app's button pressed again with no new version: open what is there (Ziad's own edits in it are kept)
        os.startfile(aep_now)
        print(f"After Effects: opening the project (already made for this version): {aep_now}")
        return
    ov = os.path.join(P["build"], "hf_overlay", "index.html")
    main_idx = os.path.join(P["build"], "hf", "index.html")
    if not os.path.exists(ov) or (os.path.exists(main_idx) and os.path.getmtime(ov) < os.path.getmtime(main_idx)):
        print("overlay page: building it (the text sampler reads it)", flush=True)
        r = subprocess.run([sys.executable, os.path.join(HERE, "build.py"), P["root"], "--overlay"])
        if r.returncode:
            die("build.py --overlay failed")
    import mogrt
    t = time.time()
    blocks = mogrt.sample(P)
    with open(os.path.join(out_dir, "blocks.json"), "w", encoding="utf-8") as f:
        json.dump(blocks, f, ensure_ascii=False, indent=1)
    print(f"{len(blocks)} text blocks sampled in {time.time() - t:.0f} s", flush=True)
    if not blocks:
        die("no on-screen text in this reel: nothing to make editable")
    if a.layers:
        video = graphics_layer(P, blocks, out_dir, name, reuse=a.no_render)
    else:
        video = os.path.join(out_dir, f"{name}_notext.mp4")
        if not (a.no_render and os.path.exists(video)):
            render_notext(P, blocks, video)
    try:   # Ziad 2026-11-24: a missing font is downloaded + installed, not left to a fallback
        subprocess.call([sys.executable, os.path.join(HERE, "fonts_get.py"), P["root"]])
    except Exception as e:  # noqa: BLE001
        print("fonts_get:", e)
    fonts = mogrt.fonts_to_install(P, blocks, out_dir)
    if fonts:
        print("fonts to install first (double-click > Install), else After Effects uses a default font: " + ", ".join(fonts))
    aep = aep_now
    log = os.path.join(out_dir, f"_ae_log{tag}.aepx")
    if os.path.exists(aep) and os.path.exists(log) and os.path.getmtime(aep) - os.path.getmtime(log) > 60:
        # saved again after this script made it = someone's edits: never overwritten (like prproj.keep_edited)
        kept = os.path.join(out_dir, f"{name} (تعديلاتك {time.strftime('%Y-%m-%d %H%M', time.localtime(os.path.getmtime(aep)))}).aep")
        os.replace(aep, kept)
        print(f"your edited After Effects project is kept as {os.path.basename(kept)}")
    for f in (log, aep):
        if os.path.exists(f):
            os.remove(f)
    total = duration(video)
    fw = lambda p: p.replace(os.sep, "/")  # noqa: E731
    token = f"{name}-{time.time():.0f}"
    import ae_track
    T = ae_track.tracks(P, blocks)
    print(f"real motion: {len(T)} of {len(blocks)} texts follow the reel frame by frame", flush=True)
    jsx = os.path.join(out_dir, f"build_ae_project{tag}.jsx")
    with open(jsx, "w", encoding="utf-8-sig", newline="\n") as f:
        f.write(build_jsx(blocks, fw(video), fw(aep), fw(log), total, token=token, comp=comp, T=T))
    import ae_scene
    found = ae_scene.find_ae()
    if not found:
        print(f"After Effects not found: run {jsx} in After Effects (File > Scripts > Run Script File)")
        return
    if ae_scene.ae_pids():
        print("After Effects is already open (it is never driven while open: it could be someone's project). "
              "In After Effects: File > Scripts > Run Script File... > " + jsx)
        return
    # This PC (memory ae-bridge-2026-11-11): `AfterFX.exe -r` never runs the script; start AE with its window, then
    # `AfterFX.com -r` sends the script into THAT instance (ae_scene.AE, which never touches an AE it did not start).
    ae = ae_scene.AE(found[0], found[1])
    t = time.time()
    print("After Effects: starting it (its window shows)", flush=True)
    import threading
    stop = threading.Event()
    # from before the start: the Warning box can come up before the main window (then start() waits for nothing); no AE
    # was open before this run (checked above), so every AfterFX.exe now is ours
    threading.Thread(target=close_warnings, args=(ae_scene.ae_pids, stop), daemon=True).start()
    ae_scene.START_TIMEOUT = 420      # a busy PC (another job transcoding) took over 4 min to show the window
    err = ae.start()
    if err:
        stop.set()
        ae.stop()      # only the pid this run started (nothing when it never started)
        print(f"After Effects: not started ({err}). Run it yourself: File > Scripts > Run Script File... > {jsx}")
        return
    ae_scene.SEND_WAIT = 240      # 32+ comps + an 80 MB video import: longer than a scene
    try:
        err = ae.send(jsx, log)
    finally:
        stop.set()
    rows = ae_scene.read_log(log) if not err else []
    for line in rows:
        if line.startswith(("ERR", "FATAL")) or (line.startswith("MISSING") and line.strip() != "MISSING"):
            print("  " + line)
    n = next((x.split()[1] for x in rows if x.startswith("DONE")), "0")
    if err:
        print(f"After Effects: the script did not report back ({err}). Run it yourself: File > Scripts > Run Script File... > {jsx}")
    print(f"After Effects: {n} of {len(blocks)} texts placed in {time.time() - t:.0f} s; project: {aep}" if os.path.exists(aep)
          else "After Effects: the project was not saved")
    if os.path.exists(aep) and a.layers:
        import premiere
        premiere.mark(aep, P)
    if a.no_open:
        ae.stop()
    elif os.path.exists(aep):
        print("After Effects stays open on the project. Premiere: File > Import > the .aep (Dynamic Link, no render).")
    print(f"ae_text: total {time.time() - t_all:.0f} s")


if __name__ == "__main__":
    main()
