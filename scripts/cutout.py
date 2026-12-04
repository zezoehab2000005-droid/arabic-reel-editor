#!/usr/bin/env python3
"""Speaker cut-out for TEXT BEHIND THE SPEAKER (scene / broll / custom beats with "behind": true).

    python cutout.py <project> [--force]      the full cut-out of every behind window (for the preview / final)
    python cutout.py <project> --stills       only the board stills (build.py makes them by itself; this is the manual way)
    python cutout.py <project> --status       which behind beat still needs its cut-out (exit 1 if any)

Full cut-out: only the windows of the `behind` beats are processed (not the whole reel): the A-roll segment is cut, run through
`hyperframes remove-background` (local model, CPU ~0.6 s per frame -> a 3 s window ~ 1 min) and saved as
05_build/hf/assets/cut_<beatid>.webm + cut_<beatid>.sig. Then run build.py again: the scene goes between the A-roll and the cut-out.
build_all.py does this by itself before the check / critic / preview once the board and treatment gates are approved, and
render.py refuses a preview or final while a behind beat has no fresh cut-out in the page (patch 128; REEL_NO_CUTOUT=1 = render anyway).

Board stills (patch 128, review 2026-11-04 finding 6): the board is made BEFORE the full cut-out, so behind text used to be drawn over
his face on every board. build.py now mattes just the 3 storyboard frames of each behind beat (one still each, ~1-2 s per frame):
assets/cuts_fNNNNNN.png (frame NNNNNN of talk.mp4) + .sig, shown in the page only at that moment (+- 3 ms, between two render
frames). The board then looks like the final; a render still has the text over him (hence the refusal above).

Provider (patch 128): CUDA is tried first (HYPERFRAMES_CUDA=1 --device cuda), then the CPU, and the provider that REALLY ran is
printed (onnxruntime drops CUDA silently when its build has none, and hyperframes then still reports "CUDA").
REEL_CUTOUT_DEVICE=cpu skips the CUDA try, =auto leaves the choice to hyperframes.
Beat: {"type":"scene","behind":true,"veil":0.35,"bg":"none", items:[huge text ...]}  (veil = how much the footage is darkened behind the text)
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys
import time

from _common import FPS, hf_cmd, die, load, need, proj_paths, run

QUALITY = "balanced"
_PROV = {}   # this process: {"cuda": True / False, "why": "...", "label": "CPU" / "CUDA", "said": bool}


def talk_sig(talk):
    st = os.stat(talk)
    return f"{st.st_size}-{int(st.st_mtime)}"


def cut_sig(talk, t, d):
    """The signature of one full cut-out: the speaker video + this window (bNN shifts when a beat is added or removed, so
    "the file exists" alone could put ANOTHER scene's cut-out here)."""
    return f"{talk_sig(talk)}|{t:.3f}|{d:.3f}|{QUALITY}"


def behind_beats(plan):
    """[(bid, beat, t, d)] in build.py's order (bNN = the index in the beats sorted by t)."""
    out = []
    for i, b in enumerate(sorted(plan.get("beats", []), key=lambda x: x["t"])):
        # patch 158: "cutout": false = an in-place patch of his own take (the clip already holds him): no cut-out is made / needed
        if b.get("behind") and b.get("type") in ("scene", "broll", "custom") and b.get("cutout", True) is not False:
            out.append((f"b{i:02d}", b, round(float(b["t"]), 3), round(float(b.get("dur", 2.5)), 3)))
    return out


def cut_state(assets, bid, t, d):
    """'fresh' | 'stale' | 'missing' for assets/cut_<bid>.webm (the same test build.py uses to put it in the page)."""
    cw = os.path.join(assets, f"cut_{bid}.webm")
    talk = os.path.join(assets, "talk.mp4")
    if not os.path.exists(cw):
        return "missing"
    if not os.path.exists(talk):
        return "stale"
    sigp = os.path.join(assets, f"cut_{bid}.sig")
    if os.path.exists(sigp):
        with open(sigp, encoding="utf-8") as f:
            return "fresh" if f.read().strip() == cut_sig(talk, t, d) else "stale"
    return "fresh" if os.path.getmtime(cw) >= os.path.getmtime(talk) else "stale"


def pending(P):
    """Behind beats the preview / final cannot render yet: [(bid, t, d, why)]. why = 'missing' / 'stale' (run cutout.py) or
    'rebuild' (the cut-out is fresh but the page was built without it: run build.py). [] = all good (or no behind beat)."""
    rp = os.path.join(P["build"], "plan_resolved.json")
    idx = os.path.join(P["build"], "hf", "index.html")
    if not os.path.exists(rp):
        return []
    assets = os.path.join(P["build"], "hf", "assets")
    page = ""
    if os.path.exists(idx):
        with open(idx, encoding="utf-8", errors="replace") as f:
            page = f.read()
    out = []
    for bid, b, t, d in behind_beats(load(rp)):
        st = cut_state(assets, bid, t, d)
        if st != "fresh":
            out.append((bid, t, d, st))
        elif f'id="cut-{bid}"' not in page:
            out.append((bid, t, d, "rebuild"))
    return out


def pending_text(rows):
    why = {"missing": "no cut-out yet", "stale": "the cut-out was made for another window / talk video", "rebuild": "cut-out ready, page built before it"}
    return "; ".join(f"{bid} {t:.2f}s +{d:.2f}s: {why.get(w, w)}" for bid, t, d, w in rows)


# ---------------------------------------------------------------- remove-background, CUDA first
def remove_bg(src, out, quality=None):
    """hyperframes remove-background src -> out. CUDA first, then the CPU (REEL_CUTOUT_DEVICE=cpu / auto changes that).
    Returns the provider that really ran ("CUDA" / "CPU"); dies with the tool's error when every try failed."""
    want = os.environ.get("REEL_CUTOUT_DEVICE", "cuda").strip().lower() or "cuda"
    tries = (["cuda"] if want == "cuda" and _PROV.get("cuda") is not False else []) + (["auto"] if want == "auto" else ["cpu"])
    err = ""
    for dev in tries:
        env = dict(os.environ)
        if dev == "cuda":
            env["HYPERFRAMES_CUDA"] = "1"     # hyperframes lists CUDA only with this set (it cannot see the build's providers)
        cmd = [*hf_cmd(), "remove-background", src, "-o", out, "--device", dev, "--json"] + (["--quality", quality] if quality else [])
        r = subprocess.run(cmd, text=True, capture_output=True, env=env, encoding="utf-8", errors="replace")
        txt = (r.stdout or "") + "\n" + (r.stderr or "")
        res = {}
        for ln in reversed((r.stdout or "").splitlines()):
            if ln.strip().startswith("{"):
                try:
                    res = json.loads(ln.strip())
                    break
                except ValueError:
                    continue
        dropped = dev == "cuda" and re.search(r'execution provider "cuda".{0,80}not available', txt, re.I)
        if r.returncode == 0 and res.get("ok", True) and os.path.exists(out):
            prov = "CPU" if (dropped or dev == "cpu") else str(res.get("provider") or dev).upper()
            if dev == "cuda":
                _PROV["cuda"] = not dropped
                if dropped:
                    _PROV["why"] = "this onnxruntime-node build has no CUDA (the Windows npm build = CPU + DirectML)"
            _PROV["label"] = prov
            return prov
        err = (res.get("error") or txt.strip())[-600:]
        if dev == "cuda":
            _PROV["cuda"], _PROV["why"] = False, (err.splitlines() or ["failed"])[-1][:160]
    die("remove-background failed:\n" + err)


def provider_line():
    """One line for the build / cut-out report: what ran, and why not CUDA."""
    if not _PROV.get("label"):
        return ""
    s = f"cut-out provider: {_PROV['label']}"
    if _PROV.get("cuda") is False:
        s += f" (CUDA tried first: {_PROV.get('why', 'not available')})"
    elif os.environ.get("REEL_CUTOUT_DEVICE", "cuda").lower() == "cpu":
        s += " (REEL_CUTOUT_DEVICE=cpu)"
    return s


# ---------------------------------------------------------------- board stills (patch 128)
def frame_of(m):
    """The talk.mp4 frame the page shows at time m (a snapshot / render at m shows frame floor(m * FPS))."""
    return int(math.floor(m * FPS + 1e-6))


STILL_HALF = 0.003


def still_window(m):
    """(data-start, data-duration) = m +- 3 ms. Board moments sit on a 0.01 s grid: one that is not itself a frame time (m * FPS
    not whole) is >= 3.3 ms from every frame, so a render / draft never shows the still (measured: a window from the frame's start
    showed frame n's matte over frame n-1 in a snapshot at 64.233 s, 3 % of the pixels off). On a frame time it shows on that one
    frame, where it IS that frame's cut-out."""
    m = round(float(m), 3)
    return round(max(0.0, m - STILL_HALF), 4), round(2 * STILL_HALF, 4)


def board_stills(assets, moments):
    """A transparent PNG of the speaker for each moment: assets/cuts_fNNNNNN.png (+ .sig = the talk video it was made from).
    Reused while talk.mp4 is the same (named by frame, so a shifted bNN reuses it). Returns [(m, start, dur, file name)]
    and the seconds spent; a still that fails is skipped (that frame keeps the text over him) and reported."""
    talk = os.path.join(assets, "talk.mp4")
    ff = need("ffmpeg")
    sig = talk_sig(talk)
    out, t0 = [], time.time()
    for m in moments:
        n = frame_of(m)
        name = f"cuts_f{n:06d}.png"
        png, sigp = os.path.join(assets, name), os.path.join(assets, name[:-4] + ".sig")
        ok = os.path.exists(png) and os.path.exists(sigp) and open(sigp, encoding="utf-8").read().strip() == sig
        if not ok:
            raw = os.path.join(assets, f"_cuts_src_f{n:06d}.png")
            try:
                # input seek = the first frame at or after the time: 2 ms before frame n's start gives frame n
                run([ff, "-v", "error", "-y", "-ss", f"{max(0.0, n / FPS - 0.002):.4f}", "-i", talk, "-frames:v", "1", raw])
                remove_bg(raw, png)
                with open(sigp, "w", encoding="utf-8") as f:
                    f.write(sig)
                ok = True
            except SystemExit as e:
                print(f"! board still at {m:.2f}s (frame {n}) failed, that frame keeps the text over him: {str(e)[-200:]}")
            finally:
                if os.path.exists(raw):
                    os.remove(raw)
        if ok:
            s0, dd = still_window(m)
            out.append((m, s0, dd, name))
    return out, time.time() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--stills", action="store_true", help="patch 128: only the 3 board stills per behind beat (seconds, not minutes)")
    ap.add_argument("--status", action="store_true", help="patch 128: which behind beat still needs its cut-out (exit 1 if any)")
    a = ap.parse_args()
    P = proj_paths(a.project)
    rp = os.path.join(P["build"], "plan_resolved.json")
    if not os.path.exists(rp):
        die("run build.py first (it resolves the @word times)")
    plan = load(rp)
    assets = os.path.join(P["build"], "hf", "assets")
    talk = os.path.join(assets, "talk.mp4")
    if not os.path.exists(talk):
        die("no assets/talk.mp4: run build.py first")
    ff = need("ffmpeg")
    todo = behind_beats(plan)
    if a.status:
        rows = pending(P)
        print(f"behind beats: {len(todo)}; " + ("all cut-outs fresh and in the page" if not rows else "NOT READY: " + pending_text(rows)))
        sys.exit(1 if rows else 0)
    if not todo:
        die('no scene / broll / custom beat has "behind": true')
    if a.stills:
        from storyboard import moments
        for bid, b, t, d in todo:
            res, secs = board_stills(assets, moments(t, d))
            print(f"{bid}: {len(res)} board still(s) in {secs:.1f}s: " + ", ".join(f"{m:.2f}s" for m, *_ in res))
        print(provider_line() or "cut-out provider: (every still was reused)")
        print("done. Run build.py again (it puts them in the page), then storyboard.py.")
        return
    frames = sum(int(d * FPS) for *_, d in todo)
    print(f"cut-out: {len(todo)} scene(s), about {frames} frames (CPU ~0.6 s per frame: up to {frames * 0.6 / 60:.1f} min if nothing "
          f"is cached; CUDA is tried first). Run this only AFTER the storyboard is approved (build_all.py does it then by itself).")
    for bid, b, t, d in todo:
        out = os.path.join(assets, f"cut_{bid}.webm")
        sig = cut_sig(talk, t, d)
        sigp = os.path.join(assets, f"cut_{bid}.sig")
        if cut_state(assets, bid, t, d) == "fresh" and not a.force:
            print(f"{bid}: cut-out is current ({os.path.getsize(out) // 1024} KB), reused")
            with open(sigp, "w", encoding="utf-8") as f:
                f.write(sig)
            continue
        seg = os.path.join(P["build"], f"_seg_{bid}.mp4")
        run([ff, "-v", "error", "-y", "-ss", f"{t:.3f}", "-t", f"{d:.3f}", "-i", talk, "-an", "-vf", f"fps={FPS}", seg])
        print(f"{bid}: removing background from {d:.1f}s ({int(d * FPS)} frames) ...", flush=True)
        t0 = time.time()
        try:
            prov = remove_bg(seg, out, QUALITY)
        finally:
            if os.path.exists(seg):
                os.remove(seg)
        with open(sigp, "w", encoding="utf-8") as f:
            f.write(sig)
        print(f"   -> {out}  ({prov}, {time.time() - t0:.0f}s)")
    print(provider_line() or "cut-out provider: (every cut-out was reused)")
    print("done. Run build.py again, then render.py --check and LOOK: is the speaker's edge clean (hair, hands)?")


if __name__ == "__main__":
    main()
