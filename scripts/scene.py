"""Scene engine v0.3: full-screen motion-graphic / typography / animation scenes for HyperFrames.

A `scene` beat is a designed room: background + camera + items. Spec: references/scene-engine.md.
Canvas 1080x1920, px, centre-anchored items, times in seconds from the scene start (`at`) or anchored to
speech (`on: "@word"`). Items: prop, text (fx: metal/neon/outline/ribbon/shadow/glitch/stack), counter,
shape (circle/rect/pill/bar/burst/ring/bracket/chevron), panel (glass UI card), img (photo/screenshot with a
frame), scribble (hand-drawn circle/underline/cross/arrow/strike), orbit (props circling a point),
link (line drawn between two items). `repeat` clones an item n times.
"""
import json
import math
import os
import re

from _common import H, W, hash01
from _hf import (SAFE_BOTTOM, SAFE_LEFT, SAFE_RIGHT, SAFE_TOP, col as _col, copy_asset, esc, kw, prop_svg, seeded, units, warn)


def col(c, default="var(--ink)"):
    """Scene colour: "ink" follows the scene ink (dark on light/flood/sunburst backgrounds)."""
    if c == "ink":
        return "var(--ink-s,var(--ink))"
    return _col(c, default)

ALLOW_BLUR = False   # set by build.py from reel.json "allow_blur" (ziad-rules 6: no blur on the video unless Ziad asked)
# patch 121 (P7 of the 2026-11-04 review, TASTE, opt-in): reel.json / client style.json "calm_in": true -> read text in calm / balanced
# pace (or no pace set) enters without overshoot; "calm_in": "all" also in motion pace. Default false = the old looks. Set by build.py.
CALM_IN = False      # the flag value (False / True / "all")
PACE = ""            # 03_plan/meta.json pace
CALM_TEXT_IN = ("settle", "rise", "mask", "emerge")   # rotated (reel-wide, by order) for text items without "in" when calm is on
SPRING_DEFAULT = {"pop": "playful", "spin": "default", "flip": "default"}   # enters that get a real damped spring unless "spring": false
SPP = {"heavy": (0.8, 4.5), "default": (0.6, 5.3), "snappy": (0.68, 6.5), "playful": (0.36, 5.0)}   # same numbers as SP() in build.py


def calm_text():
    """True when read text should enter without overshoot (the calm_in opt-in, patch 121)."""
    return CALM_IN == "all" or (CALM_IN is True and PACE != "motion")


def ease_fn(spec):
    """A GSAP ease name ("power3.out", "back.out(2.4)", 'SP("playful")', "expo.out" ...) as a python p -> value function, or None."""
    s = str(spec or "").strip().strip('"').replace(" ", "")
    m = re.match(r'SP\(["\']?(\w+)["\']?\)$', s)
    if m:
        z, S_ = SPP.get(m.group(1), SPP["default"])
        w0 = S_ / z
        wd = w0 * math.sqrt(1 - z * z)
        x = lambda p: 1 - math.exp(-z * w0 * p) * (math.cos(wd * p) + (z * w0 / wd) * math.sin(wd * p))
        e1 = 1 - x(1)
        return lambda p: 1.0 if p >= 1 else x(p) + e1 * p
    m = re.match(r"back\.out(?:\(([\d.]+)\))?$", s)
    if m:
        k = float(m.group(1) or 1.70158)
        return lambda p: (p - 1) ** 2 * ((k + 1) * (p - 1) + k) + 1
    m = re.match(r"elastic\.out(?:\(([\d.]+)(?:,([\d.]+))?\))?$", s)
    if m:
        a_, per = max(1.0, float(m.group(1) or 1)), float(m.group(2) or 0.3)
        sh = per / (2 * math.pi) * math.asin(1 / a_)
        return lambda p: 1.0 if p >= 1 else a_ * 2 ** (-10 * p) * math.sin((p - sh) * 2 * math.pi / per) + 1
    m = re.match(r"power([0-4])\.out$", s)
    if m:
        n = int(m.group(1)) + 1
        return lambda p: 1 - (1 - p) ** n
    if s in ("expo.out",):
        return lambda p: 1.0 if p >= 1 else 1 - 2 ** (-10 * p)
    if s in ("circ.out",):
        return lambda p: math.sqrt(max(0.0, 1 - (p - 1) ** 2))
    if s in ("sine.out",):
        return lambda p: math.sin(p * math.pi / 2)
    if s in ("none", "linear"):
        return lambda p: p
    return None


def overshoot(spec):
    """How far an ease goes past its end, as a fraction of the move (back.out(2.4) = 0.18, SP("playful") = 0.30)."""
    if "bounce" in str(spec or ""):
        return 0.0
    f = ease_fn(spec)
    return max(0.0, max(f(i / 400) for i in range(401)) - 1) if f else 0.0


def first_frame(dist, dur, spec, fps=30):
    """Pixels moved in the first frame by a move of `dist` px over `dur` s with this ease (power4.out 1300 px / 0.55 s = ~350)."""
    f = ease_fn(spec)
    if not f or not dur or dur <= 0:
        return 0.0
    return abs(dist) * min(1.0, abs(f(min(1.0, 1 / (fps * dur)))))


def calm_move(dist, dur, ease):
    """The distance rule (patch 121): with calm_in on, a move over ~500 px takes 0.65-0.8 s with power3.out, or power2.out when
    power3.out would still jump more than 160 px in the first frame (1300 px: power4.out 0.55 s = 349 px, power3.out 0.8 s = 203 px,
    power2.out 0.8 s = 156 px). Shorter moves keep their own ease. Same gate as text: calm / balanced / no pace with true,
    every pace with "all" (review fix: `true` no longer slows moves in motion pace)."""
    if not calm_text() or abs(dist) <= 500:
        return dur, ease
    d = round(max(dur, 0.65 + 0.15 * min(1.0, (abs(dist) - 500) / 700)), 2)
    return d, ("power3.out" if first_frame(dist, d, "power3.out") <= 160 else "power2.out")


def default_in(kind, n=0):
    """Entrance of an item with no "in": "pop" (the old default), or with calm_in on a text item gets a no-overshoot entrance that
    rotates by `n` (the reel-wide count of such text items, so the REPEAT check sees variety). build.py REPEAT uses this too."""
    if kind == "text" and calm_text():
        return CALM_TEXT_IN[n % len(CALM_TEXT_IN)]
    return "pop"


_TW = re.compile(r"""(?:\btl\.(fromTo|from|to)|\bK\.(pop|slide))\(\s*(["'])([^"']+)\3\s*,""")
_VOID = {"img", "br", "input", "hr", "meta", "link", "source", "path", "circle", "rect", "line", "polyline", "polygon", "ellipse", "stop", "use"}


def _objs(js, i, n):
    """The next n {...} literals in js after index i (brace matched; only commas / a number may sit between them)."""
    out = []
    while len(out) < n:
        k = js.find("{", i)
        gap = js[i:k].strip(" \n\t,") if k >= 0 else "x"
        if k < 0 or (gap and not re.fullmatch(r"[\w.+\-*{}]*", gap)):
            break
        dep = 0
        for j in range(k, len(js)):
            dep += {"{": 1, "}": -1}.get(js[j], 0)
            if dep == 0:
                out.append(js[k:j + 1])
                i = j + 1
                break
        else:
            break
    return out


def _num(o, key):
    m = re.search(r"(?<![\w.$])" + key + r"\s*:\s*(-?\d+(?:\.\d+)?|-?\.\d+)", o or "")
    return float(m.group(1)) if m else None


def _ease_of(o):
    m = re.search(r"""ease\s*:\s*(SP\(\s*["'](\w+)["']\s*\)|["']([^"']+)["'])""", o or "")
    if not m:
        return None
    return f'SP("{m.group(2)}")' if m.group(2) else m.group(3)


def _is_text(sel, html):
    """True when a selector points at words: a `.w` word span, or an element in the beat's html whose content is letters / digits."""
    for part in sel.split(","):
        part = part.strip()
        if re.search(r"\.w\b", part):
            return True
        m = re.match(r"#([\w-]+)$", part)
        if not m:
            continue
        a = re.search(r"""id\s*=\s*["']""" + re.escape(m.group(1)) + r"""["'][^>]*>""", html or "")
        if not a:
            continue
        dep, i, txt = 1, a.end(), []
        for tg in re.finditer(r"<(/?)([a-zA-Z][\w-]*)[^>]*?(/?)>", html[a.end():]):
            txt.append(html[i:a.end() + tg.start()])
            i = a.end() + tg.end()
            if tg.group(2).lower() in _VOID or tg.group(3):
                continue
            dep += -1 if tg.group(1) else 1
            if dep <= 0:
                break
        if len(re.findall(r"[^\W_]", re.sub(r"&\w+;", "", "".join(txt)))) >= 2:
            return True
    return False


def motion_lint(bid, html, js):
    """patch 121: in a custom beat, tweens on read text that overshoot > 8% (or bounce), and (only with calm_in on) moves that jump
    > 160 px in their first frame at 30 fps. Static: selectors written as variables (a[0]) are not checked. One warning line or None."""
    ov, jump = [], []
    for m in _TW.finditer(js or ""):
        fn, kfn, sel = m.group(1), m.group(2), m.group(4)
        if kfn:
            ob = _objs(js, m.end(), 1)   # K.pop(sel, t, {opts}): the time sits between (numbers only after {{T}})
            fr, to = "{}", (ob[0] if ob else "{}")
        else:
            ob = _objs(js, m.end(), 2 if fn == "fromTo" else 1)
            if fn == "fromTo" and len(ob) == 2:
                fr, to = ob
            elif fn in ("from", "to") and ob:
                fr, to = (ob[0], "{}") if fn == "from" else ("{}", ob[0])
            else:
                continue
        if kfn == "pop":
            sp = re.search(r"""spring\s*:\s*["'](\w+)["']""", to)
            ease = 'SP("%s")' % (sp.group(1) if sp else ("snappy" if calm_text() else "playful"))
        elif kfn == "slide":
            dx = _num(to, "x")
            dx = -1200 if dx is None else dx
            d0 = _num(to, "d")
            d_, e_ = (d0 or 0.5), "power4.out"
            if calm_text() and abs(dx) > 500:
                if d0:   # same as K.slide in build.py: an explicit d is kept, only the ease is picked by the first frame
                    e_ = "power3.out" if first_frame(dx, d_, "power3.out") <= 160 else "power2.out"
                else:
                    d_, e_ = calm_move(dx, d_, e_)
            ff = first_frame(dx, d_, e_)
            if ff > 160 and calm_text():
                jump.append(f"{sel} {abs(dx):.0f}px/{d_:g}s {e_} = {ff:.0f}px")
            continue
        else:
            ease = _ease_of(to) or _ease_of(fr) or "power1.out"
        o_ = overshoot(ease)
        if (o_ > 0.08 or "bounce" in ease) and _is_text(sel, html):
            ov.append(f"{sel} {ease} " + ("bounce" if "bounce" in ease else f"{o_ * 100:.0f}%"))
        if fn in ("fromTo", "from") and calm_text():
            dur = _num(to if fn == "fromTo" else fr, "duration") or 0.5
            for ax in ("x", "y"):
                a_, b_ = _num(fr, ax), (_num(to, ax) if fn == "fromTo" else 0.0)
                if a_ is None or b_ is None:
                    continue
                ff = first_frame(b_ - a_, dur, ease)
                if ff > 160:
                    jump.append(f"{sel} {abs(b_ - a_):.0f}px/{dur:g}s {ease} = {ff:.0f}px")
    if not ov and not jump:
        return None
    msg = f"MOTION: {bid} (custom)"
    if ov:
        msg += (f": {len(ov)} tween(s) on read text overshoot > 8% ({'; '.join(ov[:3])}{' ...' if len(ov) > 3 else ''}): "
                'use power3.out or SP("snappy")')
    if jump:
        msg += (f"{';' if ov else ':'} {len(jump)} move(s) jump > 160 px in frame 1 ({'; '.join(jump[:3])}{' ...' if len(jump) > 3 else ''}): "
                "start nearer, or power3.out / power2.out over 0.65-0.8 s")
    return msg + " (motion-craft.md 2 and 5)"


