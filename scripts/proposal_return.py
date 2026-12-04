#!/usr/bin/env python3
"""Pack the trial reel's result for the locanda-client-proposal skill (phase 2), as ONE file anyone can send back.

    python proposal_return.py <reel folder> [--max-mb 45]

Needs 06_render/proposal_return.json (Claude writes it: video, stage, musts with timecodes, covers per option label).
Writes 06_render/Return_<client>_<date>.zip with:
  proposal_return.json   paths rewritten to the names inside the zip
  video.mp4              the video (a 720p H.264 copy when it is bigger than --max-mb)
  covers/<label>.<ext>   every cover listed
  before/...             before frames, if listed
  proposal/              03_plan/proposal/ (proposal.json, trial_brief.json, handoff.json, PDFs) so phase 2 runs from any account
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from _common import die, load  # noqa: E402


def small_copy(src, dst, max_mb):
    if os.path.getsize(src) <= max_mb * 1024 * 1024:
        shutil.copy2(src, dst)
        return "copied"
    ff = shutil.which("ffmpeg") or die("ffmpeg not found (needed to make a 720p copy)")
    subprocess.run([ff, "-y", "-loglevel", "error", "-i", src, "-vf", "scale=-2:1280", "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "24", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", dst], check=True)
    return "720p copy"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--max-mb", type=float, default=45)
    a = ap.parse_args()
    p = os.path.abspath(a.project)
    rj = os.path.join(p, "06_render", "proposal_return.json")
    if not os.path.exists(rj):
        die(f"write {rj} first (format: 03_plan/proposal_handoff.md)")
    r = load(rj)
    v = r.get("video") or die("proposal_return.json has no video")
    v = v if os.path.isabs(v) else os.path.join(p, v)
    if not os.path.isfile(v):
        die(f"video not found: {v}")
    client = re.sub(r"[^\w-]+", "_", str(r.get("client") or "client")).strip("_")
    out = os.path.join(p, "06_render", f"Return_{client}_{datetime.date.today():%Y-%m-%d}.zip")
    with tempfile.TemporaryDirectory() as td:
        how = small_copy(v, os.path.join(td, "video.mp4"), a.max_mb)
        r["video"] = "video.mp4"
        for key, sub in (("covers", "covers"), ("before_frames", "before")):
            items = []
            for i, c in enumerate(r.get(key) or [], 1):
                f = c.get("file") if isinstance(c, dict) else c
                f = f if f and os.path.isabs(f) else os.path.join(p, f or "")
                if not os.path.isfile(f):
                    print(f"! missing {key[:-1]}: {f}")
                    continue
                label = re.sub(r"[^\w-]+", "_", str(c.get("label", i) if isinstance(c, dict) else i))
                name = f"{sub}/{label or i}{os.path.splitext(f)[1].lower()}"
                os.makedirs(os.path.join(td, sub), exist_ok=True)
                shutil.copy2(f, os.path.join(td, name))
                items.append({**(c if isinstance(c, dict) else {}), "file": name})
            r[key] = items
        pd = os.path.join(p, "03_plan", "proposal")
        if os.path.isdir(pd):
            shutil.copytree(pd, os.path.join(td, "proposal"))
        with open(os.path.join(td, "proposal_return.json"), "w", encoding="utf-8") as f:
            json.dump(r, f, ensure_ascii=False, indent=1)
        with open(os.path.join(td, "README.txt"), "w", encoding="utf-8") as f:
            f.write("ابعت الملف ده لسكيل البروبوزال (locanda-client-proposal) وقول: الفيديو التجريبي خلص.\n")
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
            for root_, _, files in os.walk(td):
                for fn in files:
                    full = os.path.join(root_, fn)
                    zf.write(full, os.path.relpath(full, td))
    print(f"video: {how}")
    print(f"return zip: {out} ({os.path.getsize(out) // 1024} KB)")


if __name__ == "__main__":
    main()
