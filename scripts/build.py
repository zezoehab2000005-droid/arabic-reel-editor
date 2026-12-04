#!/usr/bin/env python3
"""Step 6 - Compile reel.json into a HyperFrames project (HTML + GSAP), ready to lint/snapshot/render.

    python build.py <project> [--overlay]

Reads   03_plan/reel.json (takes already cut), 05_build/talk_cut.mp4, 05_build/cuts.json,
        02_analysis/words_cut.json, 02_analysis/face.json, the client brand.json, styles/<style>.json
Writes  05_build/hf/index.html (+ assets/)            full reel
        05_build/hf_overlay/index.html (--overlay)     graphics only, transparent (ProRes 4444 for Premiere)
Prints  the beat table, the SFX table and WARNINGS. Fix every warning in reel.json or say why it stays.

Claude is the editor: it decides every beat in reel.json. This script only turns those decisions
into the same deterministic HTML every time (captions, zooms, cards, transitions, SFX, music).
For anything the built-in beat types cannot express, use {"type":"custom","html":"cards/x.html","js":"cards/x.js"}.
"""
import argparse
import copy
import html
import json
import math
import os
import re
import shutil
import sys

from _common import FPS, H, SKILL_DIR, W, die, hash01, load, proj_paths, save, seam_scales
from _hf import (SAFE_BOTTOM, SAFE_LEFT, SAFE_RIGHT, SAFE_TOP, WARN, col, db, esc, is_ltr, kw, resolve, warn)
import ae_scene as ae_mod
import blender_scene as bl_mod
import cut as cut_mod
import cutout as cutout_mod
import face_track
import scene as scene_mod
import sound as sound_mod
from sync import Sync


# ---------------------------------------------------------------- inputs
def fonts_css(brand, bdir, assets):
    css, fams = [], {}
    for role, f in brand.get("fonts", {}).items():
        fams[role] = f["family"]
        for face in f.get("faces", []):
            src = resolve(face["file"], bdir)
            if not os.path.exists(src):
                warn(f"font file missing: {src}")
                continue
            dst = os.path.join(assets, "fonts", os.path.basename(src))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            ur = f' unicode-range: {face["range"]};' if face.get("range") else ""
            fmt = {".woff2": "woff2", ".woff": "woff", ".ttf": "truetype", ".otf": "opentype"}.get(os.path.splitext(src)[1].lower(), "woff2")
            css.append(f'@font-face{{font-family:"{f["family"]}";font-weight:{face.get("weight", 400)};'
                       f'src:url(assets/fonts/{os.path.basename(src)}) format("{fmt}");{ur}}}')
    return "\n".join(css), fams


def chunk_words(words, fixes, max_words, seams, max_chars=22):
    fx = fixes or {}
    chunks, cur = [], []
    seamset = [s for s in seams]
    for i, w in enumerate(words):
        t = fx.get(w["w"], w["w"])
        if t == "":
            continue  # a fix of "" drops the word (filler)
        cur.append({**w, "w": t})
        nxt = words[i + 1] if i + 1 < len(words) else None
        nchars = sum(len(x["w"]) + 1 for x in cur) + (len(nxt["w"]) if nxt else 0)
        brk = (not nxt or len(cur) >= max_words or nchars > max_chars or nxt["s"] - w["e"] > 0.35
               or re.search(r"[.!?؟،,:]$", t) or any(w["e"] <= s <= nxt["s"] + 0.01 for s in seamset))
        if brk:
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    for c in chunks:
        for w in c:
            w["w"] = re.sub(r"[.،,؟?!:]+$", "", w["w"])
    return chunks


# ---------------------------------------------------------------- beat builders
# each returns (html, js, sfx_list); js uses the global timeline `tl`; times are edit seconds


def world_bg(bid, full=True):
    return (f'<div class="world" id="{bid}-world"><div class="blob b1" id="{bid}-blob1"></div>'
            f'<div class="blob b2" id="{bid}-blob2"></div><div class="grain"></div></div>')


def world_js(bid, t, d):
    return (f'tl.fromTo("#{bid}-world",{{scale:1.08,rotation:-1}},{{scale:1,rotation:0,duration:{d},ease:"none"}},{t});'
            f'tl.fromTo("#{bid}-blob1",{{x:0,y:0}},{{x:160,y:-120,duration:{d},ease:"sine.inOut"}},{t});'
            f'tl.fromTo("#{bid}-blob2",{{x:0,y:0}},{{x:-140,y:90,duration:{d},ease:"sine.inOut"}},{t});')


def out_js(sel, t, d, kind="whip"):
    e = round(t + d - 0.32, 3)
    if kind == "fade":
        return f'tl.to("{sel}",{{opacity:0,duration:.25,ease:"power1.in"}},{e});'
    # "whip" = a clean slide-off (ziad-rules 6, patch 116): move + opacity, no filter; MB() adds the real motion blur
    return f'tl.to("{sel}",{{x:-420,opacity:0,duration:.32,ease:"power3.in"}},{e});'


def b_kinetic(b, bid, t, d, ctx):
    lines = b.get("lines") or [b.get("text", "")]
    num = b.get("number", "")
    sub = b.get("sub", "")
    h = [f'<section id="{bid}" class="clip card full" data-start="{t}" data-duration="{d}">', world_bg(bid)]
    if num:
        h.append(f'<div class="bignum" id="{bid}-num">{esc(num)}</div>')
    h.append(f'<div class="stack" id="{bid}-stack">')
    longest = max(len(re.sub(r"\*", "", l)) for l in lines) or 1
    fs = int(min(150, max(80, 820 / (0.62 * longest))))
    h += [f'<span class="line" style="font-size:{fs}px">{kw(l)}</span>' for l in lines]
    if sub:
        h.append(f'<div class="sub" id="{bid}-sub">{esc(sub)}</div>')
    h.append("</div></section>")
    js = world_js(bid, t, d)
    if num:
        js += f'tl.fromTo("#{bid}-num",{{scale:.7,opacity:0}},{{scale:1,opacity:1,duration:1,ease:"expo.out"}},{t + .05});'
    js += (f'tl.fromTo("#{bid} .w",{{y:90,opacity:0}},{{y:0,opacity:1,duration:.5,'
           f'ease:"power4.out",stagger:.1}},{t + .12});'
           f'tl.fromTo("#{bid} .hl",{{scaleX:0}},{{scaleX:1,duration:.38,ease:"power3.inOut"}},{t + .55});')
    if sub:
        js += f'tl.fromTo("#{bid}-sub",{{opacity:0,y:20}},{{opacity:1,y:0,duration:.45}},{t + .8});'
    js += out_js(f"#{bid}-stack,#{bid}-num", t, d, b.get("out", "whip"))
    return "\n".join(h), js, [("whoosh", t - 0.06)]


def b_chips(b, bid, t, d, ctx):
    items = b.get("items", [])
    full = b.get("full", False)
    title = b.get("title", "")
    cls = "card full" if full else "card band"
    h = [f'<section id="{bid}" class="clip {cls}" data-start="{t}" data-duration="{d}" style="{ctx["band_style"] if not full else ""}">']
    if full:
        h.append(world_bg(bid))
    h.append(f'<div class="chipwrap" id="{bid}-wrap">')
    if title:
        h.append(f'<div class="chiptitle">{kw(title)}</div>')
    h.append('<div class="chips">')
    for i, it in enumerate(items, 1):
        h.append(f'<span class="chip" id="{bid}-c{i}"><b>{i}</b>{esc(it)}</span>')
    h.append("</div></div></section>")
    gap = min(0.45, max(0.2, (d - 1.2) / max(1, len(items))))
    at = b.get("at")  # optional explicit times per chip (edit seconds, e.g. when each item is said)
    js = world_js(bid, t, d) if full else ""
    if title:
        js += f'tl.fromTo("#{bid} .chiptitle .w",{{y:50,opacity:0}},{{y:0,opacity:1,duration:.4,stagger:.08,ease:"power3.out"}},{t + .05});'
        js += f'tl.fromTo("#{bid} .hl",{{scaleX:0}},{{scaleX:1,duration:.35}},{t + .35});'
    sfx = []
    for i in range(1, len(items) + 1):
        ti = at[i - 1] if at and i - 1 < len(at) else round(t + 0.35 + (i - 1) * gap, 3)
        _cs, _ce = (".9", "power3.out") if ctx.get("calm") else (".6", "back.out(2.2)")   # patch 121: calm_in = no overshoot
        js += f'tl.fromTo("#{bid}-c{i}",{{scale:{_cs},opacity:0,y:40}},{{scale:1,opacity:1,y:0,duration:.42,ease:"{_ce}"}},{ti});'
        sfx.append(("pop", ti))
    js += out_js(f"#{bid}-wrap", t, d, b.get("out", "fade" if not full else "whip"))
    return "\n".join(h), js, sfx


def b_counter(b, bid, t, d, ctx):
    val = float(b.get("value", 0))
    dec = int(b.get("decimals", 0))
    pre, suf, label = b.get("prefix", ""), b.get("suffix", ""), b.get("label", "")
    full = b.get("full", False)
    cls = "card full" if full else "card band"
    h = [f'<section id="{bid}" class="clip {cls}" data-start="{t}" data-duration="{d}" style="{ctx["band_style"] if not full else ""}">']
    if full:
        h.append(world_bg(bid))
    h.append(f'<div class="counter" id="{bid}-box"><div class="cval"><span class="cpre">{esc(pre)}</span>'
             f'<span id="{bid}-n">0</span><span class="csuf">{esc(suf)}</span></div>')
    if label:
        h.append(f'<div class="clabel">{kw(label)}</div>')
    h.append("</div></section>")
    js = world_js(bid, t, d) if full else ""
    dur = min(1.4, d * 0.5)
    _bs, _be = (".9", "power3.out") if ctx.get("calm") else (".8", "back.out(1.8)")   # patch 121: calm_in = no overshoot
    js += (f'tl.fromTo("#{bid}-box",{{scale:{_bs},opacity:0}},{{scale:1,opacity:1,duration:.4,ease:"{_be}"}},{t});'
           f'(function(){{const o={{v:0}};const el=document.getElementById("{bid}-n");'
           f'tl.fromTo(o,{{v:0}},{{v:{val},duration:{dur},ease:"power2.out",onUpdate:()=>{{el.textContent='
           f'o.v.toLocaleString("en-US",{{minimumFractionDigits:{dec},maximumFractionDigits:{dec}}})}}}},{t + .15});}})();')
    if label:
        js += f'tl.fromTo("#{bid} .clabel .w",{{opacity:0,y:20}},{{opacity:1,y:0,duration:.35,stagger:.06}},{t + .3});'
    js += out_js(f"#{bid}-box", t, d, b.get("out", "fade"))
    return "\n".join(h), js, [("tick", t + .15), ("impact", t + .15 + dur)]


def b_title(b, bid, t, d, ctx):
    """Hook title over the speaker (top band), big and bold, like the Locanda hook frames."""
    txt = b.get("text", "")
    h = (f'<section id="{bid}" class="clip card band" data-start="{t}" data-duration="{d}" style="{ctx["band_style"]}">'
         f'<div class="hook" id="{bid}-h">{kw(txt)}</div></section>')
    js = (f'tl.fromTo("#{bid} .w",{{scale:1.6,opacity:0}},{{scale:1,opacity:1,'
          f'duration:.45,stagger:.09,ease:"expo.out"}},{t});'
          f'tl.fromTo("#{bid} .hl",{{scaleX:0}},{{scaleX:1,duration:.35}},{t + .4});')
    js += out_js(f"#{bid}-h", t, d, b.get("out", "fade"))
    return h, js, [("impact", t)]


def b_lowerthird(b, bid, t, d, ctx):
    # patch 123 (reel.json "pill_band": true): the lower third sits in the rule-5 band (bottom at y1500, compact type, class "pill")
    pos = (f'class="l3 pill" id="{bid}-l3"' if ctx.get("pill_band") else f'class="l3" id="{bid}-l3" style="top:{ctx["l3_y"]}px"')
    h = (f'<section id="{bid}" class="clip card" data-start="{t}" data-duration="{d}">'
         f'<div {pos}><i class="l3bar" id="{bid}-bar"></i>'
         f'<div class="l3name">{esc(b.get("name", ""))}</div><div class="l3role">{esc(b.get("role", ""))}</div></div></section>')
    js = (f'tl.fromTo("#{bid}-bar",{{scaleY:0}},{{scaleY:1,duration:.35,ease:"power3.out"}},{t});'
          f'tl.fromTo("#{bid} .l3name,#{bid} .l3role",{{x:60,opacity:0}},{{x:0,opacity:1,duration:.45,stagger:.1,ease:"power3.out"}},{t + .15});')
    js += out_js(f"#{bid}-l3", t, d, "fade")
    return h, js, [("ui", t)]


RAMP_STEPS = 16    # patch 131: the smooth ramp's pieces (each speed change ~ 1/8 of the swing: reads as one continuous ease)


def ramp_plan(L, d, r=3.0, curve="smooth"):
    """Speed ramp for an AI transition clip (references/ai-transitions.md): the whole source (L s) fits the slot (d s) exactly, the
    two ends play near real speed (the first frame = his frame, the last frame = the card) and the middle runs r times faster.
    curve "smooth" (patch 131, the default): 16 equal source pieces on a sin^2 speed curve, played by build.py as ONE continuous
    time map (setpts), so the speed never jumps and the slot length is exact. curve "steps" (the pre-131 ramp, reel.json
    "ramp_curve": "steps"): 5 segments (15/15/40/15/15 % of the source). Returns [(src offset, src length, speed)] or None when the
    clip is not longer than the slot (then it plays at 1x)."""
    if curve == "steps":
        f = [0.15, 0.15, 0.4, 0.15, 0.15]

        def mult(r_):
            return [1.0, (1 + r_) / 2, r_, (1 + r_) / 2, 1.0]
    else:
        f = [1.0 / RAMP_STEPS] * RAMP_STEPS

        def mult(r_):
            return [1.0 + (r_ - 1.0) * math.sin(math.pi * (i + 0.5) / RAMP_STEPS) ** 2 for i in range(RAMP_STEPS)]

    def total(r_):   # output seconds with the ends at 1x
        return L * sum(fi / mi for fi, mi in zip(f, mult(r_)))
    if L <= d + 0.02:
        return None
    se = total(r) / d
    if se < 1:       # with the ends at 1x this ramp would be too short: flatten it until it fills the slot exactly
        lo, hi = 1.0, r
        for _ in range(40):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if total(mid) > d else (lo, mid)
        r, se = (lo + hi) / 2, 1.0
    sp = [se * m for m in mult(r)]
    return [(L * sum(f[:i]), L * f[i], sp[i]) for i in range(len(f))]


def ramp_setpts(plan):
    """The ramp as one continuous time map for ffmpeg setpts (after trim + PTS-STARTPTS): output time = the sum over the pieces of
    the source seconds already played in that piece / its speed. No trim / concat seams (each seam rounded to a source frame and
    shifted the length: the slot drifted by up to a frame per piece)."""
    terms = "+".join(f"clip(T-{a_:.5f},0,{l_:.5f})/{s_:.6f}" for a_, l_, s_ in plan)
    return f"setpts='({terms})/TB'"


def cadence(fps, speed):
    """How a source at `fps` played at `speed` lands on the 30 fps grid: source frames per output frame. 1.0 = one new frame per
    frame (clean), 2.0 = every 2nd frame (clean), 0.5 = each frame twice (clean); 0.8 (24 fps at 1x) = a repeat every 4th frame
    = judder."""
    return fps * speed / FPS


def cadence_clean(fps, speed):
    c = cadence(fps, speed)
    if c >= 1:
        return abs(c - round(c)) < 0.01
    return abs(1 / c - round(1 / c)) < 0.01


def snap_speed(speed, fps, L, d, tol=1.34, top=4.0):
    """Patch 131 (FINDINGS 11): the clean speed nearest `speed` for a `fps` source = n * 30 / fps (24 fps: 1.25 / 2.5 / 3.75; 25 fps:
    1.2 / 2.4; 30 fps: 1 / 2 / 3; 60 fps: 0.5 / 1 / 1.5 ...), so every 30 fps frame is a new source frame (no repeats, no uneven
    drops, no blending). Only a speed that still fills the slot (L / s >= d, one frame of slack) and is within `tol` of the planned
    one. Returns the planned speed when it is already clean or nothing fits."""
    if not fps or cadence_clean(fps, speed):
        return speed
    base = FPS / fps
    best = None
    for n in range(1, 64):
        c = base * n
        if c > top + 1e-9:
            break
        if L / c < d - 1.0 / FPS:
            continue
        k = abs(math.log(c / speed))
        if k <= math.log(tol) + 1e-9 and (best is None or k < best[0]):
            best = (k, c)
    return round(best[1], 6) if best else speed


def has_face(path, n=5):
    """True / False: does any of n frames of the clip show a face (face_track's YuNet, Haar fallback)? None = cannot tell."""
    try:
        import tempfile
        import cv2
        from face_track import detector
        from _common import need, run
        from _common import duration as _dur
        L = _dur(path)
        found = False
        with tempfile.TemporaryDirectory() as td:
            for i in range(n):
                fp = os.path.join(td, f"f{i}.png")
                run([need("ffmpeg"), "-v", "error", "-y", "-ss", f"{L * (i + 0.5) / n:.3f}", "-i", path, "-frames:v", "1",
                     "-vf", "scale=360:-2", fp])
                img = cv2.imread(fp)
                if img is None:
                    return None
                _, det = detector(cv2, img.shape[1], img.shape[0])
                if det(img):
                    found = True
                    break
        return found
    except Exception:
        return None


INTERP = f"minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"


def interp_ok(b, bid, p):
    """Motion-interpolated frames (minterpolate) only for FACE-FREE B-roll (it warps faces, hands and text): never on a clip made
    from his frame (seamless / behind) or a speaker transition unless "no_face": true, and only when no face is found in the clip."""
    if b.get("seamless") or b.get("behind") or ("speaker" in str(b.get("tx") or "")):
        if not b.get("no_face"):
            return False, "it is made from / lands on the speaker's frame (set \"no_face\": true only if no face is in it)"
    f = has_face(p)
    if f is None:
        return False, "the face detector could not read the clip"
    if f:
        return False, "a face was found in the clip"
    return True, ""


def tx_placeholder(b, bid, t, d, ctx):
    """An AI transition clip that is not generated yet: the board shows its start frame melting into its end frame (both cut with
    frame.py), labelled, so Ziad sees where it goes and what it joins. Never left in a preview: the build warns."""
    frames = [resolve(b[k], ctx["proj"]) for k in ("frame", "end_frame") if b.get(k)]
    frames = [f for f in frames if os.path.exists(f)]
    if not frames:
        return None
    imgs = []
    for k, f in enumerate(frames):
        nm = f"{bid}-ph{k}{os.path.splitext(f)[1]}"
        shutil.copy2(f, os.path.join(ctx["assets"], nm))
        imgs.append(f'<img src="assets/{nm}" id="{bid}-ph{k}" class="bmedia" style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover"/>')
    tag = esc(f"AI {b.get('ai_id') or ''} {b.get('tx') or ''} {b.get('move') or ''}".strip())
    h = (f'<section id="{bid}" class="clip" data-start="{t}" data-duration="{d}"><div class="bwrap" id="{bid}-w">{"".join(imgs)}'
         f'<div style="position:absolute;left:70px;top:260px;padding:10px 18px;background:rgba(0,0,0,.6);color:#fff;font:600 30px sans-serif;'
         f'border:2px dashed #fff">{tag}</div></div></section>')
    js = ""
    if len(imgs) == 2:
        js = (f'tl.set("#{bid}-ph1",{{opacity:0}},0);tl.fromTo("#{bid}-ph1",{{opacity:0}},{{opacity:1,duration:{round(d * 0.6, 3)},ease:"power1.inOut"}},'
              f'{round(t + d * 0.2, 3)});tl.fromTo("#{bid}-w",{{scale:1}},{{scale:1.06,duration:{d},ease:"none"}},{t});')
    return h, js, []


def join_js(sel, t, d, how_in, how_out, xf):
    """How an AI clip meets its neighbours: "cut" = hard (frame-matched), "blur" = a hard cut hidden in a 0.18 s blur + light pulse
    (hides the drift of an AI clip's first / last frames, reads as a camera move), default = a short cross-blend (xf s)."""
    # patch 196: a clip that starts AT 0 is visible by its CSS from frame 0 (no hide + show at the same instant: frame 0 of the
    # render showed the layer under it, e.g. the speaker under Gateaux ريل 1's cake hook, 2026-12-02)
    at0 = float(t) <= 0.001 and how_in in ("cut", "blur")
    js = "" if at0 else f'tl.set("{sel}",{{opacity:0}},0);'
    if how_in == "cut":
        js += "" if at0 else f'tl.set("{sel}",{{opacity:1}},{t});'
    elif how_in == "blur":
        js += (f'tl.set("{sel}",{{opacity:1}},{t});tl.fromTo("{sel}",{{filter:"blur(16px) brightness(1.25)"}},'
               f'{{filter:"blur(0px) brightness(1)",duration:.18,ease:"power2.out"}},{t});')
    else:
        js += f'tl.fromTo("{sel}",{{opacity:0}},{{opacity:1,duration:{xf},ease:"none"}},{t});'
    end = round(t + d, 3)
    if how_out == "cut":
        js += f'tl.set("{sel}",{{opacity:0}},{end});'
    elif how_out == "blur":
        js += (f'tl.fromTo("{sel}",{{filter:"blur(0px) brightness(1)"}},{{filter:"blur(16px) brightness(1.25)",duration:.18,ease:"power2.in"}},'
               f'{round(end - 0.18, 3)});tl.set("{sel}",{{opacity:0}},{end});')
    else:
        js += f'tl.to("{sel}",{{opacity:0,duration:{xf},ease:"none"}},{round(end - xf, 3)});'
    return js


def b_broll(b, bid, t, d, ctx):
    src = b["src"]
    p = resolve(src, ctx["proj"])
    if not os.path.exists(p):
        warn(f"{bid}: B-roll missing {p} (generate it in Flow / shoot it, then rebuild)")
        if b.get("tx"):      # an AI transition not generated yet: show its start -> end frames on the board instead of nothing
            ph = tx_placeholder(b, bid, t, d, ctx)
            if ph:
                return ph
    name = f"{bid}{os.path.splitext(p)[1]}"
    speed = float(b.get("speed", 1) or 1)   # Omni Flash clips are >= 4 s: speed 1.5-2.5 fits a whole move into a 2 s slot
    ramp = b.get("ramp")                    # AI transition: the whole clip in the slot, ends near 1x, middle fast (ai-transitions.md)
    baked = speed != 1                      # trim already cut into the transcoded file
    if os.path.exists(p):
        dst = os.path.join(ctx["assets"], name)
        if name.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
            shutil.copy2(p, dst)
        else:  # 1080x1920, 30 fps, keyframe every frame-second: HyperFrames seeks cleanly (no freezes)
            from _common import need, run, video_encoder, video_fps
            from _common import duration as _dur
            fit = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS}"
            sfps = video_fps(p)       # patch 131: 24 fps Flow / Omni / Veo clips repeat every 4th frame at 30 fps (judder)
            if (b.get("src_kind") or "").lower() == "ai" or "ai_broll" in str(src).replace("\\", "/"):
                # patch 152: the generation size of every AI clip, for the one MIXED RES warning in main() (print only)
                try:
                    from _common import probe
                    _vs = next(s_ for s_ in probe(p).get("streams", []) if s_.get("codec_type") == "video")
                    ctx.setdefault("ai_sizes", []).append((bid, int(_vs["width"]), int(_vs["height"])))
                except Exception:
                    pass
            plan_r = None
            curve = "steps" if str(b.get("ramp_curve", ctx.get("ramp_curve", "smooth"))) == "steps" else "smooth"
            if ramp:
                trim0, trim1 = float(b.get("trim", 0) or 0), float(b.get("trim_end", 0) or 0)
                L = _dur(p) - trim0 - trim1
                plan_r = ramp_plan(L, d, float(ramp) if not isinstance(ramp, bool) and float(ramp) > 1 else 3.0, curve)
                if plan_r is None:
                    warn(f"{bid}: ramp: the clip ({L:.2f} s after trim) is not longer than its {d:.2f} s slot: nothing to ramp, it plays at 1x")
                else:
                    speed = 1.0   # the ramp replaces speed (and bakes the trim)
                    sp_ = [s for _, _, s in plan_r]
                    print(f"  {bid}: ramp ({curve}) {L:.2f} s -> {d:.2f} s, speeds {sp_[0]:.2f} .. {max(sp_):.2f} .. {sp_[-1]:.2f}"
                          + (" / ".join([""] + [f"{s:.2f}" for s in sp_]) if curve == "steps" else ""))
            # interpolated in-between frames: opt-in ("interp": true), face-free B-roll only (warps faces); never blending by default
            interp = False
            if b.get("interp") and not plan_r:
                ok_, why_ = interp_ok(b, bid, p)
                if ok_:
                    interp = True
                    print(f"  {bid}: interp: motion-interpolated to {FPS} fps ({sfps or '?'} fps source, face-free)")
                else:
                    warn(f'{bid}: "interp": true refused: {why_}; the clip is retimed without in-between frames')
            # patch 131: a free speed snaps to the nearest clean one (24 fps -> 1.25x, 25 -> 1.2x, 30 -> whole numbers) when it still fills
            # the slot; AI clips at 1x count as free, real footage at 1x keeps real time; tx clips (both ends matched), "out": "cut",
            # "speed_lock": true and reel.json "fps_snap": false keep the planned speed
            if not plan_r and not interp and sfps:
                free = (not b.get("speed_lock") and ctx.get("fps_snap", True) and not b.get("tx") and b.get("out") != "cut"
                        and (speed != 1 or b.get("src_kind") == "ai" or "ai_broll" in str(src).replace("\\", "/")))
                L0 = _dur(p) - float(b.get("trim", 0) or 0)
                s2 = snap_speed(speed, sfps, L0, d) if free else speed
                if s2 != speed:
                    print(f"  {bid}: {sfps:g} fps source: speed {speed:g} -> {s2:g} (one new source frame per 30 fps frame, no "
                          f"repeats); the slot plays the first {min(L0, d * s2):.2f} s of the {L0:.2f} s clip (\"speed_lock\": true keeps "
                          f"{speed:g})")
                    speed = s2
                    baked = speed != 1
                elif not cadence_clean(sfps, speed):
                    c = cadence(sfps, speed)
                    rep = (f"{round(FPS * (1 - c))} repeated frame(s) / s" if c < 1 else f"{round(FPS * (c - math.floor(c)))} uneven drop(s) / s")
                    why = ("speed_lock" if b.get("speed_lock") else "fps_snap false" if not ctx.get("fps_snap", True) else
                           "tx: both ends matched" if b.get("tx") else 'out "cut"' if b.get("out") == "cut" else
                           "real footage keeps real time at 1x" if not free else "no clean speed fills the slot")
                    print(f"  {bid}: judder: {sfps:g} fps x {speed:g} on 30 fps = {rep} ({why})" + '; face-free B-roll: "interp": true')
            if plan_r and curve == "smooth":
                fc = (f"[0:v]trim=start={trim0:.4f}:duration={L:.4f},setpts=PTS-STARTPTS,{ramp_setpts(plan_r)},{fit}[out]")
                run([need("ffmpeg"), "-v", "error", "-y", "-i", p, "-an", "-filter_complex", fc, "-map", "[out]",
                     *video_encoder(), "-g", str(FPS), "-keyint_min", str(FPS),
                     "-pix_fmt", "yuv420p", "-movflags", "+faststart", dst])
            elif plan_r:
                fc = "".join(f"[0:v]trim=start={trim0 + a_:.4f}:duration={l_:.4f},setpts=(PTS-STARTPTS)/{s_:.5f}[r{k}];"
                             for k, (a_, l_, s_) in enumerate(plan_r))
                fc += "".join(f"[r{k}]" for k in range(len(plan_r))) + f"concat=n={len(plan_r)}:v=1:a=0,{fit}[out]"
                run([need("ffmpeg"), "-v", "error", "-y", "-i", p, "-an", "-filter_complex", fc, "-map", "[out]",
                     *video_encoder(), "-g", str(FPS), "-keyint_min", str(FPS),
                     "-pix_fmt", "yuv420p", "-movflags", "+faststart", dst])
            else:
                pre = ["-ss", str(float(b.get("trim", 0)))] if speed != 1 or interp else []
                if interp:
                    baked = True
                retime = f"setpts=PTS/{speed:.6g}," if speed != 1 else ""
                if speed != 1 and not interp and sfps and cadence_clean(sfps, speed) and cadence(sfps, speed) >= 1:
                    # a clean speed: number the frames instead of scaling timestamps (PTS / 1.25 lands on frame-time ties that the
                    # fps filter rounds both ways: 2 repeats + 2 skips per clip); every c-th source frame, one per 30 fps frame
                    c = int(round(cadence(sfps, speed)))
                    retime = (f"select='not(mod(n,{c}))'," if c > 1 else "") + f"setpts=N/({FPS}*TB),"
                run([need("ffmpeg"), "-v", "error", "-y", *pre, "-i", p, "-an", "-vf",
                     retime + (INTERP + "," if interp else "") + fit,
                     *video_encoder(), "-g", str(FPS), "-keyint_min", str(FPS),
                     "-pix_fmt", "yuv420p", "-movflags", "+faststart", dst])
            try:     # a clip shorter than its slot freezes on the last frame (or shows the speaker through) at the end
                left = d if plan_r else (_dur(p) - float(b.get("trim", 0) or 0)) / speed
                if left < d - 0.05:
                    warn(f"{bid}: clip is {left:.2f} s for a {d:.1f} s slot: lower speed/trim or shorten the beat")
            except Exception:
                pass
            if plan_r:
                baked = True   # the trim is cut into the file (below: data-media-start 0)
    is_img = name.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
    # AI blended with reality (Ziad 2026-10-07): "seamless" = generated FROM the speaker's own frame (frame.py), so the cut must be
    # invisible: no push, no grade, no grain, no whoosh, a short cross-blend in and out; "behind" = an AI world behind the real speaker
    # "tx" = an AI TRANSITION clip (references/ai-transitions.md): its first / last frames ARE the neighbouring shots, so it is seamless too
    seam = bool(b.get("seamless") or b.get("behind") or b.get("tx"))
    grade = b.get("grade", "none" if seam else "match")
    filt = {"match": "contrast(1.06) saturate(.92) brightness(.97)", "bw": "grayscale(1) contrast(1.15)",
            "none": "none"}.get(grade, grade)
    trim = 0 if baked else b.get("trim", 0)     # with a speed change or a ramp the trim is already baked into the file
    media = (f'<img src="assets/{name}" class="bmedia" style="filter:{filt}"/>' if is_img else
             f'<video id="{bid}-v" class="clip bmedia" src="assets/{name}" data-start="{t}" data-duration="{d}" '
             f'data-media-start="{trim}" muted playsinline style="filter:{filt}"></video>')
    grain = "" if seam else ('<div class="grain"></div>' if is_img else '<div class="grain gtimed"></div>')
    if is_img:
        media = f'<section id="{bid}" class="clip" data-start="{t}" data-duration="{d}"><div class="bwrap" id="{bid}-w">{media}{grain}</div></section>'
    else:
        media = f'<div class="bwrap" id="{bid}-w">{media}{grain}</div>'
    cap = b.get("caption")
    capx = ""
    if cap:
        capx = (f'<section id="{bid}-cap" class="clip card" data-start="{t}" data-duration="{d}">'
                f'<div class="bcap" id="{bid}-c">{kw(cap)}</div></section>')
    if seam:
        xf = float(b.get("xfade", 0.12))     # seconds of cross-blend with the real footage at each end (0 = hard, frame-matched cut)
        j_in, j_out = b.get("in"), b.get("out")
        if not ctx.get("allow_blur"):        # ziad-rules 6 (patch 116): no blur on the video unless the reel sets "allow_blur": true
            for side, v in (("in", j_in), ("out", j_out)):
                if v == "blur":
                    warn(f'{bid}: "{side}": "blur" blurs the video (ziad-rules 6): using a frame-matched "cut" (set "allow_blur": true in reel.json only if Ziad asked)')
            j_in, j_out = ("cut" if j_in == "blur" else j_in), ("cut" if j_out == "blur" else j_out)
        js = join_js(f"#{bid}-w", t, d, "cut" if not xf else j_in, "cut" if not xf else j_out, xf)
    else:
        js = (f'tl.fromTo("#{bid}-w",{{scale:1.12}},{{scale:1.0,duration:{d},ease:"none"}},{t});')
    if not is_img and not seam:
        js += ((f'tl.set("#{bid}-w",{{opacity:0}},0);tl.set("#{bid}-w",{{opacity:1}},{t});' if float(t) > 0.001 else "")
               + f'tl.set("#{bid}-w",{{opacity:0}},{round(t + d, 3)});')     # patch 196: at 0 = visible from frame 0
    if cap:
        js += f'tl.fromTo("#{bid}-c .w",{{y:30,opacity:0}},{{y:0,opacity:1,duration:.35,stagger:.07}},{t + .2});'
    if ((b.get("src_kind") or "").lower() == "ai" or "ai_broll" in src) and not b.get("behind"):
        if d > 3.2:
            warn(f"{bid}: AI B-roll on screen {d:.1f}s (> 3 s makes it read as AI)")
    if (b.get("seamless") or "speaker" in str(b.get("tx") or "")) and not b.get("behind") and d > 1.6 and not b.get("no_lips"):
        warn(f"{bid}: seamless AI clip {d:.1f}s while he talks: the generated mouth will not match the voice; keep it <= 1.5 s, "
             "put it on a pause, or use behind:true (AI world, real speaker on top); set no_lips:true if his mouth is not visible")
    if seam:   # seamless: no automatic whoosh; a transition gets its ONE designed sound from "sfx": ["whoosh"] (at the change, 40 %)
        return media + capx, js, [(x, t + d * 0.4) for x in (b.get("sfx") if isinstance(b.get("sfx"), list) else [])]
    return media + capx, js, [("whoosh", t - 0.05)]


def b_cta(b, bid, t, d, ctx):
    handle = b.get("handle") or ctx["brand"].get("handle", "")
    text = b.get("text", "تابعنا")
    h = (f'<section id="{bid}" class="clip card" data-start="{t}" data-duration="{d}">'
         f'<div class="cta" id="{bid}-cta" style="top:{ctx["cta_y"]}px"><div class="ctah">{esc(handle)}</div>'
         f'<div class="ctab" id="{bid}-btn"><span id="{bid}-bt">{esc(text)}</span></div></div></section>')
    _ce = "power3.out" if ctx.get("calm") else "back.out(1.7)"   # patch 121: calm_in = no overshoot
    js = (f'tl.fromTo("#{bid}-cta",{{y:80,opacity:0}},{{y:0,opacity:1,duration:.45,ease:"{_ce}"}},{t});'
          f'tl.fromTo("#{bid}-btn",{{scale:1}},{{scale:.9,duration:.12,yoyo:true,repeat:1}},{t + 1.0});'
          f'tl.fromTo("#{bid}-bt",{{opacity:1}},{{opacity:.75,duration:.2}},{t + 1.12});')
    return h, js, [("pop", t), ("ui", t + 1.0)]


# ---------------------------------------------------------------- custom-fragment CSS (patch 132, GEN-9)
# The engine's classes are global (.b1 / .b2 = 700 px blurred blobs, .sub = LTR 44 px muted, .line, .chip ...) and a custom fragment
# was pasted unscoped: Client C lost 2 boards to an engine blob over the face (a fragment's own .b1), and a fragment rule like `.w{}`
# or `.chip{}` restyles the engine's elements in every other beat. Two parts:
#  - lint: a fragment's markup that uses a loud engine class, and a <style> rule that names an engine class, are said (warn)
#  - scoping: an unscoped rule of the fragment's <style> gets "#bNN " in front, so it styles its own section only. NOT scoped:
#    rules that start with an id (#{{ID}}, #whip ...), :root / html / body, @keyframes / @font-face, rules on the engine's caption /
#    layer classes (a reel-wide caption look: Client J .capline, Client E .cap-glass), and a reel-wide KIT (a class another
#    beat's markup uses without its own rule: Client D's .al-line kit in s01). reel.json "css_scope": false = the pre-132 page.
ENGINE_OUTSIDE = {"capline", "capbox", "cw", "cwt", "cwbg", "ck-key", "ckbr", "brun", "gsweep", "gtimed", "sfr", "cutv", "trov",
                  "trleak", "trinv", "trgl", "txg", "txg-st", "txg-pu", "txg-dr", "txs", "txe", "global", "veil", "pill"}
ENGINE_KIT = {"w", "kw", "hl", "it", "idle", "card", "full", "clip", "cam", "camo", "scin", "shk", "vig", "grain", "glow", "flash", "pt",
              "scflash", "ishine", "band"}     # engine classes fragments use on purpose (K kit words, camera rigs, texture): no markup lint
_ENGINE_CLS = []


def engine_classes():
    """Every class the engine's own CSS styles (build.CSS + scene.SCENE_CSS), read from their selectors."""
    if not _ENGINE_CLS:
        css = (CSS + scene_mod.SCENE_CSS).replace("{{", "{").replace("}}", "}")
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        for pre in re.findall(r"([^{}]+)\{", css):
            _ENGINE_CLS.extend(re.findall(r"\.(-?[A-Za-z_][\w-]*)", pre))
        _ENGINE_CLS[:] = sorted(set(_ENGINE_CLS))
    return set(_ENGINE_CLS)


def _outside(c):
    return c in ENGINE_OUTSIDE or c.startswith("cap-")


def frag_text(b, proj):
    """The custom beat's html as written (inline in reel.json or a file), '' when it cannot be read."""
    v = b.get("html") or ""
    if any(ch in v for ch in ("<", chr(10), ";", "(")):
        return v
    try:
        return open(resolve(v, proj), encoding="utf-8").read()
    except (OSError, TypeError):
        return ""


def _mask_css(css):
    """Comments and strings -> placeholders, so braces / commas inside them do not count."""
    keep = []

    def sub(m):
        keep.append(m.group(0))
        return f"\x00{len(keep) - 1}\x00"
    return re.sub(r"/\*.*?\*/|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'", sub, css, flags=re.S), keep


def _unmask(s, keep):
    return re.sub(r"\x00(\d+)\x00", lambda m: keep[int(m.group(1))], s)