_OV = []   # (iid, anim, ease, how, explicit) of the scene being built; one MOTION line per scene (review fix of patch 121)


def _text_overshoot(iid, anim, ease, explicit):
    """patch 121: a read text item whose entrance overshoots more than 8% (or bounces) in calm / balanced pace, or with calm_in on.
    Collected per scene; _flush_overshoot() prints one line for the scene."""
    if not (PACE in ("calm", "balanced") or calm_text()):
        return
    e = str(ease).strip('"')
    ov = overshoot(e)
    if ov <= 0.08 and "bounce" not in e:
        return
    _OV.append((iid, anim, e, "bounces" if "bounce" in e else f"{ov * 100:.0f}%", explicit))


def _flush_overshoot(bid):
    if not _OV:
        return
    it = [f"{i} '{a}' ({e}) {h}" for i, a, e, h, _x in _OV]
    fix = ('set "in" (settle / rise / mask / emerge) or "calm_in": true' if not any(x for *_r, x in _OV)
           else 'use settle / rise / mask / emerge (or "spring": "snappy")')
    warn(f"MOTION: {bid}: {len(it)} text item(s) enter with overshoot > 8% ({'; '.join(it[:3])}{' ...' if len(it) > 3 else ''}): "
         f"read text lands without overshoot in {PACE or 'this'} pace (motion-craft.md 5); {fix}")
    _OV.clear()


ENTER = {  # name -> (from, to, duration, ease)
    "settle": ({"scale": 0.92, "y": 36, "opacity": 0}, {"scale": 1, "y": 0, "opacity": 1}, 0.55, "power3.out"),   # patch 121: a calm pop, no overshoot (text in calm / balanced)
    "pop": ({"scale": 0.15, "opacity": 0}, {"scale": 1, "opacity": 1}, 0.55, "back.out(2.4)"),
    "rise": ({"y": 140, "opacity": 0}, {"y": 0, "opacity": 1}, 0.6, "power4.out"),   # its blur is the real motion blur (build MB), not a fixed blur(14px): that fade-up is the CapCut-template look
    "slam": ({"scale": 2.6, "opacity": 0}, {"scale": 1, "opacity": 1}, 0.36, "expo.out"),
    "drop": ({"y": -1100, "opacity": 1}, {"y": 0, "opacity": 1}, 0.9, "bounce.out"),
    "spin": ({"rotation": -200, "scale": 0, "opacity": 0}, {"scale": 1, "opacity": 1}, 0.7, "back.out(1.5)"),
    "left": ({"x": -1300, "opacity": 1}, {"x": 0, "opacity": 1}, 0.55, "power4.out"),
    "right": ({"x": 1300, "opacity": 1}, {"x": 0, "opacity": 1}, 0.55, "power4.out"),
    "grow": ({"scaleY": 0, "opacity": 1}, {"scaleY": 1, "opacity": 1}, 0.6, "power3.out"),
    "swipe": ({"clipPath": "inset(0 0 0 100%)", "opacity": 1}, {"clipPath": "inset(0 0 0 0%)", "opacity": 1}, 0.5, "power3.inOut"),
    "wipe": ({"clipPath": "inset(0 100% 0 0)", "opacity": 1}, {"clipPath": "inset(0 0% 0 0)", "opacity": 1}, 0.55, "power3.inOut"),
    "fade": ({"opacity": 0, "y": 46, "scale": 0.96}, {"opacity": 1, "y": 0, "scale": 1}, 0.5, "power3.out"),  # drift + fade, never a bare fade; no filter (patch 116: MB() blurs the move)
    "zoomblur": ({"scale": 1.9, "opacity": 0}, {"scale": 1, "opacity": 1}, 0.55, "expo.out"),   # the zoom's blur comes from MB(), not a filter (patch 116)
    "stamp": ({"scale": 2.3, "opacity": 0, "rotation": -9}, {"scale": 1, "opacity": 1, "rotation": 0}, 0.28, "power4.in"),
    "flip": ({"rotationX": -95, "opacity": 0, "transformPerspective": 900}, {"rotationX": 0, "opacity": 1, "transformPerspective": 900}, 0.6, "back.out(1.4)"),
    "emerge": ({"yPercent": 100, "clipPath": "inset(0% 0% 100% 0%)", "opacity": 1}, {"yPercent": 0, "clipPath": "inset(0% 0% 0% 0%)", "opacity": 1}, 0.85, "power3.out"),  # rises out of a fixed horizon (its own bottom edge): best behind the speaker
    "mask": ({"opacity": 1}, {"opacity": 1}, 0.01, "none"),      # handled per word (slide up out of a mask)
    "typeon": ({"opacity": 1}, {"opacity": 1}, 0.01, "none"),    # handled per word (one after the other)
}
IDLE = {  # name -> (vars, period)
    "float": ({"y": -16, "ease": "sine.inOut"}, 1.4),
    "pulse": ({"scale": 1.07, "ease": "sine.inOut"}, 0.8),
    "wiggle": ({"rotation": 5, "ease": "sine.inOut"}, 0.5),
    "spin": ({"rotation": 360, "ease": "none"}, 6.0),
    "sway": ({"x": 22, "ease": "sine.inOut"}, 1.6),
    "shake": ({"x": 6, "ease": "sine.inOut"}, 0.09),
}
SFX_FOR = {"emerge": "swish", "settle": "swish", "pop": "pop", "slam": "impact", "drop": "thud", "rise": "swish", "left": "swish", "right": "swish",
           "swipe": "swish", "wipe": "swish", "grow": "swish", "spin": "swish", "fade": None, "zoomblur": "whoosh",
           "stamp": "stamp", "flip": "swish", "mask": "swish", "typeon": "tick"}
SCRIBBLE = {  # 200x100 design space, list of sub-paths (each a list of cubic/line commands)
    "circle": ["M 110 8 C 60 4 12 24 14 52 C 16 82 66 96 112 92 C 160 88 194 68 188 40 C 184 18 150 8 112 10 C 96 10 84 12 74 16"],
    "underline": ["M 6 62 C 40 50 70 70 104 58 C 138 46 166 66 194 52"],
    "strike": ["M 4 52 C 60 46 130 56 196 48"],
    "cross": ["M 22 12 C 70 40 130 64 178 90", "M 178 10 C 130 38 70 66 22 92"],
    "arrow": ["M 8 76 C 50 14 130 6 178 60", "M 178 60 L 150 52", "M 178 60 L 172 30"],
    "check": ["M 20 56 C 40 70 52 84 66 92 C 96 60 140 28 184 10"],
}


def _scale_path(d, sx, sy):
    def f(m):
        return f"{float(m.group(1)) * sx:.1f} {float(m.group(2)) * sy:.1f}"
    return re.sub(r"(-?\d+(?:\.\d+)?) (-?\d+(?:\.\d+)?)", f, d)


def img_info(src, proj):
    """(width / height, has transparency) of a picture item, or (None, False) when it cannot be read."""
    if not src:
        return None, False
    try:
        from _hf import resolve
        from PIL import Image
        path = resolve(src, proj)
        if path.lower().endswith(".svg"):
            m = re.search(r'viewBox="[\d.\-]+ [\d.\-]+ ([\d.]+) ([\d.]+)"', open(path, encoding="utf-8", errors="ignore").read(4000))
            return (float(m.group(1)) / float(m.group(2)), True) if m else (None, True)
        with Image.open(path) as im:
            alpha = im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info)
            if alpha and im.mode == "RGBA":
                alpha = im.getchannel("A").getextrema()[0] < 250      # an alpha channel that is fully opaque is not a cut-out
            return im.width / max(1, im.height), bool(alpha)
    except Exception:  # noqa: BLE001  (missing file: copy_asset warns)
        return None, False


def expand_items(items):
    """`repeat:{n,dx,dy,stagger,lit}` clones an item n times (ids id0..). `lit` = the index left bright."""
    out = []
    for it in items:
        rp = it.get("repeat")
        if not rp:
            out.append(it)
            continue
        base = {k: v for k, v in it.items() if k != "repeat"}
        n = int(rp.get("n", 3))
        for i in range(n):
            c = dict(base)
            c["id"] = f'{it.get("id", "r")}{i}'
            c["x"] = it.get("x", 540) + rp.get("dx", 0) * (i - (n - 1) / 2 if rp.get("center", True) else i)
            c["y"] = it.get("y", 960) + rp.get("dy", 0) * (i - (n - 1) / 2 if rp.get("center", True) else i)
            if "at" in it or "on" not in it:
                c["at"] = round(float(it.get("at", 0.2)) + rp.get("stagger", 0.12) * i, 3)
            if "lit" in rp and i != rp["lit"]:
                c["dim"] = True
            if "lit" in rp and i == rp["lit"]:
                c.setdefault("idle", "pulse")
            out.append(c)
    return out


def cam_max(cam):
    """Biggest on-screen magnification the scene camera reaches (zoom + a little for 3D tilt)."""
    if isinstance(cam, dict):
        sc = max(float(cam.get("from", 1.0)), float(cam.get("to", 1.06)))
        tilt = max(abs(float(cam.get(k, 0))) for k in ("rx", "ry", "rx0", "ry0"))
    else:
        sc = max([1.0] + [float(m.get("scale", 1.2)) for m in cam])
        tilt = max([0.0] + [max(abs(float(m.get("rx", 0))), abs(float(m.get("ry", 0)))) for m in cam])
    return sc * (1 + 0.006 * tilt)


