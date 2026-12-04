#!/usr/bin/env python3
"""Every motion scene of a reel as its own MOGRT, made in After Effects, editable INSIDE Premiere (patch 186, Ziad 2026-11-24:
«المشهد في Premiere متقسم: مشهد motion، مشهد مشهد، وأقدر أعدله جوة Premiere كـ MoGrt، مش يفتح لي After Effects»).

    python ae_mogrt.py <reel> [--no-render]
    -> 06_render/after_effects_text/scenes_mogrt/NN <scene>.mogrt + manifest.json (where each goes on the timeline)
       06_render/after_effects_text/<reel>_scenes.aep (the source project, all scene comps)

Each scene comp = that scene's graphics with their text hidden (the transparent ProRes layer of ae_text.py --layers, cut to the
scene) + every text of the scene as a LIVE text layer with the reel's motion. In Premiere's Essential Graphics panel each text shows
as «نص N» (the words; font / size / colour too) and «مكان N» (its position). The scene's shapes / map / cards stay the reel's own
pixels (so they look exactly like the version); only the texts are editable.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from _common import FPS, H, W, die, duration, proj_paths  # noqa: E402
import ae_text  # noqa: E402
from ae_text import js  # noqa: E402


def scenes_of(P, blocks, total):
    """The reel cut into scenes ONE AFTER ANOTHER (no overlap): every scene start / end of the overlay page is a cut, so a scene that
    stays on under others (596: the name card over the whole reel) is part of each piece. Each piece = all the graphics showing in
    it (one cut of the global no-text layer) + every text showing in it. One track, nothing hidden under another template.
    [{sid, t0, t1, lane 0, blocks}] (sid = the scene that starts the piece)."""
    src = open(os.path.join(P["build"], "hf_overlay", "index.html"), encoding="utf-8").read()
    secs = []
    for m in re.finditer(r'<section id="(b\d+)" class="clip card[^"]*" data-start="([\d.]+)" data-duration="([\d.]+)"', src):
        a = float(m.group(2))
        e = min(total, a + float(m.group(3)))
        secs.append((m.group(1), round(a * FPS) / FPS, round(e * FPS) / FPS))   # the same frame grid as the cuts below
    # on the frame grid: Premiere snaps a clip to frames, so a piece of 5.02 s at 17.05 s left its last frame as a 1-frame clip on
    # the track at the end of the reel (596: «مشهد 06» at 38.6 s)
    cuts = sorted({0.0, round(total * FPS) / FPS} | {a for _, a, _ in secs} | {e for _, _, e in secs})
    total = round(total * FPS) / FPS
    merged = [cuts[0]]
    for c in cuts[1:]:   # a cut closer than ~0.3 s to the previous one makes a sliver: merge it
        if c - merged[-1] < 0.3 and c != total:
            continue
        merged.append(c)
    if merged[-1] != total:
        merged[-1] = total
    out = []
    for a, e in zip(merged, merged[1:]):
        if e - a < 1 / FPS:
            continue
        starts = [sid for sid, sa, _ in secs if abs(sa - a) < 0.3]
        live = [sid for sid, sa, se in secs if sa < e - 1e-3 and se > a + 1e-3]
        if not live:
            continue   # nothing on screen: no template
        sid = (starts or live)[-1]
        bl = [b for b in blocks if b["t0"] < e - 1e-3 and b["t1"] > a + 1e-3]
        out.append({"sid": sid, "t0": a, "t1": e, "lane": 0, "blocks": bl, "piece": len(out) + 1})
    return out


def cut(layer, s, dst):
    """The scene's part of the transparent no-text layer, ProRes 4444 10-bit at a fixed quality (keeps alpha, ~5x smaller)."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{s['t0']:.3f}", "-i", layer, "-t", f"{s['t1'] - s['t0']:.3f}", "-an",
                    "-c:v", "prores_ks", "-profile:v", "4", "-pix_fmt", "yuva444p10le", "-qscale:v", "10", dst], check=True)


