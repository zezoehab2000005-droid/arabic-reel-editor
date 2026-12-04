#!/usr/bin/env python3
"""Study reference reels (one video or a whole folder) so Claude can LEARN an editing style from them, cheaply.

    python ref_study.py <video or folder> --out <dir> [--max 40]

Claude cannot watch a video, so each reference becomes numbers + 3 pictures it can read in a few hundred tokens:
  <name>_sheet.jpg   the whole reel, 2 frames/s (max 64), every frame stamped with its time
  <name>_cuts.jpg    every cut as a pair: the frame just BEFORE and just AFTER it (= how they transition: hard cut, whip,
                     flash, zoom-through, match cut, wipe...), up to 24 cuts
  <name>_fast.jpg    the 3 fastest moments (springs, whips, slams), 8 consecutive frames each at 30 fps: the motion style
  <name>_motion_NN.jpg  THE MAIN ONE (Ziad, 2026-10-06: "you miss the animation"): the whole reel, adaptive. Every 0.1 s while
                     something moves (text entering, motion scenes, transitions), one frame a second over a still talking head.
                     60 frames a sheet, a yellow time label = a moving frame. Read all of them in order: this is where the
                     text animation, the scene builds and the transitions are visible frame by frame.
and the numbers per reel (ref_study.json + REF_SUMMARY.md, one table for all of them):
  cuts per minute, median / average shot length, first cut (hook speed), flashes, fast moments per minute,
  low hits per second (< 150 Hz transients: impacts, subs, kicks) and bright transients per second (> 6 kHz: swishes,
  whooshes, clicks, risers): speech sits between those bands, so the two counts follow the sound design, loudness (LUFS).
Limits: a jump cut inside the same framing can be missed; the sound counts are an estimate (music hits count too).
Then Claude follows references/ref-learning.md: look at the three sheets of each reel, write what to steal into
references/idea-bank.md (and recipes into references/recipes.md when a technique repeats), never copy a layout 1:1.
"""
import argparse
import glob
import json
import os
import re
import subprocess

import numpy as np

from _common import duration, loudness, need

VIDEO = (".mp4", ".mov", ".m4v", ".mkv", ".webm")
AW, AH = 90, 160            # analysis frames (grey, 10 fps)
TW, TH = 180, 320           # sheet thumbnails


def _raw(cmd, w, h, ch):
    r = subprocess.run(cmd, capture_output=True)
    n = w * h * ch
    k = len(r.stdout) // n
    return np.frombuffer(r.stdout[: k * n], dtype=np.uint8).reshape(k, h, w, ch) if k else np.zeros((0, h, w, ch), np.uint8)


def motion_track(f, fps=10):
    """Mean absolute frame difference and mean luma per frame (grey, small)."""
    fr = _raw([need("ffmpeg"), "-v", "error", "-i", f, "-vf", f"fps={fps},scale={AW}:{AH},format=gray", "-f", "rawvideo", "-"], AW, AH, 1)
    g = fr[..., 0].astype(np.float32)
    if len(g) < 3:
        return np.zeros(0), np.zeros(0), fps
    diff = np.abs(np.diff(g, axis=0)).mean(axis=(1, 2))
    return np.concatenate([[0.0], diff]), g.mean(axis=(1, 2)), fps


def find_cuts(diff, luma, fps):
    """Cuts = frames whose change is far above the reel's normal motion; flashes = luma spikes that come back."""
    if not len(diff):
        return [], []
    med = float(np.median(diff)) + 1e-6
    thr = max(18.0, 4.0 * med)
    cuts, last = [], -99
    for i in range(1, len(diff)):
        if diff[i] > thr and diff[i] >= diff[max(0, i - 1)] and (i + 1 >= len(diff) or diff[i] >= diff[i + 1]) and i - last > 2:
            cuts.append(round(i / fps, 2))
            last = i
    flashes = []
    for i in range(1, len(luma) - 3):
        if luma[i] - luma[i - 1] > 35 and luma[i] - min(luma[i + 1:i + 4]) > 25:
            flashes.append(round(i / fps, 2))
    return cuts, flashes


