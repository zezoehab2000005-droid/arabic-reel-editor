#!/usr/bin/env python3
"""Step 9, the last step of every reel: the cover photo (Instagram / TikTok thumbnail), 1080x1920 PNG. finish.py runs it after
the final render, so the app's "ريندر نهائي" makes the cover too.

    python cover.py <reel>                 # 03_plan/cover.json (+ <client>/cover.json defaults + brand.json colours) -> the cover
    python cover.py <reel> --frame 12.4    # force the speaker frame (edit seconds of the A-roll)

What it does by itself:
- speaker: picks the best frame of the A-roll (05_build/hf/assets/talk.mp4): biggest sharp frontal face, near the centre, in a gap
  between words (mouth closed), never the first / last half second; cuts him out (hyperframes remove-background, edge eroded so no
  light halo) and places the face at x 540, head top about y 790. `"photo"` in cover.json uses a portrait instead.
- background: `"bg"` in cover.json (an image of the reel's real material, optional crop), else the middle frame of the longest full
  motion scene of the final render, blurred and graded; else the brand gradient.
- colours: the client's identity only (brand.json accent / bg / ink, overridden by `"colors"` in the client's cover.json).
- title: `"line1"` + `"key"` (words in the accent) + `"big"` (the number). Missing = guessed from the hook (the first number said
  in the first 25 s, with captions.fixes applied) and a WARNING: Claude writes 03_plan/cover.json in Chat 3 (references/cover-photo.md).
- `"approved": "<path in the reel>"` in the reel's cover.json: a hand-made cover Ziad approved; it is copied as the cover, no render.
Outputs in 06_render/cover/: <reel>_cover.png, <reel>_cover_grid.jpg (3:4 centre crop = the profile grid), _frames.jpg (the 5 best
speaker frames with their times, to pick another one with --frame / "frame_t"), src/ (the page, cut-out, background, fonts).
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

from _common import SKILL_DIR, W, H, die, hf_cmd, load, need, proj_paths
from _hf import resolve
from locanda import find

FACE_MODEL = os.path.join(SKILL_DIR, "library", "models", "face_detection_yunet_2023mar.onnx")


def imread(path, flags=1):
    """cv2.imread that takes any path (a variant reel's folder is «... - نسخة 3»: cv2 returns None on non-ASCII Windows paths)."""
    import cv2
    import numpy as np
    try:
        return cv2.imdecode(np.fromfile(path, np.uint8), flags)
    except (OSError, ValueError):
        return None


def imwrite(path, img, params=None):
    import cv2
    ok, buf = cv2.imencode(os.path.splitext(path)[1] or ".png", img, params or [])
    if ok:
        buf.tofile(path)
    return ok


def merged_cfg(p):
    cfg = {}
    for f in (os.path.join(os.path.dirname(os.path.dirname(p)), "cover.json"), os.path.join(p, "03_plan", "cover.json")):
        if os.path.exists(f):
            d = load(f)
            cfg.update({k: ({**cfg.get(k, {}), **v} if k == "colors" else v) for k, v in d.items() if not k.startswith("_")})
    return cfg


def rgb(h):
    h = h.lstrip("#")
    return ",".join(str(int(h[i:i + 2], 16)) for i in (0, 2, 4)) if len(h) == 6 else "15,26,43"


def colors(brand, cfg):
    c = brand.get("colors", {})
    out = {"bg": c.get("bg2", "#08111D"), "panel": rgb(c.get("bg1", "#0F1A2B")), "ink": c.get("ink", "#F2F5F8"),
           "label": c.get("muted", "#A9C7E2"), "key": c.get("accent", "#5B8DB8"), "glow": rgb(c.get("accent", "#5B8DB8"))}
    out["num"] = c.get("pop", out["key"])
    out["win"] = out["num"]
    for k, v in cfg.get("colors", {}).items():
        out[k] = rgb(v) if k in ("panel", "glow") and v.startswith("#") else v
    return out


def fonts(brand, bp, src):
    css, n = [], 0
    f = brand.get("fonts", {})
    for alias, role in (("CA", "display"), ("CL", "latin"), ("CL", "display")):
        faces = f.get(role, {}).get("faces", [])
        if alias == "CL" and role == "display" and f.get("latin", {}).get("faces"):
            continue
        for face in faces:
            fp = resolve(face["file"], os.path.dirname(bp))
            if os.path.exists(fp):
                shutil.copy(fp, src)
                css.append(f"@font-face{{font-family:{alias};src:url('{os.path.basename(fp)}');font-weight:{face.get('weight', 400)}}}")
                n += 1
    return "\n".join(css), n


def detector(cv2, w, h):
    d = cv2.FaceDetectorYN.create(FACE_MODEL, "", (w, h), 0.6)

    def run(img):
        f = d.detect(img)[1]
        return [] if f is None else list(f)
    return run


def loudness(vid):
    """Voice level every 40 ms (RMS of the A-roll's audio): a low value = between words, mouth closed."""
    import numpy as np
    r = subprocess.run([need("ffmpeg"), "-v", "error", "-i", vid, "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                       capture_output=True)
    x = np.frombuffer(r.stdout, np.int16).astype(np.float32)
    k = 320
    return np.sqrt(np.mean(x[:len(x) // k * k].reshape(-1, k) ** 2, axis=1)) if len(x) >= k else np.zeros(1)


def hands_up(img, box):
    """Share of skin-coloured pixels under the chin (hands / mic at the chest, Client C 2026-11-02: every pick had her hand on the
    mic): the face's own skin tone (YCrCb) searched in the chest area. 0 = hands down."""
    import cv2
    import numpy as np
    x, y, w, h = box
    ih, iw = img.shape[:2]
    face = img[int(y + .45 * h):int(y + .75 * h), int(x + .3 * w):int(x + .7 * w)]
    chest = img[min(ih, int(y + 1.15 * h)):min(ih, int(y + 2.6 * h)), max(0, int(x - .5 * w)):min(iw, int(x + 1.5 * w))]
    if not face.size or not chest.size:
        return 0.0
    ref = cv2.cvtColor(face, cv2.COLOR_BGR2YCrCb).reshape(-1, 3).astype(np.float32).mean(0)
    c = cv2.cvtColor(chest, cv2.COLOR_BGR2YCrCb).astype(np.float32)
    m = (np.abs(c[:, :, 1] - ref[1]) < 9) & (np.abs(c[:, :, 2] - ref[2]) < 9) & (c[:, :, 0] > 50)
    return float(m.mean())


def mouth_open(img, f):
    """Open mouth share (teeth = bright and grey, the gap = dark) between the YuNet mouth corners, on the half-size detection
    coordinates f. Client C 2026-11-02: the "between words" pick still had her lips apart; closed lips are only lip / skin colour."""
    import cv2
    import numpy as np
    (rx, ry), (lx, ly) = (f[10] * 2, f[11] * 2), (f[12] * 2, f[13] * 2)
    mw = abs(lx - rx)
    if mw < 8:
        return 0.0
    cy = (ry + ly) / 2
    roi = img[max(0, int(cy - .3 * mw)):int(cy + .4 * mw), max(0, int(min(rx, lx) + .15 * mw)):int(max(rx, lx) - .15 * mw)]
    if not roi.size:
        return 0.0
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    teeth = (hsv[:, :, 2] > 165) & (hsv[:, :, 1] < 75)
    gap = hsv[:, :, 2] < 50
    return float((teeth | gap).mean())


def hires(P, t, out):
    """The same moment from 01_raw at full resolution (4K iPhone = a face twice as sharp as the 1080 A-roll, Client C 2026-11-02:
    the big-face styles blur when upscaled). Edit time -> raw time through cuts.json takes; only with one raw video whose length
    matches 02_analysis/talk.mp4 (prep keeps the raw timeline). None when it can't be mapped."""
    from _common import HDR_TO_SDR, HDR_TRANSFERS, color_tags, duration
    cj = os.path.join(P["build"], "cuts.json")
    raws = [os.path.join(P["raw"], f) for f in os.listdir(P["raw"])] if os.path.isdir(P["raw"]) else []
    raws = [f for f in raws if f.lower().endswith((".mov", ".mp4", ".m4v", ".mkv"))]
    if not os.path.exists(cj) or len(raws) != 1:
        return None
    try:
        if abs(duration(raws[0]) - duration(os.path.join(P["analysis"], "talk.mp4"))) > 0.5:
            return None
    except Exception:
        return None
    cum, rt = 0.0, None
    for tk in load(cj).get("takes", []):
        d = float(tk["b"]) - float(tk["a"])
        if t < cum + d:
            rt = float(tk["a"]) + t - cum
            break
        cum += d
    if rt is None:
        return None
    vf = ["-vf", HDR_TO_SDR] if color_tags(raws[0]).get("color_transfer") in HDR_TRANSFERS else []
    r = subprocess.run([need("ffmpeg"), "-v", "error", "-y", "-ss", f"{rt:.3f}", "-i", raws[0], "-frames:v", "1", *vf, out], capture_output=True)
    return out if r.returncode == 0 and os.path.exists(out) else None


def face_box(img):
    import cv2
    sc = 1200 / max(img.shape[:2])
    sm = cv2.resize(img, (int(img.shape[1] * sc), int(img.shape[0] * sc)))
    faces = detector(cv2, sm.shape[1], sm.shape[0])(sm)
    return [int(v / sc) for v in max(faces, key=lambda f: f[2] * f[3])[:4]] if len(faces) else None


def pick_frame(P, force=None):
    """The 5 best speaker frames of the A-roll [(row, BGR image)], best first: eyes open (contrast at the eye landmarks), head straight
    (eye line level, nose between the eyes), sharp, big, centred, and quiet audio (between words, mouth closed)."""
    import math
    import cv2
    import numpy as np
    vid = os.path.join(P["build"], "hf", "assets", "talk.mp4")
    if not os.path.exists(vid):
        vid = os.path.join(P["build"], "talk_cut.mp4")
    if not os.path.exists(vid):
        die("no A-roll (05_build/hf/assets/talk.mp4): run the build first")
    cap = cv2.VideoCapture(vid)
    dur = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) / (cap.get(cv2.CAP_PROP_FPS) or 30)
    rms = loudness(vid)
    lvl = lambda t: float(rms[min(len(rms) - 1, max(0, int(t / 0.04)))])
    quiet_th = float(np.percentile(rms, 30))
    step = max(0.2, dur / 400)
    times = [force] if force is not None else [round(k * step, 2) for k in range(int(0.5 / step), int((dur - 0.5) / step))]
    det, rows = None, []
    for t in times:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, img = cap.read()
        if not ok:
            continue
        sm = cv2.resize(img, (img.shape[1] // 2, img.shape[0] // 2))
        if det is None:
            det = detector(cv2, sm.shape[1], sm.shape[0])
        faces = det(sm)
        if not len(faces):
            continue
        f = max(faces, key=lambda f: f[2] * f[3])
        x, y, w, h = [int(v * 2) for v in f[:4]]
        eyed = abs(f[4] - f[6]) or 1
        frontal = max(0.0, 1 - abs(f[8] - (f[4] + f[6]) / 2) / eyed)          # nose between the eyes = looking at the lens
        roll = abs(math.degrees(math.atan2(f[7] - f[5], f[6] - f[4])))
        roll = min(roll, abs(180 - roll))                                     # degrees the head leans
        gray = cv2.cvtColor(img[max(0, y):y + h, max(0, x):x + w], cv2.COLOR_BGR2GRAY)
        sharp = cv2.Laplacian(gray, cv2.CV_64F).var() if gray.size else 0
        g2 = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        rr = max(4, int(eyed * 2 * 0.18))
        eyes = float(np.mean([g2[max(0, int(ey * 2) - rr):int(ey * 2) + rr, max(0, int(ex * 2) - rr):int(ex * 2) + rr].std()
                              for ex, ey in ((f[4], f[5]), (f[6], f[7]))]))          # open eye = dark iris on white = contrast
        centre = 1 - min(1, abs((x + w / 2) - img.shape[1] / 2) / (img.shape[1] / 2))
        rows.append({"t": t, "w": w, "sharp": sharp, "frontal": frontal, "roll": roll, "eyes": eyes, "centre": centre,
                     "conf": float(f[-1]), "quiet": lvl(t) <= quiet_th, "box": (x, y, w, h), "hands": hands_up(img, (x, y, w, h)), "mouth": mouth_open(img, f)})
    if not rows:
        die("no face found in the A-roll: give a portrait with \"photo\" in 03_plan/cover.json")
    ms = float(np.median([r["sharp"] for r in rows])) or 1
    mw = max(r["w"] for r in rows)
    me = float(np.median([r["eyes"] for r in rows])) or 1
    for r in rows:
        r["eyes"] = r["eyes"] / me
        r["score"] = (1.0 * min(r["sharp"] / ms, 2) + 2.0 * r["frontal"] - r["roll"] / 6 + 1.5 * min(r["eyes"], 1.6) + 0.6 * r["centre"]
                      + 0.5 * r["w"] / mw + 0.5 * r["conf"] + (0.9 if r["quiet"] else 0) - 6 * r["hands"] - 8 * r["mouth"])
    rows.sort(key=lambda r: -r["score"])
    kept = []
    for r in rows:                                    # 5 different moments, not 5 neighbours of one
        if all(abs(r["t"] - k["t"]) > 1.0 for k in kept):
            kept.append(r)
        if len(kept) == 5:
            break
    top = []
    for r in kept:
        cap.set(cv2.CAP_PROP_POS_MSEC, r["t"] * 1000)
        top.append((r, cap.read()[1]))
    cap.release()
    return top


def contact(top, out):
    import cv2
    import numpy as np
    tiles = []
    for i, (r, img) in enumerate(top):
        th = cv2.resize(img, (270, 480))
        cv2.putText(th, f"{i + 1}  t={r['t']:.2f}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        tiles.append(th)
    imwrite(out, np.hstack(tiles))


def solid_alpha(a):
    """The model's alpha -> one solid silhouette: a white shirt on a white wall comes back half transparent (the stage showed
    through his arm, Client A 2026-10-27), and specks / a desk float apart. Threshold low, close gaps, keep the biggest piece,
    fill every hole; the edge stays the model's own (hair detail), the inside is solid."""
    import cv2
    import numpy as np
    m = cv2.morphologyEx((a > 40).astype(np.uint8) * 255, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17)))
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    filled = np.zeros_like(m)
    if cs:
        cv2.drawContours(filled, [max(cs, key=cv2.contourArea)], -1, 255, -1)
    k = lambda n: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n))
    core = cv2.GaussianBlur(cv2.erode(filled, k(21)), (9, 9), 0)                      # solid inside
    edge = cv2.GaussianBlur(cv2.erode(a, k(3)), (5, 5), 0)                            # the model's own edge (hair detail)
    alpha = np.minimum(np.maximum(edge, core), cv2.dilate(filled, k(3)))
    return filled, alpha


def defringe(rgb, filled):
    """Edge pixels still carry the wall's colour (a light halo round the hair): the outer 6 px take the colour of the speaker
    just inside, the next 6 px half of it."""
    import cv2
    import numpy as np
    k = lambda n: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n))
    inner = cv2.erode(filled, k(25)).astype(np.float32) / 255
    num = cv2.GaussianBlur(rgb.astype(np.float32) * inner[:, :, None], (0, 0), 9)
    den = cv2.GaussianBlur(inner, (0, 0), 9)[:, :, None] + 1e-4
    spread = num / den
    outer = ((filled > 0) & (cv2.erode(filled, k(13)) == 0)).astype(np.float32)
    mid = ((cv2.erode(filled, k(13)) > 0) & (cv2.erode(filled, k(25)) == 0)).astype(np.float32) * 0.5
    w = np.clip(outer + mid, 0, 1)[:, :, None]
    ok = den > 0.02
    return np.where(ok, rgb * (1 - w) + spread * w, rgb).clip(0, 255).astype(np.uint8)


def clean_edge(rgb, filled, band=70):
    """A light wall seen through a sheer edge (Client C 2026-11-02: her chiffon scarf kept the white curtain as a bright rim on the
    black stage): in the outer band px, pixels much brighter than the speaker just inside take that inside colour. Then a gentle
    unsharp mask (phone footage is smoothed; the cover shows the face big)."""
    import cv2
    import numpy as np
    k = lambda n: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n))
    inner = cv2.erode(filled, k(band * 2 + 1)).astype(np.float32) / 255
    num = cv2.GaussianBlur(rgb.astype(np.float32) * inner[:, :, None], (0, 0), band * .8)
    den = cv2.GaussianBlur(inner, (0, 0), band * .8)[:, :, None] + 1e-4
    spread = num / den
    g = cv2.cvtColor(rgb, cv2.COLOR_BGR2GRAY).astype(np.float32)
    sg = cv2.cvtColor(spread.clip(0, 255).astype(np.uint8), cv2.COLOR_BGR2GRAY).astype(np.float32)
    rim = ((filled > 0) & (inner == 0)).astype(np.float32)
    w = (np.clip((g - sg - 18) / 50, 0, 1) * rim * (den[:, :, 0] > 0.02))[:, :, None]
    w = cv2.GaussianBlur(w, (0, 0), 2)[:, :, None] if w.ndim == 3 else w
    out = rgb * (1 - w) + spread * w
    blur = cv2.GaussianBlur(out, (0, 0), 1.2)
    return np.clip(out * 1.25 - blur * 0.25, 0, 255).astype(np.uint8)


