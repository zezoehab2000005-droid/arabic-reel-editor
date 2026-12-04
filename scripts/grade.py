#!/usr/bin/env python3
"""Colour grade of the speaker footage (stage "4c Colour", before the build).

    python grade.py <reel> --auto                 measure the footage, write a gentle 03_plan/grade.json
    python grade.py <reel> --preview [t t ...]    before/after stills -> 05_build/grade/ (LOOK at them)
    python grade.py <reel> --apply                05_build/talk_cut.mp4 -> 05_build/talk_graded.mp4 (audio copied)
    python grade.py <reel> --still <sec> [--before] --out <jpg> [--grade '<json>']   one frame (the app uses this)

03_plan/grade.json = {"preset": "natural", "brightness": 0, "contrast": 0, "saturation": 0, "temperature": 0, "tint": 0,
"vignette": 0, "lut": ""}. A preset is the base, the numbers (-100..100, vignette 0..100) are added on top. When the reel has
no grade.json, the client's default (03_plan/style.json -> "grade", copied from the client) is used. build.py uses
talk_graded.mp4 automatically when it exists and is newer than talk_cut.mp4; build_all.py re-applies it when needed.
"""
import argparse
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import SDR_OUT_FLAGS, die, hdr_to_sdr_filter, load, need, proj_paths, save, video_encoder  # noqa: E402

VIDEO = (".mp4", ".mov", ".mxf", ".m4v", ".mkv", ".avi")
KEYS = ("brightness", "contrast", "saturation", "temperature", "tint", "vignette")
PRESETS = {
    "none": {},
    "natural": {"contrast": 6, "saturation": 6},
    "warm": {"temperature": 25, "contrast": 8, "saturation": 6},
    "cool": {"temperature": -20, "contrast": 8, "saturation": 2},
    "punchy": {"contrast": 18, "saturation": 18, "vignette": 10},
    "cinematic": {"contrast": 14, "saturation": -8, "temperature": 8, "vignette": 22},
}
PRESET_AR = {"none": "من غير تلوين", "natural": "طبيعي (لمسة خفيفة)", "warm": "دافي", "cool": "بارد",
             "punchy": "قوي وألوان حيّة", "cinematic": "سينمائي"}


def merged(g):
    """Preset values + the manual numbers on top, as plain floats."""
    g = g or {}
    base = dict.fromkeys(KEYS, 0.0)
    for k, v in PRESETS.get(g.get("preset") or "none", {}).items():
        base[k] = float(v)
    for k in KEYS:
        base[k] += float(g.get(k) or 0)
    return base


def active(g):
    return bool(g) and bool(chain(g))      # was: a LUT path from another PC counted as a grade and ran ffmpeg with an empty filter


def chain(g):
    """The ffmpeg -vf filter chain for a grade (empty string when there is nothing to do)."""
    m = merged(g)
    f = []
    if g.get("lut") and os.path.exists(g["lut"]):
        f.append("lut3d=file='" + g["lut"].replace("\\", "/").replace(":", "\\:").replace("'", "'\\''") + "'")   # a ' in the path ended the quote
    t, tint = m["temperature"] / 100.0, m["tint"] / 100.0
    if abs(t) > 0.001 or abs(tint) > 0.001:
        f.append(f"colorbalance=rs={t * 0.08:.4f}:bs={-t * 0.08:.4f}:rm={t * 0.18:.4f}:bm={-t * 0.18:.4f}"
                 f":rh={t * 0.12:.4f}:bh={-t * 0.12:.4f}:gm={-tint * 0.14:.4f}")
    b, c, s = m["brightness"] / 250.0, 1 + m["contrast"] / 200.0, max(0.0, 1 + m["saturation"] / 100.0)
    if abs(b) > 0.001 or abs(c - 1) > 0.001 or abs(s - 1) > 0.001:
        f.append(f"eq=brightness={b:.4f}:contrast={c:.4f}:saturation={s:.4f}")
    if m["vignette"] > 0.5:
        f.append(f"vignette=angle={0.35 + m['vignette'] / 100.0 * 0.45:.3f}")
    return ",".join(f)


def read_grade(P):
    gp = os.path.join(P["plan"], "grade.json")
    if os.path.exists(gp):
        return load(gp)
    sp = os.path.join(P["plan"], "style.json")
    return (load(sp).get("grade") if os.path.exists(sp) else None) or {}


def source(P):
    cut = os.path.join(P["build"], "talk_cut.mp4")
    if os.path.exists(cut):
        return cut
    raws = sorted(f for f in os.listdir(P["raw"]) if f.lower().endswith(VIDEO)) if os.path.isdir(P["raw"]) else []
    if not raws:
        die(f"no video in {P['raw']}")
    return os.path.join(P["raw"], raws[0])