def fast_moments(diff, cuts, fps, k=3):
    """The k strongest motion peaks that are NOT cuts (animations, whips, slams), at least 1.5 s apart."""
    if not len(diff):
        return []
    cut_i = {int(round(c * fps)) for c in cuts}
    order = np.argsort(-diff)
    out = []
    for i in order:
        if any(abs(i - c) <= 1 for c in cut_i) or diff[i] <= 0:
            continue
        if all(abs(i - j) > 1.5 * fps for j in out):
            out.append(int(i))
        if len(out) == k:
            break
    return sorted(round(i / fps, 2) for i in out)


def audio_events(f):
    """(low hits/s, bright transients/s, duration) from band-limited spectral flux."""
    r = subprocess.run([need("ffmpeg"), "-v", "error", "-i", f, "-vn", "-ac", "1", "-ar", "22050", "-f", "f32le", "-"], capture_output=True)
    x = np.frombuffer(r.stdout[: len(r.stdout) // 4 * 4], dtype=np.float32)
    sr, n, hop = 22050, 1024, 220
    if len(x) < n * 8:
        return 0.0, 0.0, []
    win = np.hanning(n)
    frames = np.lib.stride_tricks.sliding_window_view(x, n)[::hop]
    S = np.log1p(40 * np.abs(np.fft.rfft(frames * win, axis=1)))
    hz = np.fft.rfftfreq(n, 1 / sr)
    d = np.maximum(0, np.diff(S, axis=0))

    def peaks(band):
        fl = d[:, band].sum(1)
        if not len(fl) or fl.max() <= 0:
            return []
        base = np.convolve(fl, np.ones(51) / 51, mode="same")
        thr = base + 2.5 * np.std(fl) + 1e-6
        ev, last = [], -99
        for i in range(1, len(fl) - 1):
            if fl[i] > thr[i] and fl[i] >= fl[i - 1] and fl[i] >= fl[i + 1] and i - last > 8:   # >= 80 ms apart
                ev.append(round((i + 1) * hop / sr, 2))
                last = i
        return ev
    low = peaks(hz < 150)
    bright = peaks(hz > 6000)
    dur = len(x) / sr
    return round(len(low) / dur, 2), round(len(bright) / dur, 2), sorted(set(low) | set(bright))


def grab(f, times, w=TW, h=TH):
    """Frames at the given times (one decode pass at 30 fps, frame-exact) -> list of HxWx3 arrays in the same order."""
    if not times:
        return []
    idx = sorted({max(0, int(round(t * 30))) for t in times})
    sel = "+".join(f"eq(n\\,{i})" for i in idx)
    fr = _raw([need("ffmpeg"), "-v", "error", "-i", f, "-vf", f"fps=30,select='{sel}',scale={w}:{h}", "-fps_mode", "passthrough",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], w, h, 3)
    got = dict(zip(idx, fr))
    blank = np.zeros((h, w, 3), np.uint8)
    return [got.get(max(0, int(round(t * 30))), blank) for t in times]


def motion_frames(diff, fps, dur, cap=300):
    """Adaptive sampling: every frame (1/fps s) while the picture moves more than the reel's normal (talking) motion,
    one frame per second elsewhere. Returns [(t, moving)]. Above `cap` frames the moving parts are thinned to every 2nd."""
    if not len(diff):
        return []
    med = float(np.median(diff))
    thr = 1.6 * med + 1.0
    act = diff > thr
    # a moving stretch keeps 2 frames of context on each side (the start and the settle of an animation)
    grow = act.copy()
    for k in (1, 2):
        grow[k:] |= act[:-k]
        grow[:-k] |= act[k:]
    for step in (1, 2, 3):
        out, last = [], -99.0
        for i in range(len(diff)):
            t = i / fps
            if grow[i]:
                if i % step == 0:
                    out.append((round(t, 2), True))
                    last = t
            elif t - last >= 1.0:
                out.append((round(t, 2), False))
                last = t
        if len(out) <= cap:
            break
    return [(min(t, max(0.0, dur - 0.05)), m) for t, m in out]


def sheet(frames, labels, cols, path, pad=4, marks=None):
    from PIL import Image, ImageDraw
    if not frames:
        return None
    h, w = frames[0].shape[:2]
    rows = -(-len(frames) // cols)
    im = Image.new("RGB", (cols * (w + pad) + pad, rows * (h + pad + 18) + pad), (18, 18, 18))
    dr = ImageDraw.Draw(im)
    for k, (fr, lb) in enumerate(zip(frames, labels)):
        x, y = pad + (k % cols) * (w + pad), pad + (k // cols) * (h + pad + 18)
        dr.text((x + 2, y + 2), lb, fill=(255, 210, 40) if marks and marks[k] else (235, 235, 235))
        im.paste(Image.fromarray(fr), (x, y + 16))
    im.save(path, quality=82)
    return path


def study(f, out):
    base = re.sub(r"[^\w\-]+", "_", os.path.splitext(os.path.basename(f))[0])[:40]
    dur = duration(f)
    diff, luma, fps = motion_track(f)
    cuts, flashes = find_cuts(diff, luma, fps)
    fast = fast_moments(diff, cuts, fps)
    shots = np.diff([0.0] + cuts + [dur]) if dur else np.zeros(0)
    low_s, bright_s, onsets = audio_events(f)
    i, tp = loudness(f)
    # overview: 2 frames/s, max 64
    n = int(min(64, max(8, round(dur * 2))))
    ts = [round((k + 0.5) * dur / n, 2) for k in range(n)]
    sheet(grab(f, ts), [f"{t:.1f}s" for t in ts], 8, os.path.join(out, f"{base}_sheet.jpg"))
    # every cut as a before / after pair (max 24 cuts)
    cs = cuts[:24]
    pts, lbs = [], []
    for c in cs:
        pts += [max(0.0, c - 0.12), c + 0.12]
        lbs += [f"{c:.2f} before", f"{c:.2f} after"]
    if pts:
        sheet(grab(f, pts, 135, 240), lbs, 8, os.path.join(out, f"{base}_cuts.jpg"))
    # the 3 fastest moments: 8 consecutive frames each
    fp, fl = [], []
    for m in fast:
        for k in range(-4, 4):
            fp.append(max(0.0, m + k / 30))
            fl.append(f"{m:.2f} {k:+d}f")
    if fp:
        sheet(grab(f, fp, 135, 240), fl, 8, os.path.join(out, f"{base}_fast.jpg"))
    # the adaptive motion sheets (every 0.1 s while something moves): 60 frames a sheet
    mf = motion_frames(diff, fps, dur)
    msheets = []
    for k in range(0, len(mf), 60):
        part = mf[k:k + 60]
        nm = f"{base}_motion_{k // 60 + 1:02d}.jpg"
        sheet(grab(f, [t for t, _ in part], 144, 256), [f"{t:.1f}" for t, _ in part], 10, os.path.join(out, nm), marks=[m for _, m in part])
        msheets.append(nm)
    return {"file": os.path.basename(f), "duration": round(dur, 2), "motion_sheets": msheets,
            "moving_share": round(sum(1 for _, m in mf if m) / max(1, len(mf)), 2),
            "cuts": len(cuts), "cuts_per_min": round(len(cuts) / max(dur, 1) * 60, 1),
            "median_shot_s": round(float(np.median(shots)), 2) if len(shots) else None,
            "avg_shot_s": round(float(np.mean(shots)), 2) if len(shots) else None,
            "first_cut_s": cuts[0] if cuts else None, "flashes": len(flashes),
            "fast_moments": fast, "fast_per_min": round(len(fast) / max(dur, 1) * 60, 1),
            "low_hits_per_s": low_s, "bright_transients_per_s": bright_s,
            "lufs": i, "true_peak": tp, "cut_times": cuts[:80], "flash_times": flashes[:40],
            # kept for older readers (the app, earlier cards)
            "events": len(cuts), "events_per_min": round(len(cuts) / max(dur, 1) * 60, 1), "avg_gap_s": round(dur / (len(cuts) + 1), 2),
            "first_event_s": cuts[0] if cuts else None, "flash_transitions": len(flashes), "event_times": cuts[:80],
            "sheets": [f"{base}_sheet.jpg", f"{base}_cuts.jpg" if pts else None, f"{base}_fast.jpg" if fp else None]}


def summary(cards, out):
    L = ["# Reference study", "", "| reel | s | cuts/min | median shot | first cut | flashes | fast/min | low hits/s | bright/s | LUFS |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for c in cards:
        L.append(f"| {c['file'][:34]} | {c['duration']:.0f} | {c['cuts_per_min']} | {c['median_shot_s']} | {c['first_cut_s']} | {c['flashes']} | "
                 f"{c['fast_per_min']} | {c['low_hits_per_s']} | {c['bright_transients_per_s']} | {c['lufs']} |")
    if len(cards) > 1:
        av = lambda k: round(float(np.mean([c[k] for c in cards if c.get(k) is not None] or [0])), 2)
        L.append(f"| **average** | {av('duration'):.0f} | {av('cuts_per_min')} | {av('median_shot_s')} | {av('first_cut_s')} | | {av('fast_per_min')} | "
                 f"{av('low_hits_per_s')} | {av('bright_transients_per_s')} | {av('lufs')} |")
    L += ["", "Per reel: `<name>_motion_NN.jpg` FIRST (the whole reel frame by frame wherever something moves: text animation, scene builds, transitions; yellow label = moving), `<name>_sheet.jpg` (whole reel, time on every frame), `<name>_cuts.jpg` (before/after every cut: the transition "
          "vocabulary), `<name>_fast.jpg` (the 3 fastest moments, 8 frames each: the motion style).",
          "Next: follow references/ref-learning.md (look at the sheets, write the steals into idea-bank.md / recipes.md)."]
    p = os.path.join(out, "REF_SUMMARY.md")
    open(p, "w", encoding="utf-8").write("\n".join(L) + "\n")
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--out", required=True)
    ap.add_argument("--max", type=int, default=40, help="study at most N videos (newest first)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    if os.path.isdir(a.src):
        files = [p for p in glob.glob(os.path.join(a.src, "*")) if p.lower().endswith(VIDEO)]
        files = sorted(files, key=os.path.getmtime, reverse=True)[: a.max]
    else:
        files = [a.src]
    old = {}
    jp = os.path.join(a.out, "ref_study.json")
    if os.path.exists(jp):
        try:
            old = {c["file"]: c for c in json.load(open(jp, encoding="utf-8")) if c.get("motion_sheets") is not None}
        except (ValueError, KeyError, TypeError):
            old = {}
    cards = []
    for f in files:
        c = old.get(os.path.basename(f))
        sh = os.path.join(a.out, re.sub(r"[^\w\-]+", "_", os.path.splitext(os.path.basename(f))[0])[:40] + "_sheet.jpg")
        if c and os.path.exists(sh) and os.path.getmtime(sh) >= os.path.getmtime(f):
            print(f"{c['file'][:40]:40s} (already studied)")
        else:
            c = study(f, a.out)
            print(f"{c['file'][:40]:40s} {c['duration']:6.1f}s  cuts/min {c['cuts_per_min']:5.1f}  median shot {c['median_shot_s']}s  "
                  f"first cut {c['first_cut_s']}s  fast/min {c['fast_per_min']}  low {c['low_hits_per_s']}/s  bright {c['bright_transients_per_s']}/s  {c['lufs']} LUFS")
        cards.append(c)
    with open(jp, "w", encoding="utf-8") as fh:
        json.dump(cards, fh, ensure_ascii=False, indent=1)
    sp = summary(cards, a.out)
    print(f"\n-> {jp}\n-> {sp}\nNow LOOK at each reel's _sheet / _cuts / _fast images and follow references/ref-learning.md")


if __name__ == "__main__":
    main()
