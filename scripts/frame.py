#!/usr/bin/env python3
"""Cut a still out of the reel's footage: the start (or end) frame for an Omni Flash / Flow / Seedance generation.

    python frame.py <reel> <ID> <time> [--end <time>] [--src cut|raw|build] [--end-src cut|raw|build] [--file <name in 01_raw>]

<ID> = the shot id from flow_prompts.md (B01...). <time> is EDIT seconds when the rough cut exists
(05_build/talk_cut.mp4, the default), otherwise raw seconds. --src raw forces the original take.
--src cut reads the GRADED cut (05_build/talk_graded.mp4) when it exists and is not older than talk_cut.mp4: the same file the
build plays (patch 152; before, the frame was always ungraded, so the AI clip started from another colour than the shot before it).
--src build / --end-src build = the frame of the BUILT reel (05_build/hf, after build.py) at that edit second, captions hidden:
the motion card an AI transition starts from or lands on (references/ai-transitions.md). Example, speaker -> card:
    frame.py <reel> T01 12.40 --end 13.62 --end-src build      (his frame at 12.40, the card at 13.62)
Writes 04_assets/refs/<ID>_start.png (and <ID>_end.png with --end), full resolution, ready to upload to Flow / Seedance.
Next to each png a small <ID>_start.json / <ID>_end.json (patch 152): the time, where the frame came from (cut / raw / build)
and the signature of that video file, so build.py can warn when the cut or the grade changed after the frame was made
(START FRAME STALE) or when the build shows him zoomed in at that moment (START FRAME FRAMING).
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import H, W, die, hdr_to_sdr_filter, hf_cmd, need, proj_paths  # noqa: E402

VIDEO = (".mp4", ".mov", ".mxf", ".m4v", ".mkv", ".avi")


def file_sig(path):
    """Size and whole-second mtime of a video: the same signature cutout.py keeps for its cut-outs (talk_sig)."""
    st = os.stat(path)
    return f"{st.st_size}-{int(st.st_mtime)}"


def source(P, kind, name):
    cut = os.path.join(P["build"], "talk_cut.mp4")
    if kind == "cut" and os.path.exists(cut) and not name:
        tg = os.path.join(P["build"], "talk_graded.mp4")    # patch 152: the rule of build.py: the graded cut when it is not stale
        if os.path.exists(tg) and os.path.getmtime(tg) >= os.path.getmtime(cut):
            return tg, "edit seconds (graded cut)"
        return cut, "edit seconds (rough cut)"
    raws = sorted(f for f in os.listdir(P["raw"]) if f.lower().endswith(VIDEO)) if os.path.isdir(P["raw"]) else []
    if name:
        raws = [f for f in raws if name.lower() in f.lower()]
    if not raws:
        die(f"no video in {P['raw']}" + (f" matching '{name}'" if name else ""))
    return os.path.join(P["raw"], raws[0]), "raw seconds"


def grab(ff, src, t, out):
    pre = hdr_to_sdr_filter(src)
    vf = ["-vf", pre] if pre else []
    r = subprocess.run([ff, "-y", "-ss", f"{t:.3f}", "-i", src, "-frames:v", "1", *vf, "-q:v", "1", out],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode or not os.path.exists(out):
        die(f"ffmpeg failed at {t}s: {(r.stderr or '')[-400:]}")


HIDE = '<style id="txframe-hide">.capline{display:none!important}</style>'


def snap_build(P, t, out):
    """The built reel (05_build/hf/index.html) at edit second t, captions hidden (an AI model letters any text it sees in a frame),
    via `hyperframes snapshot`. The page is restored right after, even on an error."""
    hfdir = os.path.join(P["build"], "hf")
    page = os.path.join(hfdir, "index.html")
    if not os.path.exists(page):
        die("no build yet (05_build/hf/index.html): run build.py (or build_all.py --board) first, then cut the card frame")
    with open(page, encoding="utf-8") as f:
        orig = f.read()
    tmp = tempfile.mkdtemp(prefix="txframe_")
    try:
        with open(page, "w", encoding="utf-8") as f:
            f.write(orig.replace("</head>", HIDE + "</head>", 1) if "</head>" in orig else HIDE + orig)
        r = subprocess.run([*hf_cmd(), "snapshot", hfdir, "--at", f"{t:.3f}", "--no-end", "--describe", "false", "-o", tmp],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        shots = glob.glob(os.path.join(tmp, "**", "*.png"), recursive=True)
        if not shots:
            die(f"snapshot failed at {t}s: {((r.stderr or '') + (r.stdout or ''))[-400:]}")
        ff = need("ffmpeg")      # always 1080x1920, like the footage frames
        subprocess.run([ff, "-y", "-v", "error", "-i", shots[0], "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}", out],
                       capture_output=True, text=True)
        if not os.path.exists(out):
            shutil.copy2(shots[0], out)
    finally:
        with open(page, "w", encoding="utf-8") as f:
            f.write(orig)
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("reel")
    ap.add_argument("id")
    ap.add_argument("time", type=float)
    ap.add_argument("--end", type=float, help="also cut an end frame (for a controlled first->last frame move)")
    ap.add_argument("--src", choices=("cut", "raw", "build"), default="cut")
    ap.add_argument("--end-src", choices=("cut", "raw", "build"), default=None, help="where the end frame comes from (default: --src)")
    ap.add_argument("--file", default="", help="part of the raw file name when 01_raw has several takes")
    a = ap.parse_args()
    P = proj_paths(a.reel)
    ff = need("ffmpeg")
    d = os.path.join(P["assets"], "refs")
    os.makedirs(d, exist_ok=True)
    out = [(a.time, os.path.join(d, f"{a.id}_start.png"), a.src)]
    if a.end is not None:
        out.append((a.end, os.path.join(d, f"{a.id}_end.png"), a.end_src or a.src))
    for t, o, kind in out:
        side = os.path.splitext(o)[0] + ".json"     # patch 152: what this frame was cut from (read by build.py)
        if kind == "build":
            snap_build(P, t, o)
            with open(side, "w", encoding="utf-8") as f:
                json.dump({"id": a.id, "t": round(t, 3), "src": "build", "unit": "edit"}, f)
            print(f"{o}   ({t:.2f} s, edit seconds, from the built reel 05_build/hf, captions hidden)")
            continue
        src, unit = source(P, kind, a.file)
        grab(ff, src, t, o)
        with open(side, "w", encoding="utf-8") as f:
            json.dump({"id": a.id, "t": round(t, 3), "src": "raw" if unit.startswith("raw") else "cut",
                       "unit": "raw" if unit.startswith("raw") else "edit", "file": os.path.basename(src), "sig": file_sig(src)}, f)
        print(f"{o}   ({t:.2f} s, {unit}, from {os.path.basename(src)})")


if __name__ == "__main__":
    main()
