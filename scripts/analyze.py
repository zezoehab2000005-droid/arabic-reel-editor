#!/usr/bin/env python3
"""Step 1 in one command, no Claude needed: prep -> transcribe -> face_track -> burned text -> one-take suggestion -> SUMMARY.md.

    python analyze.py <reel | "client / reel"> [--prompt "<names, brands, terms>"] [--video <file in 01_raw>]

Ziad can run it from outside Claude (analyze.bat: drag the reel folder onto it). Claude then reads only
02_analysis/SUMMARY.md and sheet_raw.jpg. A step that already ran is skipped unless --force.
"""
import argparse
import os
import subprocess
import sys
import time

from _common import SKILL_DIR, load, proj_paths
from locanda import find

HERE = os.path.join(SKILL_DIR, "scripts")
VIDEO = (".mp4", ".mov", ".mxf", ".m4v", ".mkv", ".avi")


def step(name, args, log):
    t0 = time.time()
    print(f"... {name}", flush=True)
    r = subprocess.run([sys.executable, os.path.join(HERE, args[0]), *args[1:]], text=True, encoding="utf-8",
                       errors="replace", capture_output=True)
    out = (r.stdout or "") + (r.stderr or "")
    log.append(f"## {name}  (exit {r.returncode}, {time.time() - t0:.0f}s)\n{out.strip()}\n")
    print(f"    {'OK' if r.returncode == 0 else 'FAILED'} in {time.time() - t0:.0f}s", flush=True)
    if r.returncode:
        print(out[-1500:])
    return r.returncode == 0, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("reel")
    ap.add_argument("--prompt", default="")
    ap.add_argument("--video")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    p = find(a.reel)
    P = proj_paths(p)
    os.makedirs(P["analysis"], exist_ok=True)
    raws = sorted(f for f in os.listdir(P["raw"]) if f.lower().endswith(VIDEO)) if os.path.isdir(P["raw"]) else []
    src = a.video or (raws[0] if raws else None)
    if not src and os.path.exists(os.path.join(P["raw"], "_zip_sources.json")):
        # patch 187: a shoot read straight from a zip (cuts.py --zip): the cuts step IS its analysis; each approved reel is analysed
        ok, out = step("cuts (takes + reels, from the zip)", ["cuts.py", p, "--propose"] + (["--prompt", a.prompt] if a.prompt else []), [])
        print(out[-3000:])
        sys.exit(0 if ok else 1)
    if not src:
        sys.exit(f"no video in {P['raw']}: put the raw footage there first")
    if len(raws) > 1 and not a.video:
        print(f"! {len(raws)} videos in 01_raw, analysing {src} (pick another with --video)")
    prompt = a.prompt
    if not prompt and os.path.exists(os.path.join(P["plan"], "brand.json")):
        b = load(os.path.join(P["plan"], "brand.json"))
        prompt = " ".join(x for x in (b.get("name", ""), b.get("handle", "").lstrip("@")) if x and x != "CLIENT")

    log, ok = [], True
    done = lambda f: os.path.exists(os.path.join(P["analysis"], f)) and not a.force  # noqa: E731
    if not done("talk.mp4"):
        ok, _ = step("prep", ["prep.py", os.path.join(P["raw"], src), p], log)
    mp = os.path.join(P["plan"], "meta.json")
    kind = (load(mp).get("kind") if os.path.exists(mp) else None) or ""
    if ok and kind == "music" and not done("words.json"):
        # a music-only motion reel: no speech, and Whisper invents words on silence / music ("ترجمة نانا"): no transcription
        import json as _json
        with open(os.path.join(P["analysis"], "words.json"), "w", encoding="utf-8") as f:
            _json.dump([], f)
        with open(os.path.join(P["analysis"], "transcript.txt"), "w", encoding="utf-8") as f:
            f.write("(music-only reel: no speech. The on-screen text is in 03_plan/script.md; time the scenes in seconds, on the music)\n")
        log.append("## transcribe  (skipped: music-only reel)\n")
    if ok and not done("words.json"):
        ok, _ = step("transcribe", ["transcribe.py", p] + (["--prompt", prompt] if prompt else []), log)
    if ok and not done("face.json"):
        ok, _ = step("face_track", ["face_track.py", p], log)
    burned = ""
    if ok and kind != "music" and not done("burned.json"):
        # patch 132 (CRIT-4): captions / titles already printed in the footage (advisory: a failure never stops the analysis)
        _, burned = step("burned text", ["burned_text.py", p], log)
    sug = ""
    if ok and kind != "music":
        ok, sug = step("one-take suggestion", ["cut.py", p, "--suggest"], log)
    cuts_out = ""
    if ok and kind != "music":
        # patch 187 «الكاتات»: every video + repeated lines -> 03_plan/cuts_plan.json (auto-skipped on one complete video)
        c_ok, cuts_out = step("cuts (takes + reels)", ["cuts.py", p, "--propose", "--analysed", os.path.basename(src)] + (["--prompt", prompt] if prompt else []), log)
        ok = c_ok or len(raws) < 2      # one video: a failed proposal never costs the analysis (Claude works as before)

    tt = os.path.join(P["analysis"], "transcript.txt")
    s = [f"# ANALYSIS SUMMARY: {os.path.basename(p)}", f"video: 01_raw/{src}   whisper prompt: {prompt or '-'}",
         f"status: {'ALL OK' if ok else 'A STEP FAILED, see below'}", "",
         "Look at 02_analysis/sheet_raw.jpg (frames), then choose the takes from the table below.", ""]
    if os.path.exists(tt):
        with open(tt, encoding="utf-8") as f:
            s += [f.read().strip(), ""]
    if "! BURNED TEXT" in (burned or ""):
        s += ["# TEXT BURNED INTO THE FOOTAGE (burned_text.py: plan the captions / scenes around it, or a plate over it)",
              chr(10).join(ln for ln in burned.splitlines() if "BURNED TEXT" in ln), ""]
    if sug:
        s += ["# ONE CLEAN TAKE (pauses > 0.55 s removed)", sug.strip(), ""]
    if "CUTS:" in (cuts_out or ""):
        s += ["# CUTS (patch 187: 03_plan/cuts_plan.json; while WAITING, plan nothing: Ziad picks the takes / reels in the app)",
              cuts_out[cuts_out.index("CUTS:"):].strip(), ""]
    s += ["# STEP LOG"] + [x.split("\n")[0] for x in log]
    if not ok:
        s += ["", log[-1]]
    with open(os.path.join(P["analysis"], "SUMMARY.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(s) + "\n")
    print(f"\n-> {os.path.join(P['analysis'], 'SUMMARY.md')}")
    if ok:
        from locanda import paste_line
        print(f"التحليل جاهز. افتح كلود في أي فولدر والصق:\n{paste_line(p)}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
