#!/usr/bin/env python3
"""Patch 165: the render frame cache (a re-render only captures the frames that changed).

How: HyperFrames captures every frame in Chrome (~70 % of a render). With the hooks of hf_patch.py, each frame gets a key from
what the page shows (visible DOM + styles + asset content + the speaker's ORIGINAL source frame). A key seen in an earlier
render reuses that render's JPEG; only new keys are screenshotted. So:
  - the final right after the preview captures nothing (same JPEG quality 95);
  - an audio-only change (SFX, music, mix) captures nothing;
  - a text / beat change captures only the frames where something changed;
  - a trim captures the trimmed spot; the rest of the reel is found again shifted (the speaker key is the source frame).
The film grain jitter (.grain / .k-grain x/y, random every 1/15 s on absolute time) is left out of the key: a reused frame
keeps its old grain offset (5-9 % opacity noise), the only pixel difference from a full render.

    python frame_cache.py               where the cache is, its size
    python frame_cache.py --prune       trim it to the size cap now
    python frame_cache.py --clear       empty it (all reels render fully once more)
Env: REEL_FRAME_CACHE=0 = off (every frame captured, as before patch 165); LOCANDA_FRAME_CACHE_DIR = where; LOCANDA_FRAME_CACHE_GB
= size cap (default 12).
"""
import hashlib
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from _common import FPS, load, video_encoder  # noqa: E402

VERSION = "165.2"
JITTER = [".grain", ".k-grain"]
KEEP_FREE = 8e9          # never let the cache leave the drive with less than this free
HOME_CFG = os.path.join(os.path.expanduser("~"), ".locanda", "frame_cache_dir")


def enabled():
    return os.environ.get("REEL_FRAME_CACHE", "1") != "0"


def root():
    """The cache folder: LOCANDA_FRAME_CACHE_DIR, else the one chosen before (~/.locanda/frame_cache_dir), else
    <the roomiest of the temp drive / D: / E:>\\LocandaCache (chosen once, then kept: a moving cache is an empty cache)."""
    env = os.environ.get("LOCANDA_FRAME_CACHE_DIR", "").strip()
    if env:
        return env
    try:
        with open(HOME_CFG, encoding="utf-8") as f:
            p = f.read().strip()
        if p and os.path.isdir(os.path.splitdrive(p)[0] + os.sep):
            return p
    except OSError:
        pass
    import tempfile
    best = None
    for d in {os.path.splitdrive(tempfile.gettempdir())[0], "D:", "E:"}:
        try:
            free = shutil.disk_usage(d + os.sep).free
        except OSError:
            continue
        if best is None or free > best[0]:
            best = (free, d)
    p = os.path.join((best[1] if best else os.path.splitdrive(tempfile.gettempdir())[0]) + os.sep, "LocandaCache")
    try:
        os.makedirs(os.path.dirname(HOME_CFG), exist_ok=True)
        with open(HOME_CFG, "w", encoding="utf-8") as f:
            f.write(p)
    except OSError:
        pass
    return p


def frames_dir():
    return os.path.join(root(), "frames")


def extract_dir():
    return os.path.join(root(), "extract")