def safe_box(x, y, wd, hg, rot=0, k=1.0):
    """Clamp a centre-anchored box into the platform safe area (as seen through a camera magnifying by k
    around the screen centre). Returns (x, y, moved)."""
    r = abs(math.radians(rot))
    bw, bh = wd * math.cos(r) + hg * math.sin(r), wd * math.sin(r) + hg * math.cos(r)
    L, R = W / 2 - (W / 2 - SAFE_LEFT) / k, W / 2 + (SAFE_RIGHT - W / 2) / k
    T, B = H / 2 - (H / 2 - SAFE_TOP) / k, H / 2 + (SAFE_BOTTOM - H / 2) / k
    sw, sh = R - L, B - T
    nx, ny = x, y
    if bw <= sw:
        nx = min(max(x, L + bw / 2), R - bw / 2)
    if bh <= sh:
        ny = min(max(y, T + bh / 2), B - bh / 2)
    return nx, ny, (abs(nx - x) > 6 or abs(ny - y) > 6)


def b_scene(b, bid, t, d, ctx):
    _OV.clear()
    S = ctx["sync"]
    bg = b.get("bg", "gradient")
    light = bool(b.get("light"))
    items = expand_items(b.get("items", []))
    cmax = cam_max(b.get("camera", {"from": 1.0, "to": 1.06}))
    ink = "var(--bg2)" if (light or bg in ("flood", "sunburst")) else "var(--ink)"
    h = [f'<section id="{bid}" class="clip card full scene{" light" if light else ""}" data-start="{t}" data-duration="{d}">'
         f'<div class="scin" id="{bid}-in"><div class="shk" id="{bid}-shk">']
    hits = []          # landing times of hard hits (slam / stamp / drop): the camera shakes there when "shake" is on
    js, sfx = [], [("whoosh", t - 0.06, 3)]
    if bg == "flood" or b.get("hit"):
        sfx.append(("impact", t, 3))

    def rel(it, key="at", default=0.2, anchor_key="on"):
        """Item time in seconds from the scene start: numeric `at`, or `on: "@word"` anchored to speech."""
        spec = it.get(anchor_key) if anchor_key in it else it.get(key)
        if isinstance(spec, str) and spec.startswith("@"):
            a = S.time(spec, after=max(0.0, t - 0.4))
            if a is None:
                warn(f"{bid}: anchor {spec} not found in the speech; using {default}s")
                return float(default)
            return max(0.0, round(a - t, 3))
        return float(spec if spec is not None else default)

    # ---------------------------------------------------------------- background
    style_bg = f' style="background-color:{col(b["c1"])}"' if b.get("c1") and bg not in ("sunburst",) else ""
    if bg == "gradient":
        h.append(f'<div class="world" id="{bid}-world"><div class="blob b1" id="{bid}-blob1"></div><div class="blob b2" id="{bid}-blob2"></div><div class="grain"></div></div>')
        js.append(f'tl.fromTo("#{bid}-world",{{scale:1.08,rotation:-1}},{{scale:1,rotation:0,duration:{d},ease:"none"}},{t});'
                  f'tl.fromTo("#{bid}-blob1",{{x:0,y:0}},{{x:160,y:-120,duration:{d},ease:"sine.inOut"}},{t});'
                  f'tl.fromTo("#{bid}-blob2",{{x:0,y:0}},{{x:-140,y:90,duration:{d},ease:"sine.inOut"}},{t});')
    elif bg == "sunburst":
        c1 = col(b.get("c1"), "var(--accent)")
        c2 = col(b.get("c2"), "color-mix(in srgb, var(--accent) 78%, #000)")
        rays = int(b.get("rays", 24))
        step = 360 / rays
        h.append(f'<div class="world" id="{bid}-world" style="background:{c2}"><div class="sunburst" id="{bid}-sb" '
                 f'style="background:repeating-conic-gradient(from 0deg at 50% 46%,{c1} 0deg {step / 2}deg,{c2} {step / 2}deg {step}deg)"></div>'
                 f'<div class="vig"></div><div class="grain"></div></div>')
        js.append(f'tl.fromTo("#{bid}-sb",{{rotation:0}},{{rotation:{b.get("spin", 24)},duration:{d},ease:"none"}},{t});')
    elif bg == "none":  # transparent scene: items float over the video (speaker window / full-frame speaker)
        pass
    else:
        cls = {"paper": "bg-paper", "grid": "bg-grid", "dots": "bg-dots", "flood": "bg-flood", "solid": "bg-solid",
               "spot": "bg-spot", "stripes": "bg-stripes", "checker": "bg-checker"}.get(bg, "bg-solid")
        extra = ""
        if bg == "spot":
            sx, sy = b.get("spot", [50, 34])
            extra = f'<div class="spotlight" id="{bid}-spot" style="left:{sx}%;top:{sy}%"></div>'
        h.append(f'<div class="world {cls}" id="{bid}-world"{style_bg}>{extra}<div class="grain"></div></div>')
        if bg in ("grid", "dots", "stripes", "checker"):
            js.append(f'tl.fromTo("#{bid}-world",{{scale:1.06,backgroundPosition:"0px 0px"}},{{scale:1,backgroundPosition:"-120px 120px",duration:{d},ease:"none"}},{t});')
        else:
            js.append(f'tl.fromTo("#{bid}-world",{{scale:1.06}},{{scale:1,duration:{d},ease:"none"}},{t});')
        if bg == "spot":
            js.append(f'tl.fromTo("#{bid}-spot",{{x:-60,opacity:.6}},{{x:60,opacity:1,duration:{d},ease:"sine.inOut"}},{t});')
    if b.get("halftone"):
        pos = b["halftone"] if isinstance(b["halftone"], str) else "bottom"
        h.append(f'<div class="ht ht-{pos}"></div>')
    if b.get("vignette"):
        h.append('<div class="vig"></div>')
    if b.get("lightsweep"):
        ls_at = round(t + float(b["lightsweep"]) if not isinstance(b["lightsweep"], bool) else t + 0.2, 3)
        h.append(f'<div class="sweep" id="{bid}-sweep"></div>')
        js.append(f'tl.fromTo("#{bid}-sweep",{{x:-1500,opacity:.0}},{{x:1500,opacity:1,duration:1.1,ease:"power2.inOut"}},{ls_at});')
    pt = b.get("particles")
    if pt:
        n = int(min(70, pt.get("n", 36)))
        rnd = seeded(sum(map(ord, bid)) * 977 + n)
        kind = pt.get("kind", "dust")
        pc = col(pt.get("color"), "var(--pop)" if kind == "spark" else "var(--ink)")
        ph = []
        for k in range(n):
            x0, y0 = rnd() * W, rnd() * H
            sz = (5 + rnd() * 9) if kind == "spark" else (4 + rnd() * 8)
            ph.append(f'<i class="pt" id="{bid}-pt{k}" style="left:{x0:.0f}px;top:{y0:.0f}px;width:{sz:.0f}px;height:{sz:.0f}px;background:{pc}"></i>')
            dy = -(240 + rnd() * 520) * (1.6 if kind == "spark" else 1)
            dx = (rnd() - .5) * 160
            op = 0.85 if kind == "spark" else 0.45
            st = round(t + rnd() * max(0.1, d * 0.6), 3)
            dur = round(min(d - (st - t) - 0.05, 1.4 + rnd() * 2.4), 3)
            if dur >= 1.0:
                js.append(f'tl.set("#{bid}-pt{k}",{{opacity:0,x:0,y:0}},0);'
                          f'tl.to("#{bid}-pt{k}",{{y:{dy:.0f},x:{dx:.0f},duration:{dur},ease:"power1.out"}},{st});'
                          f'tl.to("#{bid}-pt{k}",{{opacity:{op},duration:.3,ease:"none"}},{st});'
                          f'tl.to("#{bid}-pt{k}",{{opacity:0,duration:.4,ease:"none"}},{round(st + dur - 0.4, 3)});')
        h.append(f'<div class="parts">{"".join(ph)}</div>')

    h.append(f'<div class="cam" id="{bid}-cam" style="--ink-s:{ink}"><div class="camo" id="{bid}-out">')

    # ---------------------------------------------------------------- links (behind items)
    centers = {it["id"]: (it.get("x", 540), it.get("y", 960)) for it in items if it.get("id") and "link" not in it}
    links = [it for it in items if "link" in it]
    if links:
        h.append(f'<svg class="links" viewBox="0 0 {W} {H}">')
        for k, it in enumerate(links):
            (x1, y1), (x2, y2) = centers.get(it["link"][0], (200, 500)), centers.get(it["link"][1], (800, 1400))
            cv = it.get("curve", 120)
            mx, my = (x1 + x2) / 2 + cv, (y1 + y2) / 2 - cv
            wdt = it.get("width", 12)
            colr = col(it.get("color", "accent"))
            h.append(f'<path id="{bid}-lk{k}" d="M{x1} {y1} Q{mx} {my} {x2} {y2}" pathLength="1" fill="none" stroke="{colr}" '
                     f'stroke-width="{wdt}" stroke-linecap="round" stroke-dasharray="1" stroke-dashoffset="1"/>')
            if it.get("arrow", True):
                h.append(f'<circle id="{bid}-lk{k}-h" cx="{x2}" cy="{y2}" r="{wdt * 1.3}" fill="{colr}" opacity="0"/>')
        h.append("</svg>")
        for k, it in enumerate(links):
            at = round(t + rel(it, default=0.5), 3)
            dd = float(it.get("dur", 0.6))
            js.append(f'tl.to("#{bid}-lk{k}",{{strokeDashoffset:0,duration:{dd},ease:"power2.inOut"}},{at});')
            if it.get("arrow", True):
                js.append(f'tl.fromTo("#{bid}-lk{k}-h",{{opacity:0,scale:.2,transformOrigin:"50% 50%"}},{{opacity:1,scale:1,duration:.25,ease:"back.out(3)"}},{round(at + dd - .05, 3)});')
            sfx.append(("scribble", at, 1))

    # ---------------------------------------------------------------- items
    firsts = []
    ats_ = []
    for i, it in enumerate(items):
        if "link" in it:
            continue
        iid = f"{bid}-{it.get('id', f'i{i}')}"
        x, y = it.get("x", 540), it.get("y", 960)
        at = round(t + rel(it, default=0.05 if i == 0 else 0.2), 3)   # the first item is on screen almost at once: frame 1 is never empty
        if not it.get("sync"):
            ats_.append(at)   # sync text waits for its spoken words: it does not fill frame 1
        firsts.append(at - t)
        ctx.setdefault("marks", []).append(round(min(t + d - 0.2, at + 0.75), 2))
        rot = it.get("rot", 0)
        kind = next((k for k in ("prop", "text", "counter", "panel", "img", "scribble", "orbit") if k in it), "shape")
        if "in" in it:
            anim = it["in"]
        else:   # patch 121: "pop" as before, or a rotating calm entrance for text when calm_in is on (same count as build.py REPEAT)
            anim = default_in(kind, ctx.get("auto_in", 0))
            if kind == "text":
                ctx["auto_in"] = ctx.get("auto_in", 0) + 1
        inner, wd, hg = "", it.get("w", 300), it.get("h", 300)
        words_js, extra_js = [], []
        item_sfx = []
        cw = None  # width used for the safe-area clamp (text: the real text width, not the box)
        if kind == "prop":
            size = it.get("size", 380)
            wd = hg = size
            svg = prop_svg(it["prop"])
            lab = f'<div class="plabel">{kw(it["label"])}</div>' if it.get("label") else ""
            inner = f'<div class="idle" id="{iid}-i" style="width:{size}px;height:{size}px">{svg}</div>{lab}'
        elif kind == "text" and it.get("arc"):
            # text on a curve around the head (r06, r09): "arc": radius in px, + = over the top like a rainbow, - = under (a smile)
            rad = float(it["arc"])
            ra = abs(rad)
            size = it.get("size", 64)
            wd, hg = int(2 * ra + size * 2), int(ra + size * 2)
            cy_ = (size * 1.4 + ra) if rad > 0 else size * 0.6
            pth = (f"M {size} {cy_:.0f} A {ra:.0f} {ra:.0f} 0 0 1 {size + 2 * ra:.0f} {cy_:.0f}" if rad > 0 else
                   f"M {size} {cy_:.0f} A {ra:.0f} {ra:.0f} 0 0 0 {size + 2 * ra:.0f} {cy_:.0f}")
            if rad < 0:
                hg = int(ra + size * 2.2)
            plen = 3.14159 * ra
            colr = col(it.get("color"), ink)
            plain = re.sub(r"\*", "", it["text"])
            inner = (f'<svg class="idle" id="{iid}-i" width="{wd}" height="{hg}" viewBox="0 0 {wd} {hg}" style="overflow:visible">'
                     f'<path id="{iid}-p" d="{pth}" fill="none"/><text font-size="{size}" font-weight="{it.get("weight", 800)}" fill="{colr}" '
                     f'text-anchor="middle" class="txt" style="filter:drop-shadow(0 4px 14px rgba(0,0,0,.55))">'
                     f'<textPath id="{iid}-tp" href="#{iid}-p" startOffset="{plen / 2:.0f}">{esc(plain)}</textPath></text></svg>')
            cw = wd
            # it slides along the curve into place (from the side it is read from), then a soft settle
            extra_js.append(f'tl.fromTo("#{iid}-tp",{{attr:{{startOffset:{plen * (1.05 if rad > 0 else -0.05):.0f}}}}},'
                            f'{{attr:{{startOffset:{plen / 2:.0f}}},duration:.7,ease:"power3.out"}},{at});')
            extra_js.append(f'tl.fromTo("#{iid}-i",{{opacity:0}},{{opacity:1,duration:.2}},{at});')
            anim = "none"
            item_sfx.append(("swish", at, 2))
        elif kind == "text":
            wd = min(it.get("w", 900), (SAFE_RIGHT - SAFE_LEFT) / cmax) if not it.get("bleed") else it.get("w", 900)
            size = it.get("size", 120)
            plain = re.sub(r"\*", "", it["text"])
            fx = it.get("fx", "")
            if fx == "stack" and re.search(r"[؀-ۿ]", plain):
                warn(f"{iid}: fx 'stack' breaks Arabic letter joining; use it for Latin words only")
                fx = ""
            lines = plain.split("\n")
            longest = max(len(x_) for x_ in lines) or 1
            if it.get("fit", True) and fx != "stack":
                size = int(min(size, 0.94 * wd / (0.60 * longest + 1.2)))
            hg = int(size * (1.3 if fx == "ribbon" else 1.25) * len(lines) + (size * 0.5 if it.get("sub") else 0))
            cw = wd if fx == "ribbon" else min(wd, int(size * (0.62 * longest + 0.8)))
            colr = col(it.get("color"), ink)
            weight = it.get("weight", 900)
            al = it.get("align", "center")
            mask = anim in ("mask",)
            sync_mode = bool(it.get("sync"))
            body = kw(it["text"], mask=mask, idp=f"{iid}-w" if (sync_mode or anim in ("mask", "typeon")) else None)
            cls = f'txt{" fx-" + fx if fx else ""}'
            sub = f'<div class="tsub" id="{iid}-sub" style="font-size:{int(size * 0.34)}px">{esc(it["sub"])}</div>' if it.get("sub") else ""
            stroke = f'--stroke:{col(it["stroke"])};' if it.get("stroke") else ""
            inner = (f'<div class="idle {cls}" id="{iid}-i" style="font-size:{size}px;font-weight:{weight};color:{colr};{stroke}'
                     f'text-align:{al}">{body}</div>{sub}')
            if anim in ("mask", "typeon") or sync_mode:
                us = units(it["text"])
                if sync_mode:
                    seq = S.sequence(us, at)
                    for k, (u, tm, found) in enumerate(seq):
                        if not found:
                            warn(f"{iid}: word '{u}' is not spoken after {at:.1f}s (timed after the previous word)")
                        words_js.append((k, round(tm, 3)))
                else:
                    gap = float(it.get("stagger", 0.1 if anim == "mask" else 0.16))
                    words_js = [(k, round(at + k * gap, 3)) for k in range(len(us))]
        elif kind == "counter":
            c = it["counter"]
            size = it.get("size", 200)
            wd, hg = it.get("w", 800), int(size * 1.55)
            cw = min(wd, int(size * 0.66 * (len(str(c.get("prefix", ""))) + len(str(int(float(c.get("to", 100))))) + len(str(c.get("suffix", "")))) + size * 0.4))
            ccol = col(it.get("color"), "var(--bg2)" if bg in ("flood", "sunburst") else "var(--accent)")
            fxc = f' fx-{it["fx"]}' if it.get("fx") else ""
            inner = (f'<div class="idle scval{fxc}" id="{iid}-i" style="font-size:{size}px;color:{ccol}"><span>{esc(c.get("prefix", ""))}</span>'
                     f'<span id="{iid}-n">0</span><span>{esc(c.get("suffix", ""))}</span></div>')
        elif kind == "panel":
            p = it["panel"]
            wd, hg = it.get("w", 800), it.get("h", 220 + 130 * len(p.get("rows", [])))
            rows = []
            for k, r in enumerate(p.get("rows", [])):
                ic = r.get("icon", "dot")
                tag = f'<b class="ptag">{esc(r["tag"])}</b>' if r.get("tag") else ""
                rows.append(f'<div class="prow" id="{iid}-r{k}"><i class="pico ic-{ic}"></i><span class="ptx">{esc(r.get("text", ""))}</span>{tag}</div>')
            head = f'<div class="ptitle">{esc(p["title"])}</div>' if p.get("title") else ""
            inner = f'<div class="idle panel{" glow" if p.get("glow", True) else ""}" id="{iid}-i">{head}{"".join(rows)}</div>'
            gap = float(p.get("gap", 0.3))
            for k, r in enumerate(p.get("rows", [])):
                tm = round(t + rel(r, default=(at - t) + 0.35 + k * gap), 3) if ("on" in r or "at" in r) else round(at + 0.35 + k * gap, 3)
                extra_js.append(f'tl.fromTo("#{iid}-r{k}",{{x:60,opacity:0}},{{x:0,opacity:1,duration:.4,ease:"power3.out"}},{tm});')
                item_sfx.append(("tick", tm, 1))
        elif kind == "img":
            wd = min(it.get("w", 600), 1000)
            ar, alpha = img_info(it.get("img"), ctx["proj"])
            # no "h": the box takes the picture's own shape (a fixed 600x750 box cropped tall product bottles: note on فاطمة IMG_1515)
            hg = it.get("h", int(wd / ar) if ar else int(wd * 1.25))
            url = copy_asset(it["img"], ctx["proj"], ctx["assets"], f"{iid}") if it.get("img") else None
            fr = it.get("frame", "cutout" if alpha else "none")     # a transparent PNG (a product cut-out) never gets a grey box
            fxi = f' img-{it["fx"]}' if it.get("fx") else ""
            if url:
                media = f'<img src="{url}" class="pimg{fxi}" style="object-fit:{it.get("fit", "contain" if (alpha or fr in ("cutout", "glass")) else "cover")}"/>'
            else:
                media = f'<div class="pimg missing">{esc(os.path.basename(str(it.get("img", "image"))))}</div>'
            shine = ""
            if it.get("shine") and url:   # a light sweep across the picture; on a cut-out it is masked by the product's own shape
                msk = f'-webkit-mask-image:url({url});mask-image:url({url});-webkit-mask-size:contain;mask-size:contain;-webkit-mask-repeat:no-repeat;mask-repeat:no-repeat;-webkit-mask-position:center;mask-position:center;' if fr == "cutout" else ""
                shine = f'<i class="ishine" style="{msk}"><b id="{iid}-sh"></b></i>'
                sh_at = it.get("shine") if isinstance(it.get("shine"), (int, float)) and not isinstance(it.get("shine"), bool) else 0.45
                extra_js.append(f'tl.fromTo("#{iid}-sh",{{xPercent:-160}},{{xPercent:260,duration:.9,ease:"power2.inOut"}},{round(at + float(sh_at), 3)});')
            refl = ' style="width:100%;height:100%;-webkit-box-reflect:below 8px linear-gradient(transparent 58%,rgba(255,255,255,.28))"' if it.get("reflect") else ' style="width:100%;height:100%"'
            inner = f'<div class="idle imgwrap frame-{fr}" id="{iid}-i"{refl}>{media}{shine}</div>'
        elif kind == "scribble":
            sk = it["scribble"]
            wd, hg = it.get("w", 500), it.get("h", 260)
            colr = col(it.get("color"), "var(--pop)")
            sw = it.get("width", 12)
            paths = SCRIBBLE.get(sk, SCRIBBLE["circle"])
            pp = "".join(f'<path id="{iid}-s{k}" d="{_scale_path(pth, wd / 200, hg / 100)}" pathLength="1" fill="none" stroke="{colr}" '
                         f'stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="1" stroke-dashoffset="1"/>'
                         for k, pth in enumerate(paths))
            inner = f'<svg class="idle" id="{iid}-i" viewBox="0 0 {wd} {hg}" width="{wd}" height="{hg}" style="overflow:visible">{pp}</svg>'
            dd = float(it.get("dur", 0.55))
            for k in range(len(paths)):
                extra_js.append(f'tl.to("#{iid}-s{k}",{{strokeDashoffset:0,duration:{dd},ease:"power2.inOut"}},{round(at + k * dd * .7, 3)});')
            anim = "none"
            item_sfx.append(("scribble", at, 2))
        elif kind == "orbit":
            r_ = it.get("r", 380)
            size = it.get("size", 150)
            names = it["orbit"]
            wd = hg = 2 * r_ + size
            kids = []
            turns = float(it.get("turns", 0.5))
            rem = max(0.5, t + d - at)
            for k, nm in enumerate(names):
                a = 2 * math.pi * k / len(names) - math.pi / 2
                cx, cy = wd / 2 + r_ * math.cos(a), hg / 2 + r_ * math.sin(a)
                kids.append(f'<div class="orbc" id="{iid}-c{k}" style="left:{cx - size / 2:.0f}px;top:{cy - size / 2:.0f}px;width:{size}px;height:{size}px">'
                            f'<div class="orbi" id="{iid}-c{k}-i" style="width:{size}px;height:{size}px">{prop_svg(nm)}</div></div>')
                extra_js.append(f'tl.fromTo("#{iid}-c{k}",{{scale:0,opacity:0}},{{scale:1,opacity:1,duration:.5,ease:"back.out(2.4)"}},{round(at + .1 * k, 3)});')
                extra_js.append(f'tl.to("#{iid}-c{k}-i",{{rotation:{-turns * 360},duration:{rem},ease:"none"}},{at});')
            ring = f'<div class="orbring" style="left:{size / 2}px;top:{size / 2}px;width:{2 * r_}px;height:{2 * r_}px"></div>' if it.get("ring", True) else ""
            inner = f'<div class="orbrot" id="{iid}-rot" style="width:100%;height:100%">{ring}{"".join(kids)}</div>'
            extra_js.append(f'tl.to("#{iid}-rot",{{rotation:{turns * 360},duration:{rem},ease:"none"}},{at});')
            anim = "none"
            item_sfx.append(("sparkle", at, 2))
        else:  # shape
            sh = it.get("shape", "circle")
            wd, hg = it.get("w", 300), it.get("h", it.get("w", 300))
            fill = col(it.get("fill"), "var(--accent)")
            op = it.get("opacity", 1)
            if sh == "burst":
                n_ = int(it.get("points", 12))
                pts = []
                for k in range(n_ * 2):
                    rr = 50 if k % 2 == 0 else 34
                    aa = math.pi * k / n_
                    pts.append(f"{50 + rr * math.sin(aa):.1f},{50 - rr * math.cos(aa):.1f}")
                inner = (f'<svg class="idle" id="{iid}-i" viewBox="0 0 100 100" style="width:100%;height:100%;opacity:{op}">'
                         f'<polygon points="{" ".join(pts)}" fill="{fill}"/></svg>')
            elif sh == "ring":
                inner = f'<div class="idle" id="{iid}-i" style="width:100%;height:100%;border:{it.get("width", 10)}px solid {fill};border-radius:50%;opacity:{op};box-sizing:border-box"></div>'
            elif sh == "bracket":
                lw = it.get("width", 10)
                ln = it.get("len", 0.22)
                pth = (f"M {ln * 100} 2 L 2 2 L 2 {ln * 100} M {100 - ln * 100} 2 L 98 2 L 98 {ln * 100} "
                       f"M 2 {100 - ln * 100} L 2 98 L {ln * 100} 98 M 98 {100 - ln * 100} L 98 98 L {100 - ln * 100} 98")
                inner = (f'<svg class="idle" id="{iid}-i" viewBox="0 0 100 100" preserveAspectRatio="none" style="width:100%;height:100%;opacity:{op}">'
                         f'<path d="{pth}" fill="none" stroke="{fill}" stroke-width="{lw}" vector-effect="non-scaling-stroke" stroke-linecap="square"/></svg>')
            elif sh == "chevron":
                cv = "".join(f'<polyline points="{6 + k * 32},10 {28 + k * 32},50 {6 + k * 32},90" fill="none" stroke="{fill}" '
                             f'stroke-width="{it.get("width", 12)}" vector-effect="non-scaling-stroke" stroke-linejoin="miter" opacity="{1 - k * .28:.2f}"/>'
                             for k in range(3))
                inner = f'<svg class="idle" id="{iid}-i" viewBox="0 0 100 100" preserveAspectRatio="none" style="width:100%;height:100%;opacity:{op}">{cv}</svg>'
            else:
                rad = {"circle": "50%", "rect": f'{it.get("r", 24)}px', "pill": "999px", "bar": "8px"}.get(sh, "50%")
                blur = f"filter:blur({it['blur']}px);" if it.get("blur") else ""
                inner = f'<div class="idle" id="{iid}-i" style="width:100%;height:100%;background:{fill};border-radius:{rad};opacity:{op};{blur}"></div>'
        # ---- safe area
        if not it.get("bleed") and kind not in ("shape",) and not (kind == "img" and it.get("bleed")):
            nx, ny, moved = safe_box(x, y, cw or wd, hg, rot, cmax)
            if (cw or wd) > (SAFE_RIGHT - SAFE_LEFT) / cmax + 4 or hg > (SAFE_BOTTOM - SAFE_TOP) / cmax + 4:
                warn(f"{iid}: bigger than the safe area at camera zoom x{cmax:.2f} ({(cw or wd):.0f}x{hg:.0f} px vs "
                     f"{(SAFE_RIGHT - SAFE_LEFT) / cmax:.0f}x{(SAFE_BOTTOM - SAFE_TOP) / cmax:.0f}); make it smaller, lower the camera zoom, or set bleed:true")
            if moved:
                warn(f"{iid}: moved into the platform safe area (x {x:.0f}->{nx:.0f}, y {y:.0f}->{ny:.0f}); set bleed:true if it must touch the edge")
                x, y = nx, ny
        tilt = it.get("tilt")
        origin = "50% 100%" if anim == "grow" else "50% 50%"
        dim = ' style="opacity:.32"' if it.get("dim") else ""
        h.append(f'<div class="it" id="{iid}"{" data-bleed=1" if (it.get("bleed") or kind == "shape") else ""}{" data-pass=1" if it.get("pass") else ""} style="left:{x - wd / 2:.0f}px;top:{y - hg / 2:.0f}px;width:{wd:.0f}px;height:{hg:.0f}px;'
                 f'transform-origin:{origin}">' + (f'<div class="dimwrap"{dim}>{inner}</div>' if it.get("dim") else inner) + '</div>')
        # ---- entrance
        if kind == "text" and (words_js):
            grp = anim
            us_n = len(words_js)
            for k, tm in words_js:
                if grp == "mask":
                    js.append(f'tl.fromTo("#{iid}-w{k} .wi",{{yPercent:118}},{{yPercent:0,duration:.55,ease:"power4.out"}},{tm});')
                elif grp == "typeon":
                    js.append(f'tl.fromTo("#{iid}-w{k}",{{opacity:0}},{{opacity:1,duration:.05}},{tm});')
                else:  # synced words use the chosen entrance, one word at a time
                    f_, t_, du_, ea_ = ENTER.get(grp, ENTER["pop"])
                    if grp in ("left", "right"):
                        du_, ea_ = calm_move(f_.get("x", 0), du_, ea_)
                    fj = ",".join(f"{a}:{json.dumps(b_)}" for a, b_ in f_.items())
                    tj = ",".join(f"{a}:{json.dumps(b_)}" for a, b_ in t_.items())
                    js.append(f'tl.fromTo("#{iid}-w{k}",{{{fj}}},{{{tj},duration:{du_},ease:"{ea_}"}},{tm});')
            if grp not in ("mask", "typeon"):
                _text_overshoot(iid, grp, ENTER.get(grp, ENTER["pop"])[3], "in" in it)
            if it.get("sync") and grp not in ("mask", "typeon"):
                js.append(f'tl.set("#{iid}",{{opacity:1}},{at});')
                # words start hidden until their own time
                js.append(f'tl.set("#{iid} .w",{{opacity:0}},0);' if grp != "pop" else f'tl.set("#{iid} .w",{{opacity:0}},0);')
            if it.get("sync"):
                for k, tm in words_js[:8]:
                    item_sfx.append(("tick", tm, 1))
            else:
                item_sfx.append((SFX_FOR.get(grp) or "swish", at, 2))
            if grp in ("mask", "typeon"):
                js.append(f'tl.set("#{iid}",{{opacity:1}},0);')
        elif anim != "none":
            frm, to, dur_, ease = ENTER.get(anim, ENTER["pop"])
            frm, to = dict(frm), dict(to)
            if rot and "rotation" not in to:
                to["rotation"] = rot
                frm.setdefault("rotation", rot)
            target = f"#{iid} .w" if (kind == "text" and anim in ("slam", "rise", "pop", "settle")) else f"#{iid}"
            stag = ",stagger:.09" if target.endswith(".w") else ""
            f_js = ",".join(f'{k}:{json.dumps(v)}' for k, v in frm.items())
            t_js = ",".join(f'{k}:{json.dumps(v)}' for k, v in to.items())
            spr = it.get("spring", b.get("spring", SPRING_DEFAULT.get(anim)))
            if CALM_IN and anim == "pop" and "spring" not in it and "spring" not in b and kind != "text" and calm_text():
                spr = "snappy"   # patch 121: objects keep a spring, a small one (5.5%, motion-craft 5: 3-8% on objects)
            if anim in ("left", "right"):   # patch 121 distance rule (calm_in): 1300 px no longer jumps ~350 px in frame 1
                dur_, ease = calm_move(frm.get("x", 0), dur_, ease)
            if anim == "fade":
                warn(f"{iid}: 'fade' enter is a drift + fade (bare fades read as unfinished); pick rise/pop for a stronger entrance")
            if spr and spr is not True and spr != "none" and anim not in ("swipe", "wipe", "drop", "stamp"):
                ease_js, dur_ = f'SP("{spr}")', round(dur_ * 1.25, 3)
            else:
                ease_js = f'"{ease}"'
            if kind == "text":
                _text_overshoot(iid, anim, ease_js, "in" in it)
            js.append(f'tl.fromTo("{target}",{{{f_js}}},{{{t_js},duration:{dur_},ease:{ease_js}{stag}}},{at});')
            if anim in ("slam", "stamp", "drop"):
                hits.append(round(at + (dur_ * 0.55 if anim == "slam" else dur_ * 0.9), 3))
            sr = it.get("sfx") if "sfx" in it else SFX_FOR.get(anim)
            if sr and kind in ("prop", "shape", "text", "counter", "panel", "img"):
                if kind == "text" and anim == "slam":
                    sr = "impact" if i == 0 else "thud"
                if kind == "img":
                    sr = "paper" if it.get("frame") in ("paper", "tape", "polaroid") and not it.get("sfx") else sr
                if kind == "panel" and not it.get("sfx"):
                    sr = "ui"
                if kind == "shape" and it.get("shape") in ("bar",) and anim == "grow":
                    sr = "swish"
                item_sfx.append((sr, at, 2))
        elif "rot" in it and kind not in ("orbit",):
            js.append(f'tl.set("#{iid}",{{rotation:{rot}}},0);')
        if anim in ("mask", "typeon") and kind != "text":
            pass
        if kind == "text":
            fx = it.get("fx", "")
            if fx == "ribbon":
                js.append(f'tl.fromTo("#{iid}-i",{{scaleX:0,transformOrigin:"100% 50%"}},{{scaleX:1,duration:.4,ease:"power3.out"}},{at});')
            if fx == "glitch":
                js.append(f'tl.fromTo("#{iid}-i",{{x:-14}},{{x:0,duration:.05,repeat:5,yoyo:true,ease:"none"}},{at});')
                item_sfx.append(("glitch", at, 2))
            if fx in ("metal", "neon"):
                item_sfx.append(("sparkle", round(at + .25, 3), 1))
            if not words_js:
                js.append(f'tl.fromTo("#{iid} .hl",{{scaleX:0}},{{scaleX:1,duration:.35,ease:"power3.inOut"}},{round(at + .35, 3)});')
            elif it.get("in") in ("mask", "typeon") or it.get("sync"):
                js.append(f'tl.fromTo("#{iid} .hl",{{scaleX:0}},{{scaleX:1,duration:.35,ease:"power3.inOut"}},{round(at + .5, 3)});')
            if it.get("sub"):
                js.append(f'tl.fromTo("#{iid}-sub",{{opacity:0,y:18}},{{opacity:.9,y:0,duration:.45,ease:"power3.out"}},{round(at + .35, 3)});')
        if kind == "counter":
            c = it["counter"]
            dec = int(c.get("decimals", 0))
            dd = float(c.get("dur", 1.2))
            js.append(f'(function(){{const o={{v:0}};const el=document.getElementById("{iid}-n");tl.fromTo(o,{{v:0}},{{v:{float(c["to"])},duration:{dd},'
                      f'ease:"power2.out",onUpdate:()=>{{el.textContent=o.v.toLocaleString("en-US",{{minimumFractionDigits:{dec},maximumFractionDigits:{dec}}})}}}},{at});}})();')
            item_sfx.append(("tick", at, 1))
        if tilt:
            js.append(f'tl.set("#{iid}-i",{{rotationX:{tilt.get("rx", 0)},rotationY:{tilt.get("ry", 0)},rotationZ:{tilt.get("rz", 0)},transformPerspective:1000}},0);')
        js += extra_js
        # ---- idle motion
        idle = it.get("idle")
        if idle in IDLE:
            v, per = IDLE[idle]
            dur_e = ENTER.get(anim, ENTER["pop"])[2] if anim != "none" else 0.3
            rem = max(0.5, t + d - (at + dur_e))
            if idle == "spin":
                js.append(f'tl.to("#{iid}-i",{{rotation:360,duration:{rem},ease:"none"}},{round(at + dur_e, 3)});')
            else:
                # items with the same idle used to breathe in lockstep (same period, same size): a template tell. Each item gets its
                # own period (0.8-1.25x) and size (0.7-1.3x), and float / sway / wiggle may go the other way
                r1, r2, r3 = (hash01("idle", iid, k) for k in (1, 2, 3))
                per = round(per * (0.8 + 0.45 * r1), 3)
                amp, sign = 0.7 + 0.6 * r2, (-1 if r3 < 0.4 and idle in ("float", "sway", "wiggle") else 1)
                vv = {k: (round(1 + (val - 1) * amp, 4) if k == "scale" else round(val * amp * sign, 2)) if isinstance(val, (int, float)) else val
                      for k, val in v.items()}
                reps = max(1, int(rem / per))
                reps += reps % 2 == 0
                js.append(f'tl.to("#{iid}-i",{{{",".join(f"{k}:{json.dumps(val)}" for k, val in vv.items())},duration:{per / 2},yoyo:true,repeat:{reps}}},{round(at + dur_e, 3)});')
                if idle in ("float", "sway"):
                    # one axis on a loop is a metronome (2026-11-02, "not smooth / AI"): a slower drift on the other axis at a golden-ratio
                    # period, so the path never repeats exactly, like something really hanging in the air
                    ax, main = ("x", "y") if idle == "float" else ("y", "x")
                    per2 = round(per * 1.618, 3)
                    reps2 = max(1, int(rem / per2))
                    reps2 += reps2 % 2 == 0
                    a2 = round(abs(vv[main]) * 0.45 * (1 if hash01("idle", iid, 4) < 0.5 else -1), 2)
                    js.append(f'tl.to("#{iid}-i",{{{ax}:{a2},duration:{per2 / 2},yoyo:true,repeat:{reps2},ease:"sine.inOut"}},{round(at + dur_e, 3)});')
        # ---- leave
        if it.get("leave") is not None:
            lv = round(t + rel({"on": it["leave"]} if isinstance(it["leave"], str) else {"at": it["leave"]}, default=d - 0.5), 3)
            js.append(f'tl.to("#{iid}",{{opacity:0,scale:.85,duration:.25,ease:"power2.in"}},{lv});')
        if it.get("sfx") is False:
            item_sfx = []
        elif isinstance(it.get("sfx"), str) and anim == "none":
            item_sfx.append((it["sfx"], at, 2))
        sfx += item_sfx
    h.append("</div></div>")  # camo, cam
    h.append("</div></div>")  # shk, scin
    if firsts and min(firsts) > 0.6 and b.get("bg", "gradient") != "none":
        warn(f"{bid}: the scene is empty for the first {min(firsts):.1f}s (first item at {min(firsts):.1f}s): put an item at <= 0.3s or start the scene later")

    # ---------------------------------------------------------------- camera
    cam = b.get("camera", {"from": 1.0, "to": 1.06})
    h.append("</section>")
    tp = ",transformPerspective:1400"
    if isinstance(cam, dict):
        r3 = any(k in cam for k in ("rx", "ry", "rx0", "ry0"))
        p3 = tp if r3 else ""
        js.append(f'tl.fromTo("#{bid}-cam",{{scale:{cam.get("from", 1.0)},x:{cam.get("x0", 0)},y:{cam.get("y0", 0)},'
                  f'rotationX:{cam.get("rx0", 0)},rotationY:{cam.get("ry0", 0)}{p3}}},'
                  f'{{scale:{cam.get("to", 1.06)},x:{cam.get("x", 0)},y:{cam.get("y", 0)},rotationX:{cam.get("rx", 0)},rotationY:{cam.get("ry", 0)},'
                  f'duration:{d},ease:"{cam.get("ease", "none")}"{p3}}},{t});')
    else:
        js.append(f'tl.set("#{bid}-cam",{{scale:1}},{t});')
        for mv in cam:
            p3 = tp if ("rx" in mv or "ry" in mv) else ""
            rr = (f',rotationX:{mv["rx"]}' if "rx" in mv else "") + (f',rotationY:{mv["ry"]}' if "ry" in mv else "")
            js.append(f'tl.to("#{bid}-cam",{{scale:{mv.get("scale", 1.2)},x:{mv.get("x", 0)},y:{mv.get("y", 0)}{rr},duration:{mv.get("dur", 0.9)},'
                      f'ease:"{mv.get("ease", "power2.inOut")}"{p3}}},{round(t + float(mv["t"]), 3)});')
    if ats_ and b.get("bg", "grid") not in ("none",) and min(ats_) - t > 0.25 and not b.get("allow_empty_start"):
        warn(f"{bid}: nothing enters until {min(ats_) - t:.2f}s after the scene starts: frame 1 would be an empty background (put an item at <= 0.25s or set allow_empty_start)")
    # scene ENTER: how the scene replaces the shot under it ("in": iris | wipe | push | zoom | flash | fade | cut | none);
    # patch 125: the code lives in enter_js(), shared with custom beats (build.py b_custom) when they set "in"
    _ej, _es, _fl = enter_js(bid, t, b.get("in"), f"#{bid}-in")
    js += _ej
    sfx += _es
    if _fl:
        h.insert(1, f'<i class="scflash" id="{bid}-fl"></i>')
    # camera shake on the hard hits (and on the scene start when "hit" is set): "shake": true or a strength in px
    shk = b.get("shake")
    if shk:
        amp = 14 if shk is True else float(shk)
        for ht in sorted(set(([t] if b.get("hit") else []) + hits)):
            if ht < t + d - 0.2:
                js.append(f'tl.to("#{bid}-shk",{{keyframes:[{{x:{-amp},y:{amp * .4:.1f},duration:.035}},{{x:{amp * .8:.1f},y:{-amp * .5:.1f},duration:.035}},'
                          f'{{x:{-amp * .5:.1f},y:{amp * .3:.1f},duration:.035}},{{x:{amp * .25:.1f},y:{-amp * .15:.1f},duration:.035}},{{x:0,y:0,duration:.05}}],ease:"none"}},{ht});')
    js += exit_js(bid, t, d, b.get("out", "slide"), f"#{bid}-in", f"#{bid}-out")   # patch 116: default = clean move + opacity
    _flush_overshoot(bid)
    return "\n".join(h), "\n".join(js), sfx