def text_layer_jsx(b, n, s0, dur, trk=None, link=False):
    """One text as a layer INSIDE the scene comp SC (so its properties can go to Essential Graphics), timed from the scene start.
    The motion = ae_text's expressions, with time counted from the layer's own in point."""
    import mogrt
    lines = ae_text.text_comp_jsx(b, n, trk=trk)
    out = []
    for x in lines:
        if x.startswith("var c=app.project.items.addComp("):
            continue
        if x.startswith("var L2=MAIN.layers.add(c)"):
            continue
        x = x.replace("var l=c.layers.addText(", "var l=SC.layers.addText(")
        if ".expression=" in x:
            x = x.replace("D=thisComp.duration", "D=outPoint-inPoint").replace("(time,", "(time-inPoint,")
        if x.startswith("//LAYER_END"):
            # this layer's time in the piece (it may start before the piece: its keys stay in time) + its Essential Graphics fields
            suf = x[len("//LAYER_END"):].strip()
            nm = f"{n}.{suf}" if suf else f"{n}"
            a = b["t0"] - s0
            e = min(dur, b["t1"] - s0)
            if link:   # --link: a comp Premiere shows by Dynamic Link: timing only, no Essential Graphics fields
                x = f"l.startTime={a:.3f};l.inPoint={max(0.0, a):.3f};l.outPoint={e:.3f};"
                out.append(x)
                continue
            x = (f"l.startTime={a:.3f};l.inPoint={max(0.0, a):.3f};l.outPoint={e:.3f};"
                 # a counting number keeps its Source Text keys: exposed in Essential Graphics it would freeze
                 f"if(l.property('ADBE Text Properties').property('ADBE Text Document').numKeys==0)"
                 f"l.property('ADBE Text Properties').property('ADBE Text Document').addToMotionGraphicsTemplateAs(SC,{js(f'نص {nm}')});"
                 # Premiere freezes an exposed Position at its value AFTER the expression at the layer's first frame (596: the
                 # amenity labels stuck ~100 px up, the Esri credit off screen). So with a motion the field is a Point Control
                 # «مكان» (no expression: Premiere shows it as it is) and Position = that point + the motion
                 "var fx=l.property('ADBE Effect Parade');var po=l.property('ADBE Transform Group').property('ADBE Position');"
                 "if(fx.property('حركة')){var pv=po.valueAtTime(0,true);var mk=fx.addProperty('ADBE Point Control');mk.name='مكان';"
                 "mk.property(1).setValue([pv[0],pv[1]]);po.expression=\"effect('مكان')(1)+effect('حركة')(1)\";"
                 f"mk.property(1).addToMotionGraphicsTemplateAs(SC,{js(f'مكان {nm}')});}}"
                 f"else po.addToMotionGraphicsTemplateAs(SC,{js(f'مكان {nm}')});")
        out.append(x)
    return out


