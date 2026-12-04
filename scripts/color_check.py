#!/usr/bin/env python3
"""Colour check of a reel's videos, and the cheap fix for wrong tags.

    python color_check.py <reel>          table: raw, 02_analysis/talk.mp4, 05_build/talk_cut.mp4, talk_graded.mp4, hf/assets/talk.mp4
    python color_check.py <reel> --fix    re-tag mislabeled derived files WITHOUT re-encoding (seconds, not a 10 minute chain)

Why it exists: iPhone footage is HDR (HLG, 10-bit, bt2020). prep.py tone-maps it to SDR bt709, and every derived file must
SAY bt709 as well. An 8-bit file that still carries "arib-std-b67 / bt2020" tags is rendered with the wrong colours by Chrome
(HyperFrames, the app, the Claude browser pane), and re-running prep -> cut -> build -> storyboard for it (about 10 minutes
a round) does not help when the tags are what is wrong. This tells you WHICH single step to redo:
  raw is HDR, talk.mp4 is HDR pixels      -> prep.py (tone-map)
  derived file has HDR tags, SDR pixels   -> color_check.py --fix (re-tag, no re-encode), then build
  everything bt709                        -> colours are fine, do not re-run anything
"""
import argparse
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import HDR_TRANSFERS, SDR_OUT_FLAGS, color_tags, is_hdr_pixels, need, proj_paths  # noqa: E402

VIDEO = (".mp4", ".mov", ".mxf", ".m4v", ".mkv", ".avi")


def verdict(tags, derived):
    if not tags:
        return "?", "unreadable"
    if is_hdr_pixels(tags):
        return ("HDR", "HDR pixels (HLG/PQ): expected for the raw take") if not derived else ("BAD", "HDR pixels in a derived file: re-run prep.py (tone-map)")
    wrong = [f"{k}={tags.get(k)}" for k in ("color_transfer", "color_primaries", "color_space")
             if tags.get(k) in HDR_TRANSFERS + ("bt2020", "bt2020nc")]
    if wrong:
        return "TAGS", "SDR pixels with HDR tags (" + ", ".join(wrong) + "): run color_check.py --fix"
    return "OK", "SDR bt709"


def retag(path):
    tmp = path + ".retag.mp4"
    r = subprocess.run([need("ffmpeg"), "-v", "error", "-y", "-i", path, "-map", "0", "-c", "copy", *SDR_OUT_FLAGS,
                        "-movflags", "+faststart", tmp], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode or not os.path.exists(tmp):
        if os.path.exists(tmp):
            os.remove(tmp)
        return False, (r.stderr or "")[-300:]
    shutil.move(tmp, path)
    return True, ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("reel")
    ap.add_argument("--fix", action="store_true")
    a = ap.parse_args()
    P = proj_paths(a.reel)
    raws = sorted(f for f in os.listdir(P["raw"]) if f.lower().endswith(VIDEO)) if os.path.isdir(P["raw"]) else []
    rows = [("raw", os.path.join(P["raw"], raws[0]) if raws else "", False),
            ("02_analysis/talk.mp4", os.path.join(P["analysis"], "talk.mp4"), True),
            ("05_build/talk_cut.mp4", os.path.join(P["build"], "talk_cut.mp4"), True),
            ("05_build/talk_graded.mp4", os.path.join(P["build"], "talk_graded.mp4"), True),
            ("05_build/hf/assets/talk.mp4", os.path.join(P["build"], "hf", "assets", "talk.mp4"), True)]
    bad = 0
    for name, path, derived in rows:
        if not path or not os.path.exists(path):
            continue
        t = color_tags(path)
        v, why = verdict(t, derived)
        line = f"{name:<28} {t.get('pix_fmt', '?'):<12} {t.get('color_space', '-')}/{t.get('color_transfer', '-')}/{t.get('color_primaries', '-')}  [{v}] {why}"
        if v == "TAGS" and a.fix and derived:     # never rewrite the raw footage in 01_raw
            ok, err = retag(path)
            line += "  -> re-tagged" if ok else f"  -> FIX FAILED: {err}"
            v = "OK" if ok else "BAD"
        print(line)
        bad += v in ("BAD", "TAGS")
    print("\nOK: colours are consistent, do not re-run anything." if not bad else
          "\nPROBLEM: fix only the step named above (a tag problem needs --fix, not another prep/cut/build round).")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
