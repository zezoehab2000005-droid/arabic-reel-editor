#!/usr/bin/env python3
"""Build LocandaReels-Setup-<version>.exe: clean package (make_package.py) + Inno Setup.

    python _setup/build_installer.py <out dir>
"""
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
ISCC = [os.path.expandvars(r"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"), r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"]


def main():
    out = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(SKILL, "..", "installer"))
    ver = json.load(open(os.path.join(SKILL, "version.json"), encoding="utf-8"))["version"]
    stage = os.path.join(out, "stage")
    if os.path.isdir(stage):    # the last build's copy: make_package.py refuses to write over it, so a 2nd run failed
        shutil.rmtree(stage)
    # --zip: the same clean copy as "LOCANDA REELS SKILL.zip" = the update asset (publish_release.py uploads it)
    subprocess.run([sys.executable, os.path.join(HERE, "make_package.py"), stage, "--zip"], check=True)
    pkg = os.path.join(stage, "LOCANDA REELS SKILL")
    iscc = next((p for p in ISCC if os.path.exists(p)), None) or sys.exit("Inno Setup 6 not found (winget install JRSoftware.InnoSetup)")
    env = dict(os.environ, LOCANDA_VER=ver, LOCANDA_PKG=pkg, LOCANDA_OUT=out)
    subprocess.run([iscc, "/Q", os.path.join(HERE, "installer.iss")], check=True, env=env)
    print(f"-> {os.path.join(out, f'LocandaReels-Setup-{ver}.exe')}")


if __name__ == "__main__":
    main()
