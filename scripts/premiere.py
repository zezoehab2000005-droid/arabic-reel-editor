#!/usr/bin/env python3
"""Optional - Premiere Pro handoff with every layer separate (FCP7 XML: imports in Premiere / Resolve / FCP).

    python build.py <project> --overlay     (graphics-only composition, transparent)
    python premiere.py <project>            -> 06_render/premiere/<name>_premiere.xml + its media

Ziad (2026-10-06): "the Premiere project should come out with ALL the layers: sound, text, overlays; and if possible the graphics
editable inside Premiere". The overlay composition is rendered once per layer (ProRes 4444 with alpha), the sound is placed clip by clip:

  V1  every chosen take as its OWN clip from 02_analysis/talk.mp4 (re-trim each cut), snap-zoom scale set in Motion
  V2  motion graphics: one clip PER SCENE (cut from graphics.mov at the scene's in/out: move, trim, delete each scene on its own)
  V3  overlays: transitions, light leaks, flashes (fx.mov)
  V4  captions (captions.mov)  + captions.srt next to the XML = the same lines as EDITABLE text (File > Import, it becomes a
      caption track in Premiere; style it there, or turn it into graphics)
  A1/A2  voice (the takes)
  A3..   every sound effect as its own clip at its own level (the file the reel used: pitch / pan already baked in)
  last   music, with the ducking under the voice as volume keyframes
Text inside the motion scenes is a picture in Premiere (HTML animation, not a Premiere title): edit it in reel.json and rebuild,
or hide that scene's clip on V2 and type your own title over it.
"""
import html
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time
from xml.sax.saxutils import escape

from _common import FPS, H, SKILL_DIR, W, die, duration, load, proj_paths

LAYERS = [   # name, which top-level clips stay visible (CSS selector), what it is
    ("graphics", ".clip.card", "motion scenes and cards"),
    ("fx", ".clip:not(.card):not(.capline), .grain", "transitions, light leaks, flashes"),
    ("captions", ".capline", "captions"),
]


def uri(p):
    return pathlib.Path(os.path.abspath(p)).as_uri().replace("file:///", "file://localhost/")


def fileel(fid, path, dur_f, video=True, audio=True):
    name = escape(os.path.basename(path))
    media = ((f"<video><samplecharacteristics><width>{W}</width><height>{H}</height></samplecharacteristics></video>" if video else "")
             + ("<audio><channelcount>2</channelcount></audio>" if audio else ""))
    return (f'<file id="{fid}"><name>{name}</name><pathurl>{uri(path)}</pathurl>'
            f"<rate><timebase>{FPS}</timebase></rate><duration>{dur_f}</duration><media>{media}</media></file>")


def fr(t):
    return int(round(float(t) * FPS))


def level(gain, keys=None):
    """FCP7 'Audio Levels' (linear gain, 1 = 0 dB); keys = [(frame, gain)] for the music ducking."""
    kf = "".join(f"<keyframe><when>{w}</when><value>{v:.4f}</value></keyframe>" for w, v in (keys or []))
    return ("<filter><effect><name>Audio Levels</name><effectid>audiolevels</effectid><effectcategory>audiolevels</effectcategory>"
            "<effecttype>audiolevels</effecttype><mediatype>audio</mediatype><parameter><parameterid>level</parameterid><name>Level</name>"
            f"<valuemin>0</valuemin><valuemax>3.98109</valuemax><value>{gain:.4f}</value>{kf}</parameter></effect></filter>")


def layer_html(src, keep, extra=""):
    """The overlay page with only this layer visible and no audio (the sound goes into the XML clip by clip). `extra` = more head html."""
    s = re.sub(r"<audio\b[^>]*>\s*</audio>", "", src)
    hide = (f"#root > .clip:not({keep}), #root > .grain:not({keep}) {{ opacity: 0 !important; }}"
            if "grain" not in keep else f"#root > .clip.card, #root > .capline {{ opacity: 0 !important; }}")
    return s.replace("</head>", f"<style>{hide}</style>{extra}</head>", 1)


