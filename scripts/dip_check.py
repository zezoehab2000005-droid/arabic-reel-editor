#!/usr/bin/env python3
"""Luma-dip check (patch 125, FINDINGS #8 / CRIT-6): a fade that dips to the black #root, a growing speaker card on black, a dark
empty frame at the end. Ziad saw these by eye (Client I 72.8 / 81.1 «dark flash», Client D's empty dark end frame).

    python dip_check.py <project>                 frames from the built page (hyperframes snapshot, ~1 s a moment + one load)
    python dip_check.py <project> --video X.mp4   frames from a rendered video (preview / draft), exact and fast

Moments (from 05_build/boundaries.json, written by build.py): every full-scene boundary (start / end, not at 0 or the reel end):
-0.6 s, -0.3 s, -0.15 s (an exit), frames 1 / 4, +0.3 s (an entrance), +0.6 s; every animated speaker grow: before, 1/3, 2/3, after; the reel end (the
last frame, and the first frame past the footage when outro_hold runs past it). Per frame: mean luma (0-255) and the share of
near-black pixels (Y <= 10) on a 54x96 copy.
Rows: `! BLACK FLASH` (near-black share up by >= 20 points to >= 25 % between two normal frames), `! LUMA DIP` (mean luma under
55 % of both neighbours and >= 25 lower), `! DARK END` (the last frame >= 60 % near-black or mean < 12).
Advisory (patch 125): never counted by check_summary.py, exit 0 always; writes 05_build/dip_report.json every run (ran_at).
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

from _common import hf_cmd, load, proj_paths

BLACK_Y = 10


def moments(bd):
    """[(t, group, role)] role: pre / mid / post; group = 'scene 72.78' / 'grow 50.64' / 'end'."""
    D, foot = float(bd["D"]), float(bd["footage"])
    out, seen = [], []
    for x in sorted(set(bd.get("starts", []) + bd.get("ends", []))):
        if x <= 0.15 or x >= D - 0.15 or any(abs(x - y) < 0.1 for y in seen):
            continue
        seen.append(x)
        g = f"scene boundary {x:.2f}s"
        out += [(x - 0.6, g, "pre"), (x - 0.3, g, "mid-"), (x - 0.15, g, "mid-"), (x + 0.034, g, "mid+"), (x + 0.134, g, "mid+"),
                (x + 0.3, g, "mid+"), (x + 0.6, g, "post")]
    for g_ in bd.get("grows", []):
        tt, du = float(g_[0]), float(g_[1])
        g = f"speaker grow {tt:.2f}s"
        out += [(tt - 0.1, g, "pre"), (tt + du / 3, g, "mid+"), (tt + 2 * du / 3, g, "mid+"), (tt + du + 0.1, g, "post")]
    out += [(D - 0.6, "end", "pre"), (D - 0.04, "end", "last")]
    if D > foot + 0.1:
        out.append((foot + 0.07, "end", "past footage"))
    return [(round(min(max(0.0, t), D - 0.034), 3), g, r) for t, g, r in out]


def stats_png(path):
    from PIL import Image
    im = Image.open(path).convert("L").resize((54, 96))
    px = im.tobytes()
    return sum(px) / len(px), sum(1 for p in px if p <= BLACK_Y) / len(px)


def stats_video(video, t):
    ff = shutil.which("ffmpeg")
    r = subprocess.run([ff, "-v", "error", "-ss", f"{t:.3f}", "-i", video, "-frames:v", "1", "-vf", "scale=54:96,format=gray",
                        "-f", "rawvideo", "-"], capture_output=True, timeout=60)
    px = r.stdout
    if len(px) < 54 * 96:
        return None
    return sum(px) / len(px), sum(1 for p in px if p <= BLACK_Y) / len(px)


def grab_snapshots(hfdir, ts, outdir):
    """{t: (mean, black)} from hyperframes snapshot (parallel runs like storyboard.py)."""
    shutil.rmtree(outdir, ignore_errors=True)
    n = max(1, min(int(os.environ.get("REEL_SNAP_PARALLEL", "3")), len(ts)))
    procs = [subprocess.Popen([*hf_cmd(), "snapshot", "--at", ",".join(f"{x:.3f}" for x in ts[k::n]), "--no-end", "--describe", "false",
                               "-o", os.path.join(outdir, f"p{k}")], cwd=hfdir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
             for k in range(n)]
    for pr in procs:
        try:
            pr.wait(timeout=600)
        except subprocess.TimeoutExpired:
            pr.kill()
    res = {}
    for f in glob.glob(os.path.join(outdir, "**", "frame-*-at-*.png"), recursive=True):
        m = re.search(r"-at-([\d.]+)s\.png$", f)
        if m:
            k = min(ts, key=lambda x: abs(x - float(m.group(1))))
            if abs(k - float(m.group(1))) < 0.01:
                res[k] = stats_png(f)
    return res


def judge(ms, st):
    rows = []
    groups = {}
    for t, g, r in ms:
        if t in st:
            groups.setdefault(g, []).append((t, r, *st[t]))
    for g, fr in groups.items():
        fr.sort()
        if g == "end":
            last = [x for x in fr if x[1] in ("last", "past footage")]
            for t, r, m, b in last:
                if b >= 0.6 or m < 12:
                    rows.append(f"! DARK END at {t:.2f}s ({r}): mean luma {m:.0f}, {b * 100:.0f}% near-black: an empty dark frame (ziad-rules 6): "
                                "end on a beat that covers it")
            continue
        pre = [x for x in fr if x[1] == "pre"]
        post = [x for x in fr if x[1] == "post"]
        mid = [x for x in fr if x[1].startswith("mid")]
        if not (pre and post and mid):
            continue
        mp, bp = pre[0][2], pre[0][3]
        ma, ba = post[0][2], post[0][3]
        worst_b = max(mid, key=lambda x: x[3])
        worst_m = min(mid, key=lambda x: x[2])
        if worst_b[3] >= 0.25 and worst_b[3] >= max(bp, ba) + 0.2:
            rows.append(f"! BLACK FLASH at {worst_b[0]:.2f}s ({g}): near-black {bp * 100:.0f}% -> {worst_b[3] * 100:.0f}% -> {ba * 100:.0f}%, "
                        f"mean luma {mp:.0f} -> {worst_b[2]:.0f} -> {ma:.0f}: the black #root shows "
                        + ("while a scene leaves (its \"out\" uncovers nothing: the speaker is hidden): cut it, or bring the speaker / the "
                           "next scene in under it" if worst_b[1] == "mid-" else
                           "during an entrance: hold the scene before under it (reel.json \"in\" on the beat) or make its stage opaque "
                           "from frame 1"))
        elif worst_m[2] < 0.55 * min(mp, ma) and min(mp, ma) - worst_m[2] >= 25:
            rows.append(f"! LUMA DIP at {worst_m[0]:.2f}s ({g}): mean luma {mp:.0f} -> {worst_m[2]:.0f} -> {ma:.0f}: the frame goes dark "
                        "between two bright shots (a fade through black)")
    return rows


def run(project, video=None):
    P = proj_paths(project)
    bp = os.path.join(P["build"], "boundaries.json")
    if not os.path.exists(bp):
        return None, "05_build/boundaries.json missing: run build.py (patch 125) first", []
    bd = load(bp)
    ms = moments(bd)
    ts = sorted({t for t, _, _ in ms})
    try:
        if video:
            # patch 184: one ffmpeg per moment, 8 at a time (58 moments: 27 s one by one -> a few seconds)
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=8) as ex:
                st = {t: v for t, v in zip(ts, ex.map(lambda x: stats_video(video, x), ts)) if v}
        else:
            hfdir = os.path.join(P["build"], "hf")
            if not os.path.exists(os.path.join(hfdir, "index.html")):
                return None, "05_build/hf/index.html missing: run build.py first", ms
            st = grab_snapshots(hfdir, ts, os.path.join(hfdir, "snapshots", "dip"))
    except Exception as e:  # noqa: BLE001  (a check never stops the pipeline)
        return None, f"frames could not be read: {e}", ms
    if len(st) < len(ts) * 0.8:
        return None, f"only {len(st)} of {len(ts)} frames were captured", ms
    return {"rows": judge(ms, st), "frames": {f"{t:.3f}": [round(v[0], 1), round(v[1], 3)] for t, v in sorted(st.items())},
            "source": video or "hyperframes snapshot", "moments": len(ts)}, None, ms


def report(res, err):
    if err:
        return [f"dip check did not run: {err}"]
    if not res["rows"]:
        return [f"luma dips: none ({res['moments']} frames at scene boundaries, speaker grows and the end; {res['source']})"]
    return res["rows"]


def save(project, res, err):
    P = proj_paths(project)
    if not os.path.isdir(P["build"]):
        return
    try:
        with open(os.path.join(P["build"], "dip_report.json"), "w", encoding="utf-8") as f:
            json.dump({"ran_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "ran": err is None, "reason": err,
                       **({k: res[k] for k in ("rows", "source", "moments", "frames")} if res else {"rows": []})}, f, ensure_ascii=False, indent=1)
    except OSError:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--video", default=None, help="measure a rendered mp4 (preview / draft) instead of snapshots of the page")
    a = ap.parse_args()
    t0 = time.time()
    res, err, _ = run(a.project, a.video)
    save(a.project, res, err)
    print("\n".join(report(res, err)))
    print(f"(dip check {time.time() - t0:.0f}s; advisory, not counted in the checks verdict)")
    sys.exit(0)


if __name__ == "__main__":
    main()