# ---------------------------------------------------------------- scene in / out (patch 125: shared by scene and custom beats)
# No filter anywhere (ziad-rules 6). The speaker layer (#whip) moves only in push / zoom, and a push of it carries motionBlur:false
# so MB() never blurs his footage (the build's own motion blur is for graphics). "cut" / "custom" / "none" write no code: a planned
# hard cut, or the beat's own js brings it in / takes it out (build.py stops warning about it).
ENTER_KINDS = ("iris", "wipe", "push", "zoom", "flash", "fade")
EXIT_KINDS = ("iris", "wipe", "push", "slide", "zoom", "fade", "whip")
PLANNED = ("cut", "custom", "none")
ENTER_LEN = {"iris": .5, "wipe": .42, "push": .45, "zoom": .4, "flash": .35, "fade": .35}


def inout_kind(v, side):
    """Patch 126: the kind in a planned in / out (03_plan/scenes.json "in" / "out", the same words a reel.json beat takes). The plan may
    add a note after the kind ("wipe: the map wipes in from his hand", "custom · he shrinks into the pin"). Returns (kind, ok):
    kind = the first word lower-cased ("" when empty), ok = it is a known kind for that side (in: ENTER_KINDS + PLANNED, out:
    EXIT_KINDS minus whip + PLANNED)."""
    if not isinstance(v, str) or not v.strip():
        return "", False
    k = re.split(r"[\s:·,;(\-–—/]+", v.strip().lower(), maxsplit=1)[0]
    known = ENTER_KINDS + PLANNED if side == "in" else tuple(x for x in EXIT_KINDS if x != "whip") + PLANNED
    return k, k in known


