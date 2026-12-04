#!/usr/bin/env python3
"""Fetch a Google Font (Arabic + Latin woff2) into the reel project, for the client's brand.json.

    python get_font.py <project> "Cairo" [--weights 400,700,900]

Downloads the Fontsource package (npm) for the family and copies the Arabic and Latin woff2 files
of the requested weights into <project>/03_plan/fonts/. It prints a ready "faces" list to paste
into 03_plan/brand.json. Client-owned fonts (not on Google Fonts): ask Ziad for the .woff2/.ttf files and
put them in 03_plan/fonts/ yourself (convert .ttf -> .woff2 is optional; ttf works with format("truetype")).
"""
import argparse
import glob
import re
import json
import os
import shutil
import subprocess
import sys
import tempfile

from _common import die, proj_paths


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("family")
    ap.add_argument("--weights", default="400,700,900")
    a = ap.parse_args()
    slug = a.family.strip().lower().replace(" ", "-")
    npm = shutil.which("npm") or shutil.which("npm.cmd") or die("npm not found (install Node.js)")
    P = proj_paths(a.project)
    dst = os.path.join(P["plan"], "fonts")
    os.makedirs(dst, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", slug):
            die(f"bad font name: {slug}")
        r = subprocess.run([npm, "pack", f"@fontsource/{slug}", "--silent"], cwd=td, capture_output=True, text=True)
        tgz = glob.glob(os.path.join(td, "*.tgz"))
        if r.returncode or not tgz:
            die(f"'{a.family}' not found on Fontsource. Check the exact Google Fonts name, or ask for the font files.")
        subprocess.run(["tar", "-xzf", tgz[0]], cwd=td, check=True)
        files = os.path.join(td, "package", "files")
        faces = {"arabic": [], "latin": []}
        for w in a.weights.split(","):
            for sub in ("arabic", "latin"):
                f = os.path.join(files, f"{slug}-{sub}-{w.strip()}-normal.woff2")
                if os.path.exists(f):
                    shutil.copy2(f, dst)
                    faces[sub].append({"weight": int(w), "file": f"fonts/{os.path.basename(f)}"})
    if not faces["arabic"]:
        print(f"WARNING: {a.family} has NO Arabic subset. Use it for Latin/numbers only, and pick an Arabic font too.")
    print(json.dumps(faces, indent=1))
    print(f"-> {dst}   (paths are relative to 03_plan/brand.json)")


if __name__ == "__main__":
    main()
