#!/usr/bin/env python3
"""A client's identity read from its own videos (Ziad 2026-10-18: "اوبشن الهوية من الفيديوهات"): when there is no brand file, the
reels the client already approved ARE the identity. This script does the measuring; Claude does the judging (it LOOKS at the
pictures and proposes client.json values that Ziad approves).

    python identity_from_refs.py <client> [--max 6] [--frames 12]
        -> <client>/refs/_identity/
             <video>_frames.jpg   12 big frames per video (text, captions, fonts, lower thirds, logo, outro are readable)
             <video>_static.jpg   the video's median frame: what stays on screen the whole time (logo, frame, bar, background)
             shared_static.jpg    the median across videos, the parts that differ between videos dimmed: what EVERY reel carries
             palette.jpg          the colours by share, graphic colours (saturated / near white / near black) marked
             identity_from_refs.json + IDENTITY_FROM_REFS.md (what Claude reads first)
    python identity_from_refs.py <client> --logo "<video in refs>" --at <sec> --box x,y,w,h
        -> <client>/assets/logo_from_video.png (a crop at full resolution, box in 1080x1920 pixels; then put it in client.json)

Videos: the ones refs/_frameio/picked.json chose (what the client liked) first, then the newest other videos in refs/.
Never changes client.json: Claude proposes, Ziad approves (questions.json), exactly like an identity read from a brand file.
"""
import argparse
import colorsys
import datetime
import json
import os
import re
import sys

import numpy as np

from _common import duration, load, need

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
VIDEO = (".mp4", ".mov", ".m4v", ".mkv", ".webm")
FW, FH = 360, 640            # sheet frames (readable captions)
SW, SH = 540, 960            # static / median frames


def client_dir(target):
    import frameio_notes
    return frameio_notes.client_dir(target)


def pick_videos(cdir, max_n):
    refs = os.path.join(cdir, "refs")
    if not os.path.isdir(refs):
        return []
    liked = []
    pj = os.path.join(refs, "_frameio", "picked.json")
    if os.path.exists(pj):
        liked = [g["file"] for g in load(pj).get("picked", []) if g.get("file") and os.path.exists(os.path.join(refs, g["file"]))]
    rest = sorted((f for f in os.listdir(refs) if f.lower().endswith(VIDEO) and f not in liked),
                  key=lambda f: os.path.getmtime(os.path.join(refs, f)), reverse=True)
    return [os.path.join(refs, f) for f in (liked + rest)[:max_n]]


def frames_of(f, n, w, h):
    from ref_study import grab
    d = duration(f)
    ts = [d * (0.03 + 0.94 * i / max(1, n - 1)) for i in range(n)]
    return ts, grab(f, ts, w, h)


def kmeans(px, k=10, iters=12, seed=7):
    rng = np.random.default_rng(seed)
    c = px[rng.choice(len(px), k, replace=False)].astype(np.float32)
    for _ in range(iters):
        d = ((px[:, None, :] - c[None, :, :]) ** 2).sum(-1)
        lab = d.argmin(1)
        for j in range(k):
            m = px[lab == j]
            if len(m):
                c[j] = m.mean(0)
    return c, np.bincount(lab, minlength=k) / len(px)


def describe(rgb):
    r, g, b = (x / 255 for x in rgb)
    h, l, _ = colorsys.rgb_to_hls(r, g, b)
    s = colorsys.rgb_to_hsv(r, g, b)[1]          # HSV saturation: HLS calls a light beige "saturated"
    hue = h * 360
    skin = 5 <= hue <= 45 and 0.18 <= s <= 0.6 and 0.25 <= l <= 0.85
    role = "near-black" if l < 0.1 else "near-white" if l > 0.9 else "saturated" if s > 0.55 and 0.2 < l < 0.85 else "skin-like" if skin else "neutral"
    return {"hex": "#%02x%02x%02x" % tuple(int(x) for x in rgb), "hue": int(round(hue)), "sat": round(float(s), 2), "lum": round(float(l), 2),
            "role": role, "graphic": role in ("near-black", "near-white", "saturated")}


def palette_img(pal, path):
    from PIL import Image, ImageDraw
    W, H = 1200, 220
    im = Image.new("RGB", (W, H), (20, 20, 20))
    dr = ImageDraw.Draw(im)
    x = 0
    for p in pal:
        w = max(40, int(W * p["share"]))
        rgb = tuple(int(p["hex"][i:i + 2], 16) for i in (1, 3, 5))
        dr.rectangle([x, 0, min(W, x + w), 160], fill=rgb)
        dr.text((x + 4, 166), f"{p['hex']} {p['share'] * 100:.0f}%", fill=(235, 235, 235))
        dr.text((x + 4, 186), p["role"] + (" *" if p["graphic"] else ""), fill=(255, 210, 40) if p["graphic"] else (160, 160, 160))
        x += w
    im.save(path, quality=88)


def save_img(arr, path):
    from PIL import Image
    Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).save(path, quality=88)