def _split_sel(pre):
    """A selector list split at its top-level commas (not inside :is( ) / :not( ) ...)."""
    out, depth, cur = [], 0, ""
    for ch in pre:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    return out


def _close(s, i):
    """Index just after the block that opens at s[i] == '{'."""
    depth = 0
    for j in range(i, len(s)):
        if s[j] == "{":
            depth += 1
        elif s[j] == "}":
            depth -= 1
            if depth == 0:
                return j + 1
    return len(s)


def css_rules(css):
    """[(selector, inside an @media-like block)] of a <style> body (masked)."""
    out, i = [], 0
    while i < len(css):
        j = css.find("{", i)
        if j < 0:
            break
        pre = css[i:j].strip().split("}")[-1].strip()
        k = _close(css, j)
        if pre.startswith("@"):
            if re.match(r"@(media|supports|container|layer)\b", pre):
                out += css_rules(css[j + 1:k - 1])
        else:
            out += [s.strip() for s in _split_sel(pre) if s.strip()]
        i = k
    return out


def _sel_classes(sel):
    return set(re.findall(r"\.(-?[A-Za-z_][\w-]*)", re.sub(r"\x00\d+\x00", "", sel)))


def frag_census(beats, proj):
    """{bid: {"mk": classes its markup uses, "rule": classes its own <style> rules name}} of every custom beat (b00.. in time order)."""
    out = {}
    for i, b in enumerate(sorted(beats, key=lambda x: x["t"])):
        if b.get("type") != "custom" or not b.get("html"):
            continue
        f = frag_text(b, proj)
        mk = set()
        for cl in re.findall(r'class\s*=\s*["\']([^"\']*)["\']', re.sub(r"<style[^>]*>.*?</style>", "", f, flags=re.S | re.I)):
            mk |= {c for c in cl.split() if c and "{" not in c}
        js = frag_text({"html": b.get("js") or ""}, proj) if b.get("js") else ""
        for cl in re.findall(r"""class(?:Name)?\s*[=:]\s*\\?["'`]([^"'`\\]*)""", js):      # elements the js makes
            mk |= {c for c in cl.split() if re.fullmatch(r"-?[A-Za-z_][\w-]*", c)}
        for args in re.findall(r"classList\.(?:add|toggle)\(([^)]*)\)", js):
            mk |= set(re.findall(r"""["'`](-?[A-Za-z_][\w-]*)["'`]""", args))
        rule = set()
        for st in re.findall(r"<style[^>]*>(.*?)</style>", f, flags=re.S | re.I):
            m, _ = _mask_css(st)
            for s in css_rules(m):
                rule |= _sel_classes(s)
        out[f"b{i:02d}"] = {"mk": mk, "rule": rule}
    return out


def scope_selector(sel, bid, kit):
    """(new selector, why it stayed global or None). `kit` = classes other beats use as a shared kit."""
    s = sel.strip()
    low = s.lower()
    if not s or s.startswith(("#", "\x00")) or re.match(r"^(:root|html|body|\*|from|to|\d)", low):
        return s, "id / root"
    cls = _sel_classes(s)
    if any(_outside(c) for c in cls):
        return s, "engine captions / layers"
    if cls & kit:
        return s, "kit"
    first = re.split(r"\s*[ >+~]\s*", s, maxsplit=1)
    head = first[0]
    rest = s[len(head):]
    # the section itself: ".card.full > .x" / "section.clip .x" -> "#bNN.card.full > .x" (the beat's own section carries these)
    if re.fullmatch(r"(section)?((\.(clip|card|full))+)", head):
        return f"#{bid}" + re.sub(r"^section", "", head) + rest, None
    return f"#{bid} {s}", None


def scope_style(css, bid, kit):
    """A fragment's <style> body with each unscoped rule prefixed by #bNN; returns (css, [(selector, why kept global)])."""
    m, keep = _mask_css(css)
    out, kept, i = [], [], 0
    while i < len(m):
        j = m.find("{", i)
        if j < 0:
            out.append(m[i:])
            break
        head = m[i:j]
        cut = head.rfind("}")
        lead, pre = (head[:cut + 1], head[cut + 1:]) if cut >= 0 else ("", head)
        k = _close(m, j)
        p = pre.strip()
        if p.startswith("@"):
            if re.match(r"@(media|supports|container|layer)\b", p):
                inner, kk = scope_style(_unmask(m[j + 1:k - 1], keep), bid, kit)
                kept += kk
                out.append(_unmask(lead + pre, keep) + "{" + inner + "}")
            else:
                out.append(_unmask(lead + pre + m[j:k], keep))
            i = k
            continue
        ws = pre[:len(pre) - len(pre.lstrip())]
        new = []
        for s in _split_sel(p):
            ns, why = scope_selector(s, bid, kit)
            new.append(ns)
            if why and why not in ("id / root",):
                kept.append((_unmask(s.strip(), keep), why))
        out.append(_unmask(lead + ws + ",".join(new), keep) + _unmask(m[j:k], keep))
        i = k
    return "".join(out), kept


def custom_css(frag, bid, ctx):
    """Patch 132: lint the fragment against the engine's classes and scope its <style> rules to #bNN (unless "css_scope": false)."""
    eng = engine_classes()
    cen = ctx.get("frag_census") or {}
    others = {k: v for k, v in cen.items() if k != bid}
    # a kit = a class another custom beat's markup uses without a rule of its own for it (it relies on this beat's rule)
    kit = {c for v in others.values() for c in v["mk"] if c not in v["rule"] and c not in eng}
    body = re.sub(r"<style[^>]*>.*?</style>", "", frag, flags=re.S | re.I)
    mk = set()
    for cl in re.findall(r'class\s*=\s*["\']([^"\']*)["\']', body):
        mk |= {c for c in cl.split() if c and "{" not in c}
    loud = sorted(c for c in mk & eng if c not in ENGINE_KIT and not _outside(c) and c not in kit)
    if loud:
        warn(f"{bid}: CSS CLASH: the custom html uses the engine class(es) {', '.join('.' + c for c in loud)}: the engine's own rule "
             "(size, position, blur, font ...) applies to it wherever the fragment's rule does not override it; rename it (reel-json.md "
             "'Custom beats: CSS')")
    scoped = ctx.get("css_scope", True)
    hits, glob_ = set(), []

    def fix(m):
        css = m.group(2)
        mm, _ = _mask_css(css)
        for s in css_rules(mm):
            if scope_selector(s, bid, kit)[1] is None:      # a rule that is (or, with css_scope off, would be) scoped
                hits.update(c for c in _sel_classes(s) & eng)
        if not scoped:
            return m.group(0)
        new, kept = scope_style(css, bid, kit)
        glob_.extend(kept)
        return m.group(1) + new + m.group(3)
    frag = re.sub(r"(<style[^>]*>)(.*?)(</style>)", fix, frag, flags=re.S | re.I)
    if hits:
        warn(f"{bid}: CSS CLASH: a <style> rule of the custom html names the engine class(es) {', '.join('.' + c for c in sorted(hits))}"
             + (f": scoped to #{bid} (patch 132), so it no longer restyles them in other beats" if scoped else
                ": unscoped (\"css_scope\": false), it restyles them in EVERY beat; start the rule with #{{ID}}"))
    cap = sorted({s for s, why in glob_ if why == "engine captions / layers"})
    if cap:
        print(f"  {bid}: <style> restyles the engine's captions / layers on the WHOLE reel (kept global): {' | '.join(cap)[:150]}")
    return frag


def b_custom(b, bid, t, d, ctx):
    inline = lambda v: any(ch in v for ch in ("<", chr(10), ";", "("))      # the code itself in reel.json, not a file path
    frag = b["html"] if inline(b["html"]) else open(resolve(b["html"], ctx["proj"]), encoding="utf-8").read()
    frag = frag.replace("{{ID}}", bid).replace("{{LOGO}}", ctx.get("logo_url") or "")
    if "<style" in frag.lower() or "class" in frag:
        frag = custom_css(frag, bid, ctx)
    for an, asrc in (b.get("assets") or {}).items():   # custom beat assets: {"name": "04_assets/x.png"} -> {{ASSET:name}}
        url = scene_mod.copy_asset(asrc, ctx["proj"], ctx["assets"], f"{bid}-{an}")
        frag = frag.replace("{{ASSET:%s}}" % an, url or "")
    js = ""
    if b.get("js"):
        js = (b["js"] if inline(b["js"]) else open(resolve(b["js"], ctx["proj"]), encoding="utf-8").read()).replace("{{ID}}", bid).replace("{{T}}", str(t)).replace("{{D}}", str(d))
    if "{{ID:" in frag or "{{ID:" in js:   # patch 127: {{ID:S8}} = the section id of the beat with "id": "S8" (K.carry targets)
        def _oid(m):
            v = ctx.get("bid_of", {}).get(m.group(1).strip())
            if not v:
                warn(f'{bid}: {{{{ID:{m.group(1)}}}}}: no beat with "id": "{m.group(1)}" in reel.json')
            return v or "missing-" + re.sub(r"\W", "", m.group(1))
        frag = re.sub(r"\{\{ID:([^}]+)\}\}", _oid, frag)
        js = re.sub(r"\{\{ID:([^}]+)\}\}", _oid, js)
    if b.get("grab"):   # patch 127: stills of his frame cut to a box, placed over the live picture by K.grab()
        g_bot, g_top = grab_imgs(b, bid, t, ctx)
        warn(f'{bid}: "grab" = his frozen frame becomes / closes into the scene: Ziad found it not convincing (taste/P12, 2026-11-05); '
             'use it only if he asked for it in this reel (patch 134)')
        frag = g_bot + frag + g_top
        if (g_bot or g_top) and "K.grab" not in js:
            warn(f'{bid}: "grab" stills stay hidden until the js shows them: K.grab("#{{{{ID}}}}-grab0", {{{{T}}}}) (patch 127)')
    if js and (scene_mod.PACE in ("calm", "balanced") or scene_mod.calm_text()):   # patch 121: overshoot on read text / first-frame jumps
        _ml = scene_mod.motion_lint(bid, frag, js)
        if _ml:
            warn(_ml)
    ctx.setdefault("custom_js", {})[bid] = js   # patch 125: build.py reads its real tween times (scene.beat_tweens) after all beats
    sfx_ = [(s, t) for s in (b.get("sfx") if isinstance(b.get("sfx"), list) else [])]   # "sfx": false = no sound effects for this beat
    if b.get("in") or b.get("out"):
        # patch 125: the same filter-free scene in / out as `scene` beats, on the section itself (only when the beat sets it)
        # review fix (patch 126): only a real kind fights the js; "custom" / "cut" / "none" (often copied from the plan) do not
        if (str(b.get("in") or "").lower() in scene_mod.ENTER_KINDS or str(b.get("out") or "").lower() in scene_mod.EXIT_KINDS) \
                and re.search(r'["\']#' + re.escape(bid) + r'["\']', js):
            warn(f'{bid}: "in" / "out" set AND its js animates #{{{{ID}}}} itself: the two fight; use one of them ("custom" = the js does it)')
        ej, es, fl = scene_mod.enter_exit(bid, t, d, b.get("in"), b.get("out"), f"#{bid}", ctx.get("face_origin", "50% 45%"),
                                          nomb="<video" in frag)
        if fl:
            frag += f'<i class="scflash" id="{bid}-fl"></i>'
        js = (js + "\n" if js else "") + "".join(ej)
        sfx_ += [(e[0], e[1]) for e in es]
    h = f'<section id="{bid}" class="clip card {"full" if b.get("full") else ""}" data-start="{t}" data-duration="{d}">{frag}</section>'
    return h, js, sfx_


def b_ae(b, bid, t, d, ctx, clip):
    """Patch 155: an After Effects scene clip in the beat's slot (scripts/ae_scene.py rendered it; the beat's own html / js is only
    the fallback and is not read here). Same section, same "in" / "out", same "sfx" list as a full custom beat, so the mix accounting,
    the scene holds and the sound do not change with the engine. The text inside the clip is pixels: no check reads it."""
    name = f"{bid}-ae.mp4"
    dst = os.path.join(ctx["assets"], name)
    if not os.path.exists(dst) or os.path.getsize(dst) != os.path.getsize(clip) or os.path.getmtime(dst) < os.path.getmtime(clip):
        shutil.copy2(clip, dst)
    frag = (f'<div class="bwrap" id="{bid}-w"><video id="{bid}-v" class="clip bmedia" src="assets/{name}" data-start="{t}" '
            f'data-duration="{d}" data-media-start="0" muted playsinline></video></div>')
    # patch 157: the wrapper is NOT a timed section (hyperframes lint E video_nested_in_timed_element: a <video data-start> inside a
    # <section data-start> plays the wrong frames). Like a B-roll video: an untimed box shown by opacity sets on the timeline.
    js = f'tl.set("#{bid}",{{opacity:0}},0);tl.set("#{bid}",{{opacity:1}},{t});tl.set("#{bid}",{{opacity:0}},{round(t + d, 3)});'
    sfx_ = [(s, t) for s in (b.get("sfx") if isinstance(b.get("sfx"), list) else [])]
    if b.get("in") or b.get("out"):
        ej, es, fl = scene_mod.enter_exit(bid, t, d, b.get("in"), b.get("out"), f"#{bid}", ctx.get("face_origin", "50% 45%"), nomb=True)
        if fl:
            frag += f'<i class="scflash" id="{bid}-fl"></i>'
        js += "".join(ej)
        sfx_ += [(e[0], e[1]) for e in es]
    h = f'<div id="{bid}" class="card full" data-ae="{ae_mod.safe_id(b)}" style="opacity:0">{frag}</div>'
    return h, js, sfx_


# ---------------------------------------------------------------- graphics that live with the video (patch 127, TASTE, opt-in)
# FINDINGS #9 (MGV-1 / MGV-4 / MGV-8): transitions moved only #whip, the K kit had no carry / expand / grab (client-a IMG_6862 hand-typed
# y:-176 scale:.3793 for its price fly). Own code: the HyperFrames online catalog (whip-pan-cut, zoom-through ...) was NOT fetched
# (a network download, licence not checked offline: references/credits.md). No filter, no motion blur on his footage (ziad-rules 6).
TWO_SHOT = {"push": .5, "wipe": .5, "iris": .55, "circle": .55, "diamond": .55, "bars": .6, "split": .55, "zoom": .5}
TWO_UNDER = {"wipe", "iris", "diamond"}   # the live shot is revealed through a shape over the still (the still sits under #whip)


def _still(src, sec, out, vf=None):
    """One frame of the speaker video: the first frame at or after `sec` (ffmpeg input seek drops earlier frames)."""
    from _common import need, run
    run([need("ffmpeg"), "-v", "error", "-y", "-ss", f"{max(0.0, sec):.4f}", "-i", src, "-frames:v", "1", *(["-vf", vf] if vf else []),
         "-q:v", "2", out])


def grab_imgs(b, bid, t, ctx):
    """Patch 127: custom beat "grab": [{"t": s | "@word" (default the beat start), "box": "face" | [x, y, w, h] (px of his video as it
    fills the frame before any zoom), "pad": 0.25, "layer": "top" | "bottom"}] -> hidden <img id="bNN-grabK" class="k-grab"> = his
    frame just before t, cut to the box. K.grab("#{{ID}}-grab0", t) puts it exactly over the live picture of that moment (seam zoom,
    drift, punch, speaker card) and shows it from t; K.carry / K.collapse then fly it into the scene. Returns (html under, html over)."""
    env = ctx["grab_env"]
    gl = b["grab"] if isinstance(b["grab"], list) else [b["grab"]]
    lo, hi = [], []
    for k, g in enumerate(gl):
        if not isinstance(g, dict):
            warn(f"{bid}: grab {k} is not an object {{t, box}}: skipped")
            continue
        tg = g.get("t", t)
        if isinstance(tg, str):
            tg = env["S"].time(tg) if tg.startswith("@") else _num(tg)
        if tg is None:
            warn(f"{bid}: grab {k}: t {g.get('t')!r} not found in the speech: skipped")
            continue
        tg = float(tg)
        fr = max(1, int(math.ceil(tg * FPS - 1e-6)))   # the first frame at / after tg; the still is the frame before it
        box = g.get("box", "face")
        if box == "face":
            fb = cam_face({"footage": env["footage"]}, env["face"], env["tmap"], env["med"], (0, 0), (fr - 1) / FPS + 0.001, raw=True)
            if not fb:
                warn(f"{bid}: grab {k} at {tg:.2f}s: no face in face.json then: give a box [x, y, w, h]; skipped")
                continue
            p = float(g.get("pad", 0.25))
            x, y, w, h = fb[2] - p * (fb[3] - fb[2]), fb[0] - p * (fb[1] - fb[0]), (fb[3] - fb[2]) * (1 + 2 * p), (fb[1] - fb[0]) * (1 + 2 * p)
        elif isinstance(box, (list, tuple)) and len(box) == 4 and all(isinstance(v, (int, float)) for v in box):
            x, y, w, h = (float(v) for v in box)
        else:
            warn(f'{bid}: grab {k}: box {box!r} is not "face" or [x, y, w, h]: skipped')
            continue
        x, y = max(0, int(round(x))), max(0, int(round(y)))
        w, h = min(W - x, int(round(w))), min(H - y, int(round(h)))
        if w < 8 or h < 8:
            warn(f"{bid}: grab {k}: the box is outside the frame: skipped")
            continue
        name = f"grab_{bid}_{k}.jpg"
        _still(env["talk"], (fr - 1) / FPS - 0.002, os.path.join(ctx["assets"], name),
               f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}:(iw-{W})/2:(ih-{H})*{env['oy'] / 100:.3f},crop={w}:{h}:{x}:{y}")
        ctx.setdefault("grabs", []).append((bid, k, tg, (x, y, w, h)))
        (lo if g.get("layer") == "bottom" else hi).append(
            f'<img id="{bid}-grab{k}" class="k-grab" data-nomb data-t="{tg:.3f}" data-box="{x},{y},{w},{h}" src="assets/{name}" alt="">')
    return "".join(lo), "".join(hi)


def two_shot(k, tr, t, tid, typ, env):
    """Patch 127 (TASTE, opt-in "two_shot": true): a section change where BOTH shots move: push / wipe / iris (circle) / diamond /
    bars / split / zoom (zoom-through). The outgoing shot is a still of the last frame before the cut, inside the camera of that
    moment (copied in the page by K.resolve()); the live speaker layer is the incoming shot. Speaker -> speaker only (full frame, no
    scene covering him: a full scene's boundary is its own in / out, patch 125). Returns {"under", "over", "js", "t", "row"} or None
    (warned: a plain cut)."""
    kind = "iris" if typ == "circle" else typ
    if not env["on"]:
        warn(f"transition {k} at {t:.2f}s: '{typ}' is a two-shot transition (patch 127, TASTE): it needs \"two_shot\": true in reel.json "
             "(or the client style.json), only after Ziad picked it (_audit/ultracode-2026-11-04/taste/P12): a plain cut")
        return None
    if env["overlay"]:
        print(f"# TWO-SHOT: transition {k} ({typ}) at {t:.2f}s is not in the Premiere overlay (no speaker layer there): do it in Premiere")
        return None
    if env["no_stage"]:
        warn(f"transition {k} at {t:.2f}s: '{typ}' moves the speaker layer and this reel has none: a plain cut")
        return None
    sm = min(env["seams"], key=lambda s: abs(s - t), default=None)
    on_seam = sm is not None and abs(sm - t) <= 0.2
    fr = int(round((sm if on_seam else t) * FPS))
    # the start written into the page is rounded DOWN to the ms: 1208/30 = 40.26667 written as 40.267 started one frame late in the
    # render (frame 1208 showed the new take with no still: a one-frame flash, measured on the Client H test render)
    t0 = math.floor(fr / FPS * 1000 + 1e-6) / 1000
    d = float(tr.get("dur", TWO_SHOT[typ]))
    if not 0.3 <= d <= 1.0:
        warn(f"transition {k} at {t0:.2f}s: dur {d:g} s kept in 0.3-1.0 s (a two-shot move longer than 1 s drags, shorter than 0.3 s jumps)")
        d = min(1.0, max(0.3, d))
    cam = env["cam"]
    mode = cam["spk0"]
    for tt_, m_, c_ in cam["spk"]:
        if tt_ <= t0 + 1e-6:
            mode = m_
    why = None
    if mode != "full":
        why = f"the speaker is {mode} then (a two-shot moves the full-frame speaker only)"
    elif any(float(e["t"]) - 0.05 <= t0 <= float(e["t"]) + float(e.get("dur", 0.5)) + 0.05 for e in env["spk"]):
        why = "a speaker card move runs then"
    elif any(a - 0.05 <= t0 <= b + 0.05 for a, b in cam["hidden"]):
        why = "a full scene starts, ends or covers him then: that boundary is the scene's own in / out (patch 125)"
    elif t0 + d > float(cam["footage"]) - 0.05 or fr < 2:
        why = "too close to the start / end of the footage"
    elif any(abs(x - t0) < 0.6 for x in env["trs"] if abs(x - t) > 1e-6):
        why = "another transition is within 0.6 s (DOUBLE TRANSITION)"
    if why:
        warn(f"transition {k} at {t0:.2f}s: '{typ}' skipped: {why}: a plain cut")
        return None
    dr = str(tr.get("dir") or ("h" if kind == "split" else "v" if kind == "bars" else "left")).lower()
    if kind in ("push", "wipe") and dr not in ("left", "right", "up", "down"):
        warn(f"transition {k}: dir {dr!r} not understood (left / right / up / down = the side the new shot comes from): left")
        dr = "left"
    if kind in ("bars", "split") and dr not in ("h", "v"):
        warn(f"transition {k}: dir {dr!r} not understood (h / v): " + ("h" if kind == "split" else "v"))
        dr = "h" if kind == "split" else "v"
    at = tr.get("at")
    if not (isinstance(at, (list, tuple)) and len(at) == 2):
        fb = cam_face(cam, env["face"], env["tmap"], env["med"], env["origin"], t0 - 0.02)   # the face centre as seen just before
        at = [(fb[2] + fb[3]) / 2, (fb[0] + fb[1]) / 2] if fb else [float(env["med"].get("cx", 540)), float(env["med"].get("cy", 700))]
    at = [int(round(float(at[0]))), int(round(float(at[1])))]
    still = f"{tid}_out.jpg"
    _still(env["talk"], (fr - 1) / FPS - 0.002, os.path.join(env["assets"], still))
    ghost = f'<div class="txg-st"><div class="txg-dr"><div class="txg-pu"><img class="cutv" src="assets/{still}" alt=""></div></div></div>'
    o = {"dir": dr, "at": at, "span": d}
    for key in ("ease", "to", "from"):
        if key in tr:
            o[key] = tr[key]
    if kind in ("bars", "split"):
        n = 2 if kind == "split" else max(2, min(12, int(tr.get("n", 6))))
        cols = dr == ("h" if kind == "split" else "v")   # split h / bars v = columns; split v / bars h = rows
        o["axis"] = ("x" if kind == "split" else "y") if cols else ("y" if kind == "split" else "x")
        L = W if cols else H
        parts = []
        for i in range(n):
            a0, a1 = int(round(L * i / n)), min(L, int(round(L * (i + 1) / n)) + (1 if i < n - 1 else 0))   # 1 px overlap: no seam line
            ins = f"inset(0px {L - a1}px 0px {a0}px)" if cols else f"inset({a0}px 0px {L - a1}px 0px)"
            parts.append(f'<div class="txs" id="{tid}-s{i}" style="clip-path:{ins}">{ghost}</div>')
        o["n"], o["each"] = n, round(d if kind == "split" else d * 0.7, 3)
        o["stag"] = 0 if kind == "split" else round(d * 0.3 / (n - 1), 4)
        o["span"] = round(o["each"] + o["stag"] * (n - 1), 3)
        inner = "".join(parts)
    else:
        inner = ghost
    o["edge"] = bool(tr.get("edge")) and kind == "wipe"
    html_ = (f'<div id="{tid}" class="clip txg" data-start="{t0:.3f}" data-duration="{o["span"] + 0.05:.3f}" data-nomb aria-hidden="true">'
             f'{inner}</div>')
    over = [] if kind in TWO_UNDER else [html_]
    if o["edge"]:
        over.append(f'<div id="{tid}-e" class="clip txe{" h" if dr in ("up", "down") else ""}" data-start="{t0:.3f}" '
                    f'data-duration="{d + 0.05:.3f}"></div>')
    js_ = f'TX2("{tid}",{t0:.3f},{d:.3f},"{kind}",{json.dumps(o, separators=(",", ":"))});'
    if o["edge"]:
        js_ += f'tl.set("#{tid}-e",{{opacity:1}},{t0:.3f});tl.set("#{tid}-e",{{opacity:0}},{t0 + d:.3f});'
    beh = [b_ for b_, a, e in env["behind"] if a < t0 < e]
    if beh:
        warn(f"transition {k} at {t0:.2f}s: behind-the-speaker text of {', '.join(beh)} is not in the outgoing still (it vanishes for {d:.2f} s)")
    row = (f"{t0:6.2f}  {tid} {typ:8s} {d:.2f}s " + (f"dir {dr} " if kind in ("push", "wipe", "bars", "split") else f"at {at[0]},{at[1]} ")
           + ("on the cut (two takes)" if on_seam else "inside one take (the still = his last frame: reads as a slide to the next point)"))
    return {"under": [html_] if kind in TWO_UNDER else [], "over": over, "js": js_, "t": t0, "row": row}


def cam_map(cam, origin, te, box):
    """Patch 127: a box [top, bottom, left, right] in the speaker video's own space -> where the viewer sees it at edit second te
    (the camera of cam_face, for any box). None while he is hidden or covered."""
    mode, card = cam["spk0"], None
    for t, m, c in cam["spk"]:
        if t <= te:
            mode, card = m, c
    if mode == "hidden" or te >= cam.get("footage", 1e9) or (mode != "window" and any(a <= te < e for a, e in cam["hidden"])):
        return None
    k = cam_scale(cam, te)
    Ox, Oy = origin
    top, bot, lft, rgt = (Oy + k * (box[0] - Oy), Oy + k * (box[1] - Oy), Ox + k * (box[2] - Ox), Ox + k * (box[3] - Ox))
    if cam.get("shift"):         # patch 150: a framed shot also moves the picture
        dx, dy = cam_shift(cam, te, k)
        top, bot, lft, rgt = top + dy, bot + dy, lft + dx, rgt + dx
    if mode == "window" and card:
        vx, vy, s_, _ = card
        top, bot, lft, rgt = vy + s_ * top, vy + s_ * bot, vx + s_ * lft, vx + s_ * rgt
    return [top, bot, lft, rgt]


BUILDERS = {"kinetic": b_kinetic, "chips": b_chips, "counter": b_counter, "title": b_title,
            "lowerthird": b_lowerthird, "broll": b_broll, "cta": b_cta, "custom": b_custom, "scene": scene_mod.b_scene}
FULL_TYPES = {"kinetic", "broll", "scene"}
# patch 118: an empty, hidden box inside #punch, next to the speaker video. face_check.py sizes it to the face of each moment
# (02_analysis/face.json samples mapped to edit time) and reads where the browser draws it: the seam zoom (#stage), drift, punch-ins,
# the speaker card (#sfit / #swin clip) and transitions (#whip) all apply. No text, no timeline tween: the other checks and MB skip it.
FACE_PROBE = '<div id="faceprobe" data-probe data-nomb aria-hidden="true"></div>'
def _set_dur(html, bid, new_d, old_end):
    """The section of beat bid gets data-duration new_d (and data-held-from = its planned end, for the reader)."""
    return re.sub(r'(<section id="' + re.escape(bid) + r'"[^>]*?data-duration=")[^"]*(")',
                  lambda m: f'{m.group(1)}{new_d}{m.group(2)} data-held-from="{old_end}"', html, count=1)


def smooth_inout(inout, body, body_at, spk, cuts, D, plan, ctx, overlay, P):
    """Patch 125 (FINDINGS #8, Ziad: scenes pop on and off, black flashes). Full scenes = beats that cover the speaker.
    1. A full scene that STARTS fading in (its "in", or its own js fades / clips something in during its first 0.25 s) right where
       another full scene ends: the one before is held under it for the entrance (data-duration longer), so the fade crosses scene
       to scene instead of dipping to #000 / flashing the speaker (Client I 72.8 / 81.1).
    2. An animated speaker grow (window / hidden -> full, dur > 0.05): the full scene that ends at the grow is held to its end and a
       brand stage (.k-bg) sits UNDER the speaker layer for it, so the growing card never shows the black #root (rule 6 still asks
       dur 0 until Ziad approves the sample in _audit/ultracode-2026-11-04/taste/P10).
    3. Warnings (main build only): HARD CUT INTO FULL SCENE (no "in", not on a seam / speaker move / transition / scene change),
       HARD EXIT (no "out", ends on none of those, and its js moves nothing in its last 0.45 s), a repeated scene entrance, an
       "in" / "out" on the same moment as a reel transition. Writes 05_build/boundaries.json for dip_check.py.
    Returns the html to put under the speaker layer."""
    seams = [float(s) for s in cuts.get("seams", [])]
    trs = [float(x["t"]) for x in plan.get("transitions", []) if isinstance(x.get("t"), (int, float))]
    spk_ts = [float(e["t"]) for e in spk if isinstance(e.get("t"), (int, float))]
    near = lambda x, lst, tol: any(abs(x - y) <= tol for y in lst)   # noqa: E731
    cov = [m for m in inout if m["cover"] and not (m["behind"] and not overlay)]
    sc = [m for m in cov if m["typ"] == "custom" or m["scene_bg"]]   # written full scenes: the only ones held / warned (a held
    # B-roll would show its black .bwrap once its video ends)
    cjs = ctx.get("custom_js", {})
    scan = scene_mod.beat_tweens({m["bid"]: cjs[m["bid"]] for m in cov if m["typ"] == "custom" and cjs.get(m["bid"])},
                                 KIT_JS + "\n" + KIT_LIVE_JS + "\nK.thread = K.mark = K.stack = K.odometer = K.verb = K.burst = () => {};")   # patch 127 (141: K.thread adds no beat tween): K.carry / expand / collapse record their move here too
    tws = lambda bid: (scan or {}).get(bid) if isinstance((scan or {}).get(bid), list) else None   # noqa: E731
    held, rows = {}, []   # bid -> new end

    def hold(m, until, why):
        if until > held.get(m["bid"], m["end"]) + 0.01 and m["bid"] in body_at:
            held[m["bid"]] = round(min(until, D), 3)
            rows.append(f'{m["bid"]} held {m["end"]:.2f} -> {held[m["bid"]]:.2f}s ({why})')

    # 1. scene -> scene: hold A under B's entrance
    cut_fades = {}   # review fix (patch 126): "in" says cut / none (often from the plan) but the js fades the scene in itself
    for A in sc:
        for B in sc:
            if B is A or abs(B["t"] - A["end"]) > 0.05 or B["t"] <= A["t"]:
                continue
            ent = 0.0
            if B["in"] in scene_mod.ENTER_LEN:
                ent = scene_mod.ENTER_LEN[B["in"]]
            elif B["in"] in (None, "custom", "cut", "none") and tws(B["bid"]):
                ends = [s + du for _, _, s, du, f0, _, cf in tws(B["bid"]) if s is not None and (f0 or cf) and B["t"] - 0.02 <= s <= B["t"] + 0.25]
                ent = max(ends) - B["t"] if ends else 0.0
                if ent > 0.04 and B["in"] in ("cut", "none"):
                    cut_fades[B["bid"]] = (B["in"], ent)   # the hold stays: a "cut" must not flash the speaker / black
            if ent > 0.04:
                hold(A, B["t"] + min(0.8, ent + 0.05), f'under {B["bid"]}\'s {B["in"] or "own"} entrance')
    if cut_fades and not overlay:
        warn("PLAN SAYS CUT BUT THE JS FADES IN: " + ", ".join(f"{b_} (in '{k_}', its js brings it in over {e_:.2f}s)"
                                                         for b_, (k_, e_) in list(cut_fades.items())[:8])
             + ": the scene before is still held under it (no flash). Set \"in\": \"custom\" (beat and scenes.json) when the js "
               "entrance is meant, or take the fade out of the js when a hard cut is meant")
    # 2. animated speaker grows
    under, grows = [], []
    if not overlay:
        prev = "full"
        for k, e in enumerate(spk):
            m_, du = e.get("mode", "full"), float(e.get("dur", 0.5))
            if m_ == "full" and prev in ("window", "hidden") and du > 0.05 and isinstance(e.get("t"), (int, float)):
                tt = float(e["t"])
                grows.append([tt, du, prev])
                cs = [m for m in sc if m["t"] < tt - 0.05 and tt - 0.15 <= m["end"] < tt + du]
                if prev == "window":
                    for m in cs:
                        hold(m, tt + du, f"under the speaker grow at {tt:.2f}s")
                s0 = round(max(0.0, tt - 0.05), 3)
                under.append(f'<section id="grow{k}" class="clip card kstage" data-start="{s0}" data-duration="{round(tt + du - s0, 3)}">'
                             f'<div class="k-bg"></div></section>')
                if prev == "window" and not cs and not any(m["t"] <= tt and m["end"] >= tt + du for m in cov):
                    warn(f"SPEAKER GROW at {tt:.2f}s ({du:.2f}s): no full scene under the growing card: the brand stage (k-bg) fills it, "
                         "not black; end a full scene at the grow or keep dur 0 (ziad-rules 6)")
                rows.append(f"speaker grow {prev} -> full at {tt:.2f}s over {du:.2f}s: brand stage under the speaker layer"
                            + ("" if prev == "window" else " (fades in over it, not over black)"))
            prev = m_ if m_ in ("window", "hidden") else "full"
    for bid, end in held.items():
        m = next(x for x in inout if x["bid"] == bid)
        body[body_at[bid]] = _set_dur(body[body_at[bid]], bid, round(end - m["t"], 3), m["end"])
    if rows:
        print("# SMOOTH IN/OUT (patch 125): " + "; ".join(rows))
    if overlay:
        return under
    # 3. warnings
    def ends_cut(x, own):   # a hard edge that is a planned cut: the reel start / end, a seam, a speaker move, a transition, a scene change
        return (x <= 0.05 or x >= D - 0.05 or near(x, seams, 0.05) or near(x, spk_ts, 0.1) or near(x, trs, 0.1)
                or any(o is not own and (abs(o["end"] - x) <= 0.05 or abs(o["t"] - x) <= 0.05) for o in cov))
    full_scene = sc
    hc = [m for m in full_scene if m["in"] in (None, "") and not ends_cut(m["t"], m)]
    if hc:
        warn("HARD CUT INTO FULL SCENE: " + ", ".join(f'{m["bid"]} ({m["t"]:.2f}s)' for m in hc[:10])
             + ": the scene pops on over the speaker in one frame. Set \"in\" on the beat: iris / wipe / push / zoom / flash / fade, "
               "\"custom\" when its js already brings it in, or \"cut\" when the hard cut is meant (patch 125)")
    hx = []
    for m in full_scene:
        if m["out"] not in (None, "") and m["out"] != "none":
            continue
        if m["typ"] == "scene" and m["out"] is None:
            continue   # a scene's default out is slide
        end = held.get(m["bid"], m["end"])
        if ends_cut(m["end"], m):
            continue
        if m["typ"] == "custom":
            tw = tws(m["bid"])
            if tw is None:
                continue   # node missing / the js did not run in the stub: unknown, not warned
            if any(s is not None and m_ != "set" and s < end and s + du >= end - 0.45 and s >= end - 1.5 for m_, _, s, du, *_ in tw):
                continue
        hx.append(m)
    if hx:
        warn("HARD EXIT: " + ", ".join(f'{m["bid"]} (ends {m["end"]:.2f}s)' for m in hx[:10])
             + ": the scene vanishes in one frame and nothing moves in its last 0.45 s. Set \"out\" on the beat: slide / fade / zoom / "
               "iris / wipe / push (no filter), or \"cut\" when the cut is meant (patch 125)")
    if scan is None and any(m["typ"] == "custom" for m in cov):
        print("# SMOOTH IN/OUT: node did not read the custom js (HARD EXIT and fade-in holds skipped for custom beats)")
    ins = [m["in"] for m in full_scene if m["in"] in scene_mod.ENTER_KINDS]
    if len(ins) >= 3:
        top = max(set(ins), key=ins.count)
        if ins.count(top) * 2 > len(ins):
            warn(f"REPEAT: {ins.count(top)} of {len(ins)} full scenes enter with '{top}': vary the scene entrances (ziad-rules 4)")
    gap = [(A["bid"], A["out"], B["bid"]) for A in full_scene for B in full_scene if B is not A and abs(B["t"] - A["end"]) <= 0.05
           and A["out"] in scene_mod.EXIT_KINDS and B["t"] > A["t"]]
    if gap:
        warn("EXIT BEFORE THE NEXT SCENE: " + ", ".join(f"{a_} leaves with '{o_}' before {b_} starts" for a_, o_, b_ in gap[:6])
             + ": during the exit what is under it shows (the speaker, or black when he is hidden). For scene -> scene use \"out\": \"cut\" "
               "on the first and an \"in\" on the next (it is held under the entrance)")
    dbl = [m["bid"] for m in full_scene if (m["in"] in scene_mod.ENTER_KINDS and near(m["t"], trs, 0.1))
           or (m["out"] in scene_mod.EXIT_KINDS and near(m["end"], trs, 0.1))]
    if dbl:
        warn(f"DOUBLE TRANSITION: {', '.join(dbl)} has an \"in\" / \"out\" on the same moment as a reel.json transition: keep one of them")
    foot = float(cuts["duration"])
    if D > foot + 0.05 and not any(m["t"] <= foot + 0.05 and held.get(m["bid"], m["end"]) >= D - 0.05 for m in inout):
        warn(f"DARK END: outro_hold runs {D - foot:.2f}s past the footage and no beat covers {foot:.2f}-{D:.2f}s: an empty dark frame "
             "(ziad-rules 6); end on a beat that covers it (brand stage / end card)")
    save({"D": D, "footage": foot, "starts": sorted({m["t"] for m in cov}), "ends": sorted({held.get(m["bid"], m["end"]) for m in cov}),
          "grows": grows, "held": held}, os.path.join(P["build"], "boundaries.json"))
    return under