def notext_html(selectors):
    """Head html that hides the glyphs of the given text blocks (their MOGRT replaces them) and keeps every shape, card and icon.
    patch 183: only each block's OWN words are hidden (the text nodes whose group, as mogrt.sample sees it, is that block). The old
    rule hid every descendant: a phone block hid the wheel inside it, whose labels stay in the picture (they turn: not native text)."""
    return (f"<script>(function(){{var S={json.dumps(selectors)};"
            "function grp(p){return p.closest('.it')||p.closest('[id]')||p;}"
            "function m(d,s){try{return d.matches(s);}catch(_){return false;}}"
            "function hide(x){var s=x.style;['color','-webkit-text-fill-color','-webkit-text-stroke-color'].forEach(function(k){s.setProperty(k,'transparent','important');});"
            "s.setProperty('text-shadow','none','important');var c=getComputedStyle(x);"
            "if((c.backgroundClip||c.webkitBackgroundClip)==='text'){s.setProperty('background','none','important');}"
            "if(x instanceof SVGElement){s.setProperty('fill','transparent','important');s.setProperty('stroke','transparent','important');}}"
            "function f(){var G=[],keep=[],own=[];S.forEach(function(q){var g=null;try{g=document.querySelector(q);}catch(_){}if(g)G.push(g);});"
            "G.forEach(function(g){[].slice.call(g.querySelectorAll('[id], .it')).forEach(function(d){if(!d.textContent.trim()||S.some(function(s){return m(d,s);}))return;"
            "var c=getComputedStyle(d);keep.push([d,c.color,c.webkitTextFillColor,c.textShadow,c.webkitTextStrokeColor,c.fill]);});"
            "var tw=document.createTreeWalker(g,NodeFilter.SHOW_TEXT),n;while((n=tw.nextNode())){var p=n.parentElement;"
            "if(p&&n.textContent.trim()&&grp(p)===g)own.push(p);}});"
            "own.forEach(hide);"
            "keep.forEach(function(k){var s=k[0].style;s.setProperty('color',k[1],'important');s.setProperty('-webkit-text-fill-color',k[2]===k[1]?'currentcolor':k[2],'important');"
            "s.setProperty('text-shadow',k[3],'important');s.setProperty('-webkit-text-stroke-color',k[4],'important');});}"
            "if(document.readyState!=='loading')f();else document.addEventListener('DOMContentLoaded',f);setTimeout(f,300);})();</script>")


def _notext_html_old(selectors):   # before patch 183 (hid every descendant), kept for reference
    sel = ", ".join(selectors)
    sub = ", ".join(f"{x} *" for x in selectors)
    svg = ", ".join(f"{x} text, {x} tspan" for x in selectors)
    css = (f"{sel}, {sub} {{ color: transparent !important; -webkit-text-fill-color: transparent !important; text-shadow: none !important; "
           f"-webkit-text-stroke-color: transparent !important; }} {svg} {{ fill: transparent !important; stroke: transparent !important; }}")
    js = ("<script>(function(){var S=" + json.dumps(selectors) + ";function f(){S.forEach(function(q){try{document.querySelectorAll(q).forEach(function(e){"
          "[e].concat([].slice.call(e.querySelectorAll('*'))).forEach(function(x){var c=getComputedStyle(x);"
          "if((c.backgroundClip||c.webkitBackgroundClip)==='text'){x.style.setProperty('background','none','important');}});});}catch(_){}});}"
          "document.addEventListener('DOMContentLoaded',f);setTimeout(f,300);})();</script>")
    return f"<style>{css}</style>{js}"


def _shrink(dst):
    """HyperFrames writes 12-bit ProRes 4444 at a very high bitrate (graphics.mov of a 27 s reel = 1.6 GB). The same codec at a fixed
    quality (ProRes 4444 10-bit, qscale 10) keeps the alpha and is ~4-5x smaller (4 s test: 381 MB -> 77 MB at qscale 11)."""
    small = dst[:-4] + "_s.mov"
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", dst, "-c:v", "prores_ks", "-profile:v", "4", "-pix_fmt", "yuva444p10le",
                        "-qscale:v", "10", "-vendor", "apl0", "-an", small], capture_output=True, text=True)
    if r.returncode == 0 and os.path.exists(small) and os.path.getsize(small) > 1000:
        os.replace(small, dst)
    elif os.path.exists(small):
        os.remove(small)


def _render_mov(render, d, dst, extra=()):
    """2026-10-15: the raw ProRes of a 65 s reel is ~4 GB and E: had 4.5 GB free (ENOSPC on the copy into 06_render). The layer is
    rendered and shrunk in a work folder on the roomiest drive (render.disk_plan), and only the shrunk file is moved next to the project.
    2026-10-27: an 83 s graphics layer failed twice with D: (the temp drive) 8.5 GB free: on several workers every frame is a PNG with
    alpha (~5 MB at 1080x1920) before encoding, ~12 GB for 83 s, plus the raw ProRes (~45 MB/s, its shrunk copy and some room)."""
    base, streamed = render.disk_plan(d, dst, per_frame=5e6, per_sec=45e6 * 1.3, spare=2e9)
    if streamed and "--workers" not in extra:
        extra = [*extra, "--workers", "1"]
    with render.temp_on(base) as tmp:
        raw = os.path.join(tmp, os.path.basename(dst))
        code, out = render.hf(["render", "--format", "mov", *extra, "-o", raw, "--quiet"], d, watch=raw)
        if code != 0 or not os.path.exists(raw):
            return code or 1, out
        _shrink(raw)
        # 2026-10-28: 06_render/premiere vanished during an 83 s render (a build ran on the same reel meanwhile) and the finished
        # layer died on the move with WinError 3: the folder is made again here
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.exists(dst):
            os.remove(dst)
        shutil.move(raw, dst)
        return 0, out