def enter_js(bid, t, sin, sel, origin="50% 45%", nomb=False):
    """The entrance of a full scene: (js lines, sfx, needs the flash element). sel = what moves in (scene: #bNN-in, custom: #bNN)."""
    js, sfx = [], []
    mb = ",motionBlur:false" if nomb else ""
    if sin in (None, "", False) or sin in PLANNED:
        return js, sfx, False
    if sin == "iris":
        js.append(f'tl.fromTo("{sel}",{{clipPath:"circle(0% at {origin})"}},{{clipPath:"circle(150% at {origin})",duration:.5,ease:"power3.inOut"}},{t});')
        sfx.append(("swish", t, 2))
    elif sin == "wipe":     # from the right: the direction Arabic is read
        js.append(f'tl.fromTo("{sel}",{{clipPath:"inset(0% 0% 0% 100%)"}},{{clipPath:"inset(0% 0% 0% 0%)",duration:.42,ease:"power3.inOut"}},{t});')
        sfx.append(("swish", t, 2))
    elif sin == "push":     # the scene pushes the shot out to the left (both move together; the shot is never motion-blurred)
        js.append(f'tl.fromTo("{sel}",{{x:1080}},{{x:0,duration:.45,ease:"power4.inOut"{mb}}},{t});'
                  f'tl.fromTo("#whip",{{x:0}},{{x:-1080,duration:.45,ease:"power4.inOut",immediateRender:false,motionBlur:false}},{t});tl.set("#whip",{{x:0}},{round(t + .46, 3)});')
    elif sin == "zoom":     # zoom-through: the shot rushes into the camera, the scene lands on it (no filter blur: ziad-rules 6, patch 116)
        js.append(f'tl.fromTo("{sel}",{{scale:1.5,opacity:0}},{{scale:1,opacity:1,duration:.4,ease:"expo.out"{mb}}},{t});'
                  f'tl.fromTo("#whip",{{scale:1}},{{scale:1.35,duration:.4,ease:"power2.in",immediateRender:false}},{t});tl.set("#whip",{{scale:1}},{round(t + .41, 3)});')
    elif sin == "flash":
        js.append(f'tl.fromTo("#{bid}-fl",{{opacity:1}},{{opacity:0,duration:.35,ease:"power2.out"}},{t});')
        return js, sfx, True
    elif sin == "fade":     # patch 125: a plain cross-dissolve over what is under it (build.py holds the scene before under it)
        js.append(f'tl.fromTo("{sel}",{{opacity:0}},{{opacity:1,duration:.35,ease:"power2.out"}},{t});')
    else:
        warn(f'{bid}: "in": {sin!r} is not an entrance ({" / ".join(ENTER_KINDS + PLANNED)}): a hard cut')
    return js, sfx, False