TR_TYPES = {"invert", "blur", "zoomblur", "glitch", "flash", "overlay", "leak", "whip", "white"}
BLUR_TR = {"blur", "zoomblur", "whip"}   # they blur / shift the whole frame: ziad-rules 6, only with "allow_blur": true
# patch 151: the whip slid #whip +-160 px at scale 1 with an 18 px blur: #swin (1080 wide, overflow hidden) moves with it, so a
# black band up to 160 px showed at the frame edge on both sides of the cut. Now it travels WHIP_X px and overscans to WHIP_S:
# the layer must cover |x| plus the soft edge of the blur, s >= 1 + (2 * |x| + 3 * blur) / 1080 = 1.254 here; 1.30 leaves 52 px
# (about 3 blur radii) past each side at the peak. x, scale and blur share one ease, so every frame in between is covered too.
WHIP_X, WHIP_S, WHIP_BLUR = 110, 1.3, 18


# ---------------------------------------------------------------- anchors
DROPPED = []    # reel.json beat numbers dropped because their start word is not in the speech


_INT = re.compile(r"^\d+$")
_FRAC = re.compile(r"^[.,٫]\d+$")


def merge_split_numbers(words):
    """Whisper writes "4.4" as "4" + ".4" (Client I Palm Springs: 4/.4, 9/.2, 3/.8): one caption word "4.4" (patch 117).
    Captions only: anchors keep the words as transcribed."""
    out = []
    for w in words:
        t = str(w.get("w", "")).strip()
        if out and _FRAC.match(t) and _INT.match(str(out[-1].get("w", "")).strip()):
            out[-1] = {**out[-1], "w": str(out[-1]["w"]).strip() + t, "e": w["e"]}
        else:
            out.append(w)
    return out


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def resolve_anchors(plan, S):
    """Turn every "@word" time in reel.json into edit seconds (beats, dur/until, zoom, transitions, sfx, speaker)."""
    p = copy.deepcopy(plan)

    def one(v, after=0.0):
        if isinstance(v, str) and v.startswith("@"):
            r = S.time(v, after=after)
            if r is None:
                warn(f"anchor {v} not found in the speech (use words from 02_analysis/words_cut.json)")
                return None
            return r
        return v

    DROPPED.clear()
    # a beat whose start word is not found is DROPPED, never parked at 0.0 (CUTS 2026-10-07 S9 "@تيم#2" covered 0-22 s)
    keep = []
    for n, b in enumerate(p.get("beats", []), 1):
        if isinstance(b.get("t"), str):
            r = S.time(b["t"]) if b["t"].startswith("@") else _num(b["t"])
            if r is None:
                idea = str(b.get("idea", ""))[:40]
                warn(f"MISSING ANCHOR: beat {n} ({b.get('type')}, idea {idea}) t={b['t']} not found: beat dropped")
                DROPPED.append(n)
                continue
            b["t"] = r
        b["t"] = float(b["t"])
        keep.append(b)
    if "beats" in p:
        p["beats"] = keep
    for i, b in enumerate(sorted(keep, key=lambda x: x["t"])):    # same order (and bNN) as main()
        end = b.get("until", b.get("dur") if isinstance(b.get("dur"), str) else None)
        if isinstance(end, str):
            u = S.time(end, after=b["t"]) if end.startswith("@") else None
            if u is not None:
                b["dur"] = round(max(0.4, u - b["t"]), 3)
            else:
                if isinstance(b.get("dur"), str):
                    b.pop("dur")
                warn(f"b{i:02d}: until {end} not found, dur defaulted to {float(b.get('dur', 2.5)):g} s")
            b.pop("until", None)
        elif isinstance(end, (int, float)) and not isinstance(end, bool):
            # "until": 11.9 (edit seconds; music-only reels have no words to anchor on) used to be ignored -> 2.5 s scenes
            b["dur"] = round(max(0.4, float(end) - b["t"]), 3)
            b.pop("until", None)
        if isinstance(b.get("at"), list):
            b["at"] = [one(x, after=b["t"]) if isinstance(x, str) else x for x in b["at"]]
    for lst in ("zoom", "transitions", "sfx", "speaker", "voice_fx"):
        if not isinstance(p.get(lst), list):
            continue
        kept = []
        for e in p[lst]:
            if isinstance(e, dict) and isinstance(e.get("t"), str):
                r = S.time(e["t"]) if e["t"].startswith("@") else _num(e["t"])
                if r is None:
                    warn(f"MISSING ANCHOR: {lst} event t={e['t']} not found: event dropped")
                    continue
                e["t"] = r
            kept.append(e)
        p[lst] = kept
    # captions.hide ranges can be anchored to words (patch 116): ["@word", "@other"] (end = the end of that word) or numbers;
    # seconds go stale after a re-cut, words do not
    cap = p.get("captions")
    if isinstance(cap, dict) and isinstance(cap.get("hide"), list):
        hid = []
        for h in cap["hide"]:
            if not (isinstance(h, (list, tuple)) and len(h) == 2):
                warn(f"captions.hide entry {h!r} is not [start, end]: skipped")
                continue
            a0 = S.time(h[0]) if isinstance(h[0], str) and h[0].startswith("@") else _num(h[0])
            e1 = h[1]
            if isinstance(e1, str) and e1.startswith("@") and ":" not in e1:
                e1 += ":end"
            a1 = S.time(e1, after=a0 or 0.0) if isinstance(e1, str) and e1.startswith("@") else _num(e1)
            if a0 is None or a1 is None or a1 <= a0:
                warn(f"MISSING ANCHOR: captions.hide {h!r} not found in the speech: range skipped")
                continue
            hid.append([round(a0, 3), round(a1, 3)])
        cap["hide"] = hid
    return p


PRE_LOWERED_NAME = re.compile(r"(_m\d+\b|[-_]\d+\s*db|bed|level|quiet|_low\b)", re.I)


def music_level_note(mp, g, outdir, mode=""):
    """Patch 129: the music gain is applied now (the renderer ignored it). Returns True = play this reel the OLD way (data-volume, the
    track at its own file level), False = the gain goes into the automation points. mode = reel.json music "gain_mode":
    "legacy" = always the old way; "fixed" = always the fix; "" (default) = the fix, EXCEPT a pre-lowered copy (a file name like
    _m23 / -26dB / bed / leveled, or quieter than -28 LUFS: the hand workaround for the bug, Client E / Client H) under a gain of -3 dB
    or less, which would be lowered twice: that one keeps its old level (what every earlier preview played) and says so.
    Warns where the fix CHANGES what Ziad heard: this reel's last page still has the old music tag (data-volume != 1)."""
    lufs = None
    cache = os.path.join(os.path.dirname(outdir), "music_level.json")
    try:
        st = os.stat(mp)
        key = f"{os.path.abspath(mp)}|{st.st_size}|{int(st.st_mtime)}"
        c = load(cache) if os.path.exists(cache) else {}
        if c.get("key") == key:
            lufs = c.get("lufs")
        else:
            import music as music_mod
            lufs = music_mod.loudness(mp)
            with open(cache, "w", encoding="utf-8") as f:
                json.dump({"key": key, "lufs": lufs}, f)
    except Exception:  # noqa: BLE001 (a level note never stops the build)
        pass
    name_hit = bool(PRE_LOWERED_NAME.search(os.path.splitext(os.path.basename(mp))[0]))
    low = name_hit or (lufs is not None and lufs < -28)
    why = ", ".join(x for x in ((f"{lufs:.1f} LUFS" if lufs is not None and lufs < -28 else ""), ("its file name" if name_hit else "")) if x)
    if mode == "legacy":
        print(f"# MUSIC gain_mode legacy: the {g:+.1f} dB gain is NOT applied (the old page): the track plays at its own file level")
        return True
    if low and g <= -3 and mode != "fixed":
        warn(f"PRE-LOWERED MUSIC (patch 129): {os.path.basename(mp)} looks like a quieter copy made for the old level bug ({why}); "
             f"its {g:+.1f} dB gain would lower it twice, so it keeps its OWN level, as every earlier preview played it. To use the "
             "fixed level: point music.src at the original track (music.py --apply) or set music \"gain_mode\": \"fixed\".")
        return True
    old = os.path.join(outdir, "index.html")
    reel_root = os.path.dirname(os.path.dirname(outdir))
    try:
        m = re.search(r'<audio id="music"[^>]*data-volume="([\d.]+)"', open(old, encoding="utf-8").read()) if os.path.exists(old) else None
    except OSError:
        m = None
    if m and abs(float(m.group(1)) - 1) > 1e-6 and abs(g) >= 1:
        fin = os.path.join(reel_root, "06_render", os.path.basename(reel_root) + ".mp4")
        warn(f"MUSIC LEVEL (patch 129): the last build of this reel played the music at the track's own level (the renderer ignored "
             f"its {g:+.1f} dB); the gain is applied now, so the music is {abs(g):.1f} dB {'QUIETER' if g < 0 else 'LOUDER'} than in "
             f"the last preview" + (" and the delivered final" if os.path.exists(fin) else "") + ". Listen to the new preview; to keep "
             "the old level set reel.json music \"gain_mode\": \"legacy\" (or raise bed_lu / gain_db).")
    if low and g <= -3:
        warn(f"PRE-LOWERED MUSIC (patch 129): {os.path.basename(mp)} looks pre-lowered ({why}) and gain_mode \"fixed\" puts "
             f"{g:+.1f} dB on top of it: lowered twice. Point music.src at the original track and set bed_lu.")
    elif low:
        print(f"# MUSIC: {os.path.basename(mp)} looks pre-lowered ({why}); the gain {g:+.1f} dB is applied on top (patch 129).")
    if g <= -34:
        print(f"# MUSIC: at {g:+.1f} dB the ducking steps are small in absolute volume; the renderer smooths steps under 0.005 "
              "(VOLUME_SIMPLIFY_EPSILON), so the 3 dB ducking may flatten. A quieter source track + a smaller cut is safer.")
    return False


def plan_inout(plan, P):
    """Patch 126 (FINDINGS #16, MGV-6): the in / out Ziad approved with the scenes (03_plan/scenes.json "in" / "out", the same words
    a beat takes, patch 125) land on the reel.json beat with the same "id" (exact: S3 = S3) when that custom / scene beat sets none
    itself. The beat's own value wins; a different one is warned. reel.json "plan_inout": false turns it off. One source of truth:
    the plan Ziad saw is what the build plays."""
    sj = os.path.join(P["plan"], "scenes.json")
    if plan.get("plan_inout") is False or not os.path.exists(sj):
        return
    try:
        scs = {str(s["id"]): s for s in (load(sj).get("scenes") or []) if isinstance(s, dict) and s.get("id") and not s.get("removed")}
    except Exception as e:  # noqa: BLE001
        warn(f"PLAN IN/OUT: 03_plan/scenes.json unreadable ({e}): the plan's in / out were not used")
        return
    took, diff, skip = [], [], []
    for b in plan.get("beats", []):
        s = scs.get(str(b.get("id") or ""))
        if not s or b.get("type") not in ("custom", "scene"):
            continue
        # review fix (patch 126): only a FULL beat takes the plan's in / out (custom "full" / "solid", a scene with its own
        # background: the same beats smooth_inout treats as full scenes). On text over the speaker, a CTA or an end card, push /
        # zoom move #whip = the speaker himself (Client I S1 "zoom": he jumped to 1.35x and back).
        full = (b.get("full") or b.get("solid")) if b["type"] == "custom" else b.get("bg", "gradient") != "none"
        if not full:
            if any(scene_mod.inout_kind(s.get(x), x)[0] in (scene_mod.ENTER_KINDS if x == "in" else scene_mod.EXIT_KINDS)
                   for x in ("in", "out")):   # custom / cut / none on a non-full beat: nothing to ignore, no line
                skip.append(str(b["id"]))
            continue
        for side in ("in", "out"):
            k, ok = scene_mod.inout_kind(s.get(side), side)
            if not ok:
                continue
            if b.get(side) in (None, ""):
                b[side] = k
                took.append(f'{b["id"]} {side} {k}')
            elif str(b.get(side)).lower() != k:
                diff.append(f'{b["id"]} {side}: plan {k}, beat {b.get(side)}')
    if took:
        print("# PLAN IN/OUT (patch 126, from 03_plan/scenes.json): " + ", ".join(took))
    if diff:
        warn("PLAN IN/OUT DIFFERS: " + "; ".join(diff[:8]) + ": the beat's own value is used; update scenes.json too when the change "
             "is meant (Ziad approved the plan's transition)")
    if skip:
        warn("PLAN IN/OUT on a non-full beat ignored: " + ", ".join(skip[:10]) + ": the plan's in / out is for full scenes only (custom "
             "\"full\" / \"solid\", a scene with a background); over the speaker its push / zoom would move him. The beat's own js "
             "brings it in; drop the in / out from scenes.json, or make the beat full when it really covers him")


def living_camera(plan, style, cuts, D, S, rows, steady=None, cam=None, shot=None):
    """The camera of a hand-edited talking head is never still:
    - drift: a slow push over every take (#drift, default +3 %; reel.json "drift": 0 turns it off, or a number like 0.05)
    - punch: a quick punch-in on a stressed word (#punch), held until the next cut / punch, or eased back after `hold` s.
      reel.json "punch": ["@اختراع", {"t": "@تحفة", "all": true, "to": 1.18, "hold": 1.4}]   (all = every time the word is said)
      steady ("cut" / "ease", reel.json "steady_punch", patch 122): a hard cut in (or a >= 0.45 s push) held to the next seam /
      punch, `hold` ignored; a punch's own "cut": true / "ease": true does the same for that punch alone.
    Own wrappers inside #stage, so they never fight the seam snaps or zoom moves on #stage itself.
    cam (patch 123): a dict that receives the planned scales ("drift": (x0, x1, max scale), "punch": (t0, end, scale)) for the
    layout context; the camera itself is the same with or without it.
    shot (patch 150): the framing context (shot_env) when a punch carries "shot" / "x" / "y" / "side": #punch then also gets a
    translate (x, y) with its scale so the face of that moment lands where the entry asks; None = scale only, as before."""
    js = []
    fr = shot is not None
    P_ = (lambda sc, x=0.0, y=0.0: f"scale:{sc},x:{x:.1f},y:{y:.1f}") if fr else (lambda sc, x=0.0, y=0.0: f"scale:{sc}")
    NB = ",motionBlur:false" if fr else ""      # a framed move slides his picture: never the build's own blur on it (ziad-rules 6)
    zc = style.get("zoom", {}) if isinstance(style.get("zoom"), dict) else {}
    drift = plan.get("drift", zc.get("drift", 0.03))
    drift = float(drift or 0)
    seams = sorted(float(x) for x in cuts["seams"])
    edges = [0.0] + seams + [D]
    if drift > 0:
        # the same +3 % sine push on every take is a template a viewer feels: each take gets its own amount (0.5-1.5x),
        # about one in four pulls OUT instead of pushing in, and about one in six stays locked off (a tripod shot)
        for k, (x0, x1) in enumerate(zip(edges, edges[1:])):
            if x1 - x0 < 1.2:
                continue
            # patch 165: with cuts.json "seed": "take" the draw belongs to the take (its source start frame), not to (reel length,
            # index): a trim no longer re-rolls every take's drift. Old cuts keep the old draw (same look as before).
            tk = cuts.get("takes") or []
            kk = ("take", round(float(tk[k]["a"]) * FPS)) if cuts.get("seed") == "take" and k < len(tk) else (D, k)
            r1, r2, r3 = hash01("drift", *kk, 1), hash01("drift", *kk, 2), hash01("drift", *kk, 3)
            if r3 < 0.16 and k:
                continue
            amt = drift * (0.5 + r1)
            a0, a1 = (1 + amt, 1) if r2 < 0.25 else (1, 1 + amt)
            js.append(f'tl.fromTo("#drift",{{scale:{a0:.4f}}},{{scale:{a1:.4f},duration:{x1 - x0:.3f},ease:"sine.inOut",immediateRender:false}},{x0:.3f});'
                      f'tl.set("#drift",{{scale:1}},{x1:.3f});')
            if cam is not None:
                cam["drift"].append((x0, x1, max(a0, a1)))
    pts = punch_points(plan, D, S)
    stops = sorted(set(seams) | {float(z["t"]) for z in plan.get("zoom", []) if isinstance(z.get("t"), (int, float))})
    cur, held = 1.0, False                   # the #punch scale the next punch starts from; held = a steady punch is still on
    cx, cy = 0.0, 0.0                        # patch 150: the #punch translate the next punch starts from (0 unless a framed one is held)
    for k, (t, to, hold, e) in enumerate(pts):
        t0 = max(0.0, t - 0.04)              # the punch lands with the stressed syllable, not after it
        nxt0 = max(0.0, pts[k + 1][0] - 0.04) if k + 1 < len(pts) else D + 1
        cut = next((x for x in stops if t + 0.05 < x), D)
        kind = punch_kind(e, steady)
        tx, ty, srow = 0.0, 0.0, None
        if fr:                               # patch 150: where the face of this moment must land -> a translate with the scale
            tx, ty, srow = shot_frame(e, t, min(nxt0, cut, D), to, shot, cam_scale(cam, t + 0.02) if cam is not None else 1.0)
            if srow:
                srow["kind"] = kind or "punch"
                shot["rows"].append(srow)
            if cam is not None and (tx or ty):
                cam.setdefault("shift", [])
            if cam is not None and kind == "cut" and srow:
                cam.setdefault("shot_cuts", []).append(round(t0, 3))
        if kind is None:                     # the old punch (default): 0.16 s power3.out from 1, eased back after `hold`
            end = min(t + hold, cut, D)
            f0 = f"{cur:.4g}" if held else "1"   # an old punch after a held steady one starts from that frame, not from 1
            fx, fy = (cx, cy) if held else (0.0, 0.0)
            js.append(f'tl.fromTo("#punch",{{{P_(f0, fx, fy)}}},{{{P_(to, tx, ty)},duration:.16,ease:"power3.out",immediateRender:false{NB}}},{t0:.3f});')
            cur, held, cx, cy = 1.0, False, 0.0, 0.0
            if nxt0 <= end + 0.05:
                end = nxt0                   # the next punch takes over (it starts from 1): no reset here, a reset would cancel it
                cur, cx, cy = to, tx, ty
            elif end >= cut - 0.001:         # held into the cut: snap back with the cut
                js.append(f'tl.set("#punch",{{{P_(1)}}},{end:.3f});')
            else:                            # eased back inside the shot
                js.append(f'tl.fromTo("#punch",{{{P_(to, tx, ty)}}},{{{P_(1)},duration:.32,ease:"power2.inOut",immediateRender:false{NB}}},{max(t0 + 0.2, end - 0.32):.3f});')
            rows.append(f"{t:6.2f}  punch x{to:.2f} until {end:.2f}")
            if cam is not None:
                cam["punch"].append((t0, end, to))
                if tx or ty:
                    cam["shift"].append((t0, end, tx, ty))
            continue
        # patch 122 (steady punch): a cut to a tighter frame, or a slow push of at least 0.45 s, HELD until the next seam / zoom
        # event / punch. Never eased back inside the shot (Ziad, Client H Trial: «الزوم اللي اتعمل و راح ... زوم ثابت علي وشه»).
        end = min(cut, D)
        lab = "cut"
        if "hold" in e and t + hold < min(end, nxt0) - 0.05:
            if hold >= 2.0:                  # a long explicit hold = a hard cut back to the wide frame (a punch-out), never an ease
                end = t + hold
            else:
                lab = "cut, hold ignored"    # a short hold is the zoom that comes and goes: a steady punch stays
        if not ("hold" in e and hold >= 2.0) and min(end, nxt0) - t > 6.0 and not e.get("shot"):   # a short hold is ignored by steady, so it counts as none
            # (patch 150: a "shot" is a planned frame: it stays until the next punch / seam, never cut back wide by itself)
            # patch 134 (Ziad on taste/P8): with no cut / punch for a long time (a one-take reel like Client D) the tight frame goes
            # back wide ~4 s after the punch, as a hard cut (never an ease back: that is the zoom that came and went)
            end = t + 4.0
            lab += ", back wide after 4 s (no cut)"
        if min(end, nxt0) - t > 8.0:
            warn(f"punch at {t:.2f}s is held {min(end, nxt0) - t:.1f}s (no cut / punch before {min(end, nxt0):.2f}s): fine as a reframe; "
                 "for a punch-out give it \"hold\": 3-5 (a hard cut back, steady_punch)")
        if kind == "ease":
            dur = float(e.get("dur", 0.6) or 0.6)
            if dur < 0.45:
                warn(f"punch {e.get('t')}: an eased punch needs at least 0.45 s (dur {dur:g} -> 0.45): a faster ease reads as a lurch")
                dur = 0.45
            shot0 = max([0.0] + [x for x in stops if x <= t + 0.05])
            s0 = max(shot0 + 0.02, t - 0.4 * dur)   # the push is half way on the stressed word; never before its own shot
            if min(end, nxt0) - s0 >= dur + 0.25:   # and it lands a moment before the next cut / punch
                ez = e["ease"] if isinstance(e.get("ease"), str) else "sine.inOut"
                c0 = f"{cur:.4g}"
                js.append(f'tl.fromTo("#punch",{{{P_(c0, cx, cy)}}},{{{P_(to, tx, ty)},duration:{dur:.3f},ease:"{ez}",immediateRender:false{NB}}},{s0:.3f});')
                lab = f"ease {dur:.2f}s" + (", hold ignored" if lab.endswith("ignored") else "")
            else:
                kind = "cut"
                lab = "cut (no room for an eased push before the next cut / punch)"
        if kind == "cut":
            js.append(f'tl.set("#punch",{{{P_(to, tx, ty)}}},{t0:.3f});')
        if cur != 1.0 and abs(to - cur) < 0.04 and abs(tx - cx) + abs(ty - cy) < 40:   # (patch 150: a reframe to another side does change it)
            warn(f"punch at {t:.2f}s barely changes the frame (x{cur:.2f} -> x{to:.2f}, the punch before is still held): drop it or let a cut come first")
        if nxt0 <= end + 0.05:
            end = nxt0                       # the next punch takes over from this scale
            cur, held, cx, cy = to, True, tx, ty
        else:
            js.append(f'tl.set("#punch",{{{P_(1)}}},{end:.3f});')   # back to the plain frame WITH the cut, never inside the shot
            cur, held, cx, cy = 1.0, False, 0.0, 0.0
        rows.append(f"{t:6.2f}  punch x{to:.2f} {lab} until {end:.2f}")
        if cam is not None:
            cam["punch"].append((t0, end, to))
            if tx or ty:
                cam["shift"].append((t0, end, tx, ty))
    return js


# ---------------------------------------------------------------- shots (patch 150)
# A "shot" = a punch that is a FRAME, not a bump: a size (the #punch scale) + where the face sits (a #punch translate), cut to and
# held. Presets need the hi-res speaker ("hires": true -> talk_cut_hi.mp4); on the 1080 file they stop at x1.3 (an upsample past
# that goes soft).
SHOT_TO = {"wide": 1.0, "medium": 1.25, "close": 1.55, "tight": 1.9}
SHOT_TO_LO = {"wide": 1.0, "medium": 1.15, "close": 1.3, "tight": 1.3}
SHOT_SIDE = {"left": 0.36, "right": 0.64, "center": 0.5, "centre": 0.5}
SHOT = {"hires": False}        # set by main(): which preset table punch_points uses
SHOT_KEYS = ("shot", "x", "y", "side")
EYE_LINE, EYE_Y = 0.42, 0.34   # the eyes sit ~42 % down the detector box; a close / tight shot puts them at 34 % of the frame height


def shot_to(name):
    return (SHOT_TO if SHOT["hires"] else SHOT_TO_LO).get(str(name).lower())


def word_at(words, t):
    """The word being said at edit second t (the first one starting at / after t - 0.06, else the last before)."""
    nx = [w for w in words if w["s"] >= t - 0.06]
    return (nx[0] if nx else words[-1])["w"] if words else ""


def shot_frame(e, t, t1, to, env, k_out=1.0):
    """patch 150: the #punch translate (tx, ty) that puts the face of this moment where the entry asks, for a punch at edit second
    t held to t1 with scale `to`. "x" / "y" = the face CENTRE as a fraction of the frame (0..1), "side" = left / right / center
    (0.36 / 0.64 / 0.5 of the width); a "shot" close / tight with no "y" puts the eye line at 34 % of the height (and lifts it, down
    to 22 %, when the caption line would cross the eyes-mouth core). The face = face.json at the source seconds of t .. t + 0.5 (not
    the reel median). The translate is clamped so no edge of the video enters the frame (scale 1 = no room: no move).
    k_out = #stage x #drift around #punch then. Returns (tx, ty, row for the # SHOTS table or None)."""
    has = [k for k in SHOT_KEYS if k in e]
    if not has:
        return 0.0, 0.0, None
    name = str(e.get("shot", "")).lower()
    Ox, Oy = env["origin"]
    bx = [b for b in (cam_face({"footage": env["footage"]}, env["face"], env["tmap"], env["med"], (0, 0), x, raw=True)
                      for x in (t, t + 0.25, t + 0.5) if x < max(t + 0.01, t1)) if b]
    if bx:
        top, bot, lft, rgt = (sum(b[i] for b in bx) / len(bx) for i in range(4))
    else:
        m = env["med"]
        top, bot, lft, rgt = (float(m.get("top", 380)), float(m.get("bottom", 1050)), float(m.get("left", 340)), float(m.get("right", 740)))
    fcx, fcy, fh = (lft + rgt) / 2, (top + bot) / 2, bot - top
    k_out = max(1.0, float(k_out or 1.0))
    land = lambda p, O: O + to * (p - O)                 # a video point after the #punch scale (before the translate)   # noqa: E731
    want = lambda frac, L, O: O + (frac * L - O) / k_out   # a frame position, seen through #stage x #drift   # noqa: E731
    X = e.get("x", SHOT_SIDE.get(str(e.get("side", "")).lower()) if "side" in e else None)
    Y = e.get("y")
    if "side" in e and "x" not in e and X is None:
        warn(f"punch at {t:.2f}s: side {e['side']!r} not understood (left / right / center): ignored")
    for nm, v in (("x", X), ("y", Y)):
        if v is not None and not (isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1):
            warn(f"punch at {t:.2f}s: \"{nm if nm == 'y' or 'x' in e else 'side'}\" {v!r} not understood (a fraction of the frame 0..1"
                 + (", or side left / right / center)" if nm == "x" else ")") + ": ignored")
            X, Y = (None, Y) if nm == "x" else (X, None)
    tx = want(X, W, Ox) - land(fcx, Ox) if X is not None else 0.0
    if Y is not None:
        ty = want(Y, H, Oy) - land(fcy, Oy)
    elif name in ("close", "tight"):
        eye = top + EYE_LINE * fh
        ty = want(EYE_Y, H, Oy) - land(eye, Oy)
        cap_y = env.get("cap_y")
        if cap_y:
            scr = lambda p: Oy + k_out * (land(p, Oy) + ty - Oy)   # noqa: E731
            core = scr(top + 0.842 * fh)                 # the eyes-mouth core's lower edge (the caption zone / face_check rule)
            if cap_y > scr(fcy) and core > cap_y - 12:
                ty -= min(core - (cap_y - 12), max(0.0, scr(eye) - 0.22 * H)) / k_out
    else:
        ty = 0.0
    lo_x, hi_x = -(W - Ox) * (to - 1), Ox * (to - 1)     # the video's right edge stays >= W, its left edge <= 0
    lo_y, hi_y = -(H - Oy) * (to - 1), Oy * (to - 1)
    cl = lambda v, lo, hi: 0.0 if hi - lo < 2 else max(lo + 1, min(hi - 1, v))   # noqa: E731
    tx2, ty2 = round(cl(tx, lo_x, hi_x), 1), round(cl(ty, lo_y, hi_y), 1)
    ax = (Ox + k_out * (land(fcx, Ox) + tx2 - Ox)) / W   # where the face centre really lands
    ay = (Oy + k_out * (land(fcy, Oy) + ty2 - Oy)) / H
    side = str(e.get("side", "")).lower() if "side" in e and "x" not in e else (f"x{X:g}" if X is not None else "-")
    row = {"t": round(t, 3), "word": word_at(env.get("words") or [], t), "shot": name or "-", "to": round(float(to), 3),
           "side": side, "tx": tx2, "ty": ty2, "face": [round(ax, 3), round(ay, 3)],
           "clamped": bool(abs(tx2 - tx) > 12 or abs(ty2 - ty) > 12), "auto": bool(e.get("auto"))}
    return tx2, ty2, row


def shots_table(rows):
    out = []
    for r in rows:
        out.append(f"{r['t']:6.2f}  {r['word'][:14]:14s} {r['shot']:6s} x{r['to']:.2f}  {r['side']:7s} face at {r['face'][0]:.2f}, {r['face'][1]:.2f}"
                   + (f"  move {r['tx']:+.0f}, {r['ty']:+.0f}" if r["tx"] or r["ty"] else "")
                   + ("  (clamped: the video edge)" if r["clamped"] else "") + ("  auto" if r["auto"] else "")
                   + ("" if r.get("kind") == "cut" else f"  [{r.get('kind')}]"))
    return out


def auto_shots(cfg, words, seams, D, footage, hidden, hand, seed):
    """patch 150, reel.json "shots": "auto": a hard-cut reframe at sentence / phrase starts. Candidates = a word that follows
    punctuation or a pause >= 0.25 s (edit time, words_cut.json), every seam, the end of a full scene; a shot lasts min_gap (1.5)
    to max_len (3.5) s; no cut inside a full scene (the speaker is hidden). Sizes: never the same twice in a row, wide at most
    ~40 %, the reel starts close / medium; sides (center / left / right) on the non-wide shots, never the same side twice in a
    row. Seeded by the reel folder name: the same reel plans the same shots. hand = [(t, to)] of the hand-written punches: an auto
    cut within 1 s of one is dropped. Returns punch entries {"t", "shot", "side"?, "cut": true, "auto": true}."""
    import random
    rng = random.Random(f"shots|{seed}|{cfg.get('seed', 0)}")
    min_gap = max(0.8, float(cfg.get("min_gap", 1.5)))
    max_len = max(min_gap + 0.6, float(cfg.get("max_len", 3.5)))
    sizes = [str(x).lower() for x in (cfg.get("sizes") or ["wide", "medium", "close"]) if shot_to(x) is not None]
    if len(sizes) < 2:
        warn(f'shots auto: "sizes" {cfg.get("sizes")!r} needs at least two of wide / medium / close / tight: wide, medium, close used')
        sizes = ["wide", "medium", "close"]
    sides = cfg.get("sides", True) is not False
    inside = lambda t: any(a - 0.02 <= t < b - 0.02 for a, b in hidden)   # noqa: E731
    cand = {}

    def add(t, st):
        t = round(float(t), 3)
        if 0 <= t < footage - 0.6 * min_gap and not inside(t):
            cand[t] = max(cand.get(t, 0), st)
    add(0.0, 3)
    for x in seams:
        add(x, 3)
    for a, b in hidden:
        add(b, 3)
    for p, w in zip(words, words[1:]):
        txt, gap = str(p.get("w", "")).strip(), float(w["s"]) - float(p["e"])
        st = 3 if txt[-1:] in ".!?؟…" or gap >= 0.45 else 2 if txt[-1:] in "،,;؛:" or gap >= 0.25 else 0
        add(w["s"], st)
    ts = sorted(cand)
    first = next((t for t in ts if cand[t] >= 3), None)
    if first is None:
        return []
    picks, cur = [first], first
    while True:
        lo, hi = cur + min_gap, cur + max_len
        pool = [t for t in ts if lo <= t <= hi and cand[t] >= 2]
        target = cur + rng.triangular(min_gap, max_len, min_gap + 0.4 * (max_len - min_gap))
        if pool:
            nxt = max(pool, key=lambda t: cand[t] - 1.5 * abs(t - target) / (max_len - min_gap) + 0.2 * rng.random())
        else:
            weak = [t for t in ts if lo <= t <= hi]
            later = [t for t in ts if t > hi and cand[t] >= 2] or [t for t in ts if t > hi]
            if weak and not inside(min(hi, footage - 0.05)):      # no phrase start in reach: the word start nearest the wanted length
                nxt = min(weak, key=lambda t: abs(t - target))
            elif later:                                           # silence / a full scene: the first start after it
                nxt = later[0]
            elif weak:
                nxt = min(weak, key=lambda t: abs(t - target))
            else:
                break
        picks.append(nxt)
        cur = nxt
    picks = [t for t in picks if not any(abs(t - ht) <= 1.0 for ht, _ in hand)]
    n, out = len(picks), []
    wide_max = int(0.4 * n + 1e-6)
    wt = {"wide": 0.30, "medium": 0.38, "close": 0.32, "tight": 0.18}
    prev_name, prev_side, wides = None, None, 0
    hand = sorted(hand)
    for i, t in enumerate(picks):
        before = [to for ht, to in hand if ht < t and (not out or ht > out[-1]["t"])]
        prev_to = before[-1] if before else (shot_to(prev_name) if prev_name else None)
        after = [to for ht, to in hand if t < ht < (picks[i + 1] if i + 1 < n else 1e9)]
        opts = [z for z in sizes if z != prev_name and (prev_to is None or abs(shot_to(z) - prev_to) >= 0.1)
                and not (after and abs(shot_to(z) - after[0]) < 0.1)]
        if wides >= wide_max:
            opts = [z for z in opts if z != "wide"]
        if i == 0 and t <= 0.05:
            opts = [z for z in opts if z in ("close", "medium")] or opts
        opts = opts or [z for z in sizes if z != prev_name] or sizes
        name = rng.choices(opts, [wt.get(z, 0.25) for z in opts])[0]
        ent = {"t": t, "shot": name, "cut": True, "auto": True}
        if sides and name != "wide":
            so = [x for x in ("center", "left", "right") if x == "center" or x != prev_side]
            ent["side"] = rng.choices(so, [0.4 if x == "center" else 0.3 for x in so])[0]
            prev_side = ent["side"] if ent["side"] != "center" else prev_side
        wides += name == "wide"
        prev_name = name
        out.append(ent)
    return out


STEADY_PUNCH = {True: "ease", "cut": "cut", "ease": "ease"}   # patch 134: true = "ease" (Ziad's pick on taste/P8)


def punch_kind(e, steady):
    """patch 122: how one punch moves. None = the old quick punch (0.16 s, eased back after `hold`), "cut" = a hard set,
    "ease" = a slow push (>= 0.45 s). A punch's own "cut": true / "ease": true (or an ease name) wins over the reel's steady_punch."""
    if e.get("cut") is True:
        return "cut"
    if e.get("ease"):
        return "ease"
    if e.get("ease") is False or e.get("cut") is False:
        return None
    return steady or ("cut" if e.get("shot") else None)   # patch 150: a "shot" is a frame: a hard cut unless the reel / entry eases


STABLE_SEED = False   # patch 165: set by main() from cuts.json "seed" ("take" = per-take / per-plan draws, not from the reel length)


def punch_points(plan, D, S, quiet=False):
    """reel.json "punch" -> [(t, to, hold, entry)] sorted, `all: true` expanded (every time the word is said).
    quiet: count only (no warnings, no MISSING ANCHOR entries), for the density check before the camera is built."""
    pts = []
    m0 = list(S.misses)
    for n, e in enumerate(plan.get("punch", []) or []):
        e = {"t": e} if not isinstance(e, dict) else e
        # no fixed 1.15 on every punch: an unset "to" lands between 1.12 and 1.18, each punch its own
        if "to" not in e and e.get("shot"):     # patch 150: "shot": wide / medium / close / tight = a preset scale ("to" wins)
            if shot_to(e["shot"]) is None:
                if not quiet:
                    warn(f"punch {e.get('t')}: shot {e['shot']!r} not understood (wide / medium / close / tight): a plain punch")
                e = {k: v for k, v in e.items() if k != "shot"}
            else:
                e = {**e, "to": shot_to(e["shot"])}
        pk = ("plan", n) if STABLE_SEED else (D, n)   # patch 165: not from the reel length once the cut says "seed": "take"
        to, hold = float(e.get("to", round(1.12 + 0.06 * hash01("punch", *pk), 3))), float(e.get("hold", 1.6))
        tv = e.get("t")
        if isinstance(tv, str) and tv.startswith("@"):
            ts = S.all_times(tv) if e.get("all") else [S.time(tv)]
            if not ts or ts == [None]:
                if not quiet:
                    warn(f"punch {tv}: word not found in the speech")
                continue
        else:
            ts = [float(tv)] if tv is not None else []
        pts += [(t, to, hold, e) for t in ts if t is not None and 0 <= t < D]
    if quiet:
        S.misses[:] = m0
    pts.sort(key=lambda p: p[0])
    return pts


# ---------------------------------------------------------------- layout context (patch 123)
CAP_H, PILL_TOP, PILL_BOTTOM = face_track.CAP_H, face_track.PILL_TOP, face_track.PILL_BOTTOM


def new_cam():
    """The planned camera, filled while the build writes it: "stage" (t, scale, dur) seam zooms + zoom events on #stage, "drift"
    (x0, x1, max scale), "punch" (t0, end, scale), "spk" (t, mode, card) speaker modes, "hidden" (a, b) beats that cover the speaker."""
    return {"stage": [], "drift": [], "punch": [], "spk": [], "hidden": [], "spk0": "full"}


def cam_scale(cam, te):
    """#stage x #drift x #punch at edit second te (the largest value while a zoom tween or a drift runs: an envelope)."""
    st = 1.0
    for t, to, du in cam["stage"]:
        if t <= te:
            st = max(st, to) if du > 0 and te < t + du else to
    dr = max([1.0] + [m for x0, x1, m in cam["drift"] if x0 <= te < x1])
    pu = max([1.0] + [to for t0, e, to in cam["punch"] if t0 <= te < e])
    return st * dr * pu


def cam_shift(cam, te, k):
    """patch 150: the #punch translate (framed shots) as the viewer sees it at te: (x, y) times the #stage x #drift scale around
    #punch (k = cam_scale). (0, 0) without framed shots."""
    sh = [(tx, ty) for t0, e, tx, ty in cam.get("shift", ()) if t0 <= te < e]
    if not sh:
        return 0.0, 0.0
    pu = max([1.0] + [to for t0, e, to in cam["punch"] if t0 <= te < e])
    return sh[-1][0] * k / pu, sh[-1][1] * k / pu


