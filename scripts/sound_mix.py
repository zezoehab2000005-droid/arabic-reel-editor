#!/usr/bin/env python3
"""Offline sound mix of a BUILT page: hear a sound design without a render (patch 154).

    python sound_mix.py <project | path to index.html> [-o out.wav] [--from a --to b] [--master]
                        [--aba old.wav] [--onto final.mp4]

Reads <project>/05_build/hf/index.html (the page build.py wrote), takes every <audio> tag and mixes them the way the HyperFrames
renderer does (vendor chunk mixAudioTracks / buildVolumeExpression):
  - the file plays from data-media-start (0 when absent) for data-duration seconds, placed at data-start;
  - level = data-volume; when the tag has a volume lane in data-automation, the lane's points are ABSOLUTE volume, linear between
    points (data-volume is then only the level at 0 s when the first point is later: see the note in build.py at "patch 129");
  - data-fade-in / data-fade-out (seconds) when present; all tracks are summed at 48 kHz stereo and cut to the reel length.
It does not plan anything: to compare two sound designs, build the reel twice and mix each page.

Outputs (default next to the page's build folder: <project>/05_build/sound_mix.wav):
  the mix as a wav, BEFORE the master. render.py then applies one static gain to -14 LUFS and a true-peak limiter; --master does
  the same here, so the file sounds like the delivered video.
  --from a --to b   keep only that window (seconds); the master gain is measured on the whole reel first, like the render.
  --aba old.wav     a listening file old / new / old with 0.3 s of silence between: both are set to the same integrated loudness
                    (the louder one is lowered, nothing is raised), written as <out>_aba.m4a. old.wav may be any audio or video
                    file; when it is longer than the window, the same --from / --to window is cut from it.
  --onto final.mp4  the new mix (mastered) on the existing picture, video copied untouched: <out>_onto.mp4. Whole reel only.
Never writes into the page or its assets.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import wave

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import VOICE_LUFS, die, duration, loudness, need, run

SR = 48000
GAP = 0.3
# the same limiter as the final master in render.py
LIMITER = "aresample=192000,alimiter=limit=0.841:attack=2:release=60:level=disabled,aresample=48000"


def attr(tag, name, default=None):
    m = re.search(rf'\b{name}=(?:"([^"]*)"|\'([^\']*)\')', tag)
    return default if not m else (m.group(1) if m.group(1) is not None else m.group(2))


def read_page(page):
    """[{id, src, start, dur, media_start, volume, points, fade_in, fade_out}] for every <audio> tag, and the reel length."""
    html = open(page, encoding="utf-8").read()
    base = os.path.dirname(os.path.abspath(page))
    tracks = []
    for tag in re.findall(r"<audio\b[^>]*>", html):
        src = attr(tag, "src")
        if not src:
            continue
        pts = []
        au = attr(tag, "data-automation")
        if au:
            try:
                for lane in json.loads(au.replace("&quot;", '"')).get("lanes", []):
                    if lane.get("target") == "volume":
                        pts = sorted((float(p["t"]), float(p["v"])) for p in lane.get("points", []))
            except (ValueError, KeyError, TypeError):
                print(f"WARNING: {attr(tag, 'id')}: unreadable data-automation, played at data-volume")
        tracks.append({"id": attr(tag, "id", "?"), "src": os.path.join(base, src.replace("/", os.sep)),
                       "start": float(attr(tag, "data-start", 0)), "dur": float(attr(tag, "data-duration", 0)),
                       "media_start": float(attr(tag, "data-media-start", 0)), "volume": float(attr(tag, "data-volume", 1)),
                       "points": pts, "fade_in": float(attr(tag, "data-fade-in", 0) or 0),
                       "fade_out": float(attr(tag, "data-fade-out", 0) or 0)})
    loud = [v for v in re.findall(r"<video\b[^>]*>", html) if not re.search(r"\bmuted\b", v)]
    if loud:
        print(f"WARNING: {len(loud)} <video> tag(s) are not muted; their sound is in the render but not in this mix")
    root = re.search(r'<[^>]*data-composition-id[^>]*data-duration="([\d.]+)"', html)
    total = float(root.group(1)) if root else max((t["start"] + t["dur"] for t in tracks), default=0.0)
    return tracks, total


def decode(path, ss=0.0, t=None):
    """float32 stereo 48 kHz samples of a file (or a part of it)."""
    cmd = [need("ffmpeg"), "-v", "error"] + (["-ss", f"{ss:.6f}"] if ss > 0 else []) + (["-t", f"{t:.6f}"] if t else [])
    r = subprocess.run(cmd + ["-i", path, "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True)
    if r.returncode != 0:
        die(f"cannot read the sound of {path}\n{r.stderr.decode('utf-8', 'replace')[-600:]}")
    return np.frombuffer(r.stdout, dtype=np.float32).reshape(-1, 2).astype(np.float64)


def envelope(tr, n):
    """The level of every sample of a track (HyperFrames buildVolumeExpression: lane points are absolute, linear between)."""
    if not tr["points"]:
        return max(0.0, tr["volume"])
    kf = [(min(max(0.0, t - tr["start"]), tr["dur"]), max(0.0, v)) for t, v in tr["points"]]
    if kf[0][0] > 0:
        kf.insert(0, (0.0, max(0.0, tr["volume"])))
    return np.interp(np.arange(n) / SR, [k[0] for k in kf], [k[1] for k in kf])[:, None]


def mix(tracks, total):
    out = np.zeros((int(round(total * SR)), 2))
    for tr in tracks:
        if not os.path.exists(tr["src"]):
            print(f"WARNING: {tr['id']}: file missing, skipped: {tr['src']}")
            continue
        x = decode(tr["src"], tr["media_start"], tr["dur"] or None)
        if tr["dur"]:
            x = x[:int(round(tr["dur"] * SR))]
        x = x * envelope(tr, len(x))
        t = np.arange(len(x)) / SR
        if tr["fade_in"] > 0:
            x *= np.clip(t / tr["fade_in"], 0, 1)[:, None]
        if tr["fade_out"] > 0:
            x *= np.clip((len(x) / SR - t) / tr["fade_out"], 0, 1)[:, None]
        i0 = int(round(round(tr["start"] * 1000) / 1000 * SR))   # the renderer delays by whole milliseconds
        x = x[:max(0, len(out) - i0)]
        out[i0:i0 + len(x)] += x
    return out


def write_wav(path, x):
    """16-bit wav; 32-bit float when the mix goes over full scale (a mix before the master may: the render keeps it too)."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    if len(x) and np.abs(x).max() > 1.0:
        p = subprocess.run([need("ffmpeg"), "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-",
                            "-c:a", "pcm_f32le", path], input=x.astype(np.float32).tobytes(), capture_output=True)
        if p.returncode != 0:
            die(f"cannot write {path}")
        return "32-bit float (peaks over full scale before the master)"
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).round().astype("<i2").tobytes())
    return "16-bit"