def render_speaker(P, out_dir, wins):
    """2026-10-07: the overlay layers have no speaker, so a scene that frames him (circle / card / half window, plan "speaker" mode
    "window") came out with an empty window in Premiere. The MAIN build (05_build/hf) is rendered once more with only the speaker
    wrapper (#whip: the clipped video + its accent border) visible, and only inside those windows -> speaker.mov (alpha). It goes on
    its own track above the scenes (prproj.py / the XML), so the scene shows him exactly as in the reel."""
    import render
    src_dir = os.path.join(P["build"], "hf")
    idx = os.path.join(src_dir, "index.html")
    if not wins or not os.path.exists(idx):
        if wins:
            print("speaker windows: no main build (05_build/hf), skipped")
        return None
    src = open(idx, encoding="utf-8").read()
    if 'id="whip"' not in src or 'window.__timelines["main"] = tl;' not in src:
        print("speaker windows: the main build has no speaker wrapper, skipped")
        return None
    s = re.sub(r"<audio\b[^>]*>\s*</audio>", "", src)
    css = "<style>body,#root{background:transparent !important;} #root > :not(#whip){visibility:hidden !important;}</style>"
    sets = 'tl.set("#whip",{autoAlpha:0},0);' + "".join(
        f'tl.set("#whip",{{autoAlpha:1}},{a:.3f});tl.set("#whip",{{autoAlpha:0}},{b:.3f});' for a, b in wins)
    s = s.replace("</head>", css + "</head>", 1).replace('window.__timelines["main"] = tl;', sets + 'window.__timelines["main"] = tl;', 1)
    d = os.path.join(P["build"], "hf_layer_speaker")
    if os.path.isdir(d):
        shutil.rmtree(d)
    shutil.copytree(src_dir, d, ignore=shutil.ignore_patterns("snapshots"))
    with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as f:
        f.write(s)
    dst = os.path.join(out_dir, "speaker.mov")
    print(f"\n# layer speaker (the speaker inside {len(wins)} scene window(s))", flush=True)
    code, out = _render_mov(render, d, dst)
    shutil.rmtree(d, ignore_errors=True)
    if code != 0 or not os.path.exists(dst):
        print(out[-800:])
        print("speaker windows: render failed, the scenes keep their empty window")
        return None
    return dst


def render_layers(P, out_dir, layers=LAYERS, extra=None, reuse=False):
    import render
    src_dir = os.path.join(P["build"], "hf_overlay")
    idx = os.path.join(src_dir, "index.html")
    if not os.path.exists(idx):
        die("build the overlay first: build.py <project> --overlay")
    src = open(idx, encoding="utf-8").read()
    made = {}
    for name, keep, what in layers:
        sel = keep.split(",")[0].strip()
        cls = [c for c in sel.split(".") if c and not c.startswith("clip")]
        empty = (not re.search(r'class="clip (?!card|capline)', src)) if name == "fx" else not any(f'class="clip {c}' in src for c in cls)
        if empty:
            print(f"layer {name}: nothing in this reel, skipped")
            continue
        if reuse and os.path.exists(os.path.join(out_dir, f"{name}.mov")):   # --reuse-layers: only the project is rebuilt, the .mov files stay
            print(f"layer {name}: reusing the existing file", flush=True)
            made[name] = os.path.join(out_dir, f"{name}.mov")
            continue
        d = os.path.join(P["build"], f"hf_layer_{name}")
        if os.path.isdir(d):
            shutil.rmtree(d)
        shutil.copytree(src_dir, d)
        with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as f:
            f.write(layer_html(src, keep, (extra or {}).get(name, "")))
        dst = os.path.join(out_dir, f"{name}.mov")
        print(f"\n# layer {name} ({what})", flush=True)
        code, out = _render_mov(render, d, dst)
        if code != 0 or not os.path.exists(dst):
            # 2026-10-15: the graphics layer died with render_cancelled_parent_exited under the auto worker count. 2026-10-27: the retry
            # on 2 workers still kept every frame on disk and failed the same way on a full drive; ONE worker streams (slower, safest)
            print(out[-1500:])
            print(f"layer {name}: render failed, retrying once on one worker (frames streamed, not stored)", flush=True)
            code, out = _render_mov(render, d, dst, ["--workers", "1"])
        if code != 0 or not os.path.exists(dst):
            print(out[-800:])
            die(f"layer render failed: {name}")
        made[name] = dst
        shutil.rmtree(d, ignore_errors=True)
    return made, src