def cam_face(cam, face, tm, med, origin, te, raw=False):
    """The face box [top, bottom, left, right] as the viewer sees it at edit second te: face.json at the source second of that
    moment (cut.take_map), zoomed around the transform origin, put into the speaker card; None when no face is on screen (no face
    detected, the speaker hidden or covered by a full beat, past the footage). raw = in the speaker video's own space (what a
    behind:true layer inside #punch is positioned in)."""
    if not face or face.get("no_face") or te >= cam.get("footage", 1e9):
        return None
    if tm:
        b = face_track.box_at(face, cut_mod.edit_to_src(tm, te))
    else:
        b = [med.get("top", 380), med.get("bottom", 1050), med.get("left", 340), med.get("right", 740)]
    if not b:
        return None
    fw, fh = float(face.get("w") or W), float(face.get("h") or H)
    sc = max(W / fw, H / fh)
    ox, oy = (W - fw * sc) / 2, (H - fh * sc) / 2
    top, bot, lft, rgt = b[0] * sc + oy, b[1] * sc + oy, b[2] * sc + ox, b[3] * sc + ox
    if raw:
        return [top, bot, lft, rgt]
    mode, card = cam["spk0"], None
    for t, m, c in cam["spk"]:
        if t <= te:
            mode, card = m, c
    if mode == "hidden":
        return None
    if mode != "window" and any(a <= te < e for a, e in cam["hidden"]):
        return None              # a full beat covers the speaker (the speaker card sits above full beats: #whip z 40)
    k = cam_scale(cam, te)
    Ox, Oy = origin
    top, bot, lft, rgt = Oy + k * (top - Oy), Oy + k * (bot - Oy), Ox + k * (lft - Ox), Ox + k * (rgt - Ox)
    if cam.get("shift"):         # patch 150: a framed shot also moves the picture
        dx, dy = cam_shift(cam, te, k)
        top, bot, lft, rgt = top + dy, bot + dy, lft + dx, rgt + dx
    if mode == "window" and card:
        vx, vy, s_, (x0, y0, ww, wh) = card
        top, bot, lft, rgt = vy + s_ * top, vy + s_ * bot, vx + s_ * lft, vx + s_ * rgt
        top, bot, lft, rgt = max(top, y0), min(bot, y0 + wh), max(lft, x0), min(rgt, x0 + ww)
    top, bot, lft, rgt = max(0.0, top), min(float(H), bot), max(0.0, lft), min(float(W), rgt)
    return [top, bot, lft, rgt] if bot - top > 4 and rgt - lft > 4 else None


def cam_boxes(cam, face, tm, med, origin, t0, t1, raw=False, step=0.25):
    """Face boxes every `step` s from t0 to t1 (and the last moment), only the moments with a face on screen."""
    n = max(1, int((t1 - t0) / step))
    ts = [t0 + i * step for i in range(n)] + [max(t0, t1 - 0.02)]
    return [b for b in (cam_face(cam, face, tm, med, origin, x, raw) for x in ts) if b]


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, int(round(q * (len(xs) - 1)))))]


