#!/usr/bin/env python3
"""Apply the fixable QA findings of the last final render, rebuild and re-render, all in one job (the app's "صلّح وأعد الريندر" button).

    python qa_fix.py <project>

Reads 06_render/qa.md. Fixable here: `captions.sync_offset = <+x.xx>` (written into 03_plan/reel.json). Loudness is corrected by render.py itself (second
pass). Anything else in the QA list (faces, spelling, ...) is for the human check: it is printed, not touched.
Steps print `######## <name>` markers so the app shows a progress bar."""
import argparse
import os
import re
import subprocess
import sys
import time

from _common import load, proj_paths, save
from locanda import find

HERE = os.path.dirname(os.path.abspath(__file__))


def run(name, args):
    t0 = time.time()
    print(f"\n######## {name}", flush=True)
    code = subprocess.call([sys.executable, os.path.join(HERE, args[0]), *args[1:]])
    print(f"######## {name}: exit {code} in {time.time() - t0:.0f}s", flush=True)
    if code:
        sys.exit(f"STOPPED at {name} (exit {code})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("reel")
    a = ap.parse_args()
    p = find(a.reel)
    P = proj_paths(p)
    qa = os.path.join(P["out"], "qa.md")
    txt = open(qa, encoding="utf-8").read() if os.path.exists(qa) else ""
    m = re.search(r"captions\.sync_offset = ([+-]?\d+(?:\.\d+)?)", txt)
    rj = os.path.join(P["plan"], "reel.json")
    if m:
        plan = load(rj)
        plan.setdefault("captions", {})["sync_offset"] = float(m.group(1))
        save(plan, rj)
        print(f"captions.sync_offset set to {float(m.group(1)):+.2f} in reel.json")
        run("build", ["build.py", p])
    else:
        print("no fixable sync offset in qa.md: re-rendering only (loudness is corrected by the render itself)")
    run("final render + QA", ["render.py", p])
    txt = open(qa, encoding="utf-8").read() if os.path.exists(qa) else ""
    if txt and "FAIL" not in txt.split("## Result:")[-1][:40]:     # patch 129: QA passes now = the same Handover reminder as finish.py
        import finish
        finals = [os.path.join(P["out"], f) for f in os.listdir(P["out"])
                  if f.endswith(".mp4") and not f.endswith(("_preview.mp4", "_raw.mp4"))]
        finish.handover_reminder(p, max(finals, key=os.path.getmtime) if finals else "")
    print("\nqa_fix: done")


if __name__ == "__main__":
    main()