def captions_srt(src, path):
    """One SRT cue per caption line of the reel (the capline clips: start, duration, words)."""
    parts = re.split(r'(?=<div id="cp\d+" class="clip capline")', src)
    cues = []
    for seg in parts[1:]:
        m = re.match(r'<div id="cp\d+" class="clip capline" data-start="([\d.]+)" data-duration="([\d.]+)"', seg)
        if not m:
            continue
        body = seg.split('class="clip capline"', 1)[1]
        body = re.split(r'<(?:div|section|audio|video) [^>]*class="clip ', body)[0]
        words = [html.unescape(w) for w in re.findall(r'<span class="cwt">([^<]*)</span>', body)]
        if words:
            cues.append((float(m.group(1)), float(m.group(1)) + float(m.group(2)), " ".join(words)))

    def ts(t):
        ms = int(round(t * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    with open(path, "w", encoding="utf-8-sig") as f:
        for i, (a, b, txt) in enumerate(cues, 1):
            f.write(f"{i}\n{ts(a)} --> {ts(b)}\n{txt}\n\n")
    return len(cues)


def write_map(P, name, xml, path):
    """What the panel / premiere_sync.py compares the Premiere timeline against: every clip as the reel exported it (frames)."""
    items = []
    for m in re.finditer(r'<clipitem id="([^"]+)"><name>([^<]*)</name>(<enabled>FALSE</enabled>)?.*?<start>(\d+)</start><end>(\d+)</end>'
                         r'<in>(\d+)</in><out>(\d+)</out>', xml):
        cid, nm, off, st, en, i_, o_ = m.groups()
        kind = ("take" if cid.startswith(("v1-", "a1-", "a2-")) else "scene" if cid.startswith("graphics-") else
                "scene_notext" if cid.startswith("graphics_notext-") else "sfx" if cid.startswith("sfx") else
                "music" if cid == "music" else "speaker" if cid.startswith("spk-") else "layer")
        items.append({"id": cid, "name": html.unescape(nm), "kind": kind, "off": bool(off), "start": int(st), "end": int(en),
                      "in": int(i_), "out": int(o_)})
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"sequence": name, "reel": os.path.abspath(P["root"]), "fps": FPS, "items": items}, f, ensure_ascii=False, indent=1)


def page_sig(P):
    """patch 186: what the overlay page SAYS (sha1 of its html): build.py --overlay rewrites it on every «افتح في بريمير», so its
    time cannot tell a new version from the same one; a layer / template made from the same page is reused (10 min saved)."""
    import hashlib
    f = os.path.join(P["build"], "hf_overlay", "index.html")
    return hashlib.sha1(open(f, "rb").read()).hexdigest() if os.path.exists(f) else ""


def fresh(path, P):
    try:
        return os.path.exists(path) and open(path + ".sig", encoding="utf-8").read().strip() == page_sig(P)
    except OSError:
        return False


def mark(path, P):
    try:
        with open(path + ".sig", "w", encoding="utf-8") as f:
            f.write(page_sig(P))
    except OSError:
        pass


def ae_graphics(P, name):
    """--ae: the reel's scenes + texts as the After Effects comp GRAPHICS (ae_text.py --layers --no-open). A project newer than the
    overlay page is reused; an After Effects that is already open is never driven (then this stops and says so)."""
    d = os.path.join(P["out"], "after_effects_text")
    aep = os.path.join(d, f"{name}_graphics.aep")
    lay = os.path.join(d, "graphics_notext.mov")
    ov = os.path.join(P["build"], "hf_overlay", "index.html")
    if not (fresh(aep, P) and os.path.exists(lay)):
        print("\n# After Effects: the scenes + live texts (ae_text.py --layers)", flush=True)
        code = subprocess.call([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "ae_text.py"), P["root"],
                                "--layers", "--no-open", "--rebuild"])
        if code or not os.path.exists(aep):
            die("the After Effects graphics were not made (is After Effects open? close it and press again): no project written")
    else:
        print(f"After Effects graphics: reusing {aep}", flush=True)
    return {"aep": aep, "comp": "GRAPHICS", "id": 2, "layer": lay}


def ae_scenes(P, name):
    """--mogrt: the scene MOGRTs (ae_mogrt.py) when older than the overlay page; where each goes (V2.. = lane tracks)."""
    d = os.path.join(P["out"], "after_effects_text")
    man_p = os.path.join(d, "scenes_mogrt", "manifest.json")
    ov = os.path.join(P["build"], "hf_overlay", "index.html")
    if not fresh(man_p, P):
        print("\n# After Effects: every scene as a MOGRT (ae_mogrt.py)", flush=True)
        code = subprocess.call([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "ae_mogrt.py"), P["root"]])
        if code or not os.path.exists(man_p):
            die("the scene MOGRTs were not made (is After Effects open? close it and press again): no project written")
    else:
        print(f"scene MOGRTs: reusing {man_p}", flush=True)
    man = load(man_p)
    if not any(m.get("file") for m in man):
        die("no scene MOGRT was exported")
    lanes = max(m["lane"] for m in man) + 1
    place = [{"path": m["file"], "at": m["t0"], "v": 1 + m["lane"], "a": 0, "sid": m["sid"]} for m in man if m.get("file")]
    return {"layer": os.path.join(d, "graphics_notext.mov"), "lanes": lanes, "place": place}