def build_jsx(scenes, seg_dir, mg_dir, aep, log, token, T=None, link=False):
    head = [
        "(function(){",
        f"if($.global.LOCANDA_AE_MOGRT=={js(token)})return;$.global.LOCANDA_AE_MOGRT={js(token)};",
        "var LOGS=[];function L(s){LOGS.push(String(s));}",
        "function ps(fam, sty){try{var r=app.fonts.getFontsByFamilyNameAndStyleName(fam, sty);if(r.length)return r[0].postScriptName;}catch(e){}"
        "try{var a=app.fonts.allFonts;for(var i=0;i<a.length;i++){for(var j=0;j<a[i].length;j++){if(a[i][j].familyName.toLowerCase()==fam.toLowerCase())return a[i][j].postScriptName;}}}catch(e){}return null;}",
        "function slider(l, nm, v){var f=l.property('ADBE Effect Parade').addProperty('ADBE Slider Control');f.name=nm;f.property(1).setValue(v);return f;}",
        "app.beginSuppressDialogs();",
        "var MISSING={}, N=0, NM=0, TF=null;",
        # 2026-11-26: an EMPTY untitled project marked changed (*) at startup made app.newProject() wait on a
        # "save changes?" box forever (Client F نسخة 1: no log after 3 sends); close that empty one unsaved first
        "try{if(app.project&&app.project.file===null&&app.project.numItems===0)app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);}catch(e0){}",
        "try { app.newProject();",
    ]
    body = []
    k = 0
    for i, s in enumerate(scenes, 1):
        dur = round(s["t1"] - s["t0"], 3)
        nm = f"مشهد {i:02d} · {s['sid']}"
        seg = os.path.join(seg_dir, f"{s['piece']:02d}_{s['sid']}.mov").replace(os.sep, "/")
        body += [
            f"// scene {s['sid']}",
            "try {",
            f"var SC=app.project.items.addComp({js(f'S{i:02d}_{s[chr(115)+chr(105)+chr(100)]}')},{W},{H},1,{dur},{FPS});SC.motionGraphicsTemplateName={js(nm)};",
            f"var FT=app.project.importFile(new ImportOptions(new File({js(seg)})));var BG=SC.layers.add(FT);BG.name='المشهد (من غير نصوص)';"
            "BG.audioEnabled=false;BG.locked=true;",
        ]
        for b in sorted(s["blocks"], key=lambda x: x["t0"]):
            k += 1
            body += text_layer_jsx(b, k, s["t0"], dur, trk=(T or {}).get(b["id"]), link=link)
        mg = mg_dir.replace(os.sep, "/")
        body += [
            # --link: no MOGRT export (the slow part: every template packs its scene video); the comp's item id is what the
            # Dynamic Link clip in the .prproj points at
            f"L('COMP {i} '+SC.id);NM++;" if link else
            f"var ok=SC.exportAsMotionGraphicsTemplate(true,{js(mg)});L('MOGRT '+{js(s['sid'])}+' '+ok);if(ok)NM++;",
            f"}} catch(e) {{ L('ERR scene '+{js(s['sid'])}+' '+e.toString()+' line '+e.line); }}",
        ]
    tail = [
        "} catch(e) { L('FATAL '+e.toString()+' line '+e.line); }",
        "var m=[];for(var f in MISSING)m.push(f);L('MISSING '+m.join(' | '));",
        "L('DONE '+N+' '+NM);",
        "var LF=[];for(var i=0;i<LOGS.length;i++)LF.push(app.project.items.addFolder('LOG '+('00'+i).slice(-3)+' '+LOGS[i].replace(/[<>&\"]/g,' ')));",
        f"try{{app.project.save(new File({js(log)}));}}catch(e){{}}",
        "for(var i=0;i<LF.length;i++)LF[i].remove();",
        f"try{{app.project.save(new File({js(aep)}));}}catch(e){{}}",
        "app.endSuppressDialogs(false);",
        "})();",
    ]
    # ae_text.text_comp_jsx puts every text comp in folder TF; here the texts are layers, so TF is unused (null is fine)
    return "\n".join(x for x in head + body + tail if x)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--no-render", action="store_true", help="reuse the transparent no-text layer already made")
    ap.add_argument("--link", action="store_true",
                    help="Ziad 2026-11-25: the scene comps only, saved in <reel>_scenes.aep for Dynamic Link (no MOGRT export: minutes "
                         "faster); writes scenes_link.json (aep, every comp's item id + time) for premiere.py --link")
    a = ap.parse_args()
    P = proj_paths(a.project)
    name = os.path.basename(P["root"].rstrip("/\\"))
    out_dir = os.path.join(P["out"], ae_text.OUT)
    seg_dir = os.path.join(out_dir, "scenes")
    mg_dir = os.path.join(out_dir, "scenes_mogrt")
    for d in (out_dir, seg_dir, mg_dir):
        os.makedirs(d, exist_ok=True)
    t_all = time.time()
    subprocess.call([sys.executable, os.path.join(HERE, "fonts_get.py"), P["root"]])
    import mogrt
    blocks = mogrt.sample(P)
    print(f"{len(blocks)} text blocks", flush=True)
    layer = ae_text.graphics_layer(P, blocks, out_dir, name, reuse=a.no_render)
    total = duration(layer)
    scenes = scenes_of(P, blocks, total)
    import ae_track
    T = ae_track.tracks(P, blocks)
    print(f"real motion: {len(T)} of {len(blocks)} texts follow the reel frame by frame", flush=True)
    for s in scenes:
        cut(layer, s, os.path.join(seg_dir, f"{s['piece']:02d}_{s['sid']}.mov"))
    print(f"{len(scenes)} scenes cut ({sum(len(s['blocks']) for s in scenes)} texts) in {time.time() - t_all:.0f} s", flush=True)
    if not a.link:
        for f in os.listdir(mg_dir):
            if f.endswith(".mogrt"):
                os.remove(os.path.join(mg_dir, f))
    aep = os.path.join(out_dir, f"{name}_scenes.aep")
    log = os.path.join(out_dir, "_ae_log_scenes.aepx")
    link_p = os.path.join(out_dir, "scenes_link.json")
    if os.path.exists(aep) and os.path.exists(link_p) and os.path.getmtime(aep) > os.path.getmtime(link_p) + 30:
        # saved in After Effects after we made it (Ziad / an editor changed the scenes): kept, never deleted
        kept = os.path.join(out_dir, f"{name}_scenes (تعديلاتك {time.strftime('%Y-%m-%d %H%M')}).aep")
        os.replace(aep, kept)
        print(f"your After Effects edits are kept: {kept}", flush=True)
    for f in (aep, log):
        if os.path.exists(f):
            os.remove(f)
    jsx = os.path.join(out_dir, "build_scenes_mogrt.jsx")
    with open(jsx, "w", encoding="utf-8-sig", newline="\n") as f:
        f.write(build_jsx(scenes, seg_dir, mg_dir, aep.replace(os.sep, "/"), log.replace(os.sep, "/"), f"{name}-{time.time():.0f}", T,
                          link=a.link))
    import ae_scene
    found = ae_scene.find_ae()
    if not found:
        die("After Effects not found")
    if ae_scene.ae_pids():
        die("After Effects is open: close it and run again (an open After Effects is never driven)")
    ae = ae_scene.AE(found[0], found[1])
    stop = threading.Event()
    threading.Thread(target=ae_text.close_warnings, args=(ae_scene.ae_pids, stop), daemon=True).start()
    ae_scene.START_TIMEOUT = 420
    ae_scene.SEND_WAIT = 400
    t = time.time()
    print("After Effects: starting it", flush=True)
    err = ae.start()
    if not err:
        err = ae.send(jsx, log)
    stop.set()
    rows = ae_scene.read_log(log) if not err else []
    ae.stop()
    for r in rows:
        if r.startswith(("ERR", "FATAL", "MOGRT", "STYLE", "SHADOW")) or (r.startswith("MISSING") and r.strip() != "MISSING"):
            print("  " + r)
    if a.link:
        ids = {}
        for r in rows:
            m = re.match(r"COMP (\d+) (\d+)", r)
            if m:
                ids[int(m.group(1))] = int(m.group(2))
        comps = [{"name": f"S{i:02d}_{s['sid']}", "label": f"مشهد {i:02d} · {s['sid']}", "id": ids[i], "sid": s["sid"],
                  "t0": round(s["t0"], 3), "t1": round(s["t1"], 3), "texts": len(s["blocks"])} for i, s in enumerate(scenes, 1) if i in ids]
        ok = bool(comps) and len(comps) == len(scenes) and os.path.exists(aep)
        if ok:
            with open(link_p, "w", encoding="utf-8") as fh:
                json.dump({"aep": aep, "comps": comps}, fh, ensure_ascii=False, indent=1)
            import premiere
            premiere.mark(link_p, P)
        print(f"After Effects scenes: {len(comps)} of {len(scenes)} comps in {time.time() - t:.0f} s -> {aep}" + (f"  [{err}]" if err else ""))
        print(f"ae_mogrt --link: total {time.time() - t_all:.0f} s")
        sys.exit(0 if ok else 2)
    files = sorted(f for f in os.listdir(mg_dir) if f.endswith(".mogrt"))
    man = []
    for i, s in enumerate(scenes, 1):
        f = next((x for x in files if x.startswith(f"مشهد {i:02d}")), None)
        man.append({"sid": s["sid"], "file": os.path.join(mg_dir, f) if f else None, "t0": round(s["t0"], 3), "t1": round(s["t1"], 3),
                    "lane": s["lane"], "texts": len(s["blocks"])})
    with open(os.path.join(mg_dir, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1)
    if len(files) == len(scenes):
        import premiere
        premiere.mark(os.path.join(mg_dir, "manifest.json"), P)
    print(f"MOGRT: {len(files)} of {len(scenes)} scenes in {time.time() - t:.0f} s (AE) -> {mg_dir}" + (f"  [{err}]" if err else ""))
    print(f"ae_mogrt: total {time.time() - t_all:.0f} s")


if __name__ == "__main__":
    main()