def master(x, tmp):
    """render.py's final master on the samples: one static gain to VOICE_LUFS, the true-peak limiter, one correcting pass."""
    src = os.path.join(tmp, "premaster.wav")
    write_wav(src, x)
    i, tp = loudness(src)
    if i is None:
        print("master: the mix is silent, left as it is")
        return x

    def one(gain, name):
        dst = os.path.join(tmp, name)
        chain = ([f"volume={gain:.2f}dB"] if abs(gain) >= 0.05 else []) + [LIMITER]
        run([need("ffmpeg"), "-v", "error", "-y", "-i", src, "-af", ",".join(chain), "-c:a", "pcm_f32le", dst])
        return dst, loudness(dst)[0]

    gain = max(-12.0, min(12.0, VOICE_LUFS - i))
    dst, got = one(gain, "master1.wav")
    print(f"master: mix at {i} LUFS / TP {tp}: gain {gain:+.2f} dB -> {got} LUFS, true-peak limiter")
    if got is not None and abs(got - VOICE_LUFS) > 0.4:
        gain2 = max(-12.0, min(12.0, gain + (VOICE_LUFS - got)))
        dst2, got2 = one(gain2, "master2.wav")
        print(f"  second pass gain {gain2:+.2f} dB -> {got2} LUFS")
        if got2 is not None and abs(got2 - VOICE_LUFS) < abs(got - VOICE_LUFS):
            dst = dst2
    return decode(dst)[:len(x)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project", help="the reel folder, or the path of a built index.html")
    ap.add_argument("-o", "--out", help="the wav to write (default <project>/05_build/sound_mix.wav)")
    ap.add_argument("--from", dest="t0", type=float, default=None, help="window start, seconds")
    ap.add_argument("--to", dest="t1", type=float, default=None, help="window end, seconds")
    ap.add_argument("--master", action="store_true", help="apply the render's final gain to -14 LUFS + limiter")
    ap.add_argument("--aba", metavar="OLD", help="old / new / old listening file (m4a) against this audio or video file")
    ap.add_argument("--onto", metavar="MP4", help="put the mastered mix on this video (picture copied)")
    a = ap.parse_args()

    page = a.project if a.project.lower().endswith((".html", ".htm")) else os.path.join(a.project, "05_build", "hf", "index.html")
    if not os.path.exists(page):
        die(f"no built page: {page} (run build.py first)")
    if a.out:
        out = a.out
    elif os.path.isdir(a.project):
        out = os.path.join(a.project, "05_build", "sound_mix.wav")
    else:
        out = os.path.join(os.path.dirname(os.path.abspath(page)), "sound_mix.wav")
    stem = os.path.splitext(out)[0]
    windowed = a.t0 is not None or a.t1 is not None
    if a.onto and windowed:
        die("--onto needs the whole reel: drop --from / --to")
    for f in (a.aba, a.onto):
        if f and not os.path.exists(f):
            die(f"file not found: {f}")

    tracks, total = read_page(page)
    if not tracks or total <= 0:
        die(f"no <audio> tags in {page}")
    print(f"# SOUND MIX of {page}")
    print(f"  {len(tracks)} tracks, {total:g} s: " + ", ".join(
        f"{n} {k}" for k, n in (("voice", sum(t["id"].startswith(("voice", "vfx")) for t in tracks)),
                                ("sfx", sum(t["id"].startswith("sfx") for t in tracks)),
                                ("bed / music", sum(t["id"] in ("bed", "music") for t in tracks))) if n))
    for t in tracks:
        if t["points"]:
            vs = [v for _, v in t["points"]]
            print(f"  {t['id']}: volume lane, {len(vs)} points, {min(vs):g} to {max(vs):g} (absolute)")

    x = mix(tracks, total)
    with tempfile.TemporaryDirectory(prefix="sound_mix_") as tmp:
        if a.master or a.onto:
            x = master(x, tmp)
        t0 = max(0.0, a.t0 or 0.0)
        t1 = min(total, a.t1 if a.t1 is not None else total)
        if t1 - t0 < 0.1:
            die(f"empty window: --from {t0:g} --to {t1:g} (the reel is {total:g} s)")
        y = x[int(round(t0 * SR)):int(round(t1 * SR))]
        kind = write_wav(out, y)
        i, tp = loudness(out)
        print(f"-> {out}  ({t0:g}-{t1:g} s, {kind}, {i} LUFS, true peak {tp} dBFS, "
              f"{'mastered like the render' if (a.master or a.onto) else 'BEFORE the master: the render adds a gain to -14 LUFS + a limiter'})")

        if a.aba:
            old = decode(a.aba, t0, t1 - t0) if duration(a.aba) > (t1 - t0) + 0.05 else decode(a.aba)
            old_wav = os.path.join(tmp, "old.wav")
            write_wav(old_wav, old)
            lo = loudness(old_wav)[0]
            if lo is None or i is None:
                die("--aba: one of the two files is silent, cannot match the loudness")
            target = min(lo, i)
            o2, n2 = old * 10 ** ((target - lo) / 20), y * 10 ** ((target - i) / 20)
            gap = np.zeros((int(GAP * SR), 2))
            aba_wav = os.path.join(tmp, "aba.wav")
            write_wav(aba_wav, np.concatenate([o2, gap, n2, gap, o2]))
            dst = stem + "_aba.m4a"
            run([need("ffmpeg"), "-v", "error", "-y", "-i", aba_wav, "-c:a", "aac", "-b:a", "192k", dst])
            print(f"-> {dst}  (old {len(old) / SR:.1f} s, {GAP:g} s gap, new {len(y) / SR:.1f} s, {GAP:g} s gap, old; "
                  f"both at {target:.1f} LUFS: old {target - lo:+.1f} dB, new {target - i:+.1f} dB)")

        if a.onto:
            dst = stem + "_onto.mp4"
            d = duration(a.onto)   # -t, not -shortest: -shortest dropped the last video frame
            run([need("ffmpeg"), "-v", "error", "-y", "-i", a.onto, "-i", out, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                 "-c:a", "aac", "-b:a", "192k", "-t", f"{d:.6f}", "-movflags", "+faststart", dst])
            if abs(d - total) > 0.1:
                print(f"WARNING: the picture is {d:.2f} s and the page is {total:.2f} s: is this the render of this build?")
            print(f"-> {dst}  (picture copied from {os.path.basename(a.onto)}, new sound)")


if __name__ == "__main__":
    main()