def exit_js(bid, t, d, out, in_sel, out_sel, origin="50% 45%", nomb=False):
    """The exit of a full scene. in_sel = the clipped / pushed layer, out_sel = the layer that slides / zooms / fades away (a scene
    keeps its background there; a custom beat passes #bNN for both, so the whole scene leaves and shows what is under it)."""
    js = []
    mb = ",motionBlur:false" if nomb else ""
    if out in (None, "", False) or out in PLANNED:
        return js
    if out == "whip" and not ALLOW_BLUR:
        out = "slide"
    if out == "iris":
        js.append(f'tl.to("{in_sel}",{{clipPath:"circle(0% at {origin})",duration:.42,ease:"power3.inOut"}},{round(t + d - .42, 3)});')
    elif out == "wipe":
        js.append(f'tl.to("{in_sel}",{{clipPath:"inset(0% 100% 0% 0%)",duration:.4,ease:"power3.inOut"}},{round(t + d - .4, 3)});')
    elif out == "push":      # the shot pushes the scene out (the shot comes back in from the right, never motion-blurred)
        js.append(f'tl.to("{in_sel}",{{x:-1080,duration:.42,ease:"power4.inOut"{mb}}},{round(t + d - .42, 3)});'
                  f'tl.fromTo("#whip",{{x:1080}},{{x:0,duration:.42,ease:"power4.inOut",immediateRender:false,motionBlur:false}},{round(t + d - .42, 3)});')
    elif out == "whip":   # only with "allow_blur": true
        js.append(f'tl.to("{out_sel}",{{x:-1200,filter:"blur(22px)",duration:.32,ease:"power3.in"}},{round(t + d - .32, 3)});')
    elif out == "slide":   # leaves to the left, the way Arabic reads on; MB() adds the motion blur
        js.append(f'tl.to("{out_sel}",{{x:-420,opacity:0,duration:.32,ease:"power3.in"{mb}}},{round(t + d - .32, 3)});')
    elif out == "zoom":
        js.append(f'tl.to("{out_sel}",{{scale:1.6,opacity:0,duration:.3,ease:"power2.in"{mb}}},{round(t + d - .3, 3)});')
    elif out == "fade":
        js.append(f'tl.to("{out_sel}",{{opacity:0,scale:1.06,duration:.3,ease:"power2.in"{mb}}},{round(t + d - .3, 3)});')
    else:
        warn(f'{bid}: "out": {out!r} is not an exit ({" / ".join(EXIT_KINDS + PLANNED)}): a hard cut')
    return js