def tone_match(rgb, mask, panel, strength=0.8, dim=0.9):
    """Light of the room -> light of the stage: the warm / yellow cast is pulled to the stage's cool tint (LAB a/b means), chroma
    down 15 %, a little darker. Client A 2026-10-27: «الوانه الـ tone بتاعها مش نفس ألوان الخلفية»."""
    import cv2
    import numpy as np
    lab = cv2.cvtColor(rgb, cv2.COLOR_BGR2LAB).astype(np.float32)
    pr, pg, pb = [int(v) for v in panel.split(",")]
    tl = cv2.cvtColor(np.uint8([[[pb, pg, pr]]]), cv2.COLOR_BGR2LAB)[0, 0].astype(np.float32)
    sel = mask > 200
    for ch in (1, 2):
        target = 128 + (tl[ch] - 128) * 0.3
        lab[:, :, ch] += (target - lab[:, :, ch][sel].mean()) * strength
        lab[:, :, ch] = 128 + (lab[:, :, ch] - 128) * 0.85
    lab[:, :, 0] *= dim
    return cv2.cvtColor(lab.clip(0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)


def cut_speaker(img_path, out, box=None, frame=False, panel="15,26,43", tone=(0.8, 0.9), clean=False):
    """Cut-out PNG (tight crop) + the face box inside it, cleaned (solid_alpha, defringe) and matched to the stage (tone_match).
    A reel frame is cropped from above the head to the waist, full width; its bottom and any side cut by the frame edge fade out."""
    import cv2
    import numpy as np
    src = imread(img_path)
    if box is None:
        sc = 1200 / max(src.shape[:2])
        sm = cv2.resize(src, (int(src.shape[1] * sc), int(src.shape[0] * sc)))
        faces = detector(cv2, sm.shape[1], sm.shape[0])(sm)
        if not len(faces):
            die(f"no face found in {img_path}")
        box = [int(v / sc) for v in max(faces, key=lambda f: f[2] * f[3])[:4]]
    x, y, w, h = box
    ox = oy = 0
    if frame:
        oy = max(0, int(y - 1.0 * h))
        src = src[oy:min(src.shape[0], int(y + 3.4 * h)), :]          # full width (cut sides sliced his shoulders); down to the
        # waist so the body reaches the cover's bottom edge, the stage tint darkens whatever desk is there
        imwrite(img_path, src)
    r = subprocess.run([*hf_cmd(), "remove-background", img_path, "-o", out], text=True, capture_output=True)
    if r.returncode != 0 or not os.path.exists(out):
        die("remove-background failed:\n" + (r.stderr or r.stdout)[-800:])
    im = imread(out, -1)
    filled, a = solid_alpha(im[:, :, 3])
    rgb = imread(img_path)                       # the original colours (the model's PNG may hold premultiplied edges)
    rgb = tone_match(defringe(rgb, filled), filled, panel, *tone)
    if clean:
        rgb = clean_edge(rgb, filled)
    im = np.dstack([rgb, a])
    a = a.astype(np.float32)
    if frame:
        hh, ww = a.shape
        a *= (np.clip((hh * 0.97 - np.arange(hh)) / (hh * 0.12), 0, 1) ** 1.2)[:, None]     # the stage tint darkens him first
        for side in (0, ww - 1):                     # body cut by the frame's own edge = a straight line: fade that side
            if (a[:, side] > 30).sum() > hh * 0.05:
                d = np.arange(ww) if side == 0 else (ww - 1 - np.arange(ww))
                a *= (np.clip(d / (ww * 0.08), 0, 1) ** 1.2)[None, :]
    a = a.astype(np.uint8)
    im[:, :, 3] = a
    ys, xs = np.where(a > 8)
    x0, y0 = xs.min(), ys.min()
    imwrite(out, im[y0:ys.max() + 1, x0:xs.max() + 1])
    return {"x": x - ox - x0, "y": y - oy - y0, "w": w, "h": h, "cw": xs.max() + 1 - x0, "ch": ys.max() + 1 - y0, "frame": frame}


def drop_red(path, f):
    """`"cut_drop": "red"` in cover.json: a strongly red wall / shirt right behind the head that remove-background kept (GoalCast
    2026-11-14: a piece of the framed «M.SALAH 11» shirt stuck to the guest's hair). Saturated red pixels round the head (never
    inside the face: lips stay) lose their alpha."""
    import cv2
    import numpy as np
    im = imread(path, -1)
    hsv = cv2.cvtColor(im[:, :, :3], cv2.COLOR_BGR2HSV)
    hu, sa, va = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    red = (((hu < 8) | (hu > 166)) & (sa > 155) & (va > 30) & (va < 175)) \
        | (((hu < 3) | (hu > 168)) & (sa > 130) & (va > 30) & (va < 200))   # shirt s~205 v~96, its blended rim h 0/179 s~155; skin h 4-8 s<=110
    x, y, w, h = f["x"], f["y"], f["w"], f["h"]
    keep = np.zeros_like(red)
    keep[max(0, int(y + .12 * h)):int(y + 1.05 * h), max(0, int(x + .08 * w)):int(x + .92 * w)] = True   # the face itself
    rows = np.arange(im.shape[0])[:, None]
    dark = ((hsv[:, :, 0] < 10) | (hsv[:, :, 0] > 160)) & (hsv[:, :, 1] > 105) & (hsv[:, :, 2] < 140) & (rows < y + .55 * h)  # the shirt's dark rim by the hair
    cols = np.arange(im.shape[1])[None, :]
    dark &= (cols < x - .03 * w) | (cols > x + 1.15 * w) | (rows < y - .05 * h)       # never the ears or the temples
    m = ((red | dark) & ~keep & (rows < y + 1.3 * h)).astype(np.uint8) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    m = cv2.GaussianBlur(cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))), (7, 7), 0)
    a = (im[:, :, 3].astype(np.float32) * (1 - m / 255.0)).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats((a > 20).astype(np.uint8), 8)
    if n > 2:                                    # specks of the shirt left floating near the hair: keep the speaker only
        big = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
        a[(lab != big) & (lab != 0)] = 0
    im[:, :, 3] = a
    imwrite(path, im)


