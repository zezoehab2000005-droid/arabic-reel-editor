#!/usr/bin/env python3
"""Open the finished reel in HyperFrames Studio so Ziad can edit it by hand, and read back what he changed.

    python studio.py open   <project>     start Studio in the background (opens the browser), print the URL
    python studio.py where  <project>     which element is selected right now + lint state (JSON, for Claude)
    python studio.py diff   <project>     what changed in the html since build.py wrote it (port it back into reel.json)
    python studio.py undo   <project>     hyperframes history undo (his newest Studio change)
    python studio.py stop   <project>     stop the Studio server

Rules
- Studio edits the generated 05_build/hf/index.html. The FINAL render must then run WITHOUT a rebuild:
      python render.py <project>            (renders exactly what Studio shows)
  build.py backs the edited html up (05_build/studio_backups/) and warns if it finds edits before rebuilding.
- If the change should survive future rebuilds, Claude reads `studio.py diff`, applies the same change to reel.json
  (timings as anchors, positions, text) and rebuilds; the diff is the brief, not something to paste blindly.
- "Selected element": Ziad clicks an element in Studio and says "this one bigger" -> `studio.py where` tells Claude which one.
"""
import difflib
import os
import shutil
import subprocess
import sys

from _common import hf_cmd, die, proj_paths


def npx():
    return shutil.which("npx") or shutil.which("npx.cmd") or die("Node.js not found (npx)")


def hf(args, cwd, capture=True):
    cmd = [*hf_cmd(), *args]
    r = subprocess.run(cmd, cwd=cwd, text=True, encoding="utf-8", errors="replace", capture_output=capture)
    return r.returncode, ((r.stdout or "") + (r.stderr or ""))


def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ("open", "where", "diff", "undo", "stop"):
        die(__doc__)
    cmd, proj = sys.argv[1], sys.argv[2]
    P = proj_paths(proj)
    d = os.path.join(P["build"], "hf")
    if not os.path.exists(os.path.join(d, "index.html")):
        die("run build.py first")
    if cmd == "open":
        code, out = hf(["preview", "--background"], d)
        print(out.strip()[-600:])
        print("\nStudio is open. Edit what you want (text, timing, position), then tell Claude 'خلصت'.")
        print("Claude reads your selection with: studio.py where. The final render must be: render.py <project> (no build.py in between).")
    elif cmd == "where":
        code, out = hf(["preview", "--context", "--json", "--context-fields", "selection,lint"], d)
        print(out.strip()[-3000:])
    elif cmd == "diff":
        bp = os.path.join(P["build"], "hf_built.html")
        if not os.path.exists(bp):
            die("no hf_built.html: it is written by build.py (run it once)")
        a = open(bp, encoding="utf-8").read().splitlines()
        b = open(os.path.join(d, "index.html"), encoding="utf-8").read().splitlines()
        df = list(difflib.unified_diff(a, b, "built by build.py", "edited in Studio", lineterm="", n=1))
        print("\n".join(df[:400]) if df else "no changes since build.py wrote the html")
        if len(df) > 400:
            print(f"... {len(df) - 400} more lines")
    elif cmd == "undo":
        code, out = hf(["history", "undo", "--dir", d], d)
        print(out.strip()[-800:])
    elif cmd == "stop":
        code, out = hf(["preview", "--stop"], d)
        print(out.strip()[-400:])


if __name__ == "__main__":
    main()
