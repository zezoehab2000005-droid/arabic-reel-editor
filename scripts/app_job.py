#!/usr/bin/env python3
"""Ask the running Locanda Reels app to run a heavy job (it runs detached from Claude, shows progress in the app, and survives the chat ending).

    python app_job.py <reel folder> build|build_first|storyboard|critic|final|premiere|grade|analyze [--port N]  (default: the app's own port)

critic = after the treatment: build + check + an internal draft + review.py evidence, no preview (the app then sends you the ONE critic round).
storyboard = build + storyboard.py only (use it BEFORE the board gate: build/build_first stop at the gated check).

Why: a build started by Claude in the BACKGROUND of the app's chat dies when Claude finishes its message (the headless run ends and takes its
children with it, leaving a log that stops after the first step). Jobs started through the app's queue are not tied to the chat.
Prints the job id; the app's page shows the progress bar. Exit 1 when the app is not running (then run the script normally and WAIT for it)."""
import json
import os
import sys
import urllib.error
import urllib.request


def main():
    a = sys.argv[1:]
    from _common import app_port    # patch 159: the port the app really serves on (it moves off 8765 when another program holds it)
    port = int(a[a.index("--port") + 1]) if "--port" in a else app_port()
    a = [x for x in a if x != "--port" and not x.isdigit()]
    if len(a) < 2:
        sys.exit(__doc__)
    reel = os.path.normpath(a[0])
    client = os.path.basename(os.path.dirname(os.path.dirname(reel)))
    body = json.dumps({"c": client, "r": os.path.basename(reel), "action": a[1]}).encode()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/run", body, {"Content-Type": "application/json"})
        out = json.load(urllib.request.urlopen(req, timeout=10))
    except urllib.error.HTTPError as e:
        # the app IS running and answered: say why it refused (was reported as "not reachable", so Claude ran a second, duplicate build)
        try:
            msg = json.loads(e.read().decode("utf-8", "replace")).get("error", "")
        except ValueError:
            msg = str(e)
        if "الطابور" in msg:   # the same job is already queued / running (e.g. Ziad's approve button already started the build)
            print(f"already running in the app ({a[1]}): do NOT start it again. Tell Ziad to follow the progress bar on the reel page and end your turn.")
            return
        sys.exit(f"the app refused the job: {msg}. Fix the cause (wrong reel folder or action?) instead of running a second copy.")
    except Exception as e:  # noqa: BLE001
        sys.exit(f"the app is not reachable ({e}): run the script directly and wait for it to finish")
    print(f"started in the app: job {out.get('job')} ({a[1]}). Tell Ziad to follow the progress bar on the reel page; do not wait for it here.")


if __name__ == "__main__":
    main()