def merge_windows(w):
    out = []
    for a, b in sorted(w):
        if out and a <= out[-1][1] + 0.2:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--overlay", action="store_true", help="graphics only, transparent (for Premiere)")
    ap.add_argument("--proof", action="store_true", help="brand proof at intake (2-beat test) before the scenes gate")
    ap.add_argument("--verbose", action="store_true", help="print every table in full (first build of a reel, or to proofread)")
    a = ap.parse_args()
    P = proj_paths(a.project)
    if not a.proof:
        from gate import require
        require(P, "scenes", "build.py")
    plan0 = load(os.path.join(P["plan"], "reel.json"))
    # The client's style (03_plan/style.json, copied from <client>/style.json) sits over the preset.
    spath = os.path.join(P["plan"], "style.json")
    cstyle = load(spath) if os.path.exists(spath) else {}
    # reel.json "style" (Claude's pick for this reel) > the client's fixed preset > A. A client preset of "auto" (or "")
    # means Claude picks per reel and writes it into reel.json "style".
    def _preset(v):
        return v if v and os.path.exists(os.path.join(SKILL_DIR, "styles", f"{v}.json")) else None
    pname = _preset(plan0.get("style")) or _preset(cstyle.get("preset"))
    if not pname:
        pname = "A"
        if cstyle.get("preset") in (None, "", "auto"):
            print('WARNING: client style is "auto" but reel.json has no "style": using A. Set "style": "A|B|C|D" in reel.json (Claude picks it from the footage and content).')
    style = load(os.path.join(SKILL_DIR, "styles", f"{pname}.json"))

    def over(base, top):
        for k, v in top.items():
            if k.startswith("_") or k in ("preset", "mode", "music_mood", "motion_styles", "workflow") or v in ("", {}, []):
                continue
            base[k] = over(dict(base.get(k) or {}), v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
        return base
    style = over(style, cstyle)
    bpath = resolve(plan0.get("brand", "03_plan/brand.json"), P["root"])
    if not os.path.exists(bpath):
        die(f"no brand kit at {bpath}. Run the brand intake (SKILL.md step 0) and write 03_plan/brand.json first.")
    brand = load(bpath)
    bdir = os.path.dirname(bpath)
    face = load(os.path.join(P["analysis"], "face.json")) if os.path.exists(os.path.join(P["analysis"], "face.json")) else None
    words = load(os.path.join(P["analysis"], "words_cut.json"))
    w_off = float(plan0.get("captions", {}).get("sync_offset", 0.0))  # from sync_audit.py: moves captions AND anchors
    if w_off:
        words = [{**w, "s": round(w["s"] + w_off, 3), "e": round(w["e"] + w_off, 3)} for w in words]
    cuts = load(os.path.join(P["build"], "cuts.json"))
    global STABLE_SEED
    STABLE_SEED = cuts.get("seed") == "take"
    talk = os.path.join(P["build"], "talk_cut.mp4")
    if not os.path.exists(talk):
        die("run cut.py first")
    tg = os.path.join(P["build"], "talk_graded.mp4")     # colour grade (grade.py --apply); audio is copied unchanged
    if os.path.exists(tg):
        if os.path.getmtime(tg) >= os.path.getmtime(talk):
            talk = tg
            print("# GRADE: using talk_graded.mp4")
        else:
            print("WARNING: talk_graded.mp4 is older than talk_cut.mp4 (takes changed): run grade.py <reel> --apply. Using the UNGRADED video.")
    S = Sync(words)
    plan = resolve_anchors(plan0, S)
    motion = plan.get("mode") == "motion"
    mix = plan.get("mode") == "mix"   # behaves like talk (speaker + captions on); scenes are full OR over the speaker
    plan["beats"] = sorted(plan.get("beats", []), key=lambda x: x["t"])
    plan_inout(plan, P)   # patch 126: the approved scene plan's in / out lands on the beat with the same id

    outdir = os.path.join(P["build"], "hf_overlay" if a.overlay else "hf")
    assets = os.path.join(outdir, "assets")
    os.makedirs(assets, exist_ok=True)
    shutil.copy2(os.path.join(SKILL_DIR, "templates", "gsap.min.js"), os.path.join(outdir, "gsap.min.js"))
    if not a.overlay:
        shutil.copy2(talk, os.path.join(assets, "talk.mp4"))
    # patch 150 (opt-in): "hires": true in reel.json (or the client's style.json): #aroll plays the hi-res twin of the cut
    # (05_build/talk_cut_hi.mp4 from prep.py --hires + cut.py; talk_graded_hi.mp4 when the reel is graded) in the same 1080x1920
    # box, so a punch-in / shot up to x2.0 samples real pixels. Everything else (voice, cut-outs, grabs, stills, the checks)
    # keeps assets/talk.mp4: same frames, same geometry. Missing / stale file = a warning and the 1080 file.
    _hr = plan0["hires"] if "hires" in plan0 else cstyle.get("hires", False)
    aroll_src = "assets/talk.mp4"
    if _hr not in (False, None, 0, "") and _hr is not True:
        warn(f"hires {_hr!r} not understood (true / false): the 1080 speaker video is used")
    elif _hr is True and not a.overlay:
        hi = os.path.join(P["build"], "talk_graded_hi.mp4" if talk == tg else "talk_cut_hi.mp4")
        if not os.path.exists(hi):
            warn(f"HIRES: {os.path.basename(hi)} is missing: the 1080 speaker video is used (punch-ins over ~x1.3 go soft). Run "
                 "prep.py <raw> <reel> --hires-only, then cut.py <reel> --hires-only" + (", then grade.py <reel> --apply" if talk == tg else "")
                 + " (a 1080 source has no hi-res file: drop \"hires\")")
        elif os.path.getmtime(hi) < os.path.getmtime(talk):
            warn(f"HIRES: {os.path.basename(hi)} is older than {os.path.basename(talk)} (the cut / grade changed): the 1080 speaker "
                 "video is used. Run cut.py <reel> --hires-only" + (" and grade.py <reel> --apply" if talk == tg else ""))
        else:
            dst_hi = os.path.join(assets, "talk_hi.mp4")
            st_hi = os.stat(hi)
            if not (os.path.exists(dst_hi) and os.path.getsize(dst_hi) == st_hi.st_size and int(os.path.getmtime(dst_hi)) == int(st_hi.st_mtime)):
                shutil.copy2(hi, dst_hi)
            aroll_src = "assets/talk_hi.mp4"
            SHOT["hires"] = True
            print(f"# HIRES: the speaker plays {os.path.basename(hi)} ({st_hi.st_size / 1e6:.0f} MB) in the 1080x1920 frame: punch-ins / "
                  "shots up to x2.0 stay sharp (patch 150)")
    fcss, fam = fonts_css(brand, bdir, assets)
    logo_url = ""
    if brand.get("logo"):      # {{LOGO}} in custom html = the client's real logo file (a pasted SVG path cost ~6k output tokens per scene)
        lp = resolve(brand["logo"], bdir)
        if os.path.exists(lp):
            shutil.copy2(lp, os.path.join(assets, "logo" + os.path.splitext(lp)[1].lower()))
            logo_url = "assets/logo" + os.path.splitext(lp)[1].lower()
        else:
            warn(f"brand logo missing: {lp}")
    C = {**DEFAULT_COLORS, **style.get("colors", {}), **brand.get("colors", {})}

    D = round(cuts["duration"] + float(plan.get("outro_hold", 0)), 3)
    # the duration the build USES goes on every beat (readers default differently: storyboard 2, face/read 0, cutout 2.5)
    for i, b in enumerate(plan["beats"]):
        t, d = round(float(b["t"]), 3), round(float(b.get("dur", 2.5)), 3)
        if t + d > D + 0.01:
            warn(f"beat {i} {b.get('type')} ends at {t + d:.2f}s past reel end {D:.2f}s (trimmed)")
            d = round(D - t, 3)
        b["dur"] = d
    with open(os.path.join(P["build"], "plan_resolved.json"), "w", encoding="utf-8") as f:  # anchors resolved: render/qa read this
        json.dump(plan, f, ensure_ascii=False, indent=1)
    med = (face or {}).get("median", {"top": 380, "bottom": 1050, "cx": 540, "cy": 700})
    cap_cfg = {**style.get("captions", {}), **plan.get("captions", {})}
    # the reel's pace (03_plan/meta.json, picked in the app) limits the motion SCENES, never the text play:
    # calm / balanced = highlight captions (key word lit + bigger) unless a look was chosen; motion = kinetic
    _mp = os.path.join(P["plan"], "meta.json")
    pace = (load(_mp).get("pace") if os.path.exists(_mp) else "") or ""
    # cap_cfg already holds the style PRESET's look (A/B box, C/D clean): that must not block the pace default. Only a look
    # written in reel.json captions or in the CLIENT style.json captions wins over the pace.
    reel_cap = plan.get("captions", {}) if isinstance(plan.get("captions"), dict) else {}
    client_cap = cstyle.get("captions", {}) if isinstance(cstyle.get("captions"), dict) else {}
    if not reel_cap.get("look") and not client_cap.get("look"):
        if pace in ("calm", "balanced"):
            cap_cfg["look"] = "highlight"
        elif pace == "motion":
            cap_cfg["look"] = "kinetic"
    if cap_cfg.get("look") == "kinetic" and "maxWords" not in reel_cap:
        cap_cfg["maxWords"] = 3            # the preset's maxWords (4-5) is for a box line, not a stacked kinetic line
    if pace in ("calm", "balanced") and cap_cfg.get("look", "box") in ("box", "clean") and not reel_cap.get("look"):
        warn(f"pace '{pace}': captions are a static {cap_cfg.get('look', 'box')} (from the style, not this reel): calm means fewer "
             "motion SCENES, not static text; use look 'highlight' or 'kinetic' unless Ziad asked for a plain caption")
    if motion and "enabled" not in plan.get("captions", {}):
        cap_cfg["enabled"] = False
    cap_y = int(cap_cfg.get("y") or (face or {}).get("caption_y") or 1180)
    cap_y = min(max(cap_y, SAFE_TOP + 120), SAFE_BOTTOM - 150)
    # patch 123 (TASTE, opt-in): "pill_band": true in reel.json (or the client's style.json) reserves the ziad-rules 5 name pill band
    # y1380-1500 for the whole reel: a `lowerthird` beat sits in it (bottom at y1500) and the caption block ends above it (top <= 1220).
    # Default false keeps the approved caption position (lowerthird at cap_y - 190, captions down to y1350).
    # patch 134 (Ziad on taste/P9): unset = on by itself when the reel has a name pill (a `lowerthird` beat), off otherwise
    _auto_pb = any(b.get("type") == "lowerthird" for b in plan.get("beats", []) or [])
    _pb = plan["pill_band"] if "pill_band" in plan else cstyle.get("pill_band", _auto_pb)
    if _pb not in (True, False, None, 0, ""):
        warn(f"pill_band {_pb!r} not understood (true / false): the old layout is kept")
    pill_band = _pb is True
    if pill_band:
        _cy0 = cap_y
        cap_y = min(cap_y, face_track.CAP_FLOOR_PILL)
        print(f"# PILL_BAND: the name pill band y{PILL_TOP}-{PILL_BOTTOM} is kept free: lowerthird beats sit in it, captions at y{cap_y}"
              + (f" (was y{_cy0})" if _cy0 != cap_y else "") + " end above y" + str(PILL_TOP - 10) + " (patch 123)")
        if _cy0 != cap_y and cap_cfg.get("y"):
            warn(f"pill_band: captions.y {_cy0} (set by hand) is moved up to y{cap_y} so the caption block ends above the name pill "
                 f"band y{PILL_TOP}; set captions.y <= {cap_y} or pill_band false to keep a hand-set line")
    band_top = SAFE_TOP + 40
    band_style = f"--band-top:{band_top}px"
    if med["top"] - band_top < 260 and not motion:
        warn("little room above the head: 'band' cards (title/chips/counter) may touch the face; prefer full:true")
    ctx = {"proj": P["root"], "assets": assets, "brand": brand, "band_style": band_style, "sync": S, "logo_url": logo_url,
           "l3_y": min(cap_y - 190, SAFE_BOTTOM - 420), "cta_y": max(SAFE_TOP + 200, min(cap_y - 270, SAFE_BOTTOM - 520)),
           "allow_blur": bool(plan.get("allow_blur", False)),   # ziad-rules 6: blur on the video only when Ziad asked for it
           "pill_band": pill_band,
           # patch 131: B-roll speeds snap to a clean 30 fps cadence unless "fps_snap": false; "ramp_curve": "steps" = the pre-131 ramp
           "fps_snap": plan.get("fps_snap", True) is not False, "ramp_curve": plan.get("ramp_curve", "smooth"),
           # patch 125: a custom beat's "in": "iris" opens from the speaker's face (the median box), not the frame centre
           "face_origin": f'{100 * float(med.get("cx", 540)) / W:.0f}% {100 * float(med.get("cy", 700)) / H:.0f}%'}
    scene_mod.ALLOW_BLUR = ctx["allow_blur"]
    # patch 127: what a custom beat's "grab" needs (his frame at an edit second, cut to a box)
    ctx["grab_env"] = {"talk": talk, "face": face, "tmap": cut_mod.take_map(cuts), "med": med, "footage": float(cuts["duration"]),
                       "oy": round(100 * med["cy"] / H, 1), "S": S}
    ctx["bid_of"] = {str(b["id"]): f"b{i:02d}" for i, b in enumerate(sorted(plan.get("beats", []), key=lambda x: x["t"])) if b.get("id")}
    # patch 132 (GEN-9): which classes each custom fragment uses / styles (a shared kit stays global), and "css_scope" (default on)
    ctx["frag_census"] = frag_census(plan.get("beats", []), P["root"])
    ctx["css_scope"] = plan.get("css_scope", True) is not False
    # patch 121 (TASTE, opt-in): "calm_in" in reel.json (or the client's style.json): true = read text enters without overshoot in
    # calm / balanced (or unset) pace, "all" = in every pace. Default false keeps the approved looks. scene items, captions, chips /
    # counter / cta, the K kit (K.pop small spring, K.slide distance rule) all follow it.
    _ci = plan["calm_in"] if "calm_in" in plan else cstyle.get("calm_in", False)
    scene_mod.CALM_IN = "all" if _ci == "all" else bool(_ci)
    scene_mod.PACE = pace
    calm = scene_mod.calm_text()
    ctx["calm"] = calm
    if scene_mod.CALM_IN:
        _cs = "on" if calm else 'off in motion pace (use "all")'
        print(f"# CALM_IN: {_cs}: no-overshoot text, captions without back.out, moves over 500 px slower (patch 121)")
    # patch 122 (TASTE, opt-in): "steady_punch" in reel.json (or the client's style.json): true / "cut" = every punch-in is a cut to
    # a tighter frame held until the next seam / zoom event / punch (no 0.16 s lurch, never eased back inside the shot);
    # "ease" = a slow push (sine.inOut, "dur" >= 0.45 s, default 0.6), held the same way. Default false = the old quick punch.
    _sp = plan["steady_punch"] if "steady_punch" in plan else cstyle.get("steady_punch", False)
    steady = STEADY_PUNCH.get(_sp) if _sp not in (False, None, 0, "") else None
    if _sp not in (False, None, 0, "") and steady is None:
        warn(f'steady_punch {_sp!r} not understood (true / "cut" / "ease"): old punches kept')
    if steady:
        print(f"# STEADY_PUNCH: {steady}: punch-ins " + ("cut in" if steady == "cut" else "push in over >= 0.45 s")
              + " and hold to the next cut / punch, never eased back inside the shot (patch 122)")

    body, js, sfx_ev, table, tx = [], [], [], [], []
    thread_steps = []   # patch 141: (abs t, step options, beat id) from the beats' "thread" fields
    behind_html = []
    behind_rows = []   # patch 128: per behind beat {bid, t, dur, cut: fresh/stale/missing, stills: [board moments with a still matte]}
    ae_rows = []       # patch 155: (t, d, bid, id, state, why) per beat with "ae"
    bl_rows = []       # patch 157: the same per beat with "blender"
    full_windows, scene_windows = [], []
    cap_off, text_over = [], []   # beats with "captions": false / beats over the speaker that may carry their own text (patch 116)
    solid_windows, over_windows = [], []   # mix accounting: full scenes (speaker hidden) vs motion over the speaker
    beat_meta = []   # patch 123: (bid, t, end, type, covers the speaker, behind) for the layout context per beat
    inout, body_at = [], {}   # patch 125: per beat in / out / covers, and where its section sits in body
    for i, b in enumerate(sorted(plan.get("beats", []), key=lambda x: x["t"])):
        typ = b["type"]
        if typ not in BUILDERS:
            die(f"unknown beat type {typ}. Known: {', '.join(BUILDERS)}")
        t, d = round(float(b["t"]), 3), round(float(b["dur"]), 3)     # dur defaulted / trimmed above
        bid = f"b{i:02d}"
        _aec = None
        if b.get("ae"):   # patch 155: an After Effects clip takes the beat's slot while it is fresh; else the beat's own html
            _ast, _awhy = ae_mod.clip_state(P, plan, b, d)
            ae_rows.append((t, d, bid, str(b.get("id")), _ast, _awhy))
            if _ast == "fresh":
                _aec = ae_mod.clip_path(P, b)
            else:
                warn(f'{bid}: AE scene "{b.get("id")}" is {_ast} ({_awhy}): its fallback html is in the page. Run: python ae_scene.py '
                     f"<project>, then build again; the preview / final refuse until then (patch 155)")
        elif b.get("blender"):   # patch 157: a Blender clip, same contract as "ae" (same section builder b_ae)
            _ast, _awhy = bl_mod.clip_state(P, plan, b, d)
            bl_rows.append((t, d, bid, str(b.get("id")), _ast, _awhy))
            if _ast == "fresh":
                _aec = bl_mod.clip_path(P, b)
            else:
                warn(f'{bid}: Blender scene "{b.get("id")}" is {_ast} ({_awhy}): its fallback html is in the page. Run: python '
                     f"blender_scene.py <project>, then build again; the preview / final refuse until then (patch 157)")
        hx, jx, sx = b_ae(b, bid, t, d, ctx, _aec) if _aec else BUILDERS[typ](b, bid, t, d, ctx)
        if b.get("behind") and typ in ("scene", "broll", "custom") and not a.overlay:
            # TEXT BEHIND THE SPEAKER: the scene sits inside #stage between the A-roll and a transparent cut-out of the speaker
            veil = float(b.get("veil", 0.35 if typ == "scene" else 0))
            vdiv = f'<div class="veil" style="position:absolute;inset:0;background:rgba(0,0,0,{veil})"></div>'
            if typ == "broll":
                # the B-roll caption stays in the normal body (over the cut-out); the veil goes OVER the media (under it, it is invisible)
                k = hx.find(f'<section id="{bid}-cap"')
                if k >= 0:
                    body.append(hx[k:])
                    hx = hx[:k]
                if veil:
                    j = hx.rfind("</div>")
                    hx = hx[:j] + vdiv.replace("inset:0;", "inset:0;z-index:2;") + hx[j:]
            else:
                hx = hx.replace(">", ">" + vdiv, 1)
            behind_html.append(hx)
            # patch 158: "cutout": false = an IN-PLACE PATCH of his own take (e.g. an AI light pass made on talk_cut's own frames,
            # in its geometry, no zoom baked in): it rides his zoom / drift / punch inside #punch and stays under every card,
            # caption and veil; the clip already holds him, so no cut-out goes over it (and none is asked for)
            if b.get("cutout", True) is not False:
                # the cut-out is reused only for the same speaker video and the same window (cutout.py writes cut_bNN.sig);
                # bNN shifts when beats are added / removed, so "the file exists" could put ANOTHER scene's cut-out here
                cst = cutout_mod.cut_state(assets, bid, t, d)
                behind_rows.append({"bid": bid, "t": t, "dur": d, "cut": cst, "stills": []})
                if cst == "fresh":
                    behind_html.append(f'<video id="cut-{bid}" class="cutv" src="assets/cut_{bid}.webm" data-start="{t}" data-duration="{d}" '
                                       f'data-track-index="6" muted playsinline></video>')
                else:
                    warn(f"{bid}: " + ("stale cut-out (cut_" + bid + ".webm was made for another window or another talk video), not used"
                                       if cst == "stale" else "behind:true needs the speaker cut-out")
                         + ": the preview / final refuse to render without it (patch 128). build_all.py makes it after the board gate "
                           "(or: python cutout.py <project>, then build again)")
                    # patch 128 (finding 6): the board is made before the full cut-out, so the 3 storyboard frames of this beat get a
                    # still matte each (his frame, background removed, shown for exactly that one frame): the board shows the text
                    # BEHIND him as the final will. REEL_BOARD_MATTE=0 = the old board (text drawn over him).
                    if os.environ.get("REEL_BOARD_MATTE", "1") != "0":
                        from storyboard import moments as board_moments
                        got, secs = cutout_mod.board_stills(assets, board_moments(t, d))
                        behind_rows[-1]["stills"] = [m for m, *_ in got]
                        behind_rows[-1]["secs"] = round(secs, 1)
                        for k, (m, s0, dd, name) in enumerate(got):
                            behind_html.append(f'<img id="cuts-{bid}-{k + 1}" class="clip cutv cuts" src="assets/{name}" alt="" '
                                               f'data-start="{s0:.3f}" data-duration="{dd:.4f}" data-track-index="{7 + k}">')   # tracks 7-9 (free)
        else:
            body.append(hx)
            body_at[bid] = len(body) - 1   # patch 125: a scene held under the next one / under a speaker grow gets a longer data-duration
        js.append(jx)
        # patch 141: the thread object (reel.json top-level "thread"); a beat's "thread" = one step or a list of steps
        _ts = b.get("thread")
        for _st in (_ts if isinstance(_ts, list) else [_ts] if isinstance(_ts, dict) else []):
            _o = {k: v for k, v in _st.items() if k != "at"}
            if isinstance(_o.get("to"), str):
                _o["to"] = _o["to"].replace("{{ID}}", bid)
            thread_steps.append((round(t + float(_st.get("at", 0)), 3), _o, bid))
        if b.get("sfx", True) is not False:
            for e in sx:
                role, tt = e[0], e[1]
                prio = e[2] if len(e) > 2 else (3 if role in ("whoosh", "impact", "stamp") else 2)
                sfx_ev.append((role, round(max(0.0, tt), 3), bid, prio))
        _ns = len(solid_windows)
        is_full = (typ in FULL_TYPES and not (typ == "broll" and not b.get("caption"))) or b.get("full")
        if is_full and not b.get("captions"):
            full_windows.append((t, t + d))
        elif not is_full and b.get("captions") is False:
            cap_off.append((t, t + d))   # patch 116: "captions": false hides the captions under ANY beat (custom too), not only full ones
        elif not is_full and b.get("captions") is None and (typ == "custom" or (typ == "scene" and b.get("bg") == "none")):
            text_over.append((t, min(D, t + d), bid, typ))   # its own text over the speaker: checked against the captions below
        if typ in FULL_TYPES or b.get("full"):
            scene_windows.append((t, min(D, t + d)))
            over = (typ == "scene" and b.get("bg") == "none") or (typ == "broll" and b.get("behind"))   # the real speaker stays on screen
            (over_windows if over else solid_windows).append((t, min(D, t + d)))
        elif typ == "custom":
            (solid_windows if b.get("full") or b.get("solid") else over_windows).append((t, min(D, t + d)))
        beat_meta.append((bid, t, min(D, t + d), typ, len(solid_windows) > _ns,
                          bool(b.get("behind") and typ in ("scene", "broll", "custom") and not a.overlay)))
        inout.append({"bid": bid, "t": t, "end": min(D, t + d), "typ": typ, "cover": len(solid_windows) > _ns,
                      "behind": bool(b.get("behind") and typ in ("scene", "broll", "custom")), "in": b.get("in"), "out": b.get("out"),
                      "scene_bg": typ == "scene" and b.get("bg", "gradient") != "none"})
        brief = json.dumps({k: v for k, v in b.items() if k not in ("t", "dur", "type", "items")}, ensure_ascii=False)[:70]
        if typ == "scene":
            brief += f' items={len(b.get("items", []))}'
        table.append(f"{t:6.2f} +{d:4.1f}s  {typ:10s} {brief}")
        said = S.said(t, t + d)
        if said:
            tx.append(f"{t:6.2f} +{d:4.1f}s  {typ:10s} SAID: {said[:90]}")

    if not a.overlay:   # patch 128: what the board / render.py / build_all.py read about the behind beats
        if behind_rows:
            print("\n# BEHIND THE SPEAKER (patch 128: full cut-out for the preview / final, a still matte per board frame until then)")
            for r in behind_rows:
                print(f"{r['t']:6.2f} +{r['dur']:4.2f}s  {r['bid']}  cut-out {r['cut']:7s}  "
                      + ("in the page" if r["cut"] == "fresh" else
                         f"board stills {len(r['stills'])} ({', '.join(f'{m:.2f}' for m in r['stills'])}s, {r.get('secs', 0):.1f}s)" if r["stills"]
                         else "NO board stills (REEL_BOARD_MATTE=0 or they failed): the board shows the text over him"))
            pl = cutout_mod.provider_line()
            if pl:
                print(pl)
        save({"rows": behind_rows}, os.path.join(P["build"], "behind_status.json"))
    if ae_rows:   # patch 155 (printed only when a beat has "ae")
        print("\n# AE SCENES (patch 155: After Effects clips. Text inside a clip is pixels: NO check reads it, judge it by eye)")
        for _t, _d, _bid, _id, _st, _why in ae_rows:
            print(f"{_t:6.2f} +{_d:4.2f}s  {_bid}  {_id:8s} "
                  + ("AE clip in the page" if _st == "fresh" else f"FALLBACK html ({_st}: {_why})"))
    if bl_rows:   # patch 157 (printed only when a beat has "blender")
        print("\n# BLENDER SCENES (patch 157: Blender clips. Text inside a clip is pixels: NO check reads it, judge it by eye)")
        for _t, _d, _bid, _id, _st, _why in bl_rows:
            print(f"{_t:6.2f} +{_d:4.2f}s  {_bid}  {_id:8s} "
                  + ("Blender clip in the page" if _st == "fresh" else f"FALLBACK html ({_st}: {_why})"))
    # patch 152 (print only): AI clips generated at different sizes sit back to back as soft / sharp / soft (Client J v2:
    # 720 and 1080 clips in one reel). One generation size per reel (references/ai-reality-blend.md).
    _ais = ctx.get("ai_sizes", [])
    if len({min(w_, h_) for _, w_, h_ in _ais}) > 1:
        warn("MIXED RES: the AI clips of this reel were generated at different sizes ("
             + ", ".join(f"{b_} {w_}x{h_}" for b_, w_, h_ in _ais[:8]) + (" ..." if len(_ais) > 8 else "")
             + "): the smaller ones look softer next to the others; generate every clip of a reel at ONE size")
    marks = sorted(set(ctx.get("marks", [])))
    if len(marks) > 20:
        marks = [marks[int(i * (len(marks) - 1) / 19)] for i in range(20)]
    with open(os.path.join(P["build"], "check_times.json"), "w", encoding="utf-8") as f:
        json.dump(marks, f)

    # density check: something visual should happen every ~3-4 s (Locanda DNA, see styles)
    events = sorted([float(b["t"]) for b in plan.get("beats", [])] + cuts["seams"] + [z["t"] for z in plan.get("zoom", [])])
    gaps = [(x, y) for x, y in zip([0] + events, events + [D]) if y - x > style.get("max_gap", 6)]
    busy = merge_windows(scene_windows + solid_windows + over_windows)   # a long scene is not an empty gap
    gaps = [(x, y) for x, y in gaps if sum(max(0, min(y, e) - max(x, s)) for s, e in busy) < 0.9 * (y - x)]
    for x, y in gaps:
        warn(f"nothing visual between {x:.1f}s and {y:.1f}s ({y - x:.1f}s): add a push zoom, a card or B-roll")
    if len(plan.get("transitions", [])) > style.get("max_transitions", 5):
        warn("more flash/whip transitions than the style allows (they belong between sections only)")
    cover = sum(b - a_ for a_, b in merge_windows(scene_windows)) / max(D, 1)
    if motion and cover < 0.85:
        warn(f"motion mode: scenes cover only {cover * 100:.0f}% of the reel (aim for 85%+; add scenes or use mode 'mix')")
    if mix:
        solid = sum(y - x for x, y in merge_windows(solid_windows)) / max(D, 1)
        over = sum(y - x for x, y in merge_windows(over_windows)) / max(D, 1)
        print(f"# MIX: full scenes {solid * 100:.0f}%, motion over the speaker {over * 100:.0f}%, bare speaker {max(0, 1 - solid - over) * 100:.0f}%")
        if not solid_windows:
            warn("mix mode: no full motion scene (speaker hidden): add one for the strongest idea, or use mode 'talk'")
        if not over_windows:
            warn("mix mode: no motion over the speaker (scene with bg:'none'): integrate at least one, or use mode 'motion'")
        if solid + over < 0.35:
            warn(f"mix mode: scenes cover only {(solid + over) * 100:.0f}%: this reads as talk-led (aim 40-80%)")
        if solid > 0.8:
            warn(f"mix mode: full scenes cover {solid * 100:.0f}%: this reads as motion-led (keep the speaker on screen 20%+)")
    want = {"calm": (0.60, 0.75), "balanced": (0.45, 0.55), "motion": (0.15, 0.30)}.get(pace)
    if want and not motion:
        bare = max(0.0, 1 - sum(b - a_ for a_, b in merge_windows(solid_windows)) / max(D, 1))   # text play over him (bg none) is speaker time
        if bare < want[0] - 0.05:
            warn(f"pace '{pace}': plain speaker is {bare * 100:.0f}% of the reel, the pace asks {want[0] * 100:.0f}-{want[1] * 100:.0f}%: "
                 "drop or shorten scenes (text play over the speaker counts as speaker time)")
    # repetition: the same text entrance everywhere (CUTS 2026-10-07: 23 of 24 texts were "mask") reads as a template
    _ins, _seq = [], []
    _auto = 0   # patch 121: items without "in" get scene.default_in() with the same reel-wide count as scene.py (calm_in rotates them)
    for b in plan.get("beats", []):
        # same kind inference as scene.py (an item with a "text" key is text; "kind" is not a field there), repeats expanded
        _its = scene_mod.expand_items([it for it in (b.get("items") or []) if isinstance(it, dict)])
        kinds = []
        for it in _its:
            if "link" in it or next((k for k in ("prop", "text", "counter", "panel", "img", "scribble", "orbit") if k in it), "shape") != "text":
                continue
            if "in" in it:
                kinds.append(it["in"])
            else:
                kinds.append(scene_mod.default_in("text", _auto))
                _auto += 1 if b.get("type") == "scene" else 0
        _ins += kinds
        if kinds:
            _seq.append(max(set(kinds), key=kinds.count))
    if len(_ins) >= 5:
        top = max(set(_ins), key=_ins.count)
        if _ins.count(top) / len(_ins) > 0.4:
            warn(f"REPEAT: {_ins.count(top)} of {len(_ins)} text items enter with '{top}': give each moment its own move "
                 f"(slam, stamp, zoomblur, typeon, emerge, flip, left/right, swipe, rise, settle, a word swap, arc, a custom scene)")
    for i in range(len(_seq) - 2):
        if _seq[i] == _seq[i + 1] == _seq[i + 2]:
            warn(f"REPEAT: 3 scenes in a row lead with '{_seq[i]}' (scenes {i + 1}-{i + 3} that have text): change the middle one")
            break
    _ideas = [b.get("move") for b in plan.get("beats", []) if b.get("move")]
    _dup = sorted({m for m in _ideas if _ideas.count(m) > 1})
    if _dup:
        warn(f"REPEAT: the same move is used twice in this reel: {', '.join(_dup)}")
    # real shakes only: beat "shake" (true or px), camera moves with "shake", items with idle "shake" (not the word in an idea / text)
    def _shakes(b):
        cam = b.get("camera") if isinstance(b.get("camera"), list) else []
        its = scene_mod.expand_items([it for it in (b.get("items") or []) if isinstance(it, dict)])
        return (1 if b.get("shake") not in (None, False, 0) else 0) + \
            sum(1 for m in cam if isinstance(m, dict) and m.get("shake")) + sum(1 for it in its if it.get("idle") == "shake")
    nshake = sum(_shakes(b) for b in plan.get("beats", []))
    if pace in ("calm", "balanced") and nshake > 2:
        warn(f"pace '{pace}': {nshake} shakes in the reel (max 2)")
    # AI TELLS (2026-10-15, Ziad: "it must not look AI"): rhythms a viewer reads as auto-edited, measured from reel.json alone
    def _cv(xs):
        m = sum(xs) / len(xs)
        return (sum((x - m) ** 2 for x in xs) / len(xs)) ** 0.5 / m if m > 0 else 1.0
    _bt = sorted(float(b["t"]) for b in plan.get("beats", []) if isinstance(b.get("t"), (int, float)))
    _iv = [y - x for x, y in zip(_bt, _bt[1:]) if y - x > 0.3]
    if len(_iv) >= 5 and _cv(_iv) < 0.25:
        warn(f"AI TELL: the {len(_bt)} beats arrive every ~{sum(_iv) / len(_iv):.1f}s like a metronome: let the words set the rhythm "
             "(a quick pair, then a long hold before the payoff)")
    _du = [float(b["dur"]) for b in plan.get("beats", []) if isinstance(b.get("dur"), (int, float)) and float(b["dur"]) >= 1.5]
    if len(_du) >= 4 and _cv(_du) < 0.15:
        warn(f"AI TELL: {len(_du)} scenes all last ~{sum(_du) / len(_du):.1f}s: a template length; give the strong idea more time, cut the weak one short")
    # punch density by pace (patch 122): the punches the reel PLAYS (`all: true` counted every time), not the reel.json entries.
    # calm / balanced (or unset): at most ~4 a minute (3 in a short reel is fine: Locanda CUTS1, 3 in 27 s, approved); motion: ~6.
    # patch 150: "shots": "auto" (or {"auto": true, "min_gap", "max_len", "sizes", "sides", "seed"}; also in the client's style.json):
    # the build plans hard-cut reframes at sentence / phrase starts and adds them to the punch list (hand-written punches win +-1 s)
    _sh = plan["shots"] if "shots" in plan else cstyle.get("shots", None)
    shots_cfg = {} if _sh in ("auto", True) else _sh if isinstance(_sh, dict) and _sh.get("auto") is True else None
    if _sh not in (None, False, 0, "") and shots_cfg is None and not (isinstance(_sh, dict) and _sh.get("auto") is False):
        warn(f'shots {_sh!r} not understood ("auto" or {{"auto": true, "min_gap": 1.5, "sizes": [...], "sides": true}}): no auto shots')
    if shots_cfg is not None and not a.overlay and not (motion and not plan.get("speaker")):
        _hand = [(p[0], p[1]) for p in punch_points(plan, D, S, quiet=True)]
        _auto = auto_shots(shots_cfg, words, [float(x) for x in cuts["seams"]], D, float(cuts["duration"]),
                           merge_windows(solid_windows), _hand, os.path.basename(P["root"].rstrip("/\\")))
        plan["punch"] = list(plan.get("punch", []) or []) + _auto
        print(f"# SHOTS AUTO: {len(_auto)} hard-cut reframe(s) planned at sentence / phrase starts"
              + (f", {len(_hand)} hand-written punch(es) kept" if _hand else "") + " (patch 150; the table is under # SHOTS)")
    # patch 150: a hard-cut reframe (steady_punch "cut", a punch's own "cut": true, a "shot", the auto shots) is a new SHOT, the way
    # an editor cuts between two framings: not counted as a punch-in and free of the under-2-s rule (Ziad's refs 2026-11-10 cut
    # every 1.5-3 s). Eased / classic punches keep both rules.
    _pts = punch_points(plan, D, S, quiet=True)
    _hc = [p[0] for p in _pts if punch_kind(p[3], steady) == "cut"]
    _hclose = [(x, y) for x, y in zip(_hc, _hc[1:]) if y - x < 0.8]
    if _hclose:
        warn(f"SHOT CUTS: {len(_hclose)} hard-cut reframe pair(s) under 0.8 s apart (" + ", ".join(f"{x:.1f}s/{y:.1f}s" for x, y in _hclose[:4])
             + "): a shot that short reads as a glitch; drop one")
    _pp = [p[0] for p in _pts if punch_kind(p[3], steady) != "cut"]
    _np = len(_pp)
    _pmax, _prate = (max(4, 6 * D / 60), 6) if pace == "motion" else (max(3, 4 * D / 60), 4)
    if _np > _pmax:
        warn(f"AI TELL: {_np} punch-ins in {D:.0f}s ({_np / (D / 60):.1f} a minute, pace '{pace or 'unset'}' allows ~{_prate}): "
             "keep them for the 2-4 words that matter most")
    _pclose = [(a, b) for a, b in zip(_pp, _pp[1:]) if b - a < 2.0]
    if _pclose:
        warn(f"AI TELL: {len(_pclose)} punch-in pair(s) under 2 s apart (" + ", ".join(f"{a:.1f}s/{b:.1f}s" for a, b in _pclose[:4])
             + "): two punches on words in a row pump the frame; keep the stronger one")
    _tt = [str(tr.get("type", "flash")) for tr in plan.get("transitions", []) if isinstance(tr, dict)]
    if len(_tt) >= 3 and len(set(_tt)) == 1:
        warn(f"AI TELL: all {len(_tt)} transitions are '{_tt[0]}': one look per section change, or a plain cut")
    _tx = [it for b in plan.get("beats", []) if b.get("type") == "scene"
           for it in scene_mod.expand_items([i for i in (b.get("items") or []) if isinstance(i, dict)]) if "text" in it and "link" not in it]
    _cn = [it for it in _tx if isinstance(it.get("x", 540), (int, float)) and abs(float(it.get("x", 540)) - 540) < 25]
    if len(_tx) >= 6 and len(_cn) / len(_tx) > 0.85:
        warn(f"AI TELL: {len(_cn)} of {len(_tx)} scene texts sit dead centre (x 540): place them off-axis, against the speaker or the hero")
    # AI EDIT (patch 104, references/ai-transitions.md): an AI transition clip starts ON the shot before it and lands ON the shot after
    # it (its first / last frames were cut from them), so its neighbours must touch it to the frame
    _bs = sorted([b for b in plan.get("beats", []) if isinstance(b.get("t"), (int, float))], key=lambda x: float(x["t"]))
    _txb = [b for b in _bs if b.get("type") == "broll" and b.get("tx")]
    _cards = [b for b in _bs if b.get("type") in ("custom", "scene", "kinetic", "title", "counter", "chips", "cta") and not b.get("tx")]
    for b in _txb:
        t0, t1 = float(b["t"]), float(b["t"]) + float(b.get("dur", 0))
        fr, to = [x.strip() for x in (str(b["tx"]).split(">") + [""])[:2]]
        tag = f"AI transition {b.get('ai_id') or ''} at {t0:.2f}s ({b['tx']})"
        if to == "card":
            nx = [c for c in _cards if float(c["t"]) > t0 + 0.1]
            if not nx or abs(float(nx[0]["t"]) - t1) > 0.05:
                nxt = f"the next card starts at {float(nx[0]['t']):.2f}s" if nx else "no card comes after it"
                warn(f"{tag}: ends at {t1:.2f}s but {nxt}: the clip's last frame IS "
                     "the card's first frame: start the card exactly when the clip ends, already in place (no entrance)")
            if b.get("out") not in ("cut", "blur"):
                warn(f"{tag}: lands on a card: \"out\": \"cut\" (frame-matched), not a cross-blend over the speaker")
        if fr == "card":
            pv = sorted([c for c in _cards if float(c["t"]) < t0], key=lambda c: abs(float(c["t"]) + float(c.get("dur", 0)) - t0))
            if not pv or abs(float(pv[0]["t"]) + float(pv[0].get("dur", 0)) - t0) > 0.05:
                warn(f"{tag}: no card ends at {t0:.2f}s: the clip's first frame IS the card's last frame (card held still, no exit)")
            if b.get("in") not in ("cut", "blur"):
                warn(f"{tag}: leaves a card: \"in\": \"cut\" (frame-matched)")
        if not (b.get("frame") or b.get("end_frame")) and not os.path.exists(resolve(b["src"], P["root"])):
            warn(f"{tag}: no clip yet and no 'frame' / 'end_frame' for a board placeholder (frame.py <reel> <ID> <t> --end <t> --end-src build)")
    _ai_mode = (load(_mp).get("ai_edit") if os.path.exists(_mp) else "") or style.get("ai_edit") or "off"
    _ai_s = sum(float(b.get("dur", 0)) for b in _bs if b.get("type") == "broll" and
                ((b.get("src_kind") or "").lower() == "ai" or "ai_broll" in str(b.get("src", "")) or b.get("tx")))
    if _txb or _ai_mode != "off":
        print(f"# AI EDIT ({_ai_mode}): {len(_txb)} transition clip(s) [{', '.join(str(b.get('move') or '?') for b in _txb)}], "
              f"AI on screen {_ai_s:.1f}s ({_ai_s / max(D, 1) * 100:.0f}%)")
    if _ai_mode == "heavy" and len(_txb) < max(3, int(D / 15)):
        warn(f"AI EDIT heavy: only {len(_txb)} AI transition(s) in {D:.0f}s: every section turn goes through one (about one every 8-15 s)")
    elif _ai_mode == "transitions" and not _txb:
        warn("AI EDIT transitions: no AI transition clip (beat type broll with \"tx\"): plan 2-4 at the main turns")
    _mv = [str(b.get("move")) for b in _txb if b.get("move")]
    for x, y in zip(_mv, _mv[1:]):
        if x.split()[0] == y.split()[0]:
            warn(f"AI TELL: two AI transitions in a row use '{x.split()[0]}': change one (ai-transitions.md move list)")
            break

    # --- captions (synced to the word times: appear `lead` s before the word, active word lit on its own time)
    cap_html, cap_js, cap_rows = [], [], []
    lead = float(cap_cfg.get("lead", 0.05))
    off = float(cap_cfg.get("sync_offset", 0.0))
    cap_iv = []
    cap_meta = []   # patch 123: (index in cap_html, start, end) of each caption line, for the caption zone per take
    if cap_cfg.get("enabled", True):
        wsh = merge_split_numbers(words)  # sync_offset already applied at load; "4" + ".4" -> "4.4" (patch 117)
        _ltr_n = sum(1 for w in wsh if is_ltr(w["w"]))
        cap_dir = cap_cfg.get("dir") or ("ltr" if wsh and _ltr_n > 0.6 * len(wsh) else "rtl")   # an English reel reads left to right
        cap_hide = [tuple(float(v) for v in h) for h in cap_cfg.get("hide", [])]  # ranges where the same words are written on screen
        cap_hide += cap_off   # beats with "captions": false (patch 116)
        look0 = cap_cfg.get("look", "box")
        chunks = chunk_words(wsh, cap_cfg.get("fixes"), int(cap_cfg.get("maxWords", 3 if look0 == "kinetic" else 4)), list(cuts["seams"]) + [x for fw in full_windows + cap_hide for x in fw], int(cap_cfg.get("maxChars", 22)))  # full-scene edges break lines too
        over = cap_cfg.get("overCards", False)
        cap_until = cap_cfg.get("until")  # captions stop here (only the edited part of a reel is captioned)
        cap_until = float(cap_until) if cap_until is not None else D
        cap_from = float(cap_cfg.get("from", 0.0))  # captions start here (e.g. while the same words are written on screen)
        for k, c in enumerate(chunks):
            if c[0]["s"] >= cap_until:
                continue
            c = [w for w in c if cap_from <= w["s"] < cap_until]
            if not over:  # never spill a word into a full scene that starts mid-line
                c = [w for w in c if not any(fs - 0.05 <= w["s"] < fe for fs, fe in full_windows)]
            c = [w for w in c if not any(hs - 0.05 <= w["s"] < he for hs, he in cap_hide)]
            if not c:
                continue
            s0 = max(0.0, c[0]["s"] - lead)
            nxt = chunks[k + 1][0]["s"] - lead if k + 1 < len(chunks) and chunks[k + 1][0]["s"] - c[-1]["e"] < 0.6 else None
            e0 = nxt if nxt is not None else c[-1]["e"] + 0.25
            e0 = min(e0, D, cap_until)
            if not over:
                if any(fs - 0.05 <= c[0]["s"] < fe for fs, fe in full_windows):
                    continue
                e0 = min([e0] + [fs for fs, fe in full_windows if s0 < fs < e0])
            s0 = max([s0] + [he for hs, he in cap_hide if hs <= s0 < he])   # its lead never pokes into the card before it (patch 116)
            e0 = min([e0] + [hs for hs, he in cap_hide if s0 < hs < e0])   # a line ends where a hide range starts (patch 116)
            if e0 - s0 < 0.2:
                continue
            cid = f"cp{k:03d}"
            look = cap_cfg.get("look", "box")
            bgi = (lambda j: f'<i class="cwbg" id="{cid}-{j}-bg"></i>') if look == "highlight" else (lambda j: "")
            key = -1
            if look == "kinetic":
                # the 2026-10-06 references (r10 r09 r02 r11): a stacked line, ONE key word big in the accent colour with a glow, the
                # small words around it, every word lands on its own spoken time (no filter blur: MB() blurs the move). Key word = one listed in captions.emph, else the longest.
                emph = {re.sub(r"[^\w]", "", e) for e in cap_cfg.get("emph", [])}
                key = next((j for j, w in enumerate(c) if re.sub(r"[^\w]", "", w["w"]) in emph), -1)
                if key < 0:
                    key = max(range(len(c)), key=lambda j: len(re.sub(r"[^\w]", "", c[j]["w"])))
                    if len(re.sub(r"[^\w]", "", c[key]["w"])) < 3 or len(c) == 1:
                        key = key if len(c) > 1 else 0
            def span(j, w, brk=True):
                cls = "cw ck-key" if j == key else "cw"
                br = '<b class="ckbr"></b>' if brk and look == "kinetic" and j == key and j > 0 else ""
                br2 = '<b class="ckbr"></b>' if brk and look == "kinetic" and j == key and j < len(c) - 1 else ""
                return f'{br}<span class="{cls}" id="{cid}-{j}">{bgi(j)}<span class="cwt">{esc(w["w"])}</span></span>{br2} '
            # patch 117: runs of 2+ words that read against the line (English / numbers in an Arabic line) sit in one isolated
            # span, else each inline-block word is laid out right to left ("Springs Palm"). A kinetic key word inside such a run
            # gets its line breaks around the whole run.
            parts, j0 = [], 0
            while j0 < len(c):
                j1 = j0
                while j1 < len(c) and is_ltr(c[j1]["w"]) == (cap_dir == "rtl"):
                    j1 += 1
                if j1 - j0 >= 2:
                    inrun = j0 <= key < j1
                    run = "".join(span(j, c[j], brk=False) for j in range(j0, j1)).strip()
                    lb = '<b class="ckbr"></b>' if look == "kinetic" and inrun and j0 > 0 else ""
                    rb = '<b class="ckbr"></b>' if look == "kinetic" and inrun and j1 < len(c) else ""
                    parts.append(f'{lb}<span class="brun" dir="{"ltr" if cap_dir == "rtl" else "rtl"}">{run}</span>{rb} ')
                    j0 = j1
                else:
                    parts.append(span(j0, c[j0]))
                    j0 += 1
            spans = "".join(parts)
            gl = '<i class="gsweep" id="%s-gs"></i>' % cid if look == "glass" else ""
            tilt = ""
            if look == "kinetic":
                _ti = (k * 37) % 7
                _tk = c[0].get("take")
                if STABLE_SEED and isinstance(_tk, int) and _tk < len(cuts.get("takes") or []):
                    # patch 165: the tilt belongs to the line's first word (its source time), not to the line's number: a trim that
                    # drops a line no longer turns every later line (and so every later frame of the reel)
                    _src = (c[0]["s"] - w_off) - ([0.0] + [float(x) for x in cuts["seams"]])[_tk] + float(cuts["takes"][_tk]["a"])
                    _ti = int(hash01("tilt", round(_src * 100)) * 7) % 7
                tilt = f' style="transform:rotate({(_ti - 3) * 0.8:.1f}deg)"'
            cap_html.append(f'<div id="{cid}" class="clip capline" data-start="{s0:.3f}" data-duration="{max(0.2, e0 - s0):.3f}">'
                            f'<div class="capbox cap-{look}{" cap-ltr" if cap_dir == "ltr" else ""}" id="{cid}-b"{tilt}>{gl}{spans.strip()}</div></div>')
            cap_iv.append((s0, e0))
            cap_meta.append((len(cap_html) - 1, s0, e0))
            cap_rows.append(f"{s0:6.2f}-{e0:5.2f}  " + " ".join(w["w"] for w in c))
            if cap_cfg.get("look") == "pop" and calm:   # patch 121: a line swap of 0.26 s that settles, no back.out
                cap_js.append(f'tl.fromTo("#{cid}-b",{{scale:.9,y:14,opacity:0}},{{scale:1,y:0,opacity:1,duration:.26,ease:"power3.out"}},{s0:.3f});')
            elif cap_cfg.get("look") == "pop":
                cap_js.append(f'tl.fromTo("#{cid}-b",{{scale:.55,opacity:0}},{{scale:1,opacity:1,duration:.22,ease:"back.out(2.6)"}},{s0:.3f});')
            elif look == "kinetic":
                # the box is there at once; each word lands by itself (below); the line leaves with a blur just before it ends
                cap_js.append(f'tl.set("#{cid}-b",{{opacity:1}},{s0:.3f});'
                              f'tl.to("#{cid}-b",{{opacity:0,y:-22,duration:.12,ease:"power2.in"}},{max(s0 + .15, e0 - .12):.3f});')
            elif look == "glass":
                cap_js.append(f'tl.fromTo("#{cid}-b",{{opacity:0,scale:.86}},{{opacity:1,scale:1,duration:{".26" if calm else ".24"},ease:"power3.out"}},{s0:.3f});'
                              f'tl.fromTo("#{cid}-gs",{{xPercent:-160}},{{xPercent:260,duration:.6,ease:"power2.inOut"}},{s0 + .04:.3f});')
            else:   # patch 121: with calm_in a line swap takes 0.26 s (power3.out) instead of 0.16 s
                _de = '.26,ease:"power3.out"' if calm else '.16,ease:"power2.out"'
                cap_js.append(f'tl.fromTo("#{cid}-b",{{y:18,opacity:0}},{{y:0,opacity:1,duration:{_de}}},{s0:.3f});')
            reveal = cap_cfg.get("reveal") == "word"
            for j, w in enumerate(c):
                ws = w["s"]
                we = max(w["e"], ws + 0.12)
                if j + 1 < len(c) and c[j + 1]["s"] - w["e"] < 0.25:      # the light jumps straight to the next word (no dark gap)
                    we = max(ws + 0.08, c[j + 1]["s"])
                if look == "kinetic" and calm:   # patch 121: each word lands in 0.18-0.2 s with power3.out, no overshoot
                    cap_js.append(f'tl.set("#{cid}-{j}",{{opacity:0}},0);tl.fromTo("#{cid}-{j}",{{opacity:0,y:30,scale:{.7 if j == key else .86}}},'
                                  f'{{opacity:1,y:0,scale:1,duration:{.2 if j == key else .18},ease:"power3.out",immediateRender:false}},{max(s0, ws - 0.04):.3f});')
                elif look == "kinetic":
                    cap_js.append(f'tl.set("#{cid}-{j}",{{opacity:0}},0);tl.fromTo("#{cid}-{j}",{{opacity:0,y:30,scale:{.55 if j == key else .8}}},'
                                  f'{{opacity:1,y:0,scale:1,duration:{.26 if j == key else .18},ease:"back.out({2.4 if j == key else 1.6})",immediateRender:false}},{max(s0, ws - 0.04):.3f});')
                if look == "kinetic":
                    if j == key:
                        cap_js.append(f'tl.fromTo("#{cid}-{j}",{{textShadow:"0 0 0px var(--accent)"}},{{textShadow:"0 0 34px var(--accent)",duration:.3,yoyo:true,repeat:1,immediateRender:false}},{ws:.3f});')
                    continue
                if reveal and j:
                    _de = '.18,ease:"power3.out"' if calm else '.14,ease:"back.out(2.2)"'
                    cap_js.append(f'tl.set("#{cid}-{j}",{{opacity:0}},0);tl.fromTo("#{cid}-{j}",{{opacity:0,y:14,scale:{".92" if calm else ".85"}}},'
                                  f'{{opacity:1,y:0,scale:1,duration:{_de},immediateRender:false}},{max(s0, ws - 0.03):.3f});')
                if look == "highlight" and calm:
                    # patch 121: the light wipes across the word in reading order (scaleX from the start side), no back.out(3) pop
                    _org = "0% 50%" if cap_dir == "ltr" else "100% 50%"
                    cap_js.append(f'tl.fromTo("#{cid}-{j}-bg",{{scaleX:0,opacity:1,transformOrigin:"{_org}"}},{{scaleX:1,opacity:1,duration:.18,ease:"power3.out",immediateRender:false}},{ws:.3f});'
                                  f'tl.set("#{cid}-{j}",{{color:"var(--accentInk)"}},{ws:.3f});'
                                  f'tl.to("#{cid}-{j}-bg",{{opacity:0,duration:.06}},{max(we, ws + 0.13):.3f});tl.set("#{cid}-{j}",{{color:"var(--capInk)"}},{we:.3f});')
                elif look == "highlight":
                    cap_js.append(f'tl.fromTo("#{cid}-{j}-bg",{{scale:.55,opacity:0}},{{scale:1,opacity:1,duration:.12,ease:"back.out(3)",immediateRender:false}},{ws:.3f});'
                                  f'tl.set("#{cid}-{j}",{{color:"var(--accentInk)"}},{ws:.3f});'
                                  f'tl.to("#{cid}-{j}-bg",{{opacity:0,duration:.06}},{max(we, ws + 0.13):.3f});tl.set("#{cid}-{j}",{{color:"var(--capInk)"}},{we:.3f});')
                elif look == "bold":
                    # the pop is a transform (no reflow), so the word grows over the space next to it. Client G 2026-10-12: 1.12 with the
                    # thick stroke glued 70 of 98 spoken words to their neighbour ("تصيغالعرض"); 1.08 + word-spacing .2em in .cap-bold
                    cap_js.append(f'tl.set("#{cid}-{j}",{{color:"var(--accent)"}},{ws:.3f});'
                                  f'tl.fromTo("#{cid}-{j}",{{scale:1}},{{scale:1.08,duration:.1,ease:"power2.out",immediateRender:false}},{ws:.3f});'
                                  f'tl.to("#{cid}-{j}",{{scale:1,duration:.12,ease:"power2.inOut"}},{we:.3f});tl.set("#{cid}-{j}",{{color:"var(--capInk)"}},{we:.3f});')
                else:
                    cap_js.append(f'tl.set("#{cid}-{j}",{{color:"var(--accent)"}},{ws:.3f});'
                                  f'tl.set("#{cid}-{j}",{{color:"var(--capInk)"}},{we:.3f});')
        sp = [(w["s"], w["e"]) for w in words if cap_from <= w["s"] < cap_until and not any(fs - 0.05 <= w["s"] < fe for fs, fe in full_windows)]
        tot = sum(e - s for s, e in sp)
        hit = sum(max(0.0, min(e, ce) - max(s, cs)) for s, e in sp for cs, ce in cap_iv)
        if tot > 1 and hit / tot < 0.9:
            warn(f"captions cover only {hit / tot * 100:.0f}% of the speech outside scenes: check overCards / suppression windows")
        # patch 116 (Client D board 2026-11-03: 7 scenes with the caption running under the card's own words): a custom / bg:none beat
        # over the speaker that leaves the captions on. Never auto-hidden (some cards are made to sit above the caption): decide per beat.
        for bs, be, bb, bt in text_over:
            ov = sum(max(0.0, min(be, ce) - max(bs, cs)) for cs, ce in cap_iv)
            if ov > 0.3:
                warn(f"CAPTION UNDER CUSTOM TEXT: {bb} ({bt}, {bs:.2f}-{be:.2f}s) runs over {ov:.1f}s of captions: if it writes words, set "
                     "\"captions\": false on the beat (or captions.hide [\"@first\", \"@last\"]); if it is made to sit with them, \"captions\": true")

    # --- speaker layout track (window / hidden / full) and zoom on the non-timed #stage wrapper
    z_js = []
    punch_rows = []
    shot_env = None   # patch 150
    cam = new_cam()   # patch 123: the planned camera, read back by the layout context below (never changes the camera)
    has_stage = not (a.overlay or (motion and not plan.get("speaker")))
    spk = sorted(plan.get("speaker", []), key=lambda e: e["t"])
    frames = []
    spk_default_hidden = motion and not spk
    if not a.overlay:
        snap = float(style.get("zoom", {}).get("snap", 1.1))
        # hide every jump cut with a snap zoom: wide / medium / tight picked per cut, not a 1.0 <-> snap metronome (seam_scales)
        vary = plan.get("seam_vary", style.get("zoom", {}).get("vary", True))
        _tk = cuts.get("takes") or []
        _keys = [round(float(t["a"]) * FPS) for t in _tk[1:]] if cuts.get("seed") == "take" and len(_tk) == len(cuts["seams"]) + 1 else None
        scales = seam_scales(len(cuts["seams"]), snap, vary, seed=os.path.basename(P["root"].rstrip("/\\")), keys=_keys)
        for s, cur in zip(cuts["seams"], scales):
            z_js.append(f'tl.set("#stage",{{scale:{cur}}},{s});')
            cam["stage"].append((float(s), float(cur), 0.0))
        save({"snap": snap, "vary": bool(vary), "scales": scales}, os.path.join(P["build"], "seam_scales.json"))   # premiere.py uses the same
        for z in plan.get("zoom", []):
            to, dur = float(z.get("to", 1.18)), float(z.get("dur", 0.0))
            if dur <= 0.01:
                z_js.append(f'tl.set("#stage",{{scale:{to}}},{z["t"]});')
            else:
                z_js.append(f'tl.to("#stage",{{scale:{to},duration:{dur},ease:"{z.get("ease", "power2.inOut")}"}},{z["t"]});')
            if isinstance(z.get("t"), (int, float)):
                cam["stage"].append((float(z["t"]), to, dur if dur > 0.01 else 0.0))
        cam["stage"].sort(key=lambda x: x[0])
        if has_stage:
            # patch 150: framed shots ("shot" / "x" / "y" / "side" on a punch, or the auto plan): the face of each moment + the frame
            if any(isinstance(e, dict) and any(k in e for k in SHOT_KEYS) for e in plan.get("punch", []) or []):
                shot_env = {"face": face, "tmap": cut_mod.take_map(cuts), "med": med, "footage": float(cuts["duration"]), "words": words,
                            "origin": (W * round(100 * med["cx"] / W, 1) / 100, H * round(100 * med["cy"] / H, 1) / 100),
                            "cap_y": cap_y if cap_html else None, "rows": []}
                if not SHOT["hires"] and any(isinstance(e, dict) and "to" not in e and str(e.get("shot", "")).lower() in ("medium", "close", "tight")
                                             for e in plan.get("punch", [])):
                    warn("SHOTS without the hi-res speaker: the presets stop at x1.3 (medium 1.15, close / tight 1.3) so the 1080 "
                         "video does not go soft; \"hires\": true + prep.py --hires-only + cut.py --hires-only gives medium 1.25, "
                         "close 1.55, tight 1.9")
            z_js += living_camera(plan, style, cuts, D, S, punch_rows, steady, cam, shot_env)
            if shot_env and shot_env["rows"]:
                save({"hires": SHOT["hires"], "auto": shots_cfg, "presets": SHOT_TO if SHOT["hires"] else SHOT_TO_LO,
                      "shots": shot_env["rows"]}, os.path.join(P["build"], "shots_plan.json"))
        # patch 152 (prints only, the page is not touched): two checks that need the planned camera.
        # c. with the hi-res speaker a shot can go past x1.3 and stay sharp, but the cut-out of a behind beat is made from the 1080
        #    file (cutout.py; a design choice of patch 150): over a tight shot his cut-out is softer than the video around it.
        if SHOT["hires"] and has_stage:
            for m_ in beat_meta:
                if not m_[5] or m_[2] <= m_[1]:
                    continue
                _n = max(1, int((m_[2] - m_[1]) / 0.1))
                _k = max(cam_scale(cam, m_[1] + (m_[2] - m_[1]) * i_ / _n) for i_ in range(_n))
                if _k > 1.3 + 1e-6:
                    warn(f"{m_[0]}: behind beat at {m_[1]:.2f}-{m_[2]:.2f}s sits on a shot at x{_k:.2f} (over 1.3): the cut-out is 1080, "
                         "he goes softer here than the hi-res video around him; keep behind beats on wide / medium shots")
        # b. an AI clip that starts from HIS frame (seamless, or tx "speaker>..."): the start frame was cut by frame.py, which
        #    leaves <ID>_start.json next to the png. The beat names the frame ("frame") or its id ("ai_id" -> 04_assets/refs/
        #    <ai_id>_start.json). No sidecar (an older frame) = nothing is checked.
        for b_ in plan.get("beats", []):
            if b_.get("type") != "broll" or not (b_.get("frame") or b_.get("ai_id")):
                continue
            if not (b_.get("seamless") or str(b_.get("tx") or "").startswith("speaker")):
                continue
            _sc = (os.path.splitext(resolve(str(b_["frame"]), P["root"]))[0] + ".json" if b_.get("frame") else
                   os.path.join(P["assets"], "refs", f"{b_['ai_id']}_start.json"))
            if not os.path.exists(_sc):
                continue
            try:
                _fm = load(_sc)
                _ft, _fk = float(_fm.get("t", 0)), str(_fm.get("src", ""))
            except Exception:
                continue
            _tag = f"{b_.get('ai_id') or os.path.basename(str(b_.get('frame')))} at {float(b_['t']):.2f}s"
            if _fk == "cut" and _fm.get("sig"):
                _now = f"{os.stat(talk).st_size}-{int(os.stat(talk).st_mtime)}"
                if _fm.get("file") != os.path.basename(talk) or _fm["sig"] != _now:
                    warn(f"START FRAME STALE: {_tag}: its start frame was cut from {_fm.get('file')} before the speaker video changed "
                         f"(the build plays {os.path.basename(talk)} now: new cut or new grade): the AI clip no longer starts on his "
                         f"frame; re-cut it (frame.py <reel> {b_.get('ai_id') or '<ID>'} {_ft:.2f}) and generate again")
            if _fk == "cut" and has_stage:
                _k = cam_scale(cam, _ft)
                if _k > 1.02:
                    warn(f"START FRAME FRAMING: {_tag}: the build shows him at x{_k:.2f} at {_ft:.2f}s (seam zoom / punch / shot) but the "
                         "start frame was cut from the unzoomed video: the AI clip starts wider than the shot before it; cut the frame "
                         f"with --src build one frame before the clip (frame.py <reel> {b_.get('ai_id') or '<ID>'} "
                         f"{max(0.0, float(b_['t']) - 0.03):.2f} --src build)")
        acc = C.get("accent", "#f5d547")
        fx_, fy_ = float(med.get("cx", 540)), float(med.get("cy", 700))
        z_js.append('tl.set("#swin",{clipPath:"inset(0px 0px 0px 0px round 0px)"},0);tl.set("#sfit",{x:0,y:0,scale:1},0);')
        if motion and spk:
            z_js.append('tl.set("#swin",{opacity:0},0);')
        for k, e in enumerate(spk):
            m, tt, du = e.get("mode", "full"), float(e["t"]), float(e.get("dur", 0.5))
            nxt = spk[k + 1]["t"] if k + 1 < len(spk) else D
            cam["spk"].append((tt, m if m in ("hidden", "window") else "full", None))
            # patch 125 (ziad-rules 6): the card move / grow never motion-blurs his footage (MB() blurred #sfit's x / y: a smeared face)
            nomb = ",motionBlur:false" if du > 0.04 else ""
            if m == "hidden":
                z_js.append(f'tl.to("#swin",{{opacity:0,duration:{min(du, .25)}}},{tt});')
                z_js.append(f'tl.set("#whip",{{zIndex:0}},{round(tt + min(du, .25), 3)});')
                z_js.append(f'tl.to(".sfr",{{opacity:0,duration:.2}},{tt});')
            elif m == "window":
                wx, wy, ww, wh = float(e.get("x", 540)), float(e.get("y", 1000)), float(e.get("w", 560)), float(e.get("h", 760))
                r_ = e.get("r", 48)
                x0, y0 = wx - ww / 2, wy - wh / 2
                if not (SAFE_LEFT <= x0 and x0 + ww <= SAFE_RIGHT and SAFE_TOP <= y0 and y0 + wh <= SAFE_BOTTOM):
                    warn(f"speaker window at t={tt:.1f}s leaves the safe area (x {x0:.0f}..{x0 + ww:.0f}, y {y0:.0f}..{y0 + wh:.0f})")
                sc_ = max(ww / W, wh / H)  # cover the window with the video
                vx = min(x0, max(x0 + ww - W * sc_, x0 + ww / 2 - fx_ * sc_))
                vy = min(y0, max(y0 + wh - H * sc_, y0 + wh / 2 - fy_ * sc_))
                clip = f"inset({y0:.0f}px {W - x0 - ww:.0f}px {H - y0 - wh:.0f}px {x0:.0f}px round {r_}px)"
                cam["spk"][-1] = (tt, "window", (vx, vy, sc_, (x0, y0, ww, wh)))
                z_js.append(f'tl.set("#whip",{{zIndex:40}},{tt});')
                # patch 158: "enter": "fade" = the window is already in place and fades in (no shrink from full frame); for a
                # window that opens on a scene the viewer is already in (an AI clip that lands on the map): the shrink would
                # flash him full frame for a few frames first
                fade_in = e.get("enter") == "fade"
                if fade_in:
                    z_js.append(f'tl.set("#swin",{{opacity:0,clipPath:"{clip}"}},{tt});'
                                f'tl.set("#sfit",{{x:{vx:.1f},y:{vy:.1f},scale:{sc_:.4f}}},{tt});'
                                f'tl.to("#swin",{{opacity:1,duration:{du},ease:"power1.out"}},{tt});')
                else:
                    z_js.append(f'tl.to("#swin",{{opacity:1,clipPath:"{clip}",duration:{du},ease:"power3.inOut"}},{tt});'
                                f'tl.to("#sfit",{{x:{vx:.1f},y:{vy:.1f},scale:{sc_:.4f},duration:{du},ease:"power3.inOut"{nomb}}},{tt});')
                bw = int(e.get("border", 8))
                # border = an accent layer behind the clipped video, clipped to the window + bw; both clips tween together
                # (clip-path only: left/top/width tweens snap to whole pixels and stutter in the frame-by-frame capture)
                bclip = f"inset({y0 - bw:.0f}px {W - x0 - ww - bw:.0f}px {H - y0 - wh - bw:.0f}px {x0 - bw:.0f}px round {r_ + bw}px)"
                full0 = "inset(0px 0px 0px 0px round 0px)"
                frames.append(f'<div class="sfr" id="sfr{k}" style="inset:0;background:{acc};clip-path:{full0}"></div>')
                if fade_in:
                    z_js.append(f'tl.fromTo("#sfr{k}",{{clipPath:"{bclip}",opacity:0}},{{clipPath:"{bclip}",opacity:1,duration:{du},'
                                f'ease:"power1.out",immediateRender:false}},{tt});')
                else:
                    z_js.append(f'tl.fromTo("#sfr{k}",{{clipPath:"{full0}"}},{{clipPath:"{bclip}",duration:{du},ease:"power3.inOut"}},{tt});'
                                f'tl.fromTo("#sfr{k}",{{opacity:0}},{{opacity:1,duration:{du * .5:.2f},ease:"power1.out"}},{tt});')
                if k + 1 < len(spk):
                    ne = spk[k + 1]
                    ndu = float(ne.get("dur", 0.5))
                    if ne.get("mode", "full") == "full":
                        z_js.append(f'tl.to("#sfr{k}",{{clipPath:"{full0}",duration:{ndu},ease:"power3.inOut"}},{nxt});'
                                    f'tl.to("#sfr{k}",{{opacity:0,duration:{ndu:.2f},ease:"power2.in"}},{nxt});')
                    else:
                        z_js.append(f'tl.to("#sfr{k}",{{opacity:0,duration:.2}},{nxt});')
            else:  # full
                z_js.append(f'tl.set("#whip",{{zIndex:0}},{round(tt + du, 3)});')
                z_js.append(f'tl.to("#swin",{{opacity:1,clipPath:"inset(0px 0px 0px 0px round 0px)",duration:{du},ease:"power3.inOut"}},{tt});'
                            f'tl.to("#sfit",{{x:0,y:0,scale:1,duration:{du},ease:"power3.inOut"{nomb}}},{tt});')

    under_html = smooth_inout(inout, body, body_at, spk, cuts, D, plan, ctx, a.overlay, P)   # patch 125

    # --- layout context (patch 123): where the face, the captions, the safe area and the name pill are during each beat, from the
    # planned camera (face.json mapped to edit time, seam zoom / zoom events / drift / punch-ins, speaker card, full beats). Every beat
    # gets CSS vars on its own section (#bNN): --face-top/-bottom/-left/-right/-cx/-cy (the face envelope over the whole beat, after
    # the zooms; --face-on 0 = no face on screen, the values are then the median box), --cap-top/-bottom/--cap-on (the caption lines
    # shown during the beat), --room-above / --room-below; on :root --safe-*, --pill-top/-bottom (ziad-rules 5 band), --cap-h.
    # The same numbers in JS: LAYOUT.bNN. Custom html positions against these instead of fixed pixels.
    cam["footage"] = float(cuts["duration"])
    cam["spk0"] = "hidden" if spk_default_hidden else "full"
    cam["hidden"] = merge_windows(solid_windows)
    tmap = cut_mod.take_map(cuts)
    origin = (W * round(100 * med["cx"] / W, 1) / 100, H * round(100 * med["cy"] / H, 1) / 100)   # #stage transform-origin

    def _boxes(t0, t1, raw=False):
        return cam_boxes(cam, face, tmap, med, origin, t0, t1, raw)

    # captions "zone": "take" (TASTE, opt-in): the caption line moves per take, only at seams, when the reel's caption line would sit
    # on the face of that take (after its punch-ins / seam zoom). Default "reel" = one line for the reel (the approved position);
    # the takes where that line meets the face are then only listed.
    zone_mode = str(cap_cfg.get("zone", "reel") or "reel").lower()
    if zone_mode not in ("reel", "take"):
        warn(f'captions.zone {cap_cfg.get("zone")!r} not understood ("reel" / "take"): one caption line for the reel')
        zone_mode = "reel"
    floor = face_track.CAP_FLOOR_PILL if pill_band else face_track.CAP_FLOOR
    cap_line_y, zone_rows, zone_hits = {}, [], []
    zone_side = (face or {}).get("caption_zone") if not cap_cfg.get("y") else None   # an explicit captions.y: its side of the face
    zone_side = zone_side if zone_side in ("below", "above") else ("below" if cap_y >= float(med.get("cy", 700)) else "above")
    if cap_meta and face and not face.get("no_face") and not a.overlay:
        edges = [0.0] + sorted(float(x) for x in cuts["seams"]) + [max(D, float(cuts["duration"]))]
        if cam.get("shot_cuts"):   # patch 150: a hard-cut shot is a cut: the caption line is judged (zone "take": moved) per shot
            edges = sorted(set(edges) | {x for x in cam["shot_cuts"] if 0 < x < edges[-1]})
        for x0, x1 in zip(edges, edges[1:]):
            lines = [m for m in cap_meta if x0 - 0.06 <= m[1] < x1 - 0.06]
            if not lines:
                continue
            # "meets the face" = at a moment of the line, the line crosses the detector core (eyes-mouth: face_check.py's core, 23-88 %
            # of the box height, which carries hair and chin margins) by more than 4 % of the box: the moments face_check reports as
            # FACE CAPTION. A line meets it on 2 of its moments (1 for a line of <= 3 moments); a punch inside the take counts.
            meet = lambda b_, y_: y_ < b_[0] + 0.842 * (b_[1] - b_[0]) and y_ + CAP_H > b_[0] + 0.269 * (b_[1] - b_[0])
            bx = []
            for m in lines:
                bl = _boxes(m[1], m[2])
                hit_ = [b_ for b_ in bl if meet(b_, cap_y)]
                if len(hit_) >= (1 if len(bl) <= 3 else 2):
                    bx += hit_
            if not bx:
                continue
            top_e, bot_e = min(b_[0] for b_ in bx), max(b_[1] for b_ in bx)
            k = max(cam_scale(cam, m[1] + f * (m[2] - m[1])) for m in lines for f in (0, .5, .99))
            zone_hits.append(f"{x0:.1f}-{x1:.1f}s (face y{top_e:.0f}-{bot_e:.0f}" + (f", zoom x{k:.2f})" if k > 1.005 else ")"))
            if zone_mode != "take":
                continue
            # the line stays on its side of the face (a jump from under the chin to over the head and back reads as a mistake):
            # below = lower, down to the floor; above = higher, up to the safe top. No room on its side: a warning, the line stays.
            z = zone_side
            # below: under the detector's chin line (92 % of the box, the box bottom is a chin margin); above: face_track's rule
            y = (int(math.ceil(max([H * 0.62] + [b_[0] + 0.92 * (b_[1] - b_[0]) for b_ in bx]) / 10) * 10) if z == "below"
                 else int(top_e - 300))
            if (z == "below" and y > floor) or (z == "above" and y < SAFE_TOP + 120):
                warn(f"caption zone: take {x0:.1f}-{x1:.1f}s: the face fills y{top_e:.0f}-{bot_e:.0f}" + (f" (zoom x{k:.2f})" if k > 1.005 else "")
                     + f": no room for the caption {z} it (line y{cap_y}); a smaller punch / seam zoom on this take keeps the caption off "
                     "the face (or captions false on this take)")
                continue
            if any(meet(b_, y) for m in lines for b_ in _boxes(m[1], m[2])):   # the new place meets the face at another moment
                warn(f"caption zone: take {x0:.1f}-{x1:.1f}s: the face moves through y{top_e:.0f}-{bot_e:.0f}: no caption line clears it "
                     f"for the whole take (line y{cap_y}); a smaller punch / seam zoom or captions false on this take")
                continue
            for m in lines:
                cap_line_y[m[0]] = y
            zone_rows.append(f"{x0:6.2f}-{x1:6.2f}  {z:5s} y{y}  (face y{top_e:.0f}-{bot_e:.0f}"
                             + (f", zoom x{k:.2f}" if k > 1.005 else "") + f", {len(lines)} lines)")
    cap_starts = [[i_, round(s0, 3)] for i_, s0, e0 in cap_meta]
    if zone_mode == "take" and a.overlay and cap_meta:
        # the overlay build (Premiere) has no planned camera (Premiere does the zooms from seam_scales.json): it takes the per-line
        # tops of the main build's 05_build/layout.json, only when that build has the same caption lines and caption line
        # (patch 123 review fix: the Premiere captions moved with the HyperFrames render, not stayed at the reel line)
        _lp = os.path.join(P["build"], "layout.json")
        _lc = (load(_lp).get("caption") or {}) if os.path.exists(_lp) else {}
        # layout.json is written with hf/index.html, so a match = the captions the HyperFrames render shows
        if _lc.get("zone") == "take" and _lc.get("y") == cap_y and _lc.get("starts") == cap_starts:
            cap_line_y = {int(k): int(v) for k, v in (_lc.get("lines") or {}).items()}
            print(f"# CAPTION ZONE (per take, overlay): {len(cap_line_y)} caption line(s) moved as in the main build (05_build/layout.json)")
        else:
            warn('captions.zone "take" in --overlay: 05_build/layout.json is missing or from other captions / another caption line: '
                 "the Premiere captions stay on the reel line y" + str(cap_y) + "; run build.py <reel> (no --overlay) first, then --overlay")
    if cap_line_y:
        for i_, y in cap_line_y.items():   # an inline top after data-duration (premiere.py / mogrt.py match the attributes before it)
            cap_html[i_] = cap_html[i_].replace('">', f'" style="top:{y}px">', 1)
    if zone_mode == "take" and not a.overlay:
        print(f"# CAPTION ZONE (per take, patch 123): line y{cap_y}; " + (f"{len(zone_rows)} take(s) moved:" if zone_rows else "no take needs another zone"))
        if zone_rows:
            print(chr(10).join(zone_rows))
    elif zone_hits:
        print(f"# CAPTION ZONE: the caption line (y{cap_y}) meets the face in {len(zone_hits)} take(s): " + ", ".join(zone_hits[:6])
              + (" ..." if len(zone_hits) > 6 else "") + ' (captions "zone": "take" moves the line per take, patch 123)')
    lay_css, lay_js, lay_rows = [], {}, []
    for bid, t0, t1, typ, covers, behind in beat_meta:
        bx = _boxes(t0, t1, raw=behind)
        on = 1 if bx else 0
        if bx:
            f_ = [min(b_[0] for b_ in bx), max(b_[1] for b_ in bx), min(b_[2] for b_ in bx), max(b_[3] for b_ in bx)]
        else:
            f_ = [float(med.get("top", 380)), float(med.get("bottom", 1050)), float(med.get("left", 340)), float(med.get("right", 740))]
        f_ = [int(round(v)) for v in f_]
        ys = [cap_line_y.get(i_, cap_y) for i_, s0, e0 in cap_meta if s0 < t1 and e0 > t0]
        con = 1 if ys else 0
        ctop, cbot = (min(ys), max(ys) + CAP_H) if ys else (cap_y, cap_y + CAP_H)
        ra, rb = max(0, f_[0] - SAFE_TOP), max(0, (min(ctop, PILL_TOP) if con else PILL_TOP) - f_[1])
        lay_css.append(f"#{bid}{{--face-on:{on};--face-top:{f_[0]}px;--face-bottom:{f_[1]}px;--face-left:{f_[2]}px;--face-right:{f_[3]}px;"
                       f"--face-cx:{(f_[2] + f_[3]) // 2}px;--face-cy:{(f_[0] + f_[1]) // 2}px;--cap-on:{con};--cap-top:{ctop}px;"
                       f"--cap-bottom:{cbot}px;--room-above:{ra}px;--room-below:{rb}px;}}")
        lay_js[bid] = {"faceOn": on, "face": f_, "capOn": con, "cap": [ctop, cbot], "room": [ra, rb]}
        lay_rows.append(f"{t0:6.2f}-{t1:6.2f}  {bid} {typ:9s} face " + (f"y{f_[0]}-{f_[1]} x{f_[2]}-{f_[3]}" if on else "off")
                        + (f"  captions y{ctop}-{cbot}" if con else "") + ("  (behind: video space)" if behind else ""))
    lay_css.insert(0, f":root{{--safe-top:{SAFE_TOP}px;--safe-bottom:{SAFE_BOTTOM}px;--safe-left:{SAFE_LEFT}px;--safe-right:{SAFE_RIGHT}px;"
                      f"--pill-top:{PILL_TOP}px;--pill-bottom:{PILL_BOTTOM}px;--cap-h:{CAP_H}px;}}")
    lay_js["safe"], lay_js["pill"] = [SAFE_LEFT, SAFE_TOP, SAFE_RIGHT, SAFE_BOTTOM], [PILL_TOP, PILL_BOTTOM]
    save({"beats": lay_js, "caption": {"y": cap_y, "zone": zone_mode, "pill_band": pill_band, "lines": {str(k): v for k, v in cap_line_y.items()},
                                       "starts": cap_starts, "takes_on_face": zone_hits}, "origin": origin, "camera": cam},
         os.path.join(P["build"], "hf_overlay_layout.json" if a.overlay else "layout.json"))
    if not pill_band and any(m[3] == "lowerthird" for m in beat_meta):
        print(f"# NOTE: lowerthird at y{ctx['l3_y']} (ziad-rules 5 keeps the name pill in the band y{PILL_TOP}-{PILL_BOTTOM}: "
              '"pill_band": true puts it there, patch 123)')

    # patch 127: where each "grab" still sits on screen by the planned camera (data-scr): K.grab() uses it when the page has no
    # live speaker video to measure (the Premiere overlay)
    for g_bid, g_k, g_t, (gx, gy, gw, gh) in ctx.get("grabs", []):
        scr = cam_map(cam, origin, g_t - 0.02, [gy, gy + gh, gx, gx + gw])
        if scr is None:
            if not a.overlay:
                warn(f"{g_bid}: grab {g_k} at {g_t:.2f}s: the speaker is not on screen just before (hidden / covered by a full beat): the "
                     "still will not match a live frame")
            scr = [gy, gy + gh, gx, gx + gw]
        if g_bid in body_at:
            i_ = body_at[g_bid]
            body[i_] = body[i_].replace(f'id="{g_bid}-grab{g_k}" ', f'id="{g_bid}-grab{g_k}" data-scr="{scr[2]:.1f},{scr[0]:.1f},'
                                        f'{scr[3] - scr[2]:.1f},{scr[1] - scr[0]:.1f}" ', 1)

    # --- transitions
    tr_html, tr_js = [], []
    # patch 127 (TASTE, opt-in): two-shot transitions; "two_shot": true in reel.json (or the client's style.json)
    _ts = plan["two_shot"] if "two_shot" in plan else cstyle.get("two_shot", False)
    if _ts is True:   # patch 134: Ziad saw taste/P12 on 2026-11-05: «وحشين سيبهم دلوقتي»
        warn('two_shot: Ziad rejected the two-shot transitions (taste/P12, 2026-11-05): use them only if he asked for them in this reel')
    tx_under, tx_over, tx_rows = [], [], []
    tx_env = {"on": _ts is True, "overlay": a.overlay, "no_stage": bool(a.overlay or (motion and not spk)), "cam": cam, "spk": spk,
              "seams": [float(s) for s in cuts["seams"]], "face": face, "tmap": tmap, "med": med, "origin": origin, "assets": assets,
              "talk": os.path.join(assets, "talk.mp4"),
              "trs": [float(x["t"]) for x in plan.get("transitions", []) if isinstance(x.get("t"), (int, float))],
              "behind": [(m[0], m[1], m[2]) for m in beat_meta if m[5]]}
    n_white = 0
    for k, tr in enumerate(plan.get("transitions", [])):
        t = float(tr["t"])
        tid = f"tr{k:02d}"
        typ = tr.get("type", "flash")
        no_stage = bool(a.overlay or (motion and not spk))
        if typ in TWO_SHOT:
            got = two_shot(k, tr, t, tid, typ, tx_env)
            if got:
                tx_under += got["under"]
                tx_over += got["over"]
                tr_js.append(got["js"])
                tx_rows.append(got["row"])
                sfx_ev.append(("whoosh", round(got["t"], 3), tid, 3))
            continue
        if typ not in TR_TYPES:
            warn(f"transition {k} at {t:.2f}s: unknown type '{typ}' (known: {', '.join(sorted(TR_TYPES))}; two-shot with \"two_shot\": "
                 f"true: {', '.join(sorted(TWO_SHOT))}): a plain cut")
            continue
        if typ in BLUR_TR and not (ctx["allow_blur"] or tr.get("allow_blur")):
            # ziad-rules 6 (Client D board 2026-11-03): blur / zoomblur / whip blur and shift the whole frame -> a plain cut
            warn(f"transition {k} at {t:.2f}s: '{typ}' blurs the video (ziad-rules 6): dropped, the section change is a plain cut "
                 "(use a scene in/out, 'leak' / 'overlay' / 'flash' / 'invert', or \"allow_blur\": true only if Ziad asked)")
            continue
        if typ in ("blur", "zoomblur", "glitch") and no_stage:
            typ = "invert"      # those move the speaker layer; a motion-only reel has none
        if typ == "invert":
            # 2-frame negative flash on the cut (r06, r11): a white layer in "difference" mode inverts everything under it
            tr_html.append(f'<div id="{tid}" class="clip trinv" data-start="{max(0, t - .04):.3f}" data-duration=".12"></div>')
            tr_js.append(f'tl.set("#{tid}",{{opacity:1}},{max(0, t - .04):.3f});tl.set("#{tid}",{{opacity:0}},{t + .03:.3f});')
            sfx_ev.append(("glitch", round(max(0, t), 3), tid, 3))
        elif typ == "blur":
            # defocus cut (r06): the shot goes soft and pushes in, the next one comes back into focus
            tr_js.append(f'tl.to("#whip",{{filter:"blur(26px)",scale:1.06,duration:.15,ease:"power2.in"}},{max(0, t - .15):.3f});'
                         f'tl.fromTo("#whip",{{filter:"blur(26px)",scale:1.06}},{{filter:"blur(0px)",scale:1,duration:.24,ease:"power2.out",immediateRender:false}},{t:.3f});')
            sfx_ev.append(("whoosh", round(max(0, t), 3), tid, 3))
        elif typ == "zoomblur":
            # rush into the lens and land on the next shot (r01, r08, r10)
            tr_js.append(f'tl.to("#whip",{{scale:1.4,filter:"blur(16px)",duration:.12,ease:"power3.in"}},{max(0, t - .12):.3f});'
                         f'tl.fromTo("#whip",{{scale:1.4,filter:"blur(16px)"}},{{scale:1,filter:"blur(0px)",duration:.22,ease:"power3.out",immediateRender:false}},{t:.3f});')
            sfx_ev.append(("whoosh", round(max(0, t), 3), tid, 3))
        elif typ == "glitch":
            # datamosh-style slices + a jitter (r08, r11)
            bars = "".join(f'<i style="top:{(k * 23 + j * 31) % 88}%;height:{3 + (j * 7 + k) % 9}%"></i>' for j in range(6))
            tr_html.append(f'<div id="{tid}" class="clip trgl" data-start="{max(0, t - .1):.3f}" data-duration=".22">{bars}</div>')
            tr_js.append(f'tl.fromTo("#{tid} i",{{x:-60}},{{x:60,duration:.05,repeat:3,yoyo:true,ease:"none",stagger:.01}},{max(0, t - .1):.3f});'
                         f'tl.to("#whip",{{x:26,skewX:-6,duration:.033,repeat:5,yoyo:true,ease:"none"}},{max(0, t - .1):.3f});tl.set("#whip",{{x:0,skewX:0}},{t + .1:.3f});')
            sfx_ev.append(("glitch", round(max(0, t), 3), tid, 3))
        elif typ == "flash":
            tr_html.append(f'<div id="{tid}" class="clip flash" data-start="{max(0, t - .18):.3f}" data-duration=".5"><i id="{tid}-i"></i></div>')
            tr_js.append(f'tl.fromTo("#{tid}-i",{{opacity:0,scale:1.3}},{{opacity:1,scale:1,duration:.16,ease:"power2.in"}},{max(0, t - .16):.3f});'
                         f'tl.to("#{tid}-i",{{opacity:0,duration:.3,ease:"power2.out"}},{t:.3f});')
            sfx_ev.append(("whoosh", round(max(0, t), 3), tid, 3))
        elif typ == "white":
            # patch 151: a true white flash on the cut (Ziad's refs 2026-11-10): the whole frame goes #fff in 2 frames, the cut sits
            # under the white frame, then it clears in 0.2 s. "flash" above stays the warm glow (an ellipse, never the full frame).
            # The style is inline so a page without a "white" transition keeps the same stylesheet.
            n_white += 1
            if n_white == 2:
                warn(f"transition {k} at {t:.2f}s: a second 'white' flash in this reel (ai-transitions.md: at most ONE white flash "
                     "in a reel): keep the one on the strongest turn")
            tr_html.append(f'<div id="{tid}" class="clip trwhite" data-start="{max(0, t - .067):.3f}" data-duration=".3" '
                           'style="position:absolute;inset:0;background:#fff;opacity:0;pointer-events:none;"></div>')
            tr_js.append(f'tl.fromTo("#{tid}",{{opacity:0}},{{opacity:1,duration:.067,ease:"none"}},{max(0, t - .067):.3f});'
                         f'tl.to("#{tid}",{{opacity:0,duration:.2,ease:"power2.out"}},{t:.3f});')
            sfx_ev.append(("whoosh", round(max(0, t), 3), tid, 3))
        elif tr.get("type") in ("overlay", "leak"):
            # light leak / film burn / brush stroke: a real overlay clip (stock pack, any video on black) screened over the cut, the way the
            # Locanda reels do it; "leak" without a src = a coded warm light sweep
            du = float(tr.get("dur", 0.9))
            st = max(0.0, t - du * 0.45)
            blend = tr.get("blend", "screen")
            src = tr.get("src") or ""
            sp = ""
            if src:     # the reel's own file, a path inside the skill (library/overlays/x.mp4), or just the file name in library/overlays
                cands = [resolve(src, P["root"]), os.path.join(SKILL_DIR, src), os.path.join(SKILL_DIR, "library", "overlays", src)]
                sp = next((c for c in cands if os.path.exists(c)), cands[0])
            if src and os.path.exists(sp):
                from _common import need, run, video_encoder
                run([need("ffmpeg"), "-v", "error", "-y", "-ss", str(float(tr.get("trim", 0))), "-i", sp, "-an", "-t", f"{du + 0.1:.3f}", "-vf",
                     f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS}", *video_encoder(),
                     "-g", str(FPS), "-pix_fmt", "yuv420p", os.path.join(assets, f"{tid}.mp4")])
                tr_html.append(f'<video id="{tid}" class="clip trov" src="assets/{tid}.mp4" data-start="{st:.3f}" data-duration="{du:.3f}" '
                               f'muted playsinline style="mix-blend-mode:{blend};opacity:{float(tr.get("opacity", 1))}"></video>')
            else:
                if src:
                    warn(f"transition overlay missing: {src} (put light-leak / film-burn clips in library/overlays/); using the coded leak")
                tr_html.append(f'<div id="{tid}" class="clip trleak" data-start="{st:.3f}" data-duration="{du:.3f}"><i id="{tid}-a"></i><i id="{tid}-b"></i></div>')
                tr_js.append(f'tl.fromTo("#{tid}-a",{{xPercent:-120,opacity:0}},{{xPercent:120,opacity:1,duration:{du:.3f},ease:"power2.inOut"}},{st:.3f});'
                             f'tl.fromTo("#{tid}-b",{{xPercent:110,yPercent:20,opacity:0}},{{xPercent:-90,yPercent:-10,opacity:.85,duration:{du:.3f},ease:"sine.inOut"}},{st:.3f});'
                             f'tl.to("#{tid}-a,#{tid}-b",{{opacity:0,duration:.25}},{st + du - 0.25:.3f});')
            sfx_ev.append(("whoosh", round(max(0, t), 3), tid, 3))
        elif typ == "whip":   # only with allow_blur (gated above); immediateRender:false or the from-state shows from 0 s (Client C 2026-11-02)
            # patch 151: overscan (WHIP_X / WHIP_S above) so no black band shows at the frame edge; back to scale 1 at the end
            tr_js.append(f'tl.to("#whip",{{x:-{WHIP_X},scale:{WHIP_S},filter:"blur({WHIP_BLUR}px)",duration:.12,ease:"power2.in"}},{t - .12:.3f});'
                         f'tl.fromTo("#whip",{{x:{WHIP_X},scale:{WHIP_S},filter:"blur({WHIP_BLUR}px)"}},{{x:0,scale:1,filter:"blur(0px)",duration:.16,'
                         f'ease:"power2.out",immediateRender:false}},{t:.3f});')
            sfx_ev.append(("whoosh", round(max(0, t), 3), tid, 3))

    if tx_rows:
        print(f"# TWO-SHOT (patch 127, TASTE): {len(tx_rows)} transition(s), both shots move, no blur:\n" + "\n".join(sorted(tx_rows)))

    # a transition's own sound: "sfx": false silences it, "sfx": "<role or id>" swaps it (Ziad 2026-11-02 on Client E: the invert's
    # glitch «صوت الجلتش ده ai»)
    for k, tr in enumerate(plan.get("transitions", [])):
        if "sfx" in tr:
            tid = f"tr{k:02d}"
            sfx_ev[:] = [e for e in sfx_ev if e[2] != tid] + ([(tr["sfx"], e[1], tid, e[3]) for e in sfx_ev if e[2] == tid] if tr["sfx"] else [])
    # --- audio: voice, SFX plan (sound.py), ambience bed, music
    lib = load(os.path.join(SKILL_DIR, "library", "sfx", "manifest.json"))
    au_html = []
    if not a.overlay:
        au_html.append(f'<audio id="voice" src="assets/talk.mp4" data-start="0" data-duration="{cuts["duration"]}" data-track-index="10" data-volume="1"></audio>')
        # voice reverb (2026-11-02, Ziad on Client E: «هو بيكلم ف وقتها نعمل ريفيرب»): reel.json "voice_fx": [{"t", "until" | "dur",
        # "fx": "reverb", "mix_db": -6}]. A wet-only room of the voice inside the window (ffmpeg, from the cut voice) plays on its own
        # track over the dry voice: fades in 0.15 s, the tail rings 0.9 s past the window. A recorded signal, no generated sound.
        for i, fx in enumerate(plan.get("voice_fx") or []):
            from _common import need, run
            if fx.get("fx", "reverb") != "reverb":
                warn(f"voice_fx {i}: only 'reverb' exists, '{fx.get('fx')}' skipped")
                continue
            t0 = max(0.0, float(fx["t"]))
            t1 = min(float(cuts["duration"]), float(fx["until"]) if "until" in fx else t0 + float(fx.get("dur", 2.0)))
            if t1 - t0 < 0.3:
                warn(f"voice_fx {i}: window {t0:.2f}-{t1:.2f} s is too short, skipped")
                continue
            tail, L = 0.9, t1 - t0
            vf = os.path.join(assets, f"voice_fx{i}.wav")
            run([need("ffmpeg"), "-v", "error", "-y", "-ss", f"{t0:.3f}", "-t", f"{L:.3f}", "-i", os.path.join(assets, "talk.mp4"), "-vn",
                 "-ac", "2", "-ar", "48000", "-af",
                 f"afade=t=in:d=0.15,apad=pad_dur={tail},aecho=0:1:43|71|97|131|173|229|293:0.5|0.44|0.38|0.32|0.26|0.2|0.14,"
                 f"aecho=0:1:19|37:0.6|0.4,highpass=f=200,lowpass=f=6000,afade=t=out:st={max(0.0, L - 0.2):.3f}:d={tail + 0.2:.3f}", vf])
            au_html.append(f'<audio id="vfx{i}" src="assets/voice_fx{i}.wav" data-start="{t0:.3f}" data-duration="{L + tail:.3f}" '
                           f'data-track-index="{11 + i}" data-volume="{10 ** ((float(fx.get("mix_db", -6)) + 7) / 20):.3f}"></audio>')   # the wet file sits ~7 dB under the dry voice: mix_db is relative to the voice
            print(f"# VOICE FX: reverb {t0:.2f}-{t1:.2f} s at {float(fx.get('mix_db', -6)):g} dB under the dry voice")
    for x in plan.get("sfx", []):
        if x.get("id"):
            sfx_ev.append((x["id"], float(x["t"]), "manual_keep" if (x.get("hero") or x.get("keep")) else "manual", 3))   # patch 136
    mus = plan.get("music")
    has_music = bool(mus and mus.get("src") and os.path.exists(resolve(mus["src"], P["root"])))
    if plan.get("sfx") is False or plan.get("sound", {}) is False:
        res = {"clips": [], "bed": None, "rows": [], "stats": {"clips": 0}, "warnings": []}
    else:   # _music: sound.py warns loudly when the reel has no music (13 of 18 references run a bed)
        # patch 129: sound.sfx_mode "hero" (TASTE opt-in) needs the pace and the beats / transitions that ask for their sounds by name
        keep_src = [f"b{i:02d}" for i, b in enumerate(sorted(plan.get("beats", []), key=lambda x: x["t"]))
                    if b.get("hero") or b.get("sfx") is True]
        keep_src += [f"tr{k:02d}" for k, tr in enumerate(plan.get("transitions", [])) if tr.get("sfx")]
        res = sound_mod.plan(sfx_ev, D, words, cuts["seams"], merge_windows(scene_windows), lib, style,
                             {**(plan.get("sound") if isinstance(plan.get("sound"), dict) else {}), "_music": has_music,
                              "_pace": pace, "_keep_src": keep_src}, assets)
        _sm = res["stats"].get("sfx_mode")
        if _sm:
            print(f"# SFX hero only (default since patch 136; sound.sfx_mode \"all\" = every beat): " + (f"{_sm['kept']} of {_sm['asked']} sound moments kept (pace "
                  f"{_sm['pace']}, hero_gap {_sm['hero_gap']:g} s), {res['stats']['clips']} clips" if "kept" in _sm else _sm["note"]))
    os.makedirs(os.path.join(assets, "sfx"), exist_ok=True)
    sfx_dir = os.path.join(assets, "sfx")
    lib_dir = os.path.join(SKILL_DIR, "library", "sfx")
    if res["clips"]:
        sound_mod.render_variants(res, lib_dir, sfx_dir)      # trim + pitch jitter + pan sweep baked per clip
        for c in res["clips"]:
            if c["out"] == c["file"]:
                shutil.copy2(os.path.join(lib_dir, c["file"]), os.path.join(sfx_dir, c["file"]))
        n_chk, bad = sound_mod.sync_check(res, sfx_dir)
        res["rows"].append(f"sync check: {n_chk} cue-locked sounds measured on the baked wav, {len(bad)} outside +-45 ms")
        for x in bad[:6]:
            warn("SFX sync: " + x)
    au_html += sound_mod.audio_html(res, D)
    for w_ in res["warnings"]:
        warn(w_)
    with open(os.path.join(P["build"], "sound_plan.json"), "w", encoding="utf-8") as f:
        json.dump({"stats": res["stats"], "clips": res["clips"], "bed": res["bed"] and {k: v for k, v in res["bed"].items() if k != "points"}}, f, ensure_ascii=False, indent=1)
    if mus and mus.get("src"):
        mp = resolve(mus["src"], P["root"])
        if os.path.exists(mp):
            import music as music_mod
            shutil.copy2(mp, os.path.join(assets, "music" + os.path.splitext(mp)[1]))
            g_ = mus.get("gain_db")
            if g_ is None:   # no level written by music.py --apply: measure it (bed bed_lu LU under the voice, references median -15)
                g_, _, _ = music_mod.match_gain(talk, mp, mus.get("bed_lu", music_mod.BED_LU))
                g_ = -20.0 if g_ is None else g_
            v = db(float(g_))
            if mus.get("duck", True) is False:
                pts = [{"t": 0, "v": 0}, {"t": 0.6, "v": 1}, {"t": max(0.7, D - 1.2), "v": 1}, {"t": D, "v": 0}]
            else:   # sidechain ducking as a volume lane (3 dB like the references) + a short drop-out before hero hits
                st_ = mus.get("stops", "auto")
                stops = st_ if isinstance(st_, list) else ([] if st_ is False else music_mod.pick_stops(res["stats"].get("heroes"), D))
                pts = music_mod.duck_points(words, D, {"duck_db": mus.get("duck_db", music_mod.DUCK_DB), "stops": stops})
            # patch 129 (backlog 2026-11-03, Client H): the HyperFrames renderer plays an automation lane's points as ABSOLUTE volume and
            # ignores data-volume when a lane exists (vendor chunk buildVolumeExpression: the static volume is only the level before
            # the first point), so every build since the ducking lane played the track at its own file level: bed_lu / gain_db changed
            # nothing (Client C, Client H notes). The gain now goes INTO every point and data-volume is 1 (premiere.py multiplies the two,
            # so the Premiere level stays the same). "gain_mode": "legacy" = the old page (the level the old renders really had); a
            # pre-lowered copy under a cut of 3 dB or more stays legacy by itself (music_level_note), "fixed" forces the fix.
            legacy = music_level_note(mp, float(g_), outdir, str(mus.get("gain_mode", "")).lower())
            if not legacy:
                lin = 10 ** (float(g_) / 20)
                pts = [{**p_, "v": round(float(p_["v"]) * lin, 5)} for p_ in pts]
            auto = {"version": 1, "lanes": [{"target": "volume", "points": pts}]}
            au_html.append(f'<audio id="music" src="assets/music{os.path.splitext(mp)[1]}" data-start="0" data-duration="{D}" '
                           f'data-track-index="30" data-volume="{v if legacy else 1}" data-automation=\'{json.dumps(auto)}\'></audio>')
        else:
            warn(f"music missing: {mp}")

    # --- page
    ox = round(100 * med["cx"] / W, 1)
    oy = round(100 * med["cy"] / H, 1)
    css = (CSS + scene_mod.SCENE_CSS + KIT_CSS).format(**{
        "fonts": fcss, "display": fam.get("display", "sans-serif"), "body": fam.get("body", fam.get("display", "sans-serif")),
        "latin": fam.get("latin", "sans-serif"), "ox": ox, "oy": oy, "cap_y": cap_y,
        "bg": "transparent" if a.overlay else "#000",
        "capsize": cap_cfg.get("size", 62), "capweight": int(cap_cfg.get("weight", 800)), "safe_bottom": SAFE_BOTTOM,
        **{k: C.get(k, v) for k, v in DEFAULT_COLORS.items()}})
    css += "\n/* layout context per beat (patch 123): position custom html with var(--face-bottom), var(--cap-top), var(--pill-top) ... */\n" + "\n".join(lay_css)
    # patch 127: the live-graphics kit (K.carry / expand / collapse / grab, window.__spk, two-shot transitions) goes into the page
    # only when the reel uses it, so every other reel builds byte-identical
    # patch 141 (opt-in): the thread object, one brand shape alive across the graphics beats (references/recipes.md "The thread")
    thread_cfg = plan.get("thread") if isinstance(plan.get("thread"), dict) else ({} if plan.get("thread") is True else None)
    thread_html = thread_js = ""
    _uses_thread = bool(re.search(r"\bK\.thread\b", "\n".join(str(x) for x in js)))
    if (thread_steps or _uses_thread) and thread_cfg is None:
        warn('THREAD: beats use "thread" / K.thread but reel.json has no top-level "thread": {...}; nothing is drawn (patch 141)')
        js.insert(0, "K.thread = () => {};")
    elif thread_cfg is not None:
        _sz = float(thread_cfg.get("size", 36))
        _pk = thread_cfg.get("park") or [W - 150, 330]
        _col = str(thread_cfg.get("color", "var(--accent)"))
        _logo = ctx.get("logo_url") or ""
        thread_html = (f'<section id="thread" class="clip" data-start="0" data-duration="{D}" data-track-index="5">'
                       f'<div id="thread-b" style="--thc:{esc(_col)};"></div>'
                       + (f'<img id="thread-logo" src="{_logo}" alt="">' if _logo else "") + '</section>')
        css += ("\n#thread{position:absolute;inset:0;pointer-events:none;overflow:hidden;}"
                "\n#thread-b{position:absolute;left:0;top:0;width:0;height:0;box-sizing:border-box;background:var(--thc);"
                "border:0 solid var(--thc);border-radius:999px;}"
                "\n#thread-logo{position:absolute;left:0;top:0;width:10px;height:10px;object-fit:contain;opacity:0;}")
        _cfg = {"size": _sz, "park": [float(_pk[0]), float(_pk[1])], "line": float(thread_cfg.get("line", 10)),
                "ring": float(thread_cfg.get("ring", 8)), "D": D}
        thread_js = ("\nK._thcfg = " + json.dumps(_cfg, separators=(",", ":")) + ";\n" + THREAD_JS)
        js.append("\n".join(f"K.thread({tt}, {json.dumps(o, ensure_ascii=False, separators=(',', ':'))});   // patch 141, beat {bb}"
                            for tt, o, bb in sorted(thread_steps, key=lambda x: x[0])))
        if not thread_steps and not _uses_thread:
            warn('THREAD: top-level "thread" is set but no beat has a "thread" step and no js calls K.thread: nothing moves (patch 141)')
        _page = "\n".join(body)
        for tt, o, bb in thread_steps:
            to_ = o.get("to")
            if isinstance(to_, str) and to_.startswith("#") and f'id="{to_[1:].split()[0]}"' not in _page:
                warn(f'THREAD {bb} @{tt}s: target {to_} is not in the page (use "#{{{{ID}}}}-name" for this beat\'s own element)')
        # never on his face: a step with a frame-px target (or a park) inside the face box of a beat that shows him
        _meta = {m[0]: m for m in beat_meta}
        for tt, o, bb in thread_steps:
            to_ = [float(_pk[0]), float(_pk[1]), 0, 0] if o.get("as") == "park" else o.get("to") if isinstance(o.get("to"), list) else None
            if not to_:
                continue
            x0, y0 = float(to_[0]), float(to_[1])
            x1, y1 = (x0 + float(to_[2]), y0 + float(to_[3])) if len(to_) == 4 else (x0, y0)
            for bid_, m in _meta.items():
                f_ = (lay_js.get(bid_) or {}).get("face")
                if not f_ or m[4] or not (m[1] <= tt + float(o.get("d", .6)) <= m[2]) or not (lay_js[bid_].get("faceOn")):
                    continue
                if x0 < f_[3] and x1 > f_[2] and y0 < f_[1] and y1 > f_[0]:
                    warn(f'THREAD {bb} @{tt}s: "{o.get("as", "dot")}" lands on his face ({bid_} face x{f_[2]}-{f_[3]} y{f_[0]}-{f_[1]}): '
                         'aim it at a free corner / under the face (layout vars), or move "park"')
        if any(o.get("as") == "logo" for _, o, _ in thread_steps) and not _logo:
            warn('THREAD: a "logo" step but brand.json has no logo: it stays a plain disc (add the logo, or end on "box" / "ring")')
        print(f"# THREAD (patch 141): {len(thread_steps)} step(s) from beats" + (" + K.thread calls in custom js" if _uses_thread else ""))
    # patches 143-146: the extra kit only when a beat calls it
    plus_js = ("\n" + PLUS_JS) if re.search(r"\bK\.(?:mark|stack|odometer|verb|burst)\b", "\n".join(str(x) for x in js)) else ""
    live = bool(tx_rows) or bool(thread_js) or bool(re.search(r"\bK\.(?:carry|expand|collapse|grab)\b|__spk", "\n".join(str(x) for x in js)))
    live_js = live_res = ""
    if live:
        spk_ev = []
        for e in spk:
            m_, du_ = e.get("mode", "full"), float(e.get("dur", 0.5))
            if m_ == "window":
                ww_, wh_ = float(e.get("w", 560)), float(e.get("h", 760))
                rr_, rad_ = [round(float(e.get("x", 540)) - ww_ / 2, 1), round(float(e.get("y", 1000)) - wh_ / 2, 1), ww_, wh_], e.get("r", 48)
            else:
                rr_, rad_ = (None if m_ == "hidden" else [0, 0, W, H]), 0
            spk_ev.append({"t": float(e["t"]), "d": du_, "m": m_ if m_ in ("hidden", "window") else "full", "r": rr_, "rad": rad_})
        live_js = ("\nwindow.__spk = " + json.dumps({"spk0": "hidden" if motion else "full", "ev": spk_ev}, separators=(",", ":"))
                   + ";   // patch 127: the speaker window over time (window.__spk.at(t) -> {mode, rect [x, y, w, h], r, moving})\n" + KIT_LIVE_JS)
        live_res = "\nK.resolve();   // patch 127: K.carry / expand / collapse / grab and the two-shot stills, measured after every beat"
        css += "\n" + LIVE_CSS.replace("{ox}", str(ox)).replace("{oy}", str(oy))
        live_js += thread_js   # patch 141: after KIT_LIVE_JS (it measures with K._rect), before the beats' js (they may call K.thread)
    if pill_band:   # the lower third fills the rule-5 band y1380-1500 (text centred in it), compact type so it stays inside
        css += (f"\n.l3.pill{{top:{PILL_TOP}px;height:{PILL_BOTTOM - PILL_TOP}px;display:flex;flex-direction:column;justify-content:center;}}"
                ".l3.pill .l3name{font-size:50px;line-height:1.1;}.l3.pill .l3role{font-size:30px;line-height:1.15;}")
    if a.overlay or (motion and not spk):
        stage = ""
    else:
        stage = (f'<div id="whip">{"".join(frames)}<div id="swin"><div id="sfit"><div id="stage"><div id="drift"><div id="punch">'
                 f'<video id="aroll" src="{aroll_src}" data-start="0" '
                 f'data-duration="{cuts["duration"]}" data-track-index="0" muted playsinline></video>{FACE_PROBE}{"".join(behind_html)}</div></div></div></div></div>'
                 f'</div>')
        stage = "".join(under_html) + stage   # patch 125: brand stage UNDER the speaker layer during an animated grow (never #000)
        if tx_under or tx_over:   # patch 127: the outgoing still of a two-shot transition, under (shape reveals) / over the speaker
            stage = "".join(tx_under) + stage + "".join(tx_over)
    grain = '<div class="grain global"></div>' if style.get("grain", 0) and not a.overlay else ""
    # grain that never moves is a dirty screen, not film: every grain layer (global, B-roll, custom .k-grain) jumps to a new
    # offset every 2 frames (15 fps, a fixed seed: the same reel renders the same frames). Transforms only (HyperFrames lint).
    grain_js = ('(function(){const g=document.querySelectorAll(".grain,.k-grain");if(!g.length)return;let s=%d;'
                'const r=()=>(s=(Math.imul(s,1103515245)+12345)&0x7fffffff)/0x7fffffff;'
                'for(let i=0;i<%d;i++){tl.set(g,{x:Math.round((r()-.5)*90),y:Math.round((r()-.5)*90)},+(i/15).toFixed(3));}})();'
                % (int(hash01("grain", *(("take",) if STABLE_SEED else (D,))) * 1e6) + 1, int(D * 15)))   # patch 165: not from the length
    # motion blur (patch 107): the shutter as a fraction of a frame (0.5 = a 180-degree film shutter); 0 / false = off for the whole reel
    # ziad-rules 6 (patch 116): the build's own blur stays light, at most 0.3 (default 0.3) unless the reel sets "allow_blur": true
    shutter = plan.get("motion_blur", style.get("motion_blur", 0.3))
    shutter = 0.0 if shutter in (False, None) else max(0.0, min(1.0, float(shutter)))
    if shutter > 0.3 and not ctx["allow_blur"]:
        warn(f"motion_blur {shutter} is over the 0.3 rule-6 cap: using 0.3")
        shutter = 0.3
    # lint (patch 116): a fromTo on the speaker layers without immediateRender:false paints its from-state from 0 s, on every seek
    # before it (the whip bug: speaker shifted 160 px + blurred for 30 s on Client C / Client G v2 / Client H / Client D)
    _all_js = "\n".join(str(x) for x in js + z_js + tr_js)
    for _m in re.finditer(r'tl\.fromTo\(\s*["\']#(whip|stage|drift|punch|swin|sfit)["\']', _all_js):
        _call = _all_js[_m.start():_all_js.find(");", _m.end()) + 2]
        if "immediateRender:false" not in _call.replace(" ", ""):
            warn(f"LAYER FROMTO: {_call[:110]}... has no immediateRender:false: its from-state shows from 0 s; add it")
    if not ctx["allow_blur"]:   # ziad-rules 6: a custom beat that blurs the speaker's layers / footage (defocus pull, blurred shot behind a card)
        for _m in re.finditer(r'tl\.(?:to|fromTo|set)\(\s*["\']([^"\']*(?:#whip|#stage|#drift|#punch|#swin|video)[^"\']*)["\']', _all_js):
            _call = _all_js[_m.start():_all_js.find(");", _m.end()) + 2]
            if re.search(r'filter\s*:\s*["\'][^"\']*blur\((?!0)', _call):
                warn(f"BLUR ON VIDEO (ziad-rules 6): {_call[:110]}...: no blur on the speaker / footage; dim or scale it instead")
    if brand.get("corners") == "chamfer":  # Locanda element: sharp corners with one 45deg cut
        css += ("\n.chip,.cval,.cap-box,.kw .hl,.ctab{border-radius:0!important;"
                "clip-path:polygon(0 0,calc(100% - 16px) 0,100% 16px,100% 100%,16px 100%,0 calc(100% - 16px));}")
    doc = f"""<!doctype html>
<html lang="ar">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width={W}, height={H}" />
<title>{esc(plan.get('title', 'Locanda reel'))}</title>
<script src="gsap.min.js"></script>
<style>
{css}
</style>
</head>
<body>
<div id="root" data-composition-id="main" data-start="0" data-width="{W}" data-height="{H}" data-duration="{D}">
{stage}
{grain}
{chr(10).join(body)}
{thread_html}
{chr(10).join(cap_html)}
{chr(10).join(tr_html)}
{chr(10).join(au_html)}
</div>
<script>
// closed-form damped springs (heavy / default / snappy / playful): pass as ease, e.g. ease: SP("playful")
const SPP = {{heavy: [0.8, 4.5], default: [0.6, 5.3], snappy: [0.68, 6.5], playful: [0.36, 5.0]}};
function SP(name) {{
  const [z, S] = SPP[name] || SPP.default, w0 = S / z, wd = w0 * Math.sqrt(1 - z * z);
  const x = (p) => 1 - Math.exp(-z * w0 * p) * (Math.cos(wd * p) + (z * w0 / wd) * Math.sin(wd * p));
  const e1 = 1 - x(1);
  return (p) => (p >= 1 ? 1 : x(p) + e1 * p);
}}
const tl = gsap.timeline({{ paused: true }});
const CALM_IN = {str(bool(calm)).lower()}, CALM_MOVE = {str(bool(calm)).lower()};   // patch 121 (reel.json calm_in)
const LAYOUT = {json.dumps(lay_js, separators=(",", ":"))};   // patch 123: per beat face / caption boxes (px), safe area, pill band
{KIT_JS}{plus_js}{live_js}
{chr(10).join(z_js)}
{chr(10).join(js)}
{chr(10).join(cap_js)}
{chr(10).join(tr_js)}
{grain_js}{live_res}
{MB_JS}
window.__mbCount = MB(tl, {FPS}, {shutter});
tl.set({{}}, {{}}, {D});
window.__timelines["main"] = tl;
</script>
</body>
</html>
"""
    # static check (seconds, no render): the same element id twice makes every animation hit BOTH elements (a strip / bubble jumps out of
    # its scene); this was found by eye after several 80 s rebuild rounds
    ids = re.findall(r'<[a-zA-Z][^>]*?\sid="([^"]+)"', doc)
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        warn("duplicate element ids in the composition: " + ", ".join(dup[:12]) + ". Animations hit EVERY element with that id, so something "
             "jumps or flies out of its scene. Make each id unique (prefix it with the scene number) in the scene's html in reel.json.")
    idx_p = os.path.join(outdir, "index.html")
    built_p = os.path.join(P["build"], "hf_overlay_built.html" if a.overlay else "hf_built.html")
    if os.path.exists(idx_p) and os.path.exists(built_p) and open(idx_p, encoding="utf-8").read() != open(built_p, encoding="utf-8").read():
        import time as _t   # Ziad edited the reel in HyperFrames Studio: never overwrite that silently
        bk = os.path.join(P["build"], "studio_backups")
        os.makedirs(bk, exist_ok=True)
        bp = os.path.join(bk, f"index-{_t.strftime('%Y%m%d-%H%M%S')}.html")
        shutil.copy2(idx_p, bp)
        warn(f"hf/index.html was edited by hand or in Studio: saved to {bp} before rebuilding. build.py does NOT carry those edits over, so a fix "
             "made directly in that file is LOST by this build and the problem comes back (that is how a fix gets re-done round after round): "
             "put every fix in reel.json (the scene's html / css), never in hf/index.html. Run `studio.py diff` first if Studio edits must be ported.")
    with open(idx_p, "w", encoding="utf-8") as f:
        f.write(doc)
    with open(built_p, "w", encoding="utf-8") as f:
        f.write(doc)

    st = res["stats"]
    starts = [float(b["t"]) for b in plan.get("beats", [])] + [float(r.split("-")[0]) for r in cap_rows]
    if starts and not a.overlay and min(starts) > 0.1:   # the first frame is the thumbnail and the hook
        warn(f"nothing is written on screen until {min(starts):.2f}s: the first frame should already read "
             "(start the hook text at t=0, fully drawn, not mid-entrance)")
    # Client G 2026-10-12: every scene was a stock prop (folder, phone, magnifier, document, check) on an empty background and Ziad
    # called the motion ideas bad. Props are accents next to a real hero, never the hero of a full scene.
    iconic = []
    for b in plan.get("beats", []):
        props = [str(it["prop"]) for it in (b.get("items") or []) if isinstance(it, dict) and it.get("prop")]
        if b.get("type") == "scene" and props and not any(isinstance(it, dict) and it.get("img") for it in b.get("items") or []):
            iconic.append((b.get("id") or "?", b.get("bg", "gradient") != "none", props))
    # Ziad 2026-10-15: full scenes are written as `custom` beats; a full `scene` template is the Client G pattern
    tmpl = [str(b.get("id") or "?") for b in plan.get("beats", []) if b.get("type") == "scene" and b.get("bg", "gradient") != "none"]
    if tmpl:
        warn(f"TEMPLATE SCENE: {', '.join(tmpl[:8])} {'is a' if len(tmpl) == 1 else 'are'} full scene template(s) (`scene` with a background). "
             "Write each full scene as a `custom` beat for this idea (SKILL.md 'Scenes are written, not filled'); `scene` is for text play over the speaker")
    if any(f for _, f, _ in iconic) or len(iconic) >= 3:
        warn("STOCK ICONS: " + "; ".join(f"{i}{' (FULL scene)' if f else ''}: {', '.join(p)}" for i, f, p in iconic[:8])
             + ". Stock icons read as clip-art (the AI look). Make each scene's hero real material (a cut-out photo, a screenshot, the "
             "product, the speaker's own frame), big typography or data, and keep icons as small accents; never an icon as the hero of a full scene")
    try:
        import intake_check
        cw = intake_check.collage_warning(P)
        if cw:
            warn(cw)
    except Exception as e:  # noqa: BLE001  (a missing helper must not stop the build)
        warn(f"material check skipped: {e}")
    # patch 153 (review 2026-11-10, PLAN B3): two report lines for the board, before any render. PRINTS only: not warnings, nothing in
    # the page, no report file, so check_summary.py never counts them. The amount of motion is a per-reel choice (ziad-rules 2).
    #   HOOK   when the first text is on screen (a caption line, or a beat that is not B-roll) and when the picture first changes
    #   QUIET  the longest stretch with no visible event. Events = beat in / out, shot cuts and punch-ins (seam zooms included), zooms,
    #          the transitions that are built, speaker moves. Captions are not events; a move INSIDE a beat (its own js) is not seen here.
    _ev = []
    for _m in inout:
        _ev += [float(_m["t"]), float(_m["end"])]
    for _t in plan.get("transitions", []) or []:
        _ty = _t.get("type", "flash") if isinstance(_t, dict) else None
        _blurred = _ty in BLUR_TR and not (ctx["allow_blur"] or (isinstance(_t, dict) and _t.get("allow_blur")))   # dropped: a plain cut
        if _ty and isinstance(_t.get("t"), (int, float)) and (_ty in TWO_SHOT or _ty in TR_TYPES) and not _blurred:
            _ev.append(float(_t["t"]))
    if not a.overlay:
        _ev += [float(e_["t"]) for e_ in spk if isinstance(e_, dict) and isinstance(e_.get("t"), (int, float))]
    if has_stage:
        _ev += [float(p_[0]) for p_ in _pts] + [float(x_) for x_ in cuts["seams"]]
        _ev += [float(z_["t"]) for z_ in plan.get("zoom", []) or [] if isinstance(z_, dict) and isinstance(z_.get("t"), (int, float))]
    _ev = sorted({round(x_, 2) for x_ in _ev if 0.05 < x_ < D - 0.05})
    _txt = [float(r_.split("-")[0]) for r_ in cap_rows] + [float(_m["t"]) for _m in inout if _m["typ"] != "broll"]
    _edges = [0.0] + _ev + [round(D, 2)]
    _q0, _q1 = max(zip(_edges, _edges[1:]), key=lambda g_: g_[1] - g_[0])
    hook_line = ("# HOOK: first text " + (f"{max(0.0, min(_txt)):.2f} s" if _txt else "none")
                 + ", first picture change " + (f"{_ev[0]:.2f} s" if _ev else "none"))
    quiet_line = f"# QUIET: longest stretch with no visible event {_q1 - _q0:.1f} s at {_q0:.2f}-{_q1:.2f}"
    V = a.verbose   # default output = problems only, to keep each rebuild cheap to read
    print(f"# REEL {D:.2f}s  style={plan.get('style', 'A')}  mode={'motion' if motion else 'mix' if mix else 'talk'}  captions={'on' if cap_html else 'off'} ({len(cap_html)} lines at y={cap_y})")
    print(hook_line)
    print(quiet_line)
    print("\n# BEATS (edit seconds)")
    print("\n".join(table) or "(none)")
    if V:
        print("\n# LAYOUT (patch 123, per beat: the face envelope after the zooms, the caption lines; CSS vars --face-* --cap-* on #bNN)")
        print("\n".join(lay_rows))
        print("\n# TRUTH CHECK: what is said under each beat (does the scene show THIS?)")
        print("\n".join(tx) or "(no speech under beats)")
    if punch_rows:
        print(f"\n# PUNCH-INS ({len(punch_rows)})" + ("" if V else ": " + ", ".join(r.split()[0] + "s" for r in punch_rows[:14])))
        if V:
            print("\n".join(punch_rows))
    if shot_env and shot_env["rows"]:   # patch 150
        print(f"\n# SHOTS ({len(shot_env['rows'])}; time, word, size, scale, side, where the face centre lands; 05_build/shots_plan.json)")
        print("\n".join(shots_table(shot_env["rows"])))
    rep = S.report() if V else [r for r in S.report() if "!" in r or "~" in r]
    if rep:
        print("\n# ANCHORS (@word -> edit time)" + ("" if V else ": misses and fuzzy matches (~) only"))
        print("\n".join(rep))
    if cap_rows and V:
        print(f"\n# CAPTIONS ({len(cap_rows)} lines, lead {lead:.2f}s, offset {off:+.2f}s): proofread against the audio")
        print("\n".join(cap_rows))
    print(f"\n# SOUND: {st.get('clips', 0)} clips, {st.get('per_sec', 0)}/s overall, scenes {st.get('scene_per_sec', 0)}/s "
          f"(target {st.get('target_scene', '-')}), bare {st.get('bare_per_sec', 0)}/s, by role {st.get('by_role', {})}, bed {st.get('bed', '-')}")
    if V:
        print("\n".join(res["rows"]) or "(none)")
    else:
        print(f"\n(hidden: TRUTH CHECK {len(tx)} rows, CAPTIONS {len(cap_rows)} lines, SOUND rows; run with --verbose to proofread them)")
    # "moved into the platform safe area" is an AUTOMATIC correction, not a problem: one summary line (details with --verbose), so nobody
    # chases 15 harmless lines round after round
    moved = [w for w in WARN if "moved into the platform safe area" in w]
    real = list(WARN) if V else [w for w in WARN if w not in moved]
    print(f"\n# WARNINGS ({len(real)})" + (f" + {len(moved)} auto-moved" if moved and not V else ""))
    print("\n".join("! " + w for w in real) or "none")
    if moved and not V:
        print(f"({len(moved)} item(s) were auto-moved into the platform safe area: harmless, nothing to fix; --verbose lists them; "
              "set bleed:true only on an item that must touch the edge)")
    if DROPPED:
        print(f"!! {len(DROPPED)} beat(s) DROPPED for a missing t anchor (reel.json beat {', '.join(map(str, DROPPED))}): "
              "fix the @word from 02_analysis/words_cut.json and rebuild")
    print(f"\n-> {os.path.join(outdir, 'index.html')}")


