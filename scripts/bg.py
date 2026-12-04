#!/usr/bin/env python3
"""Run a skill script quietly so a long step costs Claude almost nothing.

    python bg.py <script.py> [args...]

The full output goes to <project>/00_logs/<script>-<time>.log (project = first folder argument).
At the end it prints the exit code, duration and the script's report without progress bars / tool chatter
(the same tables Claude decides from). Only a report over 250 lines is cut to its key lines.
Claude runs this with run_in_background and does not poll it.
"""
import os
import re
import subprocess
import sys
import time

import _common  # noqa: F401  (UTF-8 console + child env)

KEEP = re.compile(r"GATE|WARN|ERROR|Error|Traceback|FAIL|P0|P1|NEXT|LOOK|~ fuzzy|^#|->|!!", re.I)
# Progress bars and tool chatter: never a decision, only credits.
NOISE = re.compile(r"\d+%\||frame=\s*\d|^\s*\[?[=>.]{8,}\]?\s*$|^\s*\[[#=>. -]{8,}\]|\d\s*it/s|\d\s*s/it|^\s*(Downloading|Fetching|npm (WARN|notice))|^\s*\d+(\.\d+)?%\s*$")
FULL_MAX, KEY_MAX = 250, 60
APP_OK = {"build_all.py", "storyboard.py", "cutout.py", "render.py", "finish.py", "grade.py", "qa_fix.py", "review.py",
          "prep.py", "transcribe.py", "face_track.py", "analyze.py"}   # the long ones; build.py / qa.py stay here: Claude needs their WARNINGS at once
HEAVY = {"prep", "transcribe", "face_track", "cutout", "storyboard", "render", "review", "qa", "music", "sfx_import", "build_all"}


def recent_runs(logs, name, minutes=60):
    """How many runs of this script already started on this reel in the last hour (from the log names)."""
    n, now = 0, time.time()
    for f in os.listdir(logs):
        m = re.match(rf"{re.escape(name)}-(\d{{8}})-(\d{{6}})\.log$", f)
        if m:
            try:
                started = time.mktime(time.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S"))
            except ValueError:
                continue
            n += now - started < minutes * 60
    return n


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    here = os.path.dirname(os.path.abspath(__file__))
    script, args = sys.argv[1], sys.argv[2:]
    path = script if os.path.isabs(script) else os.path.join(here, script)
    proj = next((a for a in args if os.path.isdir(a)), os.getcwd())
    logs = os.path.join(proj, "00_logs")
    os.makedirs(logs, exist_ok=True)
    name = os.path.splitext(os.path.basename(script))[0]
    log = os.path.join(logs, f"{name}-{time.strftime('%Y%m%d-%H%M%S')}.log")

    # Inside the app's chat (headless Claude): a background task dies when Claude finishes its message (builds were found dead after the first step).
    # The app runs the job detached and shows a progress bar, so hand it over and return at once.
    if os.environ.get("LOCANDA_APP_CHAT") and os.path.basename(script) in APP_OK and os.path.isdir(proj):
        try:
            import json
            import urllib.error
            import urllib.request
            reel = os.path.normpath(proj)
            body = json.dumps({"c": os.path.basename(os.path.dirname(os.path.dirname(reel))), "r": os.path.basename(reel),
                               "script": os.path.basename(script), "args": [a for a in args if os.path.normpath(a) != reel]}).encode()
            req = urllib.request.Request(f"http://127.0.0.1:{_common.app_port()}/api/run-script", body,
                                         {"Content-Type": "application/json"})
            job = json.load(urllib.request.urlopen(req, timeout=10)).get("job")
            print(f"[{name}] started IN THE APP (job {job}), detached from this chat. It shows a progress bar on the reel page. "
                  f"End your turn now: tell Ziad in one line what you changed and that the build is running in the app; do NOT wait or poll.")
            sys.exit(0)
        except SystemExit:
            raise
        except urllib.error.HTTPError as e:
            msg = e.read().decode("utf-8", "replace")
            if "الطابور" in msg:                       # the same job is already queued / running in the app
                print(f"[{name}] is already running in the app (same job). End your turn: tell Ziad to watch the progress bar on the reel page.")
                sys.exit(0)
            print(f"(the app refused {name}: {msg[:200]}; running it here)", flush=True)
        except Exception as e:  # noqa: BLE001  (app not reachable: run it here as before)
            print(f"(could not hand {name} to the app: {e}; running it here)", flush=True)

    prior = recent_runs(logs, name) if name in HEAVY else 0
    if name == "render":       # --check, --preview and the final are three different steps of one normal round
        prior = max(0, prior - 2)
    loop = (f"!! LOOP WARNING: {name} already ran {prior} time(s) on this reel in the last hour and this is run {prior + 1}. "
            f"STOP re-running the chain. First find WHY the result was wrong: python color_check.py <reel> (colours / HDR tags), the "
            f"WARNINGS of the previous logs in 00_logs/, the ANCHORS / SAFE MARGINS tables. Fix the cause, tell Ziad in one line what "
            f"you found, and only then run it again.") if prior >= 2 else ""
    if loop:
        print(loop, flush=True)
    t0 = time.time()
    with open(log, "w", encoding="utf-8", errors="replace") as f:
        code = subprocess.call([sys.executable, path, *args], stdout=f, stderr=subprocess.STDOUT)
    dt = time.time() - t0

    with open(log, encoding="utf-8", errors="replace") as f:
        raw = [l.rstrip() for l in f.read().replace("\r", "\n").split("\n")]
    lines = [l for l in raw if l.strip() and not NOISE.search(l)]

    print(f"[{name}] exit {code} in {dt:.0f}s  |  full log: {log}")
    if len(lines) <= FULL_MAX:
        # The script's whole report (tables, ANCHORS, SAFE MARGINS, CAPTION SYNC ...) minus the noise:
        # Claude decides from the same numbers as before, so quality is unchanged.
        print("\n".join(lines))
    else:
        key = [l for l in lines if KEEP.search(l)]
        print(f"-- {len(lines)} lines: key lines only, read the log for the full tables --")
        print("\n".join(key[-KEY_MAX:]))
        print("-- last lines --")
        print("\n".join(lines[-15:]))
    if loop:
        print("\n" + loop)
    sys.exit(code)


if __name__ == "__main__":
    main()