def ae_links(P, name):
    """--link (Ziad 2026-11-25): every scene its own After Effects comp in <reel>_scenes.aep (ae_mogrt.py --link: no MOGRT export),
    each on V2 by Dynamic Link at its time. Double-click a scene in Premiere = it opens in After Effects; a save there shows in Premiere."""
    d = os.path.join(P["out"], "after_effects_text")
    link_p = os.path.join(d, "scenes_link.json")
    if not (fresh(link_p, P) and os.path.exists(load(link_p).get("aep", ""))):
        print("\n# After Effects: every scene as its own comp (ae_mogrt.py --link)", flush=True)
        code = subprocess.call([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "ae_mogrt.py"), P["root"], "--link"])
        if code or not os.path.exists(link_p):
            die("the After Effects scenes were not made (is After Effects open? close it and press again): no project written")
    else:
        print(f"After Effects scenes: reusing {load(link_p)['aep']}", flush=True)
    lk = load(link_p)
    return {"layer": os.path.join(d, "graphics_notext.mov"), "aep": lk["aep"], "comps": lk["comps"]}


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--reuse-layers", action="store_true", help="keep the layer .mov files already in 06_render/premiere (the text timing / project is rebuilt in a minute, not 40)")
    ap.add_argument("--no-mogrt", action="store_true", help="skip the native text (no text sampling, no no-text scene layer)")
    ap.add_argument("--fast", action="store_true",
                    help="patch 185: NO layer render: the version's own video (newest preview / final) on V2, cut at every take cut and "
                         "scene edge, over the raw takes + voice + SFX + music. Seconds instead of 10-40 min; scene texts are pixels")
    ap.add_argument("--ae", action="store_true",
                    help="patch 186: the scenes + their texts as an After Effects comp on V2 by Dynamic Link (ae_text.py --layers: live AE "
                         "text layers, edit in AE and Premiere shows it, no render); fx / captions / speaker / sound as in the full project")
    ap.add_argument("--mogrt", action="store_true",
                    help="patch 186 (Ziad's choice): every motion scene as its own MOGRT made in After Effects (ae_mogrt.py), editable in "
                         "Premiere's Essential Graphics; the project gets empty «Scenes» tracks, premiere_mogrt.py puts the MOGRTs on them")
    ap.add_argument("--link", action="store_true",
                    help="Ziad 2026-11-25: every scene its own After Effects comp on V2 by Dynamic Link (ae_mogrt.py --link): edit a scene "
                         "in After Effects (double-click), Premiere shows it; no MOGRT export")
    a_ = ap.parse_args()
    P = proj_paths(a_.project)
    name = os.path.basename(P["root"].rstrip("/\\"))
    plan = load(os.path.join(P["plan"], "reel.json"))
    style = load(os.path.join(SKILL_DIR, "styles", f'{plan.get("style", "A")}.json'))
    snap = int(round(100 * float(style.get("zoom", {}).get("snap", 1.1))))
    talk = os.path.join(P["analysis"], "talk.mp4")
    out_dir = os.path.join(P["out"], "premiere")
    os.makedirs(out_dir, exist_ok=True)
    # patch 183: the old project is NOT deleted any more: a project Ziad (or Claude through the bridge) changed in Premiere moves aside as
    # «<name> (تعديلاتك date).prproj» (prproj.keep_edited); one that is still exactly what the tool wrote is replaced when prproj.py writes
    import prproj as _pp
    kept = _pp.keep_edited(os.path.join(out_dir, f"{name}.prproj"))
    if kept:
        print(f"your Premiere edits are kept: {kept}")
    for stale in (() if a_.reuse_layers else ("speaker.mov",)) + (os.path.join("mogrt", "captions.json"),):
        if os.path.exists(os.path.join(out_dir, stale)):
            os.remove(os.path.join(out_dir, stale))
    try:   # patch 186: the reel's fonts installed (Google Fonts) so Premiere / After Effects show the real ones
        subprocess.call([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts_get.py"), P["root"]])
    except Exception as e:  # noqa: BLE001
        print("fonts_get:", e)
    fast_video = None
    if a_.fast:
        # patch 185 (Ziad: «أدوس افتح في بريمير ألاقي الفيديو تمام» without waiting): the version's own video, linked, not rendered
        idx = os.path.join(P["build"], "hf_overlay", "index.html")
        if not os.path.exists(idx):
            die("build the overlay first: build.py <project> --overlay")
        src = open(idx, encoding="utf-8").read()
        cands = [os.path.join(P["out"], f) for f in (f"{name}.mp4", f"{name}_preview.mp4")]
        cands = [c for c in cands if os.path.exists(c)]
        if not cands:
            die("no version video yet (06_render/<name>_preview.mp4): make a preview first")
        fast_video = max(cands, key=os.path.getmtime)
        link = os.path.join(out_dir, "graphics_version.mp4")      # the name tells prproj.py it is the scenes layer
        same = os.path.exists(link) and os.path.samefile(link, fast_video)
        if os.path.exists(link) and not same:
            try:
                os.remove(link)
            except OSError:      # Premiere still holds the old one (a project that had it is open / cached): a new name
                link = os.path.join(out_dir, f"graphics_version_{time.strftime('%H%M%S')}.mp4")
        try:
            if not same:
                os.link(fast_video, link)                                # same drive: instant, no copy
        except OSError:
            shutil.copy2(fast_video, link)
        print(f"fast project: V2 = {os.path.basename(fast_video)} (linked, not rendered)", flush=True)
        layers = {"graphics": link}
        mstale = os.path.join(out_dir, "mogrt", "blocks.json")     # an older full project's native texts do not belong to this one
        if os.path.exists(mstale):
            os.remove(mstale)
    elif a_.ae or a_.mogrt or a_.link:
        ae = ae_graphics(P, name) if a_.ae else ae_links(P, name) if a_.link else ae_scenes(P, name)
        ov = os.path.join(P["build"], "hf_overlay", "index.html")
        for k in ("fx", "captions"):   # a layer older than this version's overlay page is rendered again; a fresh one is kept
            f = os.path.join(out_dir, f"{k}.mov")
            if os.path.exists(f) and not fresh(f, P) and not a_.reuse_layers:
                os.remove(f)
        layers, src = render_layers(P, out_dir, layers=[x for x in LAYERS if x[0] != "graphics"], reuse=True)
        for k in ("fx", "captions"):   # made from this page: kept next time
            if k in layers:
                mark(layers[k], P)
        layers["graphics"] = ae["layer"]      # the XML fallback shows the scenes (no text); the .prproj puts the AE comp there
        mstale = os.path.join(out_dir, "mogrt", "blocks.json")
        if os.path.exists(mstale):
            os.remove(mstale)
        if "captions" in layers:   # captions stay native Premiere text
            import mogrt
            os.makedirs(os.path.join(out_dir, "mogrt"), exist_ok=True)
            with open(os.path.join(out_dir, "mogrt", "captions.json"), "w", encoding="utf-8") as f:
                json.dump(mogrt.sample_captions(P), f, ensure_ascii=False, indent=1)
    else:
        layers, src = render_layers(P, out_dir, reuse=a_.reuse_layers)
    blocks = []
    if not a_.fast and not a_.ae and not a_.mogrt and not a_.link and not a_.no_mogrt and "graphics" in layers:
        # every text block -> a .mogrt (After Effects); the scenes are rendered once more WITHOUT those texts for the MOGRT version
        import mogrt
        mdir = os.path.join(out_dir, "mogrt")
        os.makedirs(mdir, exist_ok=True)
        blocks = mogrt.sample(P)
        ends = []                       # MOGRT tracks: a block goes on the first track that is free at its start
        for b in blocks:
            k = next((i for i, e in enumerate(ends) if e <= b["t0"]), len(ends))
            if k == len(ends):
                ends.append(b["t1"])
            else:
                ends[k] = b["t1"]
            b["track"] = k
        with open(os.path.join(mdir, "blocks.json"), "w", encoding="utf-8") as f:
            json.dump(blocks, f, ensure_ascii=False, indent=1)
        with open(os.path.join(mdir, "cues.txt"), "w", encoding="utf-8") as f:
            f.write("Where each template goes on the timeline (seconds from the start; drag the .mogrt from this folder to that time):\n")
            for b in blocks:
                f.write(f"{b['t0']:7.2f}s  MOGRT track {b['track'] + 1}  {b['name']}.mogrt\n")
        if blocks:
            nt, _ = render_layers(P, out_dir, layers=[("graphics_notext", ".clip.card", "motion scenes without their text: the MOGRTs replace it")],
                                  extra={"graphics_notext": notext_html([b["id"] for b in blocks])}, reuse=a_.reuse_layers)
            layers.update(nt)
            fonts = mogrt.fonts_to_install(P, blocks, mdir)
            if fonts:
                print("fonts to install (double-click > Install) so Premiere can use them: " + ", ".join(fonts))
        if "captions" in layers:     # every caption line measured too: prproj.py makes them native text
            with open(os.path.join(mdir, "captions.json"), "w", encoding="utf-8") as f:
                json.dump(mogrt.sample_captions(P), f, ensure_ascii=False, indent=1)
    # the speaker inside the scenes that frame him (circle / card / half): the overlay has no speaker, so he is rendered on his own layer
    import prproj
    rp = os.path.join(P["build"], "plan_resolved.json")
    wins = prproj.speaker_windows(load(rp), duration(talk)) if os.path.exists(rp) and not a_.fast else []   # fast: he is in the video
    if wins and a_.reuse_layers and os.path.exists(os.path.join(out_dir, "speaker.mov")):
        layers["speaker"] = os.path.join(out_dir, "speaker.mov")
    elif wins and render_speaker(P, out_dir, wins):
        layers["speaker"] = os.path.join(out_dir, "speaker.mov")

    # --- V1 + A1/A2: the takes
    tdur = fr(duration(talk))
    v1, a1, a2, pos, scale = [], [], [], 0, 100
    cj = os.path.join(P["build"], "cuts.json")
    real = load(cj).get("takes") if os.path.exists(cj) else None
    takes = real if real and len(real) == len(plan["takes"]) else plan["takes"]
    sp = os.path.join(P["build"], "seam_scales.json")
    seam_sc = load(sp).get("scales", []) if os.path.exists(sp) else []
    for i, t in enumerate(takes):
        fin, fout = fr(t["a"]), fr(t["b"])
        ln = fout - fin
        if i:   # the same wide / medium / tight framing per cut as the build (05_build/seam_scales.json), else the old alternation
            scale = int(round(100 * seam_sc[i - 1])) if i - 1 < len(seam_sc) else (snap if scale == 100 else 100)
        f = fileel("talk", talk, tdur) if i == 0 else '<file id="talk"/>'
        motion = ("<filter><effect><name>Basic Motion</name><effectid>basic</effectid><effectcategory>motion</effectcategory>"
                  "<effecttype>motion</effecttype><mediatype>video</mediatype><parameter><parameterid>scale</parameterid>"
                  f"<name>Scale</name><value>{scale}</value></parameter></effect></filter>")
        v1.append(f'<clipitem id="v1-{i}"><name>take {i}</name><duration>{tdur}</duration><rate><timebase>{FPS}</timebase></rate>'
                  f"<start>{pos}</start><end>{pos + ln}</end><in>{fin}</in><out>{fout}</out>{f}{motion}</clipitem>")
        for trk, lst in ((1, a1), (2, a2)):
            lst.append(f'<clipitem id="a{trk}-{i}"><name>take {i}</name><duration>{tdur}</duration><rate><timebase>{FPS}</timebase></rate>'
                       f'<start>{pos}</start><end>{pos + ln}</end><in>{fin}</in><out>{fout}</out><file id="talk"/>'
                       f"<sourcetrack><mediatype>audio</mediatype><trackindex>{trk}</trackindex></sourcetrack></clipitem>")
        pos += ln
    total = pos

    # --- V2: one clip per scene, cut from graphics.mov (+ the same scenes WITHOUT text, switched off); then fx; then captions
    vtracks = []
    for gk in ("graphics", "graphics_notext"):
        if gk not in layers:
            continue
        g = layers[gk]
        off = "<enabled>FALSE</enabled>" if gk == "graphics_notext" else ""
        gdur = fr(duration(g))
        clips, first = [], True
        for m in re.finditer(r'<section id="(b\d+)" class="clip card[^"]*" data-start="([\d.]+)" data-duration="([\d.]+)"', src):
            a, b = fr(m.group(2)), min(gdur, fr(float(m.group(2)) + float(m.group(3))))
            if b <= a:
                continue
            clips.append((a, b, m.group(1)))
        clips.sort()
        if fast_video:
            # the version video covers the WHOLE reel (same look, grade, captions everywhere), cut at every take cut and scene edge
            # so each piece can be moved / trimmed / switched off on its own (the raw take under it shows then)
            cuts, acc = {0, min(gdur, total)}, 0
            for t in takes:
                acc += fr(t["b"]) - fr(t["a"])
                cuts.add(acc)
            for a, b, _ in clips:
                cuts.update((a, b))
            cuts = sorted(c for c in cuts if 0 <= c <= min(gdur, total))
            names = {}
            for a, b, bid in clips:
                for c in cuts:
                    if a <= c < b:
                        names.setdefault(c, bid)
            clips = [(a, b, f"{names.get(a, 'v')}-{k}") for k, (a, b) in enumerate(zip(cuts, cuts[1:])) if b > a]   # ids stay unique
        items, end = [], -1
        for a, b, bid in clips:          # overlapping scenes (a scene over the speaker + a card) share the file: keep them in order, no overlap
            a = max(a, end)
            if b <= a:
                continue
            items.append(f'<clipitem id="{gk}-{bid}"><name>scene {bid}{" (no text)" if off else ""}</name>{off}<duration>{gdur}</duration>'
                         f"<rate><timebase>{FPS}</timebase></rate><start>{a}</start><end>{b}</end><in>{a}</in><out>{b}</out>"
                         + (fileel(gk, g, gdur, audio=False) if first else f'<file id="{gk}"/>') + "</clipitem>")
            first, end = False, b
        vtracks.append("".join(items))
    if "speaker" in layers:
        sd = fr(duration(layers["speaker"]))
        items = []
        for i, (a, b) in enumerate(wins):
            fa, fb = fr(a), min(sd, total, fr(b))
            if fb > fa:
                items.append(f'<clipitem id="spk-{i}"><name>speaker window</name><duration>{sd}</duration><rate><timebase>{FPS}</timebase></rate>'
                             f"<start>{fa}</start><end>{fb}</end><in>{fa}</in><out>{fb}</out>"
                             + (fileel("speaker", layers["speaker"], sd, audio=False) if not items else '<file id="speaker"/>') + "</clipitem>")
        vtracks.append("".join(items))
    for k in ("fx", "captions"):
        if k in layers:
            d = fr(duration(layers[k]))
            vtracks.append(f'<clipitem id="v-{k}"><name>{k}</name><duration>{d}</duration><rate><timebase>{FPS}</timebase></rate>'
                           f"<start>0</start><end>{d}</end><in>0</in><out>{d}</out>{fileel(k, layers[k], d, audio=False)}</clipitem>")
    n_srt = captions_srt(src, os.path.join(out_dir, f"{name}_captions.srt")) if "captions" in layers else 0

    # --- SFX clip by clip (their own tracks from the page's track index), then the music with its ducking
    sfx_dir = os.path.join(out_dir, "sfx")
    os.makedirs(sfx_dir, exist_ok=True)
    tracks = {}
    n_sfx = 0
    for m in re.finditer(r'<audio id="(sfx\d+)" src="([^"]+)" data-start="([\d.]+)" data-duration="([\d.]+)" data-track-index="(\d+)" data-volume="([\d.]+)"', src):
        sid, rel, st, du, ti, vol = m.groups()
        sp = os.path.join(P["build"], "hf_overlay", rel)
        if not os.path.exists(sp) or float(st) >= total / FPS:
            continue
        dst = os.path.join(sfx_dir, f"{sid}-{os.path.basename(sp)}")
        shutil.copy2(sp, dst)
        fd = max(1, fr(duration(dst)))
        a = fr(st)
        b = min(a + min(fd, max(1, fr(du))), total)
        tracks.setdefault(int(ti), []).append(
            f'<clipitem id="{sid}"><name>{escape(os.path.basename(sp))}</name><duration>{fd}</duration><rate><timebase>{FPS}</timebase></rate>'
            f"<start>{a}</start><end>{b}</end><in>0</in><out>{b - a}</out>{fileel(sid, dst, fd, video=False)}"
            f"<sourcetrack><mediatype>audio</mediatype><trackindex>1</trackindex></sourcetrack>{level(float(vol))}</clipitem>")
        n_sfx += 1
    atracks = [f"<track>{''.join(tracks[k])}</track>" for k in sorted(tracks)]
    mm = re.search(r'<audio id="music" src="([^"]+)" data-start="0" data-duration="([\d.]+)" data-track-index="\d+" data-volume="([\d.]+)"'
                   r"(?: data-automation='([^']*)')?", src)
    has_music = False
    if mm:
        sp = os.path.join(P["build"], "hf_overlay", mm.group(1))
        if os.path.exists(sp):
            dst = os.path.join(out_dir, "music" + os.path.splitext(sp)[1])
            shutil.copy2(sp, dst)
            md = fr(duration(dst))
            vol = float(mm.group(3))
            keys = []
            if mm.group(4):
                for lane in json.loads(mm.group(4)).get("lanes", []):
                    if lane.get("target") == "volume":
                        keys = [(fr(p_["t"]), vol * float(p_["v"])) for p_ in lane.get("points", [])]
            e = min(md, total)
            atracks.append(f'<track><clipitem id="music"><name>music</name><duration>{md}</duration><rate><timebase>{FPS}</timebase></rate>'
                           f"<start>0</start><end>{e}</end><in>0</in><out>{e}</out>{fileel('music', dst, md, video=False)}"
                           f"<sourcetrack><mediatype>audio</mediatype><trackindex>1</trackindex></sourcetrack>{level(vol, keys)}</clipitem></track>")
            has_music = True

    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE xmeml>
<xmeml version="4"><sequence id="seq"><name>{escape(name)}</name><duration>{total}</duration>
<rate><timebase>{FPS}</timebase><ntsc>FALSE</ntsc></rate>
<media><video><format><samplecharacteristics><rate><timebase>{FPS}</timebase></rate><width>{W}</width><height>{H}</height>
<pixelaspectratio>square</pixelaspectratio></samplecharacteristics></format>
<track>{''.join(v1)}</track>{''.join(f'<track>{t}</track>' for t in vtracks)}</video>
<audio><track>{''.join(a1)}</track><track>{''.join(a2)}</track>{''.join(atracks)}</audio></media></sequence></xmeml>
"""
    out = os.path.join(out_dir, f"{name}_premiere.xml")
    with open(out, "w", encoding="utf-8") as f:
        f.write(xml)
    write_map(P, name, xml, os.path.join(out_dir, f"{name}_map.json"))
    # the real Premiere project, written directly (the XML above stays as a fallback: File > Import)
    try:
        pp, rep_, miss = prproj.build(P, fast=bool(fast_video), ae=ae if a_.ae else None,
                                      mogrt_lanes=ae["lanes"] if a_.mogrt else 0, ae_scenes=ae if a_.link else None)
        if not a_.mogrt and os.path.exists(os.path.join(out_dir, "mogrt_place.json")):
            os.remove(os.path.join(out_dir, "mogrt_place.json"))   # an older MOGRT plan must not make the app place templates here
        if a_.mogrt:
            with open(os.path.join(out_dir, "mogrt_place.json"), "w", encoding="utf-8") as f:
                json.dump({"prproj": pp, "sequence": name, "clips": ae["place"]}, f, ensure_ascii=False, indent=1)
        note = f"\nPremiere project (open it): {pp}" + ("" if rep_["ok"] else "  (self-check FAILED: use the XML)")
    except Exception as e:  # noqa: BLE001
        note = f"\n.prproj not written ({e}); import the XML instead"
    vn = ["V1 takes"] + [f"V{i + 2} {k}" for i, k in enumerate([k for k in ("graphics", "graphics_notext", "speaker", "fx", "captions") if k in layers])]
    print(f"-> {out}\n{', '.join(vn)} | A1/A2 voice, {n_sfx} SFX clips on {len(tracks)} tracks"
          f"{', music with ducking keyframes' if has_music else ''}{f' | {n_srt} caption lines in _captions.srt (editable text)' if n_srt else ''}{note}")


if __name__ == "__main__":
    main()