# helpers every custom beat can use (they put tweens on the same `tl`, at absolute times): K.pop("#{{ID}}-a", {{T}}+0.2) ...
# K.count (patch 132, CRIT-7): with no "dec" the decimals come from the target (7.5 lands as 7.5, not 8) and a non-integer target
# climbs from 80 % of itself (6.0 -> 7.5), not from 0 (Client I S3: «7.5 counted up from 0»). Any call that passes "dec" or "from"
# (every call in the reels so far) works exactly as before; an integer target with no options is unchanged too.
KIT_JS = """const K = {
  pop:(s,t,o={})=>tl.fromTo(s,{scale:o.from??.2,opacity:0},{scale:1,opacity:1,duration:o.d??.6,ease:SP(o.spring||(CALM_IN?"snappy":"playful")),stagger:o.stagger||0},t),
  rise:(s,t,o={})=>tl.fromTo(s,{y:o.y??110,opacity:0,...(o.blur?{filter:`blur(${o.blur}px)`}:{})},{y:0,opacity:1,...(o.blur?{filter:"blur(0px)"}:{}),duration:o.d??.55,ease:"power4.out",stagger:o.stagger||0},t),
  slam:(s,t,o={})=>tl.fromTo(s,{scale:o.from??2.4,opacity:0},{scale:1,opacity:1,duration:o.d??.32,ease:"expo.out",stagger:o.stagger||0},t),
  drop:(s,t,o={})=>tl.fromTo(s,{y:o.y??-1100},{y:0,duration:o.d??.75,ease:SP("heavy"),stagger:o.stagger||0},t),
  slide:(s,t,o={})=>{const dx=Math.abs(o.x??-1200);if(!(CALM_MOVE&&dx>500))return tl.fromTo(s,{x:o.x??-1200},{x:0,duration:o.d??.5,ease:"power4.out",stagger:o.stagger||0},t);
    const d=o.d??Math.max(.5,.65+.15*Math.min(1,(dx-500)/700)),p=1/(30*d);   // patch 121 distance rule: <= ~160 px in frame 1
    return tl.fromTo(s,{x:o.x??-1200},{x:0,duration:d,ease:dx*(1-Math.pow(1-p,4))<=160?"power3.out":"power2.out",stagger:o.stagger||0},t);},
  arc:(s,t,o={})=>(tl.fromTo(s,{x:o.x??-700},{x:0,duration:o.d??.7,ease:"power3.out",stagger:o.stagger||0},t),tl.fromTo(s,{y:o.y??260},{y:0,duration:(o.d??.7)*.8,ease:"power2.out",stagger:o.stagger||0},t),tl.fromTo(s,{opacity:0},{opacity:1,duration:(o.d??.7)*.3,ease:"none",stagger:o.stagger||0},t)),
  wipe:(s,t,o={})=>tl.fromTo(s,{clipPath:o.from||"inset(0 0 0 100%)"},{clipPath:"inset(0 0 0 0%)",duration:o.d??.5,ease:"power3.inOut"},t),
  words:(s,t,o={})=>tl.fromTo(s+" .w",{y:o.y??70,opacity:0,...(o.blur?{filter:`blur(${o.blur}px)`}:{})},{y:0,opacity:1,...(o.blur?{filter:"blur(0px)"}:{}),duration:o.d??.42,ease:"power4.out",stagger:o.stagger??.09},t),
  draw:(s,t,o={})=>tl.fromTo(s,{strokeDashoffset:1},{strokeDashoffset:0,duration:o.d??.6,ease:"power2.inOut",stagger:o.stagger||0},t),
  shake:(s,t,a=14)=>tl.to(s,{keyframes:[{x:-a,y:a*.4,duration:.035},{x:a*.8,y:-a*.5,duration:.035},{x:-a*.5,y:a*.3,duration:.035},{x:a*.25,y:-a*.15,duration:.035},{x:0,y:0,duration:.05}],ease:"none"},t),
  float:(s,t,d,a=14)=>tl.fromTo(s,{y:0},{y:-a,duration:Math.max(.4,d/2),ease:"sine.inOut",yoyo:true,repeat:1,immediateRender:false},t),
  push:(s,t,d,to=1.08)=>tl.fromTo(s,{scale:1},{scale:to,duration:d,ease:"none",immediateRender:false},t),
  out:(s,t,k="slide")=>(k==="whip"||k==="slide")?tl.to(s,{x:-420,opacity:0,duration:.32,ease:"power3.in"},t-.32):k==="zoom"?tl.to(s,{scale:1.6,opacity:0,duration:.3,ease:"power2.in"},t-.3):tl.to(s,{opacity:0,scale:.92,duration:.28,ease:"power2.in"},t-.28),
  count:(el,t,to,o={})=>{const n=document.querySelector(el),nd=(String(to).split(".")[1]||"").length,auto=o.dec===undefined,dec=auto?nd:o.dec,f0=o.from??(auto&&nd?+(to*.8).toFixed(nd):0),v={v:f0};tl.fromTo(v,{v:f0},{v:to,duration:o.d??1.2,ease:"power2.out",onUpdate:()=>{n.textContent=(o.pre||"")+v.v.toLocaleString("en-US",{minimumFractionDigits:dec,maximumFractionDigits:dec})+(o.suf||"")}},t);},
};"""