def _md5_file(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def asset_hashes(hfdir, build):
    """{relpath: md5} of every file the page can load (assets/, gsap). Cached by (size, mtime) in 05_build/.fc_hashes.json."""
    memo_p = os.path.join(build, ".fc_hashes.json")
    try:
        memo = load(memo_p)
    except Exception:  # noqa: BLE001
        memo = {}
    out, new = {}, {}
    for dp, dn, fn in os.walk(hfdir):
        dn[:] = [d for d in dn if d not in ("snapshots", "renders", ".hf-segments")]
        for f in fn:
            full = os.path.join(dp, f)
            rel = os.path.relpath(full, hfdir).replace("\\", "/")
            if rel == "index.html":
                continue
            st = os.stat(full)
            sig = [st.st_size, int(st.st_mtime)]
            old = memo.get(rel)
            h = old[2] if old and old[:2] == sig else _md5_file(full)
            out[rel] = h[:16]
            new[rel] = [*sig, h]
    try:
        with open(memo_p, "w", encoding="utf-8") as f:
            json.dump(new, f)
    except OSError:
        pass
    return out


def file_hash(path, build):
    """md5 of a big source file, remembered by (size, mtime) in 05_build/.fc_src_hash.json (a copied reel keeps its frames)."""
    memo_p = os.path.join(build, ".fc_src_hash.json")
    try:
        memo = load(memo_p)
    except Exception:  # noqa: BLE001
        memo = {}
    st = os.stat(path)
    sig = [st.st_size, int(st.st_mtime)]
    old = memo.get(path)
    if old and old[:2] == sig:
        return old[2]
    h = _md5_file(path)
    memo[path] = [*sig, h]
    try:
        with open(memo_p, "w", encoding="utf-8") as f:
            json.dump(memo, f)
    except OSError:
        pass
    return h


def _same(a, b):
    try:
        sa, sb = os.stat(a), os.stat(b)
        return sa.st_size == sb.st_size and int(sa.st_mtime) == int(sb.st_mtime)
    except OSError:
        return False


def talk_segments(P, hfdir):
    """The speaker video(s) in the page -> {src: {id, segs: [[edit_frame0, edit_frame1, source_frame0], ...]}}.
    Only when the asset is known (a copy of talk_cut / talk_graded [/ _hi]) and every take edge sits on the 30 fps grid
    (cut.py "snap"): then edit frame e of take j shows source frame round(a_j * 30) + (e - E_j), whatever the trim."""
    cj = os.path.join(P["build"], "cuts.json")
    if not os.path.exists(cj):
        return {}
    cuts = load(cj)
    takes = cuts.get("takes") or []
    segs, E = [], 0
    for t in takes:
        a, b = float(t["a"]), float(t["b"])
        n = round((b - a) * FPS)
        if abs(a * FPS - round(a * FPS)) < 0.02:   # cuts.json keeps ms (10.233 = frame 307 - 0.01)
            segs.append([E, E + n, round(a * FPS)])
        E += n
    if not segs:
        return {}
    out = {}
    gsig = ""
    gp = os.path.join(P["build"], ".grade_hash")
    if os.path.exists(gp):
        gsig = open(gp, encoding="utf-8").read().strip()
    enc = " ".join(video_encoder())
    for name, src, cut, graded in (("talk.mp4", "talk.mp4", "talk_cut.mp4", "talk_graded.mp4"),
                                   ("talk_hi.mp4", "talk_hi.mp4", "talk_cut_hi.mp4", "talk_graded_hi.mp4")):
        asset = os.path.join(hfdir, "assets", name)
        srcp = os.path.join(P["analysis"], src)
        if not os.path.exists(asset) or not os.path.exists(srcp):
            continue
        if _same(asset, os.path.join(P["build"], graded)):
            g = gsig
        elif _same(asset, os.path.join(P["build"], cut)):
            g = ""
        else:
            continue   # unknown provenance: the asset hash alone (no shifted reuse)
        ident = hashlib.md5(f"{name}|{file_hash(srcp, P['build'])}|{g}|{enc}".encode()).hexdigest()[:16]
        out["assets/" + name] = {"id": ident, "segs": segs}
    return out


def hf_version():
    try:
        pj = os.path.join(os.path.dirname(HERE), "vendor", "hyperframes", "node_modules", "hyperframes", "package.json")
        return load(pj).get("version", "?")
    except Exception:  # noqa: BLE001
        return "?"


def env_for(P, hfdir, stats_path=None):
    """Env vars for one render with the cache, or {} (off / engine without the hooks / any problem)."""
    if not enabled():
        return {}
    try:
        import hf_patch
        if not hf_patch.ensure():
            print("  frame cache: OFF (this HyperFrames build has no cache hooks)", flush=True)
            return {}
        prune(quiet=True)
        m = {"salt": f"{VERSION}|hf{hf_version()}",
             "page": {"assets": asset_hashes(hfdir, P["build"]), "videos": talk_segments(P, hfdir), "jitter": JITTER, "fps": FPS}}
        mp = os.path.join(P["build"], ".fc_map.json")
        with open(mp, "w", encoding="utf-8") as f:
            json.dump(m, f)
        os.makedirs(frames_dir(), exist_ok=True)
        os.makedirs(extract_dir(), exist_ok=True)
        env = {"LOCANDA_FRAME_CACHE_JS": os.path.join(HERE, "hf_frame_cache.cjs"),
               "LOCANDA_FRAME_CACHE": frames_dir(),
               "LOCANDA_FC_MAP": mp,
               "HYPERFRAMES_EXTRACT_CACHE_DIR": extract_dir(),   # video frames extracted once per video (was deleted with TEMP)
               "HYPERFRAMES_EXTRACT_CACHE_MAX_MB": "4096"}
        if stats_path:
            env["LOCANDA_FC_STATS"] = stats_path
        sp = " + ".join(f"{k} ({len(v['segs'])} takes)" for k, v in m["page"]["videos"].items()) or "none"
        print(f"  frame cache: ON at {root()} ({size_gb():.1f} GB); speaker source map: {sp}", flush=True)
        return env
    except Exception as e:  # noqa: BLE001
        print(f"  frame cache: OFF ({e})", flush=True)
        return {}


def _files():
    d = frames_dir()
    out = []
    if not os.path.isdir(d):
        return out
    for sub in os.listdir(d):
        sp = os.path.join(d, sub)
        if not os.path.isdir(sp):
            continue
        for f in os.listdir(sp):
            p = os.path.join(sp, f)
            try:
                st = os.stat(p)
            except OSError:
                continue
            if f.endswith(".tmp") and time.time() - st.st_mtime > 3600:
                try:
                    os.remove(p)
                except OSError:
                    pass
                continue
            out.append((st.st_mtime, st.st_size, p))
    return out


def size_gb():
    return sum(s for _, s, _ in _files()) / 1e9


def prune(quiet=False):
    """Oldest-used frames out until the cache is under its cap (LOCANDA_FRAME_CACHE_GB, default 12) and the drive keeps
    KEEP_FREE free. Only this cache's own files are touched."""
    cap = float(os.environ.get("LOCANDA_FRAME_CACHE_GB", "12")) * 1e9
    fs = sorted(_files())
    total = sum(s for _, s, _ in fs)
    try:
        free = shutil.disk_usage(root()).free
    except OSError:
        free = KEEP_FREE
    need = max(total - cap, KEEP_FREE - free, 0)
    freed = 0
    for _, s, p in fs:
        if freed >= need:
            break
        try:
            os.remove(p)
            freed += s
        except OSError:
            pass
    if not quiet or freed:
        print(f"  frame cache: {(total - freed) / 1e9:.1f} GB kept" + (f", {freed / 1e9:.1f} GB of the oldest frames removed" if freed else ""), flush=True)


def clear():
    d = frames_dir()
    if os.path.isdir(d):
        shutil.rmtree(d, ignore_errors=True)
    print(f"cleared {d}")


if __name__ == "__main__":
    if "--clear" in sys.argv:
        clear()
    elif "--prune" in sys.argv:
        prune()
    else:
        print(f"{root()}  frames {size_gb():.2f} GB  ({'on' if enabled() else 'OFF: REEL_FRAME_CACHE=0'})")