def enter_exit(bid, t, d, sin, out, sel, origin="50% 45%", nomb=False):
    """Patch 125: the scene in / out for a custom beat (build.py b_custom, only when the beat sets "in" / "out"): the section itself
    moves (HyperFrames hides clips with visibility, so its opacity / clip-path / transform are free). Returns (js, sfx, flash)."""
    js, sfx, fl = enter_js(bid, t, sin, sel, origin, nomb)
    js += exit_js(bid, t, d, out, sel, sel, origin, nomb)
    return js, sfx, fl


# ---------------------------------------------------------------- static timeline of custom js (patch 125)
# The beat's own js runs in node against a recording stub of `tl` (with the real K kit), so tween start times are real numbers even
# when written as at(72.9) / {{T}}+.3 / a loop. build.py uses it to see whether a full custom beat fades itself in (then the scene
# before it is held under it) and whether it leaves by itself (else HARD EXIT). No node / an error = None (those two are skipped).
_TL_HARNESS = r"""
const fs = require("fs");
const IN = JSON.parse(fs.readFileSync(0, "utf8"));
const num = (v) => typeof v === "number" ? v : (typeof v === "string" && /^\s*-?[\d.]+\s*$/.test(v) ? +v : null);
const any = new Proxy(function () {}, {get: (o, k) => k === Symbol.toPrimitive ? (() => 0) : k === "length" ? 0 : any,
                                       apply: () => any, construct: () => any});
const op0 = (v) => !!v && typeof v === "object" && (num(v.opacity) === 0 || num(v.autoAlpha) === 0);
const dur = (v) => { v = v || {}; let d = num(v.duration); if (d === null) d = Array.isArray(v.keyframes) ? v.keyframes.reduce((a, k) => a + (num(k && k.duration) || 0), 0) : 0.5;
  const r = num(v.repeat) || 0; return r > 0 ? d * (1 + r) : d; };
const out = {};
for (const [bid, code] of Object.entries(IN.beats)) {
  const rec = [];
  const push = (m, s, f, v, p) => { rec.push([m, typeof s === "string" ? s : "?", num(p), m === "set" ? 0 : dur(v),
    m === "from" ? op0(v) : op0(f), m === "from" ? false : op0(v), !!(f && f.clipPath) || !!(m === "from" && v && v.clipPath)]); return tl; };
  const tl = {to: (s, v, p) => push("to", s, null, v, p), from: (s, v, p) => push("from", s, null, v, p),
              fromTo: (s, f, v, p) => push("fromTo", s, f, v, p), set: (s, v, p) => push("set", s, null, v, p),
              add: () => tl, call: () => tl, addLabel: () => tl, duration: () => 0, getChildren: () => []};
  const SP = () => (p) => p;
  try {
    const K = new Function("tl", "SP", "document", "window", "gsap", "CALM_IN", "CALM_MOVE", IN.kit + "\nreturn K;")(tl, SP, any, any, any, false, false);
    new Function("tl", "K", "SP", "document", "window", "gsap", "LAYOUT", "CALM_IN", "CALM_MOVE", code)(tl, K, SP, any, any, any, any, false, false);
    out[bid] = rec;
  } catch (e) { out[bid] = {error: String(e && e.message || e).slice(0, 160)}; }
}
process.stdout.write(JSON.stringify(out));
"""


def beat_tweens(js_by_bid, kit_js):
    """{bid: js} -> {bid: [[method, selector, start, dur, from_opacity_0, to_opacity_0, clip_from], ...] | {"error": ...}} or None."""
    import shutil as _sh
    import subprocess as _sp
    node = _sh.which("node")
    if not node or not js_by_bid:
        return None
    try:
        r = _sp.run([node, "-e", _TL_HARNESS], input=json.dumps({"beats": js_by_bid, "kit": kit_js}), capture_output=True,
                    text=True, encoding="utf-8", timeout=30)
        return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None
    except Exception:  # noqa: BLE001  (a static helper must never stop the build)
        return None