# patch 127 (TASTE, opt-in; references/recipes.md "Graphics that live with the video", scene-engine.md K kit). In the page ONLY when a
# beat uses K.carry / K.expand / K.collapse / K.grab / window.__spk or a two-shot transition is built. Each helper puts its tween on
# the timeline at once (empty: the node scan of patch 125 sees the move) and K.resolve() (after every beat, caption and transition,
# before MB) fills it from the page itself: rects in frame px (1080 x 1920) with every parent's scale and the transform origin taken
# out, the target measured at the END of the move (its section shown while measured), again once the fonts are in.
KIT_LIVE_JS = r"""if (window.__spk) window.__spk.at = function (t) {
  let m = this.spk0, r = m === "hidden" ? null : [0, 0, 1080, 1920], rad = 0, mv = false;
  for (const e of this.ev) if (e.t <= t) { m = e.m; r = e.r; rad = e.rad; mv = t < e.t + e.d; }
  return {mode: m, rect: r, r: rad, moving: mv};
};
K._q = [];
K._root = () => document.querySelector("[data-composition-id]") || document.body;
K._seek = (t) => tl.seek(Math.max(0, t), false);
K._el = (s) => typeof s === "string" ? document.querySelector(s) : (s && s.nodeType === 1 ? s : null);
K._show = (el) => { const h = []; for (let a = el; a && a.nodeType === 1; a = a.parentElement) if (getComputedStyle(a).display === "none") { h.push([a, a.style.display]); a.style.display = "block"; } return () => h.forEach(([a, v]) => (a.style.display = v)); };
K._fr = (el) => { const back = K._show(el), R = K._root(), r = el.getBoundingClientRect(), q = R.getBoundingClientRect(), k = q.width / (R.offsetWidth || 1080) || 1; back(); return [(r.left - q.left) / k, (r.top - q.top) / k, r.width / k, r.height / k]; };
K._rad = (el) => (el && parseFloat(getComputedStyle(el).borderTopLeftRadius)) || 0;
K._rect = (to, at) => {
  if (Array.isArray(to)) return to.map(Number);
  if (to === "frame") return [0, 0, 1080, 1920];
  if (to === "speaker") { const s = window.__spk && window.__spk.at(at); if (s && s.rect) return s.rect.slice(); console.warn("K: no speaker window at " + at + " s: the frame is used"); return [0, 0, 1080, 1920]; }
  const e = K._el(to); if (!e) { console.warn("K: target not found: " + to); return null; }
  K._seek(at); return K._fr(e);
};
K._fx = (kind, sel, t, to, o) => {
  const d = o.d ?? (kind === "carry" ? .5 : .55);
  tl.to(sel, {duration: d, ease: o.ease || "power3.inOut", immediateRender: false}, t);
  const tw = tl.recent ? tl.recent() : null;   // the tween itself (tl.to returns the timeline)
  K._q.push({kind, sel, t, to, o, d, tw});
  if (o.handoff && typeof to === "string" && to !== "speaker" && to !== "frame") { tl.set(sel, {opacity: 0}, t + d); tl.set(to, {opacity: 1}, t + d); }
  if (o.fade) tl.to(sel, {opacity: 0, duration: d * .35, ease: "power1.in"}, t + d * .65);
  return tw;
};
// K.carry(sel, t, to, {d, ease, fit: contain|cover|width|height|fill|none, handoff, at}): sel flies onto `to` (selector, "speaker",
//   "frame" or [x, y, w, h] in frame px) and scales to fit it. K.expand(sel, t, {from}): a full layer opens out of `from` by its
//   clip-path (the card becomes the scene); without from, sel itself grows to fill o.to / the frame. K.collapse(sel, t, to = "speaker",
//   {fade, scale}): a full layer closes into `to` by its clip-path (scale: true = it shrinks instead). K.grab(sel, t): a "grab" still of
//   his frame put exactly over the live picture and shown from t.
K.carry = (sel, t, to, o = {}) => K._fx("carry", sel, t, to, o);
K.expand = (sel, t, o = {}) => K._fx(o.from ? "open" : "fill", sel, t, o.from || o.to || "frame", o);
K.collapse = (sel, t, to = "speaker", o = {}) => K._fx(o.scale ? "fill" : "close", sel, t, to, o);
K.grab = (sel, t, o = {}) => { const el = K._el(sel); if (!el) { console.warn("K.grab: not found " + sel); return; } t = t ?? +el.dataset.t; tl.set(el, {opacity: 1}, t); K._q.push({kind: "grab", sel, t, o, el}); };
K._one = (q) => {
  if (q.kind === "ghost") {   // the still of the outgoing frame gets the camera of that moment
    K._seek(q.t - .0005);
    [["#stage", "st"], ["#drift", "dr"], ["#punch", "pu"]].forEach(([s, c]) => { const src = document.querySelector(s); if (!src) return;
      const v = {}; ["x", "y", "scaleX", "scaleY", "rotation"].forEach((p) => (v[p] = gsap.getProperty(src, p)));
      document.querySelectorAll("#" + q.id + " .txg-" + c).forEach((g) => gsap.set(g, v)); });
    return;
  }
  const el = q.el || K._el(q.sel);
  if (!el) { console.warn("K." + q.kind + ": not found " + q.sel); return; }
  if (q.kind === "grab") {   // his frame of that moment, cut to the box, put exactly over the live picture
    const b = (el.dataset.box || "").split(",").map(Number), v = document.getElementById("aroll");
    K._seek(q.t - .0005);
    let r = (el.dataset.scr || "").split(",").map(Number);
    if (v) { const A = K._fr(v), s = A[2] / (v.offsetWidth || 1080); r = [A[0] + b[0] * s, A[1] + b[1] * s, b[2] * s, b[3] * s]; }
    const back = K._show(el), P = el.offsetParent || el.parentElement, Q = K._fr(P), k = Q[2] / (P.offsetWidth || 1080) || 1; back();
    Object.assign(el.style, {left: (r[0] - Q[0]) / k + "px", top: (r[1] - Q[1]) / k + "px", width: r[2] / k + "px", height: r[3] / k + "px"});
    return;
  }
  const at = q.o.at ?? (q.kind === "open" ? q.t : q.t + q.d), T = K._rect(q.to, at), tw = q.tw;   // open: the rect it opens out of, at the start
  if (!T || !tw || !tw.targets) return;
  K._seek(q.t - .0005);
  const C = K._fr(el);
  if (q.kind === "open" || q.kind === "close") {   // a full layer's clip-path opens out of / closes into the rect: no scaling, text stays sharp
    const kx = C[2] / (el.offsetWidth || 1080) || 1, ky = C[3] / (el.offsetHeight || 1920) || 1;
    const rr = q.o.r ?? (q.to === "speaker" ? ((window.__spk && window.__spk.at(at).r) || 0) : K._rad(K._el(q.to)));
    // the clip is inset(sum of var(--kcN) * this op's box) on the element: GSAP's own clip-path string tween stood still (the browser
    // writes "inset(0px 0px 0px 0px round 0px)" as "inset(0px)", other number count; measured on the client-a test page), a number per op
    // tweens on every seek; an expand then a collapse on one element add up (they never run at the same time)
    const v = [(T[1] - C[1]) / ky, (C[0] + C[2] - T[0] - T[2]) / kx, (C[1] + C[3] - T[1] - T[3]) / ky, (T[0] - C[0]) / kx, +rr || 0];
    el._kc = el._kc || [];
    if (q.ci == null) q.ci = el._kc.push(v) - 1; else el._kc[q.ci] = v;
    const nm = "--kc" + q.ci, sum = (j) => "calc(" + el._kc.map((w, n) => `var(--kc${n}) * ${w[j].toFixed(2)}px`).join(" + ") + ")";
    el.style.clipPath = `inset(${sum(0)} ${sum(1)} ${sum(2)} ${sum(3)} round ${sum(4)})`;
    const a0 = q.kind === "open" ? 1 : 0;
    gsap.set(el, {[nm]: a0});
    tw.vars.startAt = {[nm]: a0};
    tw.vars[nm] = 1 - a0;
  } else {   // the centre onto the target's centre, scaled to fit; the parent's scale and the transform origin taken out
    const sx0 = +gsap.getProperty(el, "scaleX"), sy0 = +gsap.getProperty(el, "scaleY"), x0 = +gsap.getProperty(el, "x"), y0 = +gsap.getProperty(el, "y");
    const W0 = el.offsetWidth, H0 = el.offsetHeight;
    if (!W0 || !H0) { console.warn("K." + q.kind + ": " + q.sel + " has no box (inline or svg): use a div / img"); return; }
    const fit = q.o.fit || (q.kind === "carry" ? "contain" : "fill");
    let fx = T[2] / Math.max(.001, C[2]), fy = T[3] / Math.max(.001, C[3]);
    if (fit === "contain") fx = fy = Math.min(fx, fy); else if (fit === "cover") fx = fy = Math.max(fx, fy);
    else if (fit === "width") fy = fx; else if (fit === "height") fx = fy; else if (fit === "none") fx = fy = 1;
    const kx = C[2] / (W0 * Math.abs(sx0 || 1)), ky = C[3] / (H0 * Math.abs(sy0 || 1));
    const org = getComputedStyle(el).transformOrigin.split(" ").map(parseFloat), cx = W0 / 2 - (org[0] || 0), cy = H0 / 2 - (org[1] || 0);
    const sx1 = sx0 * fx, sy1 = sy0 * fy;
    const x1 = x0 + (T[0] + T[2] / 2 - C[0] - C[2] / 2) / kx - (sx1 - sx0) * cx, y1 = y0 + (T[1] + T[3] / 2 - C[1] - C[3] / 2) / ky - (sy1 - sy0) * cy;
    tw.vars.startAt = {x: x0, y: y0, scaleX: sx0, scaleY: sy0};
    Object.assign(tw.vars, {x: +x1.toFixed(2), y: +y1.toFixed(2), scaleX: +sx1.toFixed(4), scaleY: +sy1.toFixed(4)});
    if (el.closest("[data-nomb]") || el.matches("video,.k-grab") || el.querySelector("video")) tw.vars.motionBlur = false;   // ziad-rules 6
  }
  tw.invalidate();
  tl.getTweensOf(el).forEach((w) => { if (w !== tw && !w.vars.startAt && !w.vars.runBackwards && w.startTime() >= q.t) w.invalidate(); });
};
K.resolve = () => {
  if (!K._q.length) return;
  const run = () => { const cur = tl.time(); K._q.forEach(K._one); K._seek(cur); };
  run();
  if (document.fonts && document.fonts.status !== "loaded") document.fonts.ready.then(run);   // text boxes again with the real fonts
};
// two-shot section transitions (reel.json "transitions", "two_shot": true): #ID = the still of the last outgoing frame
function TX2(id, t, d, kind, o) {   // HyperFrames lint reads every branch of this function at once and lists 'GSAP tweens overlap
  // on #whip for clipPath' at each two-shot: expected (only one branch runs), like nested_structure
  const g = "#" + id, W = 1080, H = 1920, e = o.ease || "power3.inOut", nb = {motionBlur: false, immediateRender: false};
  const dv = {left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1]}[o.dir] || [-1, 0];   // the side the new shot comes from
  K._q.push({kind: "ghost", id, t});
  tl.set(g, {opacity: 1}, t);
  tl.set(g, {opacity: 0}, t + o.span);
  if (kind === "push") {
    tl.fromTo("#whip", {x: dv[0] * W, y: dv[1] * H}, {x: 0, y: 0, duration: d, ease: e, ...nb}, t);
    tl.fromTo(g, {x: 0, y: 0}, {x: -dv[0] * W, y: -dv[1] * H, duration: d, ease: e, ...nb}, t);
  } else if (kind === "wipe") {
    const c0 = {left: "inset(0% 100% 0% 0%)", right: "inset(0% 0% 0% 100%)", up: "inset(0% 0% 100% 0%)", down: "inset(100% 0% 0% 0%)"}[o.dir] || "inset(0% 100% 0% 0%)";
    tl.fromTo("#whip", {clipPath: c0}, {clipPath: "inset(0% 0% 0% 0%)", duration: d, ease: e, ...nb}, t);
    tl.set("#whip", {clipPath: "none"}, t + d);
    if (o.edge) tl.fromTo(g + "-e", dv[1] ? {y: dv[1] < 0 ? 0 : H} : {x: dv[0] < 0 ? 0 : W}, {...(dv[1] ? {y: dv[1] < 0 ? H : 0} : {x: dv[0] < 0 ? W : 0}), duration: d, ease: e, immediateRender: false}, t);
  } else if (kind === "iris" || kind === "diamond") {
    const [cx, cy] = o.at, R = 4 + Math.ceil(Math.max(...[[0, 0], [W, 0], [0, H], [W, H]].map(([a, b]) => kind === "iris" ? Math.hypot(a - cx, b - cy) : Math.abs(a - cx) + Math.abs(b - cy))));
    const sh = (r) => kind === "iris" ? `circle(${r}px at ${cx}px ${cy}px)` : `polygon(${cx}px ${cy - r}px, ${cx + r}px ${cy}px, ${cx}px ${cy + r}px, ${cx - r}px ${cy}px)`;
    tl.fromTo("#whip", {clipPath: sh(0)}, {clipPath: sh(R), duration: d, ease: o.ease || "power2.inOut", ...nb}, t);
    tl.set("#whip", {clipPath: "none"}, t + d);
  } else if (kind === "bars" || kind === "split") {
    for (let i = 0; i < o.n; i++) {
      const sg = kind === "split" ? (i ? 1 : -1) : (i % 2 ? 1 : -1), p = o.axis === "x" ? {x: sg * W} : {y: sg * H};
      tl.fromTo(g + "-s" + i, {x: 0, y: 0}, {...p, duration: o.each, ease: o.ease || (kind === "split" ? "power3.inOut" : "power3.in"), ...nb}, t + i * o.stag);
    }
  } else if (kind === "zoom") {   // zoom-through: into his face on the old shot, out of it on the new one
    const org = o.at[0] + "px " + o.at[1] + "px";
    // the old shot rushes in (power2.in), the cut sits at the fastest frame, the new shot lands out of the same point (power2.out):
    // no crossfade (a double exposure read as a dissolve on the client-a test)
    tl.fromTo(g, {scale: 1, transformOrigin: org}, {scale: o.to || 1.8, duration: d * .5, ease: "power2.in", ...nb}, t);
    tl.set(g, {opacity: 0}, t + d * .5);
    tl.fromTo("#whip", {scale: o.from || 1.25, transformOrigin: org}, {scale: 1, duration: d * .5, ease: "power2.out", ...nb}, t + d * .5);
    tl.set("#whip", {transformOrigin: "50% 50%"}, t + d);
  }
}"""