def place(face):
    """Face centred on x 540, face top at y 860, about 290 px wide. A portrait runs off the bottom edge (scaled up if needed);
    a reel frame fades out by itself."""
    s = 290 / face["w"]
    if not face.get("frame"):
        s = max(s, (H - 860 + 20) / max(1, face["ch"] - face["y"]))
    return {"left": round(540 - (face["x"] + face["w"] / 2) * s), "top": round(860 - face["y"] * s), "width": round(face["cw"] * s),
            "height": round(face["ch"] * s)}


def background(p, P, cfg, src):
    from PIL import Image, ImageFilter
    bg = cfg.get("bg")
    out = os.path.join(src, "bg.jpg")
    if isinstance(bg, dict) and bg.get("src"):
        f = resolve(bg["src"], p)
        im = Image.open(f).convert("RGB")
        if bg.get("crop"):
            im = im.crop(tuple(bg["crop"]))
        im.resize((W, H), Image.LANCZOS).save(out, quality=92)
        return {"src": "bg.jpg", **({"filter": bg["filter"]} if bg.get("filter") else {})}
    rp = os.path.join(P["build"], "plan_resolved.json")
    beats = load(rp).get("beats", []) if os.path.exists(rp) else []
    full = sorted([b for b in beats if b.get("full")], key=lambda b: -float(b.get("dur", 0)))
    finals = [os.path.join(P["out"], f) for f in os.listdir(P["out"]) if f.endswith(".mp4") and not f.endswith(("_preview.mp4", "_raw.mp4"))]
    if full and finals:
        b = full[0]
        t = float(b["t"]) + float(b.get("dur", 0)) * 0.6
        subprocess.run([need("ffmpeg"), "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", max(finals, key=os.path.getmtime), "-frames:v", "1",
                        "-q:v", "2", out], check=True)
        Image.open(out).convert("RGB").filter(ImageFilter.GaussianBlur(14)).save(out, quality=92)   # its texts must not compete
        return {"src": "bg.jpg", "filter": "brightness(.55) saturate(.8)"}
    return None