def study(cdir, max_n, n_frames):
    from ref_study import sheet
    vids = pick_videos(cdir, max_n)
    if not vids:
        sys.exit(f"no videos in {os.path.join(cdir, 'refs')}: pull them first (frameio_notes.py refs <client> <url>) or add refs in the app")
    out = os.path.join(cdir, "refs", "_identity")
    os.makedirs(out, exist_ok=True)
    medians, allpx, cards = [], [], []
    for f in vids:
        base = re.sub(r"[^\w\-]+", "_", os.path.splitext(os.path.basename(f))[0])[:40]
        ts, fr = frames_of(f, n_frames, FW, FH)
        sheet(fr, [f"{t:.1f}s" for t in ts], 6, os.path.join(out, f"{base}_frames.jpg"))
        _, big = frames_of(f, n_frames, SW, SH)
        med = np.median(np.stack(big).astype(np.float32), 0)
        save_img(med, os.path.join(out, f"{base}_static.jpg"))
        medians.append(med)
        small = np.stack([x[::6, ::6] for x in fr]).reshape(-1, 3).astype(np.float32)
        allpx.append(small)
        cards.append({"video": os.path.basename(f), "frames": f"{base}_frames.jpg", "static": f"{base}_static.jpg",
                      "times": [round(t, 1) for t in ts]})
        print(f"{os.path.basename(f)[:50]:50s} {len(fr)} frames")
    shared = None
    if len(medians) >= 2:
        st = np.stack(medians)
        med_all, spread = np.median(st, 0), st.std(0).mean(-1, keepdims=True)
        keep = np.clip(1.6 - spread / 28.0, 0.25, 1.0)          # differs between videos -> dimmed; the same in all -> kept
        save_img(med_all * keep, os.path.join(out, "shared_static.jpg"))
        shared = "shared_static.jpg"
    px = np.concatenate(allpx)
    if len(px) > 60000:
        px = px[np.random.default_rng(3).choice(len(px), 60000, replace=False)]
    cen, share = kmeans(px, k=10)
    pal = sorted(({**describe(c), "share": round(float(s), 3)} for c, s in zip(cen, share)), key=lambda p: -p["share"])
    palette_img(pal, os.path.join(out, "palette.jpg"))
    res = {"client": os.path.basename(cdir), "made": datetime.datetime.now().isoformat(timespec="seconds"), "videos": cards,
           "shared_static": shared, "palette": pal, "palette_img": "palette.jpg"}
    json.dump(res, open(os.path.join(out, "identity_from_refs.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    picked = os.path.join(cdir, "refs", "_frameio", "picked.md")
    L = [f"# Identity from the client's videos: {os.path.basename(cdir)}", "",
         "Claude: LOOK at every picture below (they are small enough), then propose the identity. Never write client.json silently.", "",
         "1. `palette.jpg`: the colours by share; `*` = graphic colours (text, boxes, accents), the rest is footage (skin, walls).",
         "2. `shared_static.jpg`" + (" (what every reel carries: a logo, a frame, a bar)" if shared else " (only one video: use the _static one)") +
         " and each `<video>_static.jpg`: a logo / handle / border that stays on screen. Crop the logo with "
         "`identity_from_refs.py <client> --logo \"<video>\" --at <sec> --box x,y,w,h` (1080x1920 pixels).",
         "3. each `<video>_frames.jpg`: caption look (box / no box, colour of text and box, the keyword colour, size, lines, position), "
         "the font (Arabic + Latin: serif or sans, weight, rounded or sharp; name the closest Google font), titles and lower thirds, "
         "corners (round / sharp / chamfer), the intro and the outro / CTA, the handle written on screen, emojis or not, tone.",
         "4. " + ("`refs/_frameio/picked.md`: which versions the client liked and what they asked to change: the identity is the LIKED "
                  "version, and an edit like a caption colour change wins over what an older version shows." if os.path.exists(picked)
                  else "(no Frame.io picks: these are the refs as they are)"),
         "", "Then: back up client.json into <client>/_history/, write the proposal as questions.json items (current vs from the videos, the "
         "videos are the proposal), and after Ziad answers write client.json (colors bg1 / accent / ink / capInk / capBg ..., fonts, logo, "
         "corners, handle, tone, do / dont) and style.json `look`. Things the videos cannot tell (font files, the exact logo file): ask.",
         "", "## Colours (share, role)"] + [f"- {p['hex']} {p['share'] * 100:.0f}% {p['role']}{' (graphic)' if p['graphic'] else ''}" for p in pal] + \
        ["", "## Videos"] + [f"- {c['video']}: {c['frames']}, {c['static']}" for c in cards]
    open(os.path.join(out, "IDENTITY_FROM_REFS.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    print(f"\n-> {os.path.join(out, 'IDENTITY_FROM_REFS.md')}\nNow LOOK at palette.jpg, shared_static.jpg and every _frames.jpg, then propose (questions.json).")


def crop_logo(cdir, video, at, box):
    import subprocess
    f = video if os.path.isabs(video) else os.path.join(cdir, "refs", video)
    if not os.path.exists(f):
        sys.exit(f"no such video: {f}")
    x, y, w, h = (int(float(v)) for v in box.split(","))
    os.makedirs(os.path.join(cdir, "assets"), exist_ok=True)
    dest = os.path.join(cdir, "assets", "logo_from_video.png")
    subprocess.run([need("ffmpeg"), "-v", "error", "-y", "-ss", str(at), "-i", f, "-frames:v", "1",
                    "-vf", f"scale=1080:1920,crop={w}:{h}:{x}:{y}", dest], check=True)
    print(f"-> {dest} (a crop from the video: ask Ziad for the real logo file when it matters; until then client.json may point here)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("client")
    ap.add_argument("--max", type=int, default=6)
    ap.add_argument("--frames", type=int, default=12)
    ap.add_argument("--logo", default="")
    ap.add_argument("--at", type=float, default=1.0)
    ap.add_argument("--box", default="")
    a = ap.parse_args()
    cdir = client_dir(a.client)
    if a.logo:
        if not a.box:
            sys.exit("--logo needs --box x,y,w,h (1080x1920 pixels)")
        return crop_logo(cdir, a.logo, a.at, a.box)
    study(cdir, a.max, a.frames)


if __name__ == "__main__":
    main()