# patches 143-146 (opt-in kit, from the prompt-motion study): in the page ONLY when a beat's js calls one of them (every other reel builds
# byte-identical). All of them build their DOM once at load (no callbacks except K.odometer's none) and put plain tweens on `tl`.
# K.mark(sel, t, {as: underline|circle|strike|highlight|arrow, d, color, sw, pad, note, replace, from: [dx, dy], dir: "ltr"}) (143)
# K.stack(sel, times, {dim: .4, keep: 3, gap}) (144) · K.odometer(sel, t, {to, d, pad, turns, drive: [[sel, {prop: v}], ...]}) (145)
# K.verb(sel, t, fall|grow|break|fast|heavy|fly|in|out, {d}) and K.burst(sel, t, {each: .18, colors: [...], hold}) (146)
PLUS_JS = r"""K._ns = "http://www.w3.org/2000/svg";
K._box = (el, pad) => ({x: el.offsetLeft - pad, y: el.offsetTop - pad, w: el.offsetWidth + 2 * pad, h: el.offsetHeight + 2 * pad});
K._svg = (el, b, cls) => { const s = document.createElementNS(K._ns, "svg"); s.setAttribute("class", "k-mark " + (cls || "")); s.setAttribute("viewBox", `0 0 ${b.w} ${b.h}`);
  Object.assign(s.style, {position: "absolute", left: b.x + "px", top: b.y + "px", width: b.w + "px", height: b.h + "px", overflow: "visible", pointerEvents: "none"}); el.parentNode.appendChild(s); return s; };
K._path = (s, d, o) => { const p = document.createElementNS(K._ns, "path"); p.setAttribute("d", d); p.setAttribute("pathLength", "1");
  Object.assign(p.style, {fill: "none", stroke: o.color || "var(--accent)", strokeWidth: (o.sw || 9) + "px", strokeLinecap: "round", strokeLinejoin: "round", strokeDasharray: "1", strokeDashoffset: "1"}); s.appendChild(p); return p; };
// 143: hand-made marks, drawn from the reading start (Arabic: right -> left), a pen ease (fast middle, slow end); objects only overshoot
K.mark = (sel, t, o = {}) => {
  const el = document.querySelector(sel); if (!el) { console.warn("K.mark: not found " + sel); return; }
  const k = o.as || "underline", d = o.d ?? (k === "circle" ? .6 : k === "highlight" ? .45 : .45), ltr = o.dir === "ltr", pad = o.pad ?? (k === "circle" ? 26 : 8);
  if (k === "highlight") {   // a marker block wiping in behind the words (inserted before them, so it sits under them)
    const h = document.createElement("i"), b = K._box(el, 0);
    Object.assign(h.style, {position: "absolute", left: b.x - 10 + "px", top: b.y + b.h * .18 + "px", width: b.w + 20 + "px", height: b.h * .72 + "px",
      background: o.color || "var(--accent)", opacity: o.alpha ?? .9, borderRadius: "6px", transform: "skewX(-6deg)", transformOrigin: ltr ? "0% 50%" : "100% 50%", pointerEvents: "none"});
    el.parentNode.insertBefore(h, el); if (getComputedStyle(el).position === "static") el.style.position = "relative";
    tl.set(h, {scaleX: 0}, 0);
    return tl.fromTo(h, {scaleX: 0}, {scaleX: 1, duration: d, ease: "power2.inOut", immediateRender: false}, t);
  }
  const b = K._box(el, pad), s = K._svg(el, b, k), W = b.w, H = b.h, j = (n) => (Math.sin(n * 12.9898 + W) * 43758.5453 % 1) * 6;   // a fixed wobble
  let dd;
  if (k === "underline") { const y = H - pad + 6; dd = `M ${W - pad} ${y + j(1)} C ${W * .66} ${y + 7 + j(2)}, ${W * .33} ${y - 5 + j(3)}, ${pad} ${y + 2 + j(4)}`; }
  else if (k === "circle") { const cx = W / 2, cy = H / 2, rx = W / 2, ry = H / 2, pts = [];
    for (let i = 0; i <= 26; i++) { const a = -Math.PI / 2.6 - i / 26 * Math.PI * 2.18, w = 1 + .05 * Math.sin(i * 1.7); pts.push(`${(cx + Math.cos(a) * rx * w).toFixed(1)} ${(cy + Math.sin(a) * ry * w).toFixed(1)}`); }
    dd = "M " + pts.join(" L "); }
  else if (k === "strike") { const m = H / 2; dd = `M ${W - pad} ${m - 10} L ${pad + 10} ${m - 4} L ${W - pad - 20} ${m + 4} L ${pad} ${m + 12}`; }
  else if (k === "arrow") { const f = o.from || [W * .6, -160], tx = ltr ? pad : W - pad, ty = pad;
    dd = `M ${tx + f[0]} ${ty + f[1]} Q ${tx + f[0] * .2} ${ty + f[1] * .9}, ${tx} ${ty}`; }
  if (ltr && k !== "arrow") s.style.transform = "scaleX(-1)";
  const p = K._path(s, dd, o);
  tl.fromTo(p, {strokeDashoffset: 1}, {strokeDashoffset: 0, duration: d, ease: "power2.inOut", immediateRender: false}, t);
  if (k === "arrow") {   // the head after the line, then the note at the tail
    const tx = ltr ? pad : W - pad, hd = K._path(s, `M ${tx + 30} ${pad - 22} L ${tx} ${pad} L ${tx + 32} ${pad + 14}`, o);
    tl.fromTo(hd, {strokeDashoffset: 1}, {strokeDashoffset: 0, duration: .18, ease: "power2.out", immediateRender: false}, t + d);
  }
  if (o.note || o.replace) {   // a note at the arrow's tail / a sticker slapped under a struck word
    const n = document.createElement("div"), f = o.from || [W * .6, -160];
    n.className = "k-note"; n.textContent = o.note || o.replace;
    Object.assign(n.style, {position: "absolute", whiteSpace: "nowrap", pointerEvents: "none", font: o.font || "800 54px var(--font-display, inherit)",
      color: o.replace ? (o.ink || "#fff") : (o.color || "var(--accent)"), direction: ltr ? "ltr" : "rtl"});
    if (o.replace) Object.assign(n.style, {background: o.color || "var(--accent)", padding: "10px 26px", borderRadius: "10px", boxShadow: "0 12px 30px rgba(0,0,0,.3)"});
    el.parentNode.appendChild(n);
    const nx = o.replace ? b.x + W / 2 - n.offsetWidth / 2 : b.x + (ltr ? pad : W - pad) + f[0] - n.offsetWidth / 2, ny = o.replace ? b.y + H + 6 : b.y + pad + f[1] - n.offsetHeight - 8;
    Object.assign(n.style, {left: nx + "px", top: ny + "px"});
    tl.set(n, {opacity: 0}, 0);
    if (o.replace) tl.fromTo(n, {scale: 1.35, rotation: -14, opacity: 0}, {scale: 1, rotation: -5, opacity: 1, duration: .22, ease: "back.out(1.4)", immediateRender: false}, t + d + .05);
    else tl.fromTo(n, {opacity: 0, y: 14}, {opacity: 1, y: 0, duration: .3, ease: "power3.out", immediateRender: false}, t + d + .12);
  }
};
// 144: lines stack; each new one lands where the first stood, the older ones step up, dim and shrink a little; the oldest past `keep` leaves
K.stack = (sel, times, o = {}) => {
  const L = [...document.querySelectorAll(sel)]; if (!L.length) { console.warn("K.stack: not found " + sel); return; }
  const box = L[0].parentNode, dim = o.dim ?? .4, keep = o.keep ?? 3, org = o.dir === "ltr" ? "0% 50%" : "100% 50%";
  L.forEach((l) => tl.set(l, {opacity: 0, transformOrigin: org}, 0));
  const st = L.map(() => ({opacity: 1, scale: 1, y: 0})), so = {immediateRender: false};   // every move is a fromTo from the last state
  let up = 0;
  L.forEach((l, i) => {
    const t = times[i] ?? (times[times.length - 1] + (i - times.length + 1) * .9); if (t == null) return;
    if (i) { const u0 = up; up += L[i].offsetTop - L[i - 1].offsetTop;
      tl.fromTo(box, {y: -u0}, {y: -up, duration: .38, ease: "power3.out", ...so}, t); }
    tl.fromTo(l, {opacity: 0, y: 46}, {opacity: 1, y: 0, duration: .38, ease: "power3.out", ...so}, t);
    for (let j = 0; j < i; j++) {
      if (st[j].opacity === 0) continue;
      const nx = i - j >= keep ? {opacity: 0, scale: st[j].scale, y: -30} : {opacity: Math.max(.15, dim - (i - j - 1) * .12), scale: .96 - (i - j - 1) * .03, y: 0};
      tl.fromTo(L[j], {...st[j]}, {...nx, duration: nx.opacity ? .35 : .25, ease: nx.opacity ? "power3.out" : "power3.in", ...so}, t);
      st[j] = nx;
    }
  });
};
// 145: digit reels; the low digits spin more turns (they smear under motion blur), the high ones tick; dim leading zeros (pad)
K.odometer = (sel, t, o = {}) => {
  const el = document.querySelector(sel); if (!el) { console.warn("K.odometer: not found " + sel); return; }
  const str = String(o.to ?? el.textContent.trim()).padStart((String(o.to ?? "").length) + (o.pad || 0), "0"), d = o.d ?? 1.4, nd = str.replace(/\D/g, "").length;
  el.textContent = ""; el.style.direction = "ltr"; el.style.display = el.style.display || "inline-block"; el.style.whiteSpace = "nowrap";
  let di = 0, lead = true;
  [...str].forEach((ch) => {
    if (!/\d/.test(ch)) { const s = document.createElement("span"); s.textContent = ch; el.appendChild(s); return; }
    // Client I test 2026-11-07: 2-3 turns per digit flashed wrong prices (4.0, 2.7 ...) and read as a slot machine: only the last digit
    // makes one extra turn by default; cells are 1.15em so tall glyphs are not cut in half
    const pos = nd - 1 - di++, v = +ch, turns = o.turns ?? (pos === 0 ? 1 : 0), N = turns * 10 + v + 1, ch_ = o.cell || "1.15em";
    const w = document.createElement("span"), r = document.createElement("span");
    Object.assign(w.style, {display: "inline-block", height: ch_, lineHeight: ch_, overflow: "hidden", verticalAlign: "bottom"});
    r.style.display = "block"; r.innerHTML = Array.from({length: N}, (_, i) => `<span style="display:block;height:${ch_}">${i % 10}</span>`).join("");
    w.appendChild(r); el.appendChild(w);
    if (lead && v === 0 && di < nd) w.style.opacity = o.dimLead ?? .3; else lead = false;
    tl.fromTo(r, {yPercent: 0}, {yPercent: -(N - 1) / N * 100, duration: d * (1 - pos * .04), ease: "power3.out", immediateRender: false}, t);
  });
  (o.drive || []).forEach(([s2, to2]) => tl.to(s2, {...to2, duration: d, ease: "power3.out", immediateRender: false}, t));   // one value, one ease, many things
};
// 146: the word does what it says. Reading text: these are deliberate moves, not the calm default (motion-craft 5).
K.verb = (sel, t, kind, o = {}) => {
  const d = o.d ?? .5, so = {immediateRender: false}, si = {};   // entrances render their from-state at once (hidden before t), like K.pop
  if (kind === "fall") { tl.fromTo(sel, {y: -460, opacity: 0}, {y: 0, opacity: 1, duration: d * .9, ease: "power2.in", ...si}, t);
    tl.fromTo(sel, {scaleY: .82, scaleX: 1.1, transformOrigin: "50% 100%"}, {scaleY: 1, scaleX: 1, duration: .34, ease: SP("snappy"), ...so}, t + d * .9); }
  else if (kind === "grow") { tl.fromTo(sel, {scale: .35, opacity: 0}, {scale: 1.16, opacity: 1, duration: d * .7, ease: "power3.out", ...si}, t);
    tl.to(sel, {scale: 1, duration: d * .6, ease: "power2.inOut", ...so}, t + d * .7); }
  else if (kind === "fast") tl.fromTo(sel, {x: o.x ?? 640, scaleX: 1.6, skewX: -18, opacity: 0}, {x: 0, scaleX: 1, skewX: 0, opacity: 1, duration: d * .7, ease: "expo.out", ...si}, t);
  else if (kind === "heavy") { tl.fromTo(sel, {y: -180, opacity: 0}, {y: 0, opacity: 1, duration: d * .8, ease: "power3.in", ...si}, t);
    tl.fromTo(sel, {scaleY: .74, scaleX: 1.14, transformOrigin: "50% 100%"}, {scaleY: 1, scaleX: 1, duration: .45, ease: SP("heavy"), ...so}, t + d * .8);
    if (o.shake !== false) K.shake(o.shakeSel || sel, t + d * .8, 10); }
  else if (kind === "fly") tl.to(sel, {keyframes: [{y: 24, duration: d * .25, ease: "power2.out"}, {x: o.x ?? -260, y: -620, rotation: -14, opacity: 0, duration: d, ease: "power2.in"}], ...so}, t);
  else if (kind === "in") tl.fromTo(sel, {x: o.x ?? 320, opacity: 0}, {x: 0, opacity: 1, duration: d, ease: "power4.out", ...si}, t);
  else if (kind === "out") tl.to(sel, {x: o.x ?? -320, opacity: 0, duration: d * .6, ease: "power3.in", ...so}, t);
  else if (kind === "break") {   // two halves of the same word split apart and stay offset
    const el = document.querySelector(sel); if (!el) return;
    const mk = (top) => { const c = el.cloneNode(true); c.removeAttribute("id"); Object.assign(c.style, {position: "absolute", left: el.offsetLeft + "px", top: el.offsetTop + "px", width: el.offsetWidth + "px", margin: 0, clipPath: top ? "inset(0 0 52% 0)" : "inset(48% 0 0 0)", opacity: 0}); el.parentNode.appendChild(c); return c; };
    const a = mk(true), c = mk(false);
    tl.set(el, {opacity: 0}, t); tl.set([a, c], {opacity: 1}, t);
    tl.fromTo(a, {x: 0, y: 0, rotation: 0}, {x: -26, y: -14, rotation: -3, duration: .4, ease: "expo.out", ...so}, t);
    tl.fromTo(c, {x: 0, y: 0, rotation: 0}, {x: 22, y: 12, rotation: 2.5, duration: .4, ease: "expo.out", ...so}, t);
  } else console.warn("K.verb: unknown kind " + kind);
};
// 146: the drum fill before the CTA: one child at a time, a full-frame colour flip on each, then a hard calm on the last one
K.burst = (sel, t, o = {}) => {
  const box = document.querySelector(sel); if (!box) { console.warn("K.burst: not found " + sel); return; }
  const C = [...box.children], each = o.each ?? .18, cols = o.colors || ["var(--accent)", "var(--bg2)", "var(--ink)", "var(--pop)"];
  C.forEach((c) => tl.set(c, {opacity: 0}, 0));
  C.forEach((c, i) => { const ti = t + i * each;
    tl.set(c, {opacity: 1}, ti); if (i < C.length - 1) tl.set(c, {opacity: 0}, ti + each);
    if (o.flip !== false) tl.set(box, {backgroundColor: cols[i % cols.length]}, ti); });
};"""

# patch 141 (opt-in, reel.json top-level "thread"): ONE brand shape alive across the graphics beats. Each step (a beat's "thread" or
# K.thread(t, {...}) in custom js) moves it to a target and turns it into something there; K.resolve() measures the targets (frame px,
# at the END of the move) and fills the tweens in order, each starting exactly where the last one ended (any seek order renders the
# same frame). Kinds ("as"): dot (default) · line (an underline drawn from the reading start: RTL right -> left, "dir": "ltr" for
# Latin) · ring (outline circle around the target) · outline (outline box) · box (filled box, the target's radius) · logo (grows,
# then the client's logo takes over) · park (a dot in the park spot) · hide (shrinks to nothing where it is).
# Options: to (selector / "frame" / [x, y, w, h] or [x, y] frame px; none = where it is), d (0.6), anchor (center | right | left |
# top | bottom, for dot), dx / dy, size, w, gap (line under the target, 14 px), r (box radius), ease / yease / sease.
THREAD_JS = r"""K._th = [];
K.thread = (t, o = {}) => {
  const b = "#thread-b", d = +(o.d ?? .6), kind = o.as || "dot", nb = (x) => (tl.to(b, {duration: x, immediateRender: false}, t), tl.recent());
  const d1 = kind === "line" ? d * .45 : d;   // a line: travel first, then grow (two tweens never animate one property at once)
  const s = {t: +t, d, o, kind, X: nb(d1), Y: nb(d1 * .9), S: nb(d1), B: nb(d1 * .3)};   // B: the fill colour, quick (a dot -> ring never passes a grey disc)
  if (kind === "line") s.L = (tl.to(b, {duration: d * .55, immediateRender: false}, t + d * .45), tl.recent());
  if (kind === "dot" || kind === "park") s.Q = (tl.to(b, {duration: .24, immediateRender: false}, t + d), tl.recent());
  K._th.push(s);
};
K._thRun = () => {
  if (!K._th.length) return;
  const cfg = K._thcfg, b = document.getElementById("thread-b"), lg = document.getElementById("thread-logo");
  if (!b) return;
  const cur = tl.time(), C = getComputedStyle(b).getPropertyValue("--thc").trim() || "#fff", CLR = "rgba(0,0,0,0)";
  const pk = cfg.park, sz = cfg.size;
  let p = {x: pk[0], y: pk[1], width: 0, height: 0, borderRadius: 0, borderWidth: 0, backgroundColor: C}, logoOn = false;
  if (!K._th0) { K._th0 = 1; tl.set(b, {xPercent: -50, yPercent: -50, ...p, opacity: 1}, 0); if (lg) tl.set(lg, {opacity: 0}, 0); }
  const fill = (tw, from, to, ease) => { if (!tw) return; tw.vars.startAt = from; Object.assign(tw.vars, to, {ease}); tw.invalidate(); };
  // holds: between two steps a still tween holds the whole state, so ANY seek (backwards too, before the first step) renders it
  (K._thH || []).forEach((h) => h.kill()); K._thH = [];
  const hold = (q, t0, t1) => { q = {...q, scaleX: 1, scaleY: 1}; if (t1 - t0 > .01) { tl.fromTo(b, {...q}, {...q, duration: t1 - t0, ease: "none", immediateRender: false, motionBlur: false}, t0); K._thH.push(tl.recent()); } };
  let tEnd = 0;
  K._th.sort((a, c) => a.t - c.t).forEach((s) => {
    hold(p, tEnd, s.t);
    const o = s.o, at = s.t + s.d;
    let T = o.to == null ? null : (Array.isArray(o.to) && o.to.length === 2 ? [+o.to[0], +o.to[1], 0, 0] : K._rect(o.to, at));
    if (T && typeof o.to === "string" && !(T[2] > 1 && T[3] > 1)) console.warn("K.thread @" + s.t + ": " + o.to + " has no box at " + at + " s (hidden / empty?)");
    if (!T) T = [p.x - p.width / 2, p.y - p.height / 2, p.width, p.height];
    const cx = T[0] + T[2] / 2, cy = T[1] + T[3] / 2, k = s.kind, n = {...p, borderWidth: 0, backgroundColor: C};
    let ax = cx, ay = cy;
    const an = o.anchor || "center";
    if (an === "right") ax = T[0] + T[2]; else if (an === "left") ax = T[0]; else if (an === "top") ay = T[1]; else if (an === "bottom") ay = T[1] + T[3];
    ax += +(o.dx || 0); ay += +(o.dy || 0);
    if (k === "dot" || k === "park" || k === "logo") {
      const w = +(o.size ?? (k === "logo" ? Math.min(T[2], T[3]) * .5 : sz));
      Object.assign(n, k === "park" ? {x: pk[0], y: pk[1]} : {x: ax, y: ay}, {width: w, height: w, borderRadius: w / 2});
    } else if (k === "line") {
      const th = cfg.line, w = +(o.w ?? T[2]), ltr = o.dir === "ltr", y = (o.anchor === "top" ? T[1] - (o.gap ?? 14) - th / 2 : T[1] + T[3] + (o.gap ?? 14) + th / 2) + +(o.dy || 0);
      const x0 = ltr ? cx - w / 2 + th / 2 : cx + w / 2 - th / 2;   // the reading start: right end in Arabic
      Object.assign(n, {x: x0, y, width: th, height: th, borderRadius: th / 2});
      s.n2 = {x: cx + +(o.dx || 0), width: w};
    } else if (k === "ring") {
      const w = +(o.size ?? Math.max(T[2], T[3]) * 1.18);
      Object.assign(n, {x: cx, y: cy, width: w, height: w, borderRadius: w / 2, borderWidth: cfg.ring, backgroundColor: CLR});
    } else if (k === "outline" || k === "box") {
      const pad = +(o.pad ?? (k === "outline" ? 18 : 0)), rr = o.r ?? (typeof o.to === "string" ? K._rad(K._el(o.to)) + pad : 0);
      Object.assign(n, {x: cx, y: cy, width: T[2] + pad * 2, height: T[3] + pad * 2, borderRadius: rr});
      if (k === "outline") Object.assign(n, {borderWidth: cfg.ring, backgroundColor: CLR});
    } else if (k === "hide") {
      Object.assign(n, {width: 0, height: 0, borderRadius: 0});
    }
    const from = {...p};
    if (p.width === 0 && k !== "hide" && o.from !== "park") { from.x = n.x; from.y = n.y; }   // hidden: it is born at its target
    fill(s.X, {x: from.x}, {x: n.x}, o.ease || "power3.inOut");
    fill(s.Y, {y: from.y}, {y: n.y}, o.yease || "power2.inOut");   // other ease on y: the path bends (motion-craft 4)
    const sv = (q) => ({width: q.width, height: q.height, borderRadius: q.borderRadius, borderWidth: q.borderWidth});
    // filled <-> outline without a grey see-through disc: a filled shape = an outline whose border is half its size, so the border
    // opens (dot -> ring) or closes (ring -> box) while the fill stays clear; the hold after it shows the same picture filled
    let nS = n;
    if (n.backgroundColor === CLR && from.backgroundColor !== CLR) { from.borderWidth = Math.min(from.width, from.height) / 2; from.backgroundColor = CLR; }
    else if (n.backgroundColor !== CLR && from.backgroundColor === CLR) nS = {...n, borderWidth: Math.min(n.width, n.height) / 2, backgroundColor: CLR};
    fill(s.S, sv(from), sv(nS), o.sease || "power3.inOut");
    fill(s.B, {backgroundColor: from.backgroundColor}, {backgroundColor: nS.backgroundColor}, "power1.out");
    if (logoOn) { tl.set(b, {opacity: 1}, s.t); if (lg) tl.set(lg, {opacity: 0}, s.t); logoOn = false; }
    if (s.L) {   // the underline grows from its reading start (both on one ease: that end stays put)
      fill(s.L, {x: n.x, width: n.width}, {x: s.n2.x, width: s.n2.width}, "power3.out");   // a pen draw (expo.out read as a snap on the render)
      n.x = s.n2.x; n.width = s.n2.width;
    }
    if (s.Q) {   // a small landing squash on a real move (objects only, motion-craft 4)
      const far = Math.hypot(n.x - from.x, n.y - from.y) > 160 && from.width > 0;
      fill(s.Q, {scaleX: far ? 1.12 : 1, scaleY: far ? .88 : 1}, {scaleX: 1, scaleY: 1}, SP("snappy"));
    }
    if (k === "logo" && lg && !s.LG) {
      const box = o.size ? [cx - o.size, cy - o.size / 2, o.size * 2, o.size] : T;
      Object.assign(lg.style, {left: box[0] + "px", top: box[1] + "px", width: box[2] + "px", height: box[3] + "px"});
      tl.fromTo(lg, {opacity: 0, scale: .82}, {opacity: 1, scale: 1, duration: s.d * .45, ease: "power3.out", immediateRender: false}, s.t + s.d * .6);
      tl.to(b, {opacity: 0, duration: s.d * .3, ease: "power1.in", immediateRender: false}, s.t + s.d * .65);
      s.LG = 1;
    }
    if (k === "logo") logoOn = true;
    p = n; tEnd = s.t + s.d + (s.Q ? .24 : 0);   // the hold starts after the landing squash (scale is held too)
  });
  hold(p, tEnd, cfg.D);
  K._seek(cfg.D); K._seek(cur);   // every thread tween initialised forward, then rewound in order: a first frame never shows a measuring leftover
};
{ const r0 = K.resolve; K.resolve = () => { r0(); K._thRun(); if (document.fonts && document.fonts.status !== "loaded") document.fonts.ready.then(K._thRun); }; }"""

LIVE_CSS = """.txg{position:absolute;inset:0;overflow:hidden;opacity:0;pointer-events:none;}
.txg-st,.txg-dr,.txg-pu{position:absolute;inset:0;transform-origin:{ox}% {oy}%;}
.txs{position:absolute;inset:0;overflow:hidden;}
.txe{position:absolute;top:0;left:-7px;width:14px;height:100%;background:var(--accent);opacity:0;pointer-events:none;}
.txe.h{left:0;top:-7px;width:100%;height:14px;}
.k-grab{position:absolute;left:0;top:0;width:0;height:0;opacity:0;pointer-events:none;object-fit:fill;}"""

# Ziad 2026-11-02: motion graphics "not smooth, looks AI". At 30 fps a power4.out slide moves ~300 px in its first frame and the
# browser draws it razor sharp: a strobe no camera makes. MB() gives every fast move the blur a 180-degree shutter would record.
MB_JS = """// motion blur: every fast move (x / y / xPercent / yPercent / scale / rotation, under 1.6 s) gets a shutter blur that follows its own
// speed curve, along its direction. Pure tweens on SVG blur nodes (no callbacks): any seek order renders the same frame.
// Opt out: motionBlur:false on a tween, data-nomb on an element, "motion_blur": 0 in reel.json. Elements whose own tweens animate
// `filter` are left alone (their blur is authored).
function MB(tl, fps, shutter) {
  const NS = "http://www.w3.org/2000/svg", MAXB = 40, SOFT = 0.35;
  const num = (v) => typeof v === "number" ? v : (typeof v === "string" && /^\\s*-?[\\d.]+(px|deg)?\\s*$/.test(v) ? parseFloat(v) : null);
  const abs = (c) => { let s = c.startTime(), p = c.parent; while (p && p !== tl) { s = p.startTime() + s / (p.timeScale() || 1); p = p.parent; } return s; };
  const kids = tl.getChildren(true, true, false);
  // slow moves (drift, push, float) snap to whole pixels unless the element has its own layer: measured 2026-11-02, a 10 px/s drift
  // stood still on 52 of 80 frames and then jumped (stair-step judder); with will-change it moved on every frame. Not on things that
  // grow past 1.5x (a layer is drawn at its first size and would go soft) nor on video layers (already composited).
  const big = new Set(), slow = new Set();
  kids.forEach((k) => {
    const v = k.vars || {}, st = v.startAt || {};
    if (!["x", "y", "xPercent", "yPercent", "scale", "rotation"].some((p) => p in v)) return;
    const a = num(st.scale) ?? 1, b = num(v.scale) ?? 1;
    k.targets().forEach((el) => { if (!(el instanceof HTMLElement)) return; if (b / Math.max(a, 0.01) > 1.5 && "scale" in v) big.add(el); if (v.repeat || k.duration() >= 0.6) slow.add(el); });
  });
  slow.forEach((el) => { if (!big.has(el) && !(el.tagName === "VIDEO" || el.querySelector("video"))) el.style.willChange = "transform"; });
  if (!(shutter > 0)) return 0;
  const authored = new Set();
  kids.forEach((k) => { const v = k.vars || {}; if ("filter" in v || (v.startAt && "filter" in v.startAt)) k.targets().forEach((e) => authored.add(e)); });
  let svg = null, n = 0;
  const per = new Map();   // element -> {f: its <filter>, wins: [[t0, t1]] while it moves}
  for (const k of kids) {
    const v = k.vars || {};
    if (v.motionBlur === false || v.repeat || v.yoyo) continue;
    if (!["x", "y", "xPercent", "yPercent", "scale", "rotation"].some((p) => p in v)) continue;
    const st = v.startAt || {};
    const each = typeof v.stagger === "number" ? v.stagger : (v.stagger && typeof v.stagger.each === "number" ? v.stagger.each : 0);
    const dur = v.stagger ? (typeof v.duration === "number" ? v.duration : 0.5) : k.duration();
    if (!(dur > 0.04) || dur > 1.6) continue;
    const t0 = abs(k);
    // from -> to of one property: fromTo = startAt -> vars; from = vars -> rest; to = the value on screen when it starts -> vars
    const delta = (el, i, p, rest) => {
      if (!(p in v) && !(p in st)) return 0;
      let a, b;
      if (v.startAt) { a = num(st[p]); b = num(v[p]); }
      else if (v.runBackwards) { a = num(v[p]); b = rest; }
      else { if (typeof v[p] === "string" && /=/.test(v[p])) return 0; tl.seek(t0 + i * each, true); a = num(gsap.getProperty(el, p)); b = num(v[p]); }
      return a === null || b === null ? 0 : b - a;
    };
    const ease = gsap.parseEase(v.ease || "power1.out") || ((p) => p);
    const vel = (p) => { const h = 0.004, a = Math.max(0, p - h), b = Math.min(1, p + h); return Math.abs(ease(b) - ease(a)) / (b - a); };
    let vmax = 0;
    for (let i = 0; i <= 80; i++) vmax = Math.max(vmax, vel(i / 80));
    if (!(vmax > 0)) continue;
    const prof = (p) => (p <= 0 || p >= 1 ? 0 : vel(p) / vmax);
    k.targets().forEach((el, i) => {
      if (!(el instanceof Element) || authored.has(el) || el.closest("[data-nomb]")) return;
      const bb = el.getBBox && !el.offsetWidth ? el.getBBox() : null, w = bb ? bb.width : el.offsetWidth, hh = bb ? bb.height : el.offsetHeight;
      const sc = Math.max(1, Math.abs(num(v.scale) ?? 1), Math.abs(num(st.scale) ?? 1));   // the blur is drawn before the element's own scale
      const dx = delta(el, i, "x", 0) + delta(el, i, "xPercent", 0) * w / 100, dy = delta(el, i, "y", 0) + delta(el, i, "yPercent", 0) * hh / 100;
      const r = Math.max(w, hh) / 2;
      // a layer holding the speaker's footage (punch-ins, drift, B-roll push) never gets the scale / spin blur: a zoom blurs radially,
      // a flat blur on his face reads as out of focus (Client E test 2026-11-02: 6-8 px on every punch-in). A whip of it still blurs.
      const vid = el.tagName === "VIDEO" || !!el.querySelector("video");
      const iso = vid ? 0 : Math.abs(delta(el, i, "scale", 1)) * r / sc + Math.abs(delta(el, i, "rotation", 0)) * Math.PI / 180 * r;
      const k1 = SOFT * shutter * vmax / (dur * fps);   // px of blur per px moved, at the fastest frame
      const sx = Math.min(MAXB, Math.hypot(dx * k1 / sc, iso * k1 * 0.5)), sy = Math.min(MAXB, Math.hypot(dy * k1 / sc, iso * k1 * 0.5));
      if (Math.max(sx, sy) < 1.2) return;   // a slow move needs none
      if (!svg) { svg = document.createElementNS(NS, "svg"); svg.setAttribute("width", "0"); svg.setAttribute("height", "0"); svg.style.position = "absolute"; document.body.appendChild(svg); }
      let rec = per.get(el);
      if (!rec) {
        const f = document.createElementNS(NS, "filter");
        f.id = "mb" + n++;
        [["x", "-60%"], ["y", "-60%"], ["width", "220%"], ["height", "220%"], ["color-interpolation-filters", "sRGB"]].forEach(([a, b]) => f.setAttribute(a, b));
        svg.appendChild(f);
        rec = { f, wins: [] };
        per.set(el, rec);
      }
      const g = document.createElementNS(NS, "feGaussianBlur");   // one per move, chained: a zero blur passes the image through
      g.setAttribute("stdDeviation", "0 0");
      rec.f.appendChild(g);
      const s0 = t0 + i * each;
      tl.fromTo(g, { attr: { stdDeviation: "0 0" } }, { attr: { stdDeviation: `${sx.toFixed(2)} ${sy.toFixed(2)}` }, duration: dur, ease: prof, immediateRender: false }, s0);
      rec.wins.push([s0, s0 + dur]);
    });
  }
  tl.seek(0, true);
  // the filter is on the element only while it moves (a filter costs a render pass on every frame it is set)
  per.forEach((rec, el) => {
    const base = getComputedStyle(el).filter, off = base && base !== "none" ? base : "none", on = `url(#${rec.f.id})` + (off === "none" ? "" : " " + off);
    const m = [];
    rec.wins.sort((a, b) => a[0] - b[0]).forEach(([a, b]) => (m.length && a <= m[m.length - 1][1] + 0.05 ? (m[m.length - 1][1] = Math.max(m[m.length - 1][1], b)) : m.push([a, b])));
    m.forEach(([a, b]) => { tl.set(el, { filter: on }, a); tl.set(el, { filter: off }, b); });
  });
  return per.size;
}"""

KIT_CSS = """
.k-bg{{position:absolute;inset:0;background:radial-gradient(120% 80% at 70% 20%,var(--bg1),var(--bg2));}}
.k-grid{{position:absolute;inset:0;opacity:.16;background-image:linear-gradient(rgba(255,255,255,.4) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.4) 1px,transparent 1px);background-size:90px 90px;}}
.k-grain{{position:absolute;inset:-10%;opacity:.08;pointer-events:none;background-image:repeating-radial-gradient(circle at 17% 32%,#fff 0 1px,transparent 1px 3px),repeating-radial-gradient(circle at 71% 64%,#000 0 1px,transparent 1px 4px);}}
.k-vig{{position:absolute;inset:0;pointer-events:none;background:radial-gradient(75% 60% at 50% 45%,transparent 45%,rgba(0,0,0,.45));}}
.k-glass{{background:linear-gradient(160deg,rgba(255,255,255,.18),rgba(255,255,255,.05));border:2px solid rgba(255,255,255,.24);box-shadow:0 30px 80px rgba(0,0,0,.45);backdrop-filter:blur(12px);border-radius:36px;}}
.k-glow{{box-shadow:0 0 60px color-mix(in srgb,var(--accent) 45%,transparent);}}
.k-chamfer{{clip-path:polygon(0 0,calc(100% - 22px) 0,100% 22px,100% 100%,22px 100%,0 calc(100% - 22px));}}
.k-title{{font-family:"{latin}","{display}";font-weight:900;color:var(--ink);direction:rtl;line-height:1.2;}}
.k-body{{font-family:"{latin}","{body}";font-weight:600;color:var(--ink);direction:rtl;}}
.k-num{{font-family:"{latin}";font-weight:900;direction:ltr;display:inline-block;}}
.k-accent{{color:var(--accent);}}
.k-pill{{display:inline-block;background:var(--accent);color:var(--accentInk);border-radius:999px;padding:.12em .6em;}}
.k-logo{{display:block;width:100%;height:100%;object-fit:contain;}}
"""

DEFAULT_COLORS = {"bg1": "#0e3b2a", "bg2": "#06180f", "blob1": "#1f7a52", "blob2": "#2f5d8a", "accent": "#f5d547",
                  "accentInk": "#0b1a12", "ink": "#ffffff", "muted": "#b9d8c7", "capInk": "#ffffff", "pop": "#FFB020",
                  "capBg": "rgba(8,12,10,.62)", "amber": "#0095f6"}

CSS = """{fonts}
:root{{--bg1:{bg1};--bg2:{bg2};--accent:{accent};--accentInk:{accentInk};--ink:{ink};--muted:{muted};
--capInk:{capInk};--capBg:{capBg};--cta:{amber};--pop:{pop};--blob1:{blob1};--blob2:{blob2};}}
body{{margin:0;background:{bg};}}
#root{{position:relative;width:100%;height:100%;overflow:hidden;background:{bg};}}
#whip,#stage{{position:absolute;inset:0;}}
#swin{{position:absolute;left:0;top:0;width:1080px;height:1920px;overflow:hidden;}}
#sfit{{position:absolute;left:0;top:0;width:1080px;height:1920px;transform-origin:0 0;}}
.sfr{{position:absolute;opacity:0;pointer-events:none;}}
#faceprobe{{position:absolute;left:0;top:0;width:0;height:0;visibility:hidden;pointer-events:none;}}
#stage,#drift,#punch{{transform-origin:{ox}% {oy}%;}}
#drift,#punch{{position:absolute;inset:0;}}
#aroll,.cutv{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:50% {oy}%;}}
.card{{position:absolute;inset:0;}}
.card.band .chipwrap,.card.band .counter,.card.band .hook{{position:absolute;left:80px;right:170px;top:var(--band-top);}}
.world{{position:absolute;inset:0;overflow:hidden;background:radial-gradient(120% 80% at 70% 20%,var(--bg1),var(--bg2));}}
.blob{{position:absolute;border-radius:50%;filter:blur(80px);opacity:.55;}}
.b1{{width:700px;height:700px;left:-200px;top:200px;background:var(--blob1);}}
.b2{{width:600px;height:600px;right:-180px;top:1100px;background:var(--blob2);}}
.grain{{position:absolute;inset:-10%;opacity:.09;pointer-events:none;background-image:repeating-radial-gradient(circle at 17% 32%,#fff 0 1px,transparent 1px 3px),repeating-radial-gradient(circle at 71% 64%,#000 0 1px,transparent 1px 4px);}}
.grain.global{{opacity:.05;}}
.bignum{{position:absolute;top:170px;left:0;right:0;text-align:center;font-family:"{latin}","{display}";font-weight:900;font-size:760px;line-height:1;color:transparent;-webkit-text-stroke:6px rgba(255,255,255,.14);}}
.stack{{position:absolute;left:90px;right:120px;top:620px;direction:rtl;text-align:right;}}
.line{{display:block;font-family:"{latin}","{display}";font-weight:900;font-size:140px;line-height:1.25;color:var(--ink);}}
.w{{display:inline-block;margin-left:.22em;}}
.kw{{position:relative;isolation:isolate;color:var(--accentInk);padding:0 .15em;}}
.kw .hl{{position:absolute;inset:.1em 0 .04em 0;background:var(--accent);border-radius:.1em;z-index:-1;transform-origin:right center;}}
.kw>span{{position:relative;}}
.sub{{margin-top:36px;direction:ltr;text-align:right;font-family:"{latin}";font-weight:400;font-size:44px;color:var(--muted);}}
.chipwrap{{direction:rtl;}}
.card.full .chipwrap{{position:absolute;left:90px;right:120px;top:700px;}}
.chiptitle{{font-family:"{latin}","{display}";font-weight:900;font-size:96px;color:var(--ink);margin-bottom:40px;text-align:right;}}
.chips{{display:flex;flex-wrap:wrap;gap:24px;}}
.chip{{display:block;font-family:"{latin}","{body}";font-weight:700;font-size:54px;color:var(--ink);background:rgba(10,14,12,.55);border:2px solid rgba(255,255,255,.22);border-radius:999px;padding:18px 40px;backdrop-filter:blur(8px);}}
.chip b{{color:var(--accent);margin-left:14px;font-family:"{latin}";}}
.counter{{direction:rtl;text-align:right;}}
.card.full .counter{{position:absolute;left:90px;right:120px;top:720px;}}
.cval{{direction:ltr;display:inline-block;font-family:"{latin}";font-weight:900;font-size:170px;line-height:1;color:var(--accentInk);background:var(--accent);border-radius:24px;padding:10px 36px;}}
.clabel{{margin-top:22px;font-family:"{latin}","{display}";font-weight:800;font-size:64px;color:var(--ink);text-shadow:0 4px 24px rgba(0,0,0,.5);}}
.hook{{direction:rtl;text-align:center;font-family:"{latin}","{display}";font-weight:900;font-size:124px;line-height:1.2;color:var(--ink);text-shadow:0 8px 40px rgba(0,0,0,.55);}}
.l3{{position:absolute;right:90px;direction:rtl;text-align:right;padding-right:28px;}}
.l3bar{{position:absolute;right:0;top:6px;bottom:6px;width:10px;background:var(--accent);border-radius:6px;transform-origin:top;}}
.l3name{{font-family:"{latin}","{display}";font-weight:800;font-size:64px;color:var(--ink);text-shadow:0 4px 20px rgba(0,0,0,.6);}}
.l3role{{font-family:"{latin}","{body}";font-weight:500;font-size:40px;color:var(--muted);text-shadow:0 4px 20px rgba(0,0,0,.6);}}
.bwrap{{position:absolute;inset:0;overflow:hidden;background:#000;}}
.bmedia{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;}}
.bcap{{position:absolute;left:80px;right:80px;top:{cap_y}px;direction:rtl;text-align:center;font-family:"{latin}","{display}";font-weight:800;font-size:66px;color:var(--ink);text-shadow:0 4px 24px rgba(0,0,0,.7);}}
.cta{{position:absolute;left:0;right:0;display:flex;flex-direction:column;align-items:center;gap:18px;}}
.ctah{{direction:ltr;font-family:"{latin}";font-weight:700;font-size:50px;color:var(--ink);text-shadow:0 4px 20px rgba(0,0,0,.6);}}
.ctab{{font-family:"{latin}","{body}";font-weight:700;font-size:52px;color:#fff;background:var(--cta);border-radius:18px;padding:16px 70px;}}
.capline{{position:absolute;left:120px;right:120px;top:{cap_y}px;display:flex;justify-content:center;}}
.capbox{{direction:rtl;text-align:center;font-family:"{latin}","{display}";font-weight:{capweight};font-size:{capsize}px;line-height:1.3;color:var(--capInk);}}
.cap-box{{background:var(--capBg);border-radius:18px;padding:10px 28px;}}
.cap-pop{{font-size:calc({capsize}px*1.55);font-weight:900;line-height:1.15;text-shadow:0 5px 0 rgba(0,0,0,.6),0 10px 34px rgba(0,0,0,.7);}}
.cap-clean{{text-shadow:0 3px 0 rgba(0,0,0,.55),0 6px 26px rgba(0,0,0,.6);}}
.cw{{display:inline-block;position:relative;isolation:isolate;}}
.cap-ltr{{direction:ltr;}}
.brun{{display:inline-block;unicode-bidi:isolate;white-space:nowrap;}}
.brun[dir=ltr]{{direction:ltr;}} .brun[dir=rtl]{{direction:rtl;}}
.cwbg{{position:absolute;left:-.16em;right:-.16em;top:.02em;bottom:-.02em;background:var(--accent);border-radius:.22em;z-index:0;opacity:0;}}
.cwt{{position:relative;z-index:1;}}
.cap-highlight{{font-weight:900;text-shadow:0 3px 0 rgba(0,0,0,.35),0 8px 24px rgba(0,0,0,.45);}}
.cap-highlight .cw{{margin:0 .06em;}}
.cap-bold{{font-size:calc({capsize}px*1.3);font-weight:900;line-height:1.2;-webkit-text-stroke:calc({capsize}px*.085) rgba(0,0,0,.92);paint-order:stroke fill;text-shadow:0 6px 18px rgba(0,0,0,.5);word-spacing:.2em;}}
.flash{{position:absolute;inset:0;pointer-events:none;}}
.trinv{{position:absolute;inset:0;background:#fff;mix-blend-mode:difference;opacity:0;pointer-events:none;}}
.trgl{{position:absolute;inset:0;pointer-events:none;mix-blend-mode:difference;overflow:hidden;}}
.trgl i{{position:absolute;left:-10%;width:120%;background:#fff;opacity:.85;}}
.cap-kinetic{{display:flex;flex-wrap:wrap;justify-content:center;align-items:baseline;column-gap:.28em;row-gap:0;font-weight:900;line-height:1.02;
  text-shadow:0 4px 0 rgba(0,0,0,.35),0 10px 30px rgba(0,0,0,.55);}}
.cap-kinetic .cw{{font-size:.82em;}}
.cap-kinetic .ck-key{{font-size:1.75em;color:var(--accent);line-height:.98;}}
.cap-kinetic .ckbr{{flex-basis:100%;height:0;}}
.cap-glass{{position:relative;overflow:hidden;padding:12px 34px;border-radius:999px;background:rgba(255,255,255,.14);
  border:1.5px solid rgba(255,255,255,.5);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);
  box-shadow:0 10px 40px rgba(0,0,0,.35),inset 0 1px 0 rgba(255,255,255,.5);text-shadow:0 2px 10px rgba(0,0,0,.35);}}
.cap-glass .gsweep{{position:absolute;top:-20%;bottom:-20%;left:0;width:40%;background:linear-gradient(100deg,transparent,rgba(255,255,255,.75),transparent);
  transform:skewX(-20deg);pointer-events:none;}}
.trov{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;pointer-events:none;}}
.trleak{{position:absolute;inset:0;pointer-events:none;mix-blend-mode:screen;overflow:hidden;}}
.trleak i{{position:absolute;top:-20%;left:-10%;width:120%;height:140%;opacity:0;}}
.trleak i:first-child{{background:radial-gradient(40% 30% at 50% 50%,rgba(255,214,140,.95),rgba(255,140,40,.55) 45%,transparent 75%);filter:blur(30px);}}
.trleak i:last-child{{background:linear-gradient(115deg,transparent 30%,rgba(255,236,190,.8) 48%,rgba(255,170,60,.45) 56%,transparent 70%);filter:blur(18px);}}
.flash i{{position:absolute;inset:-20%;background:radial-gradient(60% 40% at 50% 50%,#fffbe6,#ffe38a 40%,rgba(255,200,80,0) 75%);opacity:0;}}
"""

if __name__ == "__main__":
    main()