def guess_title(p, P):
    """The first number said in the first 25 s with up to 3 words before it (captions.fixes applied)."""
    wp = os.path.join(P["analysis"], "words_cut.json")
    words = load(wp) if os.path.exists(wp) else []
    rj = os.path.join(P["plan"], "reel.json")
    fx = load(rj).get("captions", {}).get("fixes") or {} if os.path.exists(rj) else {}
    fx = fx if isinstance(fx, dict) else dict(map(tuple, fx))   # reel.json keeps {wrong: right} (what build.py reads); old reels had [[wrong, right]]
    ws = [fx.get(w["w"], w["w"]).strip(".,،؟?") for w in words if w["s"] < 25]
    for i, w in enumerate(ws):
        if re.search(r"\d", w):
            pct = i + 1 < len(ws) and ws[i + 1] in ("%", "٪", "بالمية", "في")
            unit = [u for u in ws[i + 1:i + 3] if u in ("ألف", "الف", "مليون", "مليار", "ريال", "درهم", "جنيه", "دولار")]
            unit = ws[i + 1:i + 1 + len(unit)] if unit == ws[i + 1:i + 1 + len(unit)] else []   # "399 ألف ريال", not a cut "399"
            return " ".join(ws[max(0, i - 3):i]), " ".join([re.sub(r"[^\d.,]", "", w) + ("%" if pct or "%" in w else "")] + unit)
    return " ".join(ws[:4]), ""