SCENE_CSS = """
.cam,.camo{{position:absolute;inset:0;transform-origin:50% 50%;}}
.scin,.shk{{position:absolute;inset:0;}}
.scflash{{position:absolute;inset:0;z-index:5;background:#fff;opacity:0;pointer-events:none;}}
.ishine{{position:absolute;inset:0;overflow:hidden;pointer-events:none;}}
.ishine b{{position:absolute;top:-10%;left:0;width:38%;height:120%;background:linear-gradient(105deg,transparent 20%,rgba(255,255,255,.6) 50%,transparent 80%);}}
.frame-glass{{box-sizing:border-box;padding:7%;border-radius:44px;background:linear-gradient(160deg,rgba(255,255,255,.2),rgba(255,255,255,.05));border:2px solid rgba(255,255,255,.3);box-shadow:0 34px 90px rgba(0,0,0,.45),0 0 70px color-mix(in srgb,var(--accent) 28%,transparent);backdrop-filter:blur(12px);overflow:visible;}}
.frame-glass .pimg{{filter:drop-shadow(0 18px 26px rgba(0,0,0,.35));}}
.it{{position:absolute;}}
.it .idle{{position:relative;}}
.dimwrap{{width:100%;height:100%;}}
.it svg{{width:100%;height:100%;overflow:visible;filter:drop-shadow(0 14px 22px rgba(0,0,0,.28));}}
.scene{{--p1:var(--accent);--p2:var(--bg2);--p3:var(--ink);--p4:var(--pop);}}
.scene.light{{--p3:#ffffff;}}
.links{{position:absolute;inset:0;width:100%;height:100%;}}
.links path,.links circle{{filter:none;}}
.txt{{direction:rtl;font-family:"{latin}","{display}";line-height:1.25;}}
.tsub{{direction:rtl;text-align:center;font-family:"{latin}","{body}";font-weight:500;color:var(--ink-s,var(--ink));opacity:0;margin-top:.15em;line-height:1.3;}}
.plabel{{position:absolute;left:50%;top:100%;transform:translateX(-50%);white-space:nowrap;direction:rtl;font-family:"{latin}","{display}";font-weight:800;font-size:54px;color:var(--ink-s,var(--ink));margin-top:8px;}}
.scval{{position:relative;direction:ltr;text-align:center;display:block;font-family:"{latin}";font-weight:900;color:var(--accent);line-height:1.1;}}
.bg-paper{{background:#F2EDE3 !important;}}
.bg-solid{{background:var(--bg2);}}
.bg-flood{{background:var(--accent) !important;}}
.bg-grid{{background-color:var(--bg2);background-image:linear-gradient(rgba(255,255,255,.07) 2px,transparent 2px),linear-gradient(90deg,rgba(255,255,255,.07) 2px,transparent 2px);background-size:120px 120px;}}
.bg-dots{{background-color:var(--bg2);background-image:radial-gradient(rgba(255,255,255,.16) 6px,transparent 7px);background-size:60px 60px;}}
.bg-stripes{{background-color:var(--bg2);background-image:repeating-linear-gradient(135deg,rgba(255,255,255,.06) 0 40px,transparent 40px 120px);background-size:170px 170px;}}
.bg-checker{{background-color:var(--bg2);background-image:conic-gradient(rgba(255,255,255,.07) 25%,transparent 0 50%,rgba(255,255,255,.07) 0 75%,transparent 0);background-size:180px 180px;}}
.bg-spot{{background:radial-gradient(90% 60% at 50% 100%,var(--bg1),var(--bg2));}}
.spotlight{{position:absolute;width:1100px;height:1100px;margin:-550px 0 0 -550px;border-radius:50%;background:radial-gradient(circle,rgba(255,255,255,.34),rgba(255,255,255,.08) 45%,transparent 70%);filter:blur(10px);}}
.sunburst{{position:absolute;left:-90%;top:-60%;width:280%;height:220%;transform-origin:50% 46%;}}
.vig{{position:absolute;inset:0;background:radial-gradient(75% 60% at 50% 45%,transparent 45%,rgba(0,0,0,.42));pointer-events:none;}}
.ht{{position:absolute;inset:0;pointer-events:none;background-image:radial-gradient(circle,rgba(0,0,0,.34) 34%,transparent 36%);background-size:24px 24px;}}
.ht-bottom{{-webkit-mask-image:linear-gradient(to top,#000,transparent 62%);mask-image:linear-gradient(to top,#000,transparent 62%);}}
.ht-top{{-webkit-mask-image:linear-gradient(to bottom,#000,transparent 62%);mask-image:linear-gradient(to bottom,#000,transparent 62%);}}
.ht-full{{opacity:.5;}}
.sweep{{position:absolute;top:-10%;left:0;width:340px;height:120%;background:linear-gradient(90deg,transparent,rgba(255,255,255,.34),transparent);transform:skewX(-18deg);opacity:0;pointer-events:none;}}
.parts{{position:absolute;inset:0;pointer-events:none;}}
.pt{{position:absolute;border-radius:50%;opacity:0;}}
.scene.light .txt,.scene.light .plabel,.scene.light .tsub{{color:var(--bg2);}}
.mask{{display:inline-block;overflow:hidden;vertical-align:top;padding:0 .14em .12em;margin:0 -.14em;}}
.mask .wi{{display:inline-block;position:relative;}}
.kw>.wi{{position:relative;}}
.fx-metal .wi,.fx-metal .kw>span,.fx-metal .kw{{position:static;}}
.fx-metal{{filter:drop-shadow(0 5px 0 rgba(96,42,4,.95)) drop-shadow(0 12px 0 rgba(60,24,2,.75)) drop-shadow(0 0 34px color-mix(in srgb,var(--accent) 55%,transparent));}}
.fx-metal .w:not(.kw),.fx-metal .kw>span{{background:linear-gradient(180deg,#fff8dc 0%,var(--accent) 40%,color-mix(in srgb,var(--accent) 50%,#5a2200) 58%,var(--pop) 100%);-webkit-background-clip:text;background-clip:text;color:transparent;-webkit-text-fill-color:transparent;}}
.fx-metal .hl{{display:none;}}
.fx-neon .w{{color:#fff;text-shadow:0 0 6px #fff,0 0 20px var(--accent),0 0 48px var(--accent),0 0 96px var(--accent);}}
.fx-neon .hl{{display:none;}}
.fx-outline .w,.fx-outline .kw>span{{color:var(--bg2);-webkit-text-fill-color:var(--bg2);-webkit-text-stroke:5px var(--stroke,var(--ink));paint-order:stroke fill;}}
.fx-outline .hl{{display:none;}}
.fx-shadow .w{{text-shadow:0 4px 0 rgba(0,0,0,.35),0 8px 0 rgba(0,0,0,.3),0 12px 0 rgba(0,0,0,.24),0 22px 34px rgba(0,0,0,.4);}}
.fx-shadow .w.kw{{text-shadow:none;}}
.fx-glitch .w{{text-shadow:-5px 0 #ff2d55,5px 0 #22d3ee;}}
.fx-ribbon{{background:var(--accent);color:var(--accentInk)!important;padding:.08em .4em;box-sizing:border-box;}}
.fx-ribbon .kw{{color:var(--bg2);}}
.fx-ribbon .hl{{background:rgba(0,0,0,.14);}}
.fx-stack{{writing-mode:vertical-rl;text-orientation:upright;letter-spacing:.02em;line-height:1;}}
.scval.fx-metal,.scval.fx-metal span{{background:linear-gradient(180deg,#fff8dc 0%,var(--accent) 40%,color-mix(in srgb,var(--accent) 50%,#5a2200) 58%,var(--pop) 100%);-webkit-background-clip:text;background-clip:text;color:transparent!important;-webkit-text-fill-color:transparent;}}
.scval.fx-outline,.scval.fx-outline span{{color:var(--bg2)!important;-webkit-text-fill-color:var(--bg2);-webkit-text-stroke:5px var(--stroke,var(--ink-s,var(--ink)));paint-order:stroke fill;}}
.panel{{width:100%;height:100%;box-sizing:border-box;padding:34px 36px;border-radius:40px;direction:rtl;background:linear-gradient(160deg,rgba(255,255,255,.16),rgba(255,255,255,.05));border:2px solid rgba(255,255,255,.24);box-shadow:0 30px 80px rgba(0,0,0,.45);backdrop-filter:blur(10px);}}
.panel.glow{{box-shadow:0 30px 80px rgba(0,0,0,.45),0 0 70px color-mix(in srgb,var(--accent) 30%,transparent),inset 0 0 0 2px color-mix(in srgb,var(--accent) 35%,transparent);}}
.ptitle{{font-family:"{latin}","{display}";font-weight:800;font-size:48px;color:var(--ink);margin-bottom:22px;}}
.prow{{display:flex;align-items:center;gap:22px;padding:18px 22px;margin-bottom:14px;border-radius:26px;background:rgba(255,255,255,.08);opacity:0;}}
.ptx{{flex:1;font-family:"{latin}","{body}";font-weight:600;font-size:44px;color:var(--ink);}}
.ptag{{font-family:"{latin}";font-weight:700;font-size:30px;color:var(--accentInk);background:var(--accent);border-radius:999px;padding:6px 20px;}}
.pico{{width:58px;height:58px;border-radius:50%;flex:none;background:var(--accent);position:relative;}}
.pico::after{{content:"";position:absolute;inset:0;background:var(--accentInk);}}
.ic-check::after{{-webkit-mask:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><path d='M6 12.5l4 4 8-9' fill='none' stroke='black' stroke-width='3' stroke-linecap='round' stroke-linejoin='round'/></svg>") center/62% no-repeat;mask:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><path d='M6 12.5l4 4 8-9' fill='none' stroke='black' stroke-width='3' stroke-linecap='round' stroke-linejoin='round'/></svg>") center/62% no-repeat;}}
.ic-cross{{background:#ff5a5f;}}
.ic-cross::after{{background:#fff;-webkit-mask:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><path d='M7 7l10 10M17 7L7 17' fill='none' stroke='black' stroke-width='3' stroke-linecap='round'/></svg>") center/62% no-repeat;mask:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><path d='M7 7l10 10M17 7L7 17' fill='none' stroke='black' stroke-width='3' stroke-linecap='round'/></svg>") center/62% no-repeat;}}
.ic-dot::after{{-webkit-mask:radial-gradient(circle,#000 28%,transparent 30%);mask:radial-gradient(circle,#000 28%,transparent 30%);}}
.ic-star::after{{-webkit-mask:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><path d='M12 4l2.4 5 5.6.7-4.1 3.8 1 5.5L12 16.3 7.1 19l1-5.5L4 9.7 9.6 9z' fill='black'/></svg>") center/64% no-repeat;mask:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><path d='M12 4l2.4 5 5.6.7-4.1 3.8 1 5.5L12 16.3 7.1 19l1-5.5L4 9.7 9.6 9z' fill='black'/></svg>") center/64% no-repeat;}}
.ic-play::after{{-webkit-mask:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><path d='M9 6l9 6-9 6z' fill='black'/></svg>") center/58% no-repeat;mask:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><path d='M9 6l9 6-9 6z' fill='black'/></svg>") center/58% no-repeat;}}
.imgwrap{{overflow:hidden;box-sizing:border-box;}}
.pimg{{width:100%;height:100%;display:block;}}
.pimg.missing{{display:flex;align-items:center;justify-content:center;background:#888;color:#fff;font-family:monospace;font-size:34px;text-align:center;}}
.frame-none{{border-radius:22px;box-shadow:0 24px 60px rgba(0,0,0,.4);}}
.frame-cutout{{overflow:visible;filter:drop-shadow(0 20px 30px rgba(0,0,0,.35));}}
.frame-paper{{background:#fbf7ee;padding:20px;box-shadow:0 22px 50px rgba(0,0,0,.38);overflow:visible;}}
.frame-paper .pimg{{width:100%;height:100%;}}
.frame-polaroid{{background:#fff;padding:20px 20px 90px;box-shadow:0 22px 50px rgba(0,0,0,.38);}}
.frame-tape{{background:#fbf7ee;padding:16px;box-shadow:0 22px 50px rgba(0,0,0,.38);overflow:visible;position:relative;}}
.frame-tape::before{{content:"";position:absolute;left:50%;top:-26px;width:190px;height:52px;margin-left:-95px;background:rgba(240,215,120,.82);transform:rotate(-3deg);box-shadow:0 2px 6px rgba(0,0,0,.2);}}
.frame-phone{{border:12px solid #101418;border-radius:64px;box-shadow:0 30px 70px rgba(0,0,0,.5);}}
.img-bw .pimg,.pimg.img-bw{{filter:grayscale(1) contrast(1.12);}}
.img-halftone{{filter:grayscale(1) contrast(1.6);mix-blend-mode:multiply;}}
.orbrot{{position:relative;}}
.orbring{{position:absolute;border-radius:50%;border:5px dashed color-mix(in srgb,var(--ink) 35%,transparent);transform:translate(0,0);margin:0;}}
.orbc{{position:absolute;}}
.orbi{{position:relative;}}
"""