def duration_of(path):
    r = subprocess.run([need("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")   # cp1252 crashed on Arabic paths
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def still(src, t, out, g=None, width=540):
    vf = [f"scale={width}:-2"]
    if g is not None and chain(g):
        vf.insert(0, chain(g))          # grade at full resolution, then scale down
    pre = hdr_to_sdr_filter(src)        # a raw iPhone HDR file must be tone-mapped first or every still is washed out
    if pre:
        vf.insert(0, pre)
    r = subprocess.run([need("ffmpeg"), "-y", "-ss", f"{t:.3f}", "-i", src, "-frames:v", "1", "-vf", ",".join(vf), "-q:v", "3", out],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode or not os.path.exists(out):
        die(f"ffmpeg failed: {(r.stderr or '')[-300:]}")
    return out


def auto_grade(P):
    """Measure a few frames and suggest a gentle correction (exposure toward a mid value, a touch of contrast)."""
    from PIL import Image
    import tempfile
    src = source(P)
    dur = duration_of(src) or 10.0
    lum, rb = [], []
    with tempfile.TemporaryDirectory() as td:
        for i, k in enumerate((0.12, 0.3, 0.5, 0.7, 0.88)):
            f = still(src, dur * k, os.path.join(td, f"{i}.jpg"), None, 320)
            im = Image.open(f).convert("RGB").resize((64, 64))
            px = list(im.getdata())
            lum.append(sum(0.2126 * r + 0.7152 * g + 0.0722 * b for r, g, b in px) / len(px) / 255.0)
            rb.append((sum(r for r, g, b in px) + 1) / (sum(b for r, g, b in px) + 1))
    L, ratio = sum(lum) / len(lum), sum(rb) / len(rb)
    g = {"preset": "natural", "brightness": round(max(-15, min(15, (0.50 - L) * 110))),
         "contrast": 0, "saturation": 0, "temperature": round(max(-15, min(15, (1.18 - ratio) * 40))), "tint": 0, "vignette": 0, "lut": ""}
    return g, {"avg_luma": round(L, 3), "red_over_blue": round(ratio, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("reel")
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--preview", nargs="*", type=float, default=None)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--still", type=float)
    ap.add_argument("--before", action="store_true")
    ap.add_argument("--out", default="")
    ap.add_argument("--grade", default="")
    a = ap.parse_args()
    P = proj_paths(a.reel)
    os.makedirs(P["plan"], exist_ok=True)
    g = json.loads(a.grade) if a.grade else read_grade(P)

    if a.still is not None:
        still(source(P), a.still, a.out or os.path.join(P["build"], "grade_still.jpg"), None if a.before else g)
        print(a.out)
        return
    if a.auto:
        g, m = auto_grade(P)
        save(g, os.path.join(P["plan"], "grade.json"))
        print(f"measured {m}\nwrote 03_plan/grade.json: {json.dumps(g, ensure_ascii=False)}")
        a.preview = a.preview if a.preview is not None else []
    if a.preview is not None:
        src = source(P)
        dur = duration_of(src) or 10.0
        ts = a.preview or [dur * 0.15, dur * 0.5, dur * 0.85]
        out = os.path.join(P["build"], "grade")
        os.makedirs(out, exist_ok=True)
        for i, t in enumerate(ts, 1):
            still(src, t, os.path.join(out, f"{i}_before.jpg"), None)
            still(src, t, os.path.join(out, f"{i}_after.jpg"), g)
        print(f"-> {out}  ({len(ts)} before/after pairs; LOOK at them: skin natural, whites not tinted, nothing crushed)")
    if a.apply:
        src = os.path.join(P["build"], "talk_cut.mp4")
        if not os.path.exists(src):
            die("run cut.py first (05_build/talk_cut.mp4 is missing)")
        dst = os.path.join(P["build"], "talk_graded.mp4")
        # patch 150: the hi-res speaker (talk_cut_hi.mp4, reel.json "hires") gets the same chain -> talk_graded_hi.mp4 (video only)
        src_hi, dst_hi = os.path.join(P["build"], "talk_cut_hi.mp4"), os.path.join(P["build"], "talk_graded_hi.mp4")
        if not active(g):
            if os.path.exists(dst_hi):
                os.remove(dst_hi)
            if os.path.exists(dst):
                os.remove(dst)
            print("grade is empty: no talk_graded.mp4 (build uses talk_cut.mp4)")
            return
        cmd = [need("ffmpeg"), "-y", "-i", src, "-vf", chain(g), *video_encoder(), "-pix_fmt", "yuv420p", *SDR_OUT_FLAGS, "-g", "30", "-keyint_min", "30",
               "-c:a", "copy", dst]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode:
            die(f"grade failed: {(r.stderr or '')[-500:]}")
        print(f"-> {dst}  ({chain(g)})")
        if os.path.exists(src_hi) and os.path.getmtime(src_hi) >= os.path.getmtime(src):
            from prep import hi_encoder
            cmd = [need("ffmpeg"), "-y", "-i", src_hi, "-vf", chain(g), *hi_encoder(), "-pix_fmt", "yuv420p", *SDR_OUT_FLAGS,
                   "-g", "30", "-keyint_min", "30", "-an", dst_hi]
            r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
            if r.returncode:
                die(f"grade (hi-res) failed: {(r.stderr or '')[-500:]}")
            print(f"-> {dst_hi}  (the same grade on the hi-res speaker, patch 150)")
        elif os.path.exists(dst_hi):
            os.remove(dst_hi)      # no fresh hi-res cut any more: a stale graded twin must not be picked up


if __name__ == "__main__":
    main()