def grid_of(out):
    from PIL import Image
    grid = out[:-4] + "_grid.jpg"
    gh = W * 4 // 3
    Image.open(out).convert("RGB").crop((0, (H - gh) // 2, W, (H + gh) // 2)).save(grid, quality=90)
    return grid


SAFE_OVERLAY = """(() => { const L = Object.assign({x0: 80, x1: 1000, y0: 300, y1: 1500, soft: 1680}, (window.COVER || {}).limits || {});
  const d = document.createElement('div'); d.style.cssText = `position:absolute;left:${L.x0}px;top:${L.y0}px;width:${L.x1 - L.x0}px;`
    + `height:${L.y1 - L.y0}px;outline:4px dashed #00e5ff;z-index:99`; document.body.appendChild(d);
  const g = document.createElement('div'); g.style.cssText = `position:absolute;left:0;right:0;top:${L.y1}px;height:${L.soft - L.y1}px;`
    + 'background:rgba(0,229,255,.12);z-index:99'; document.body.appendChild(g);
  const f = window.FACE; if (f) { const e = document.createElement('div'); e.style.cssText = `position:absolute;left:${f.x}px;top:${f.head}px;`
    + `width:${f.w}px;height:${f.chin - f.head}px;outline:3px solid #ff3d7f;z-index:99`; document.body.appendChild(e); } })()"""


def render_pages(pages, safe=False):
    """[(page.html, out.png)] in one browser; a styles page says window.DONE once its fonts are in and its text is fitted.
    Returns {out: [problems]} (kit.js audit). safe = also <out>_safe.png with the safe zone and the face drawn on it."""
    reports = {}
    from playwright.sync_api import sync_playwright
    import pathlib
    import safe_check
    exe = safe_check.find_chrome()
    with sync_playwright() as pw:
        br = pw.chromium.launch(headless=True, args=["--no-sandbox"], **({"executable_path": exe} if exe else {}))
        pg = br.new_page(viewport={"width": W, "height": H})
        for html, out in pages:
            pg.goto(pathlib.Path(html).resolve().as_uri())
            pg.evaluate("document.fonts.ready")
            try:
                pg.wait_for_function("window.DONE === true || !document.querySelector('script') || !window.COVER || !window.COVER.style", timeout=15000)
            except Exception:
                pass
            pg.wait_for_timeout(500)
            pg.screenshot(path=out)
            reports[out] = pg.evaluate("window.REPORT || []")
            if safe:
                pg.evaluate(SAFE_OVERLAY)
                pg.screenshot(path=out[:-4] + "_safe.png")
        br.close()
    return reports


def render(src, out):
    render_pages([(os.path.join(src, "cover.html"), out)])
    return grid_of(out)


TEXT = ("eyebrow", "line1", "line2", "key", "big", "sub", "quote")


def board(files, out):
    """All the styles side by side (432 x 768 each, labelled) for Ziad to pick one."""
    from PIL import Image, ImageDraw
    tw, th, g = 432, 768, 24
    im = Image.new("RGB", (g + len(files) * (tw + g), th + 2 * g + 40), (18, 18, 18))
    d = ImageDraw.Draw(im)
    for i, (label, f) in enumerate(files):
        im.paste(Image.open(f).convert("RGB").resize((tw, th), Image.LANCZOS), (g + i * (tw + g), g))
        d.text((g + i * (tw + g) + 6, th + g + 10), label, fill=(230, 230, 230))
    im.save(out, quality=90)


def client_styles(p):
    """{name: file} of the client's own cover ideas (<client>/cover_styles/*.html) + this reel's one-off ideas
    (03_plan/cover_styles/*.html, same name = the reel's wins). Each is a fragment with build() on templates/cover/kit.js."""
    out = {}
    for d in (os.path.join(os.path.dirname(os.path.dirname(p)), "cover_styles"), os.path.join(p, "03_plan", "cover_styles")):
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.endswith(".html") and not f.startswith("_"):
                    out[f[:-5]] = os.path.join(d, f)
    return out


def style_colors(brand, cfg):
    c = brand.get("colors", {})
    out = {"bg": c.get("bg2", "#0B0B0B"), "bg1": c.get("bg1", "#1C1C1C"), "accent": c.get("accent", "#F2D21B"),
           "accentInk": c.get("accentInk", "#0B0B0B"), "ink": c.get("ink", "#FFFFFF"), "muted": c.get("muted", "#B5B5B5")}
    out.update({k: v for k, v in cfg.get("colors", {}).items() if k in out})
    return out


def styles_cover(p, P, cfg, brand, font_css, cov, src, name, force):
    """The styles flow (default): the speaker big from the raw at full resolution, every style rendered, the picked one = the cover."""
    import cv2
    import numpy as np
    from PIL import Image
    top = pick_frame(P, force)
    if force is None:
        contact(top, os.path.join(cov, "_frames.jpg"))
    r, img = top[0]
    full = os.path.join(src, "frame_full.jpg")
    hr = hires(P, r["t"], os.path.join(src, "frame_raw.png"))
    if hr:
        img = imread(hr)
        os.remove(hr)
    if img.shape[1] > 1600:                          # 4K -> 1600 wide: still sharper than the cover needs, a lighter page
        img = cv2.resize(img, (1600, int(img.shape[0] * 1600 / img.shape[1])), interpolation=cv2.INTER_AREA)
    box = face_box(img) or [int(v * img.shape[1] / 1080) for v in r["box"]]
    imwrite(full, img, [cv2.IMWRITE_JPEG_QUALITY, 93])
    x, y, w, h = box
    sides = np.concatenate([img[: int(img.shape[0] * .6), : int(img.shape[1] * .18)], img[: int(img.shape[0] * .6), -int(img.shape[1] * .18):]], 1)
    dark = float(cv2.cvtColor(sides, cv2.COLOR_BGR2GRAY).mean()) < 70      # a dark studio (Client E): the real frame, no cut-out
    fr = os.path.join(src, "frame.png")
    imwrite(fr, img)
    cut = cut_speaker(fr, os.path.join(src, "cut.png"), box, frame=True, panel=rgb(style_colors(brand, cfg)["bg1"]), tone=(0.1, 1.0), clean=True)
    if cfg.get("cut_drop") == "red":
        drop_red(os.path.join(src, "cut.png"), cut)
    print(f"speaker: frame t={r['t']:.2f}s ({'raw ' + str(img.shape[1]) + ' px' if hr else 'A-roll'}, "
          f"{'between words' if r['quiet'] else 'while talking'}, mouth open {r['mouth']:.2f}, hands {r['hands']:.2f}, {'dark room: real frame' if dark else 'cut-out on the stage'}; "
          "other picks: " + ", ".join(f"{q['t']:.2f}" for q, _ in top[1:]) + " in _frames.jpg, use --frame <t> / \"frame_t\")")
    data = {"colors": style_colors(brand, cfg),
            "cut": {"src": "cut.png", **{k: int(cut[k]) for k in ("x", "y", "w", "h", "cw", "ch")}},
            "frame": {"src": "frame_full.jpg", "x": int(x), "y": int(y), "w": int(w), "h": int(h), "cw": img.shape[1], "ch": img.shape[0], "dark": dark},
            "mark": cfg.get("mark", esc_html(brand.get("handle", "")))}
    if isinstance(cfg.get("bg"), dict) and cfg["bg"].get("src"):
        bg = background(p, P, cfg, src)
        data["bg"] = {**bg, **({"opacity": cfg["bg"]["opacity"]} if cfg["bg"].get("opacity") else {})}
    if cfg.get("product"):
        pf = resolve(cfg["product"], p)
        pi = Image.open(pf)
        shutil.copy(pf, os.path.join(src, "product" + os.path.splitext(pf)[1]))
        data["product"] = {"src": "product" + os.path.splitext(pf)[1], "w": pi.size[0], "h": pi.size[1]}
    if cfg.get("chip"):
        data["chip"] = cfg["chip"]
    for k, v in (cfg.get("media") or {}).items():   # real material a client's style places itself (a badge photo, a product shot)
        mf = resolve(v["src"] if isinstance(v, dict) else v, p)
        if os.path.exists(mf):
            dst = f"media_{k}{os.path.splitext(mf)[1]}"
            shutil.copy(mf, os.path.join(src, dst))
            data.setdefault("media", {})[k] = {"src": dst, "w": Image.open(mf).size[0], "h": Image.open(mf).size[1],
                                               **({kk: vv for kk, vv in v.items() if kk != "src"} if isinstance(v, dict) else {})}
    if cfg.get("line1"):
        data.update({k: cfg[k] for k in TEXT if k in cfg})
    else:
        l1, big = guess_title(p, P)
        data.update({"line1": l1, "line2": big, "key": [big]})
        print(f"WARNING: no title in 03_plan/cover.json: guessed from the hook «{l1} {big}» (it reads cut off). Claude writes cover.json "
              "(references/cover-photo.md: eyebrow, line1, line2, key, sub, quote, from the story) and runs cover.py again.")
    styles = client_styles(p)
    with open(os.path.join(src, "cover_data.json"), "w", encoding="utf-8") as f:     # what a new style is drawn from (Claude, in the chat)
        json.dump(data, f, ensure_ascii=False, indent=1)
    if not styles:
        print("NO COVER STYLE for this client yet: the kit is ready (06_render/cover/src: frame_full.jpg, cut.png, cover_data.json, "
              "_frames.jpg). Claude designs 3-5 cover ideas OF THIS CLIENT in <client>/cover_styles/<name>.html (references/cover-photo.md), "
              "runs cover.py again, Ziad picks one = \"style\" in <client>/cover.json. No cover made.")
        return 0
    page = open(os.path.join(SKILL_DIR, "templates", "cover", "page.html"), encoding="utf-8").read()
    kit = open(os.path.join(SKILL_DIR, "templates", "cover", "kit.js"), encoding="utf-8").read()
    page = page.replace("/*FONTS*/", font_css).replace("/*KIT*/", kit)
    sd = os.path.join(cov, "styles")
    os.makedirs(sd, exist_ok=True)
    langs = [("ar", data)]
    if isinstance(cfg.get("en"), dict):            # Client E: Arabic AND English covers
        langs.append(("en", {**data, **{k: v for k, v in cfg["en"].items() if k in TEXT or k == "mark"}, "lang": "en"}))
    pick = cfg.get("style") if cfg.get("style") in styles else None
    pages, outs = [], {}
    for lang, d in langs:
        for st in (styles if lang == "ar" else [pick or next(iter(styles))]):
            html = os.path.join(src, f"{st}_{lang}.html")
            frag = open(styles[st], encoding="utf-8").read()
            with open(html, "w", encoding="utf-8") as f:
                f.write(page.replace("/*DATA*/", "window.COVER = " + json.dumps({**d, "style": st}, ensure_ascii=False) + ";")
                        .replace("<!--STYLE-->", frag))
            outs[(st, lang)] = os.path.join(sd, f"{st}{'_EN' if lang == 'en' else ''}.png")
            pages.append((html, outs[(st, lang)]))
    rep = render_pages(pages, safe=True)
    tag = lambda st: "OK" if not rep.get(outs[(st, "ar")]) else f"{len(rep[outs[(st, 'ar')]])} issue(s)"
    board([(f"{i + 1}  {st}", outs[(st, "ar")]) for i, st in enumerate(styles)], os.path.join(sd, "_board.jpg"))
    board([(f"{i + 1}  {st}  {tag(st)}", outs[(st, "ar")][:-4] + "_safe.png") for i, st in enumerate(styles)], os.path.join(sd, "_board_safe.jpg"))
    for (st, lang), o in outs.items():
        for q in rep.get(o, []):
            print(f"SAFE {st}{'_EN' if lang == 'en' else ''}: {q}")
    out = os.path.join(cov, f"{name}_cover.png")
    shutil.copy(outs[(pick or next(iter(styles)), "ar")], out)
    print(f"styles of this client: {', '.join(styles)} -> 06_render/cover/styles/ + _board.jpg. "
          + (f"cover = {pick} (locked in cover.json)" if pick else
             f"NOT PICKED YET: the cover is {next(iter(styles))} for now; Ziad picks from the board = \"style\" in <client>/cover.json"))
    res = [(out, grid_of(out))]
    if len(langs) > 1:
        oe = os.path.join(cov, f"{name}_cover_EN.png")
        shutil.copy(outs[(pick, "en")], oe)
        res.append((oe, grid_of(oe)))
    for o, g in res:
        print(f"cover -> {o}\ngrid crop (3:4, the profile) -> {g}")
    print("LOOK at styles/_board.jpg and _board_safe.jpg (cyan = key text zone, light band = the mark only, pink = the head) before sending."
          + (" Fix every SAFE line first." if any(rep.values()) else ""))


def esc_html(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("reel")
    ap.add_argument("--frame", type=float, help="speaker frame time (edit seconds) instead of the automatic pick")
    a = ap.parse_args()
    p = find(a.reel)
    P = proj_paths(p)
    name = os.path.basename(p.rstrip("\\/"))
    cov = os.path.join(P["out"], "cover")
    src = os.path.join(cov, "src")
    os.makedirs(src, exist_ok=True)
    cfg = merged_cfg(p)
    if cfg.get("approved"):     # a hand-made cover Ziad approved (Client A 2026-10-28 creative B): copy it, never render over it
        from PIL import Image
        out = os.path.join(cov, f"{name}_cover.png")
        Image.open(resolve(cfg["approved"], p)).convert("RGB").save(out)
        grid = out[:-4] + "_grid.jpg"
        Image.open(out).crop((0, (H - W * 4 // 3) // 2, W, (H + W * 4 // 3) // 2)).save(grid, quality=90)
        print(f"cover: the approved one ({cfg['approved']}), not re-rendered -> {out}\ngrid crop -> {grid}")
        return 0
    bp = os.path.join(P["plan"], "brand.json")
    brand = load(bp) if os.path.exists(bp) else {}
    font_css, nf = fonts(brand, bp, src)
    if cfg.get("style", "band") != "classic" and not cfg.get("photo"):
        return styles_cover(p, P, cfg, brand, font_css, cov, src, name, a.frame if a.frame is not None else cfg.get("frame_t"))

    # speaker
    if cfg.get("photo"):
        from PIL import Image, ImageOps
        ph = os.path.join(src, "photo.png")
        ImageOps.exif_transpose(Image.open(resolve(cfg["photo"], p))).convert("RGB").save(ph)
        face = cut_speaker(ph, os.path.join(src, "cut.png"), panel=colors(brand, cfg)["panel"])
        os.remove(ph)
        print(f"speaker: portrait {cfg['photo']}")
    else:
        import cv2
        force = a.frame if a.frame is not None else cfg.get("frame_t")
        top = pick_frame(P, force)
        if force is None:
            contact(top, os.path.join(cov, "_frames.jpg"))
        r, img = top[0]
        fr = os.path.join(src, "frame.png")
        imwrite(fr, img)
        face = cut_speaker(fr, os.path.join(src, "cut.png"), r["box"], frame=True, panel=colors(brand, cfg)["panel"])
        print(f"speaker: frame t={r['t']:.2f}s ({'between words' if r['quiet'] else 'while talking'}, eyes {r['eyes']:.2f} x median, lean {r['roll']:.0f} deg; other picks: "
              + ", ".join(f"{x['t']:.2f}" for x, _ in top[1:]) + " in _frames.jpg, use --frame <t> to change)")

    data = {"colors": colors(brand, cfg), "speaker": {"src": "cut.png", **place(face)}}
    bg = background(p, P, cfg, src)
    if bg:
        data["bg"] = bg
    if cfg.get("line1") or cfg.get("big"):
        data.update({k: cfg[k] for k in ("line1", "key", "big", "line2") if k in cfg})
    else:
        l1, big = guess_title(p, P)
        data.update({"line1": l1, "big": big})
        print(f"WARNING: no title in 03_plan/cover.json: guessed from the hook «{l1} {big}». Claude writes cover.json "
              "(references/cover-photo.md) and runs cover.py again.")
    for k in ("chip", "glow", "pill", "extra", "credit"):
        if k in cfg:
            data[k] = cfg[k]
    html = open(os.path.join(SKILL_DIR, "templates", "cover", "cover.html"), encoding="utf-8").read()
    html = html.replace("/*FONTS*/", font_css).replace("/*DATA*/", "window.COVER = " + json.dumps(data, ensure_ascii=False) + ";")
    with open(os.path.join(src, "cover.html"), "w", encoding="utf-8") as f:
        f.write(html)
    out = os.path.join(cov, f"{name}_cover.png")
    grid = render(src, out)
    print(f"fonts: {nf} faces. cover -> {out}\ngrid crop (3:4, the profile) -> {grid}\nLOOK at both before sending.")


if __name__ == "__main__":
    sys.exit(main())
