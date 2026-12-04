#!/usr/bin/env python3
"""Put a reel's scene MOGRTs on its Premiere project (patch 186): opens the project in Premiere (through the Locanda panel), inserts
every scene template at its time on its «Scenes N (MOGRT)» track, saves, and marks the saved file as the tool's own (so the next
version does not mistake it for Ziad's edits).

    python premiere_mogrt.py <reel>        (after premiere.py <reel> --mogrt, which writes 06_render/premiere/mogrt_place.json)

A .prproj cannot hold a MOGRT written from outside (its graphic data is Premiere's own), so the panel's insertMogrtFromPath does it.
Needs Premiere open with the Locanda panel (Window > UXP Plugins > Locanda Reels); Premiere is started when it is closed.
"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from _common import die, proj_paths  # noqa: E402
import premiere_live as PL  # noqa: E402


def wait_panel(sec=240):
    end = time.time() + sec
    while time.time() < end:
        s = PL.status()
        if s.get("engine") and s.get("panel"):
            return True
        time.sleep(2)
    return False


def close_if_open(pp):
    """The reel's project open in Premiere is closed WITH a save before it is written again: Premiere would keep showing (and later
    save over) the old one from memory; Ziad's edits in it are kept by prproj.keep_edited as «(تعديلاتك ...)»."""
    try:
        s = PL.status()
        if not (s.get("engine") and s.get("panel")):
            return False
        cur = ((PL.op("ping", timeout=20) or {}).get("project") or {}).get("path") or ""
        if cur.startswith("\\\\?\\"):      # Premiere reports long paths as \\?\E:\...
            cur = cur[4:]
        if cur and os.path.normcase(os.path.normpath(cur)) == os.path.normcase(os.path.normpath(pp)):
            PL.op("close_project", {"save": True}, timeout=120)
            print(f"Premiere: closed {os.path.basename(pp)} (saved) before it is made again", flush=True)
            return True
    except Exception as e:  # noqa: BLE001
        print("Premiere: could not check the open project:", e)
    return False


def ensure_premiere():
    """Premiere up with the Locanda panel (started when closed). False when it never came up."""
    if not PL.status().get("engine"):
        PL.start_engine()
    if not PL.status().get("panel"):
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "app"))
        exe = None
        try:
            import glob
            for pat in (r"E:\Program Files\adobr\Adobe Premiere Pro*\Adobe Premiere Pro.exe", r"C:\Program Files\Adobe\Adobe Premiere Pro*\Adobe Premiere Pro.exe"):
                hits = sorted(glob.glob(pat))
                if hits:
                    exe = hits[-1]
                    break
        except Exception:  # noqa: BLE001
            pass
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Adobe Premiere Pro.exe", "/NH"], capture_output=True, text=True)
        if exe and "Adobe Premiere Pro.exe" not in (r.stdout or ""):
            print("Premiere: starting it", flush=True)
            subprocess.Popen([exe], close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
        if not wait_panel():
            return False
    return True


def open_in_premiere(pp, seq=None):
    """Ziad 2026-11-25: the project opens in Premiere now (the button does not wait for the build to end)."""
    if not ensure_premiere():
        print("Premiere is not ready with the Locanda panel (Window > UXP Plugins > Locanda Reels): open the project by hand", flush=True)
        return False
    try:
        PL.op("open_project", {"path": pp}, timeout=180)
        if not seq:
            import prproj_edit
            seq = prproj_edit.Project(pp).sequence().findtext("Name") or ""
        if seq:
            PL.op("open_sequence", {"sequence": seq}, timeout=60)
        print(f"Premiere: opened {os.path.basename(pp)}", flush=True)
        return True
    except Exception as e:  # noqa: BLE001
        print("Premiere: could not open the project:", e, flush=True)
        return False


def main():
    if len(sys.argv) < 2:
        die("usage: premiere_mogrt.py <reel> [--close]")
    P = proj_paths(sys.argv[1])
    if "--is-open" in sys.argv:   # exit 0 when this reel's project is the one open in Premiere
        name = os.path.basename(P["root"].rstrip("/\\"))
        pp = os.path.normcase(os.path.normpath(os.path.join(P["out"], "premiere", f"{name}.prproj")))
        try:
            cur = ((PL.op("ping", timeout=20) or {}).get("project") or {}).get("path") or ""
        except Exception:  # noqa: BLE001
            sys.exit(1)
        cur = cur[4:] if cur.startswith("\\\\?\\") else cur
        sys.exit(0 if cur and os.path.normcase(os.path.normpath(cur)) == pp else 1)
    if "--open" in sys.argv:      # open the reel's project in Premiere now
        name = os.path.basename(P["root"].rstrip("/\\"))
        sys.exit(0 if open_in_premiere(os.path.join(P["out"], "premiere", f"{name}.prproj")) else 1)
    if "--close" in sys.argv:
        name = os.path.basename(P["root"].rstrip("/\\"))
        close_if_open(os.path.join(P["out"], "premiere", f"{name}.prproj"))
        return
    place_p = os.path.join(P["out"], "premiere", "mogrt_place.json")
    if not os.path.exists(place_p):
        die("run premiere.py <reel> --mogrt first")
    with open(place_p, encoding="utf-8") as f:
        pl = json.load(f)
    pp = pl["prproj"]
    if not ensure_premiere():
        die("Premiere is not ready with the Locanda panel (Window > UXP Plugins > Locanda Reels): the scene MOGRTs were not placed. "
            "Press «افتح في بريمير» again when it is open.")
    t = time.time()
    close_if_open(pp)      # an old copy in Premiere's memory would be what gets the templates and the save
    PL.op("open_project", {"path": pp}, timeout=180)
    PL.op("open_sequence", {"sequence": pl["sequence"]}, timeout=60)
    n = 0
    for c in pl["clips"]:
        try:
            PL.op("mogrt", {"path": c["path"], "at": c["at"], "v": c["v"], "a": 0}, timeout=600)
            n += 1
            print(f"  scene {c['sid']} at {c['at']:.2f} s on V{c['v'] + 1}", flush=True)
        except PL.BridgeError as e:
            print(f"  scene {c['sid']}: NOT placed ({e})", flush=True)
    PL.op("save", {}, timeout=180)
    import prproj
    prproj.stamp_written(pp)
    if n == len(pl["clips"]):
        import premiere
        premiere.mark(pp, P)      # made + placed from this page: the button opens it as it is next time (with Ziad's edits)
    print(f"premiere_mogrt: {n} of {len(pl['clips'])} scenes placed and saved in {time.time() - t:.0f} s -> {pp}")
    if n < len(pl["clips"]):
        sys.exit(3)


if __name__ == "__main__":
    main()
