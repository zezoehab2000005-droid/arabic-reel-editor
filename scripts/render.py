#!/usr/bin/env python3
"""Step 7/8 - Check, preview, render.

    python render.py <project> --check                 lint + snapshots at every beat -> 05_build/hf/snapshots/contact-sheet.jpg
    python render.py <project> --preview               the preview mp4 Ziad watches (standard quality since patch 132; REEL_PREVIEW_Q=draft = fast)
    python render.py <project>                         final mp4 -> 06_render/<name>.mp4, then qa.py
    python render.py <project> --overlay               graphics-only ProRes 4444 .mov (run build.py --overlay first)

Behind-the-speaker text (patch 128): --preview / the final refuse while a behind beat has no fresh full cut-out in the page
(NO SPEAKER CUT-OUT; build_all.py makes it after the board gate; REEL_NO_CUTOUT=1 renders anyway). --check / --draft only warn.
Speed: GPU = NVENC encoding (--gpu) + Chrome capture (--browser-gpu), both forced; a GPU STATUS banner prints first. --require-gpu stops instead of falling back to CPU.
Set HYPERFRAMES_BROWSER_PATH if hyperframes cannot find Chrome.
"""
import argparse
import contextlib
import os
import re
import shutil
import subprocess
import sys

from _common import hf_cmd, FPS, VOICE_LUFS, die, load, loudness, need, proj_paths, run, video_encoder


def npx():
    return shutil.which("npx") or shutil.which("npx.cmd") or die("Node.js 22+ not found (npx). See references/tools-setup.md")


def _valid_video(path):
    """True when ffprobe reads a duration from the file (a complete mp4/mov, not a half-written one)."""
    try:
        r = subprocess.run([shutil.which("ffprobe") or "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                           capture_output=True, text=True, timeout=30)
        return float(r.stdout.strip() or 0) > 0
    except Exception:  # noqa: BLE001
        return False


def hf(args, cwd, watch=None, hang_secs=120):
    """Run HyperFrames. With `watch` (the output file of a render): the render process was seen to stay alive for 10+ minutes AFTER writing a complete
    file (final render of a 10 s reel: file done in 33 s, process hung), so when the file is valid and has not changed for `hang_secs` the process
    is killed and the render counts as finished."""
    import threading
    import time
    cmd = [*hf_cmd(), *args]
    print("$ hyperframes " + " ".join(args))
    pr = subprocess.Popen(cmd, cwd=cwd, text=True, encoding="utf-8", errors="replace", stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    buf = []
    threading.Thread(target=lambda: buf.extend(pr.stdout), daemon=True).start()
    last, since = None, time.time()
    t_start = time.time() - 2   # patch 148: the output file of an EARLIER render is not this render's file (it was "complete and
    # unchanged" from the first second, so a re-render was stopped after 120 s at 70 % and the old video was kept: 2026-11-07 test)
    # patch 188 (Ziad 2026-11-25 «الفيديو بيقف في الـ render»): HyperFrames' output is buffered here, so a capture of 4-13 min wrote
    # nothing to the job log and the app (no log growth for 180 s = "stuck") told him it had stopped and offered a restart. A render
    # now prints a heartbeat every 30 s: elapsed time, plus frames done / % when HyperFrames' own trace lines say how far it is.
    beat = time.time()
    is_render = bool(args) and args[0] == "render"
    while pr.poll() is None:
        time.sleep(3)
        if is_render and time.time() - beat >= 30:
            beat = time.time()
            txt = "".join(buf[-400:])
            done = re.findall(r'"framesCompleted":(\d+)', txt)
            tot = re.findall(r'"totalFrames":(\d+)', txt)
            fr = re.findall(r"\b(\d{1,5})\s*/\s*(\d{2,5})\s*frames", txt)
            if done and tot and int(tot[-1]):
                n, m = int(done[-1]), int(tot[-1])
            elif fr:
                n, m = int(fr[-1][0]), int(fr[-1][1])
            else:
                n = m = 0
            pct = f" {min(99, round(100 * n / m))}% ({n}/{m} frames)" if m else ""
            print(f"  rendering ... {int(time.time() - t_start)} s{pct}", flush=True)
        if not watch or not os.path.exists(watch) or os.path.getmtime(watch) < t_start:
            continue
        sig = (os.path.getsize(watch), int(os.path.getmtime(watch)))
        if sig != last:
            last, since = sig, time.time()
        elif time.time() - since > hang_secs and _valid_video(watch):
            print(f"\n(HyperFrames kept running {int(time.time() - since)} s after the output file was complete and unchanged: stopping it, the file is valid)")
            subprocess.run(["taskkill", "/PID", str(pr.pid), "/T", "/F"], capture_output=True)
            pr.wait()
            return 0, re.sub(r"\x1b\[[0-9;]*m", "", "".join(buf))
    return pr.returncode, re.sub(r"\x1b\[[0-9;]*m", "", "".join(buf))


def disk_plan(hfdir, dst, per_frame=1.5e6, per_sec=0.0, spare=1e9):
    """2026-10-27: the final mp4 of IMG_6374 stopped before the first frame: on several workers HyperFrames keeps every frame as an
    image (JPEG for mp4, PNG with alpha for mov) in the temp folder, it wanted 2.6 GB and D: (the temp drive) had 1.6 GB. The work
    folder goes on the drive (temp or project) with the most room, and when even that is short the render runs on ONE worker,
    which streams the frames into the encoder (nothing on disk but the output file)."""
    import tempfile
    try:
        src = open(os.path.join(hfdir, "index.html"), encoding="utf-8").read()
        m = re.search(r'id="root"[^>]*data-duration="([\d.]+)"', src)
        secs = float(m.group(1)) if m else max([float(x) for x in re.findall(r'data-duration="([\d.]+)"', src)] or [60.0])
    except OSError:
        secs = 60.0
    here = os.path.dirname(os.path.abspath(dst))
    while not os.path.isdir(here) and os.path.dirname(here) != here:   # the output folder may not exist yet: its drive still counts
        here = os.path.dirname(here)
    roots = []
    for p in (tempfile.gettempdir(), here):
        try:
            roots.append((shutil.disk_usage(p).free, p))
        except OSError:
            pass
    free, base = max(roots) if roots else (0, tempfile.gettempdir())
    if base == here:
        base = os.path.join(os.path.splitdrive(base)[0] + os.sep, "Temp") if os.path.splitdrive(base)[0] else base
    streamed = free < secs * (FPS * per_frame + per_sec) + spare
    print(f"  disk: {free / 1e9:.1f} GB free on {base} for a {secs:.0f} s render"
          + (" -> one worker, frames streamed (not enough room for the frame images)" if streamed else ""), flush=True)
    return base, streamed


@contextlib.contextmanager
def temp_on(base):
    """HyperFrames' own work folder (the frame images) follows TEMP/TMP: a fresh folder under `base`, removed afterwards."""
    import tempfile
    os.makedirs(base, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="locanda-render-", dir=base)
    old = {k: os.environ.get(k) for k in ("TEMP", "TMP")}
    os.environ["TEMP"] = os.environ["TMP"] = tmp
    try:
        yield tmp
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(tmp, ignore_errors=True)


@contextlib.contextmanager
def env_on(extra):
    """Set env vars for one HyperFrames run (the frame cache, patch 165), then put the old values back."""
    old = {k: os.environ.get(k) for k in extra}
    os.environ.update(extra)
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def cache_line(out, secs):
    """The frame-cache result of one render ("[locanda-cache] frames reused ..." printed by hf_frame_cache.cjs) + the time."""
    m = re.search(r"\[locanda-cache\][^\n]*", out or "")
    return f"  render {secs:.0f} s" + (f"  {m.group(0)}" if m else "")


def hf_render(args, hfdir, dst, P=None, **plan):
    """`hyperframes render <args> -o dst` with its frame images on the roomiest drive (disk_plan). When HyperFrames still refuses
    for lack of room (its own estimate is higher than ours), one retry on one worker, which needs no room for frames.
    Patch 165: with P, the frame cache (frame_cache.py) is on: frames whose content was rendered before are not captured again;
    and the worker count is set from the PC (REEL_WORKERS, else auto_workers) instead of HyperFrames' per-run calibration."""
    import time as _t
    base, streamed = disk_plan(hfdir, dst, **plan)
    if streamed and "--workers" not in args:
        args = [*args, "--workers", "1"]
    if "--workers" not in args:
        w = auto_workers()
        if w:
            args = [*args, "--workers", str(w)]
    fc = {}
    if P is not None:
        import frame_cache
        fc = frame_cache.env_for(P, hfdir)
    t0 = _t.time()
    with temp_on(base), env_on(fc):
        code, out = hf(["render", *args, "-o", dst], hfdir, watch=dst)
    one = "--workers" in args and args[args.index("--workers") + 1] == "1"
    if code != 0 and not one and re.search(r"Disk capture may need|ENOSPC|no space left", out, re.I):
        print(out[-600:])
        print("render: not enough disk for the frame images, retrying once on one worker (frames streamed, not stored)", flush=True)
        if "--workers" in args:
            i = args.index("--workers")
            args = args[:i] + args[i + 2:]
        with temp_on(base), env_on(fc):
            code, out = hf(["render", *args, "--workers", "1", "-o", dst], hfdir, watch=dst)
    print(cache_line(out, _t.time() - t0), flush=True)
    return code, out


def auto_workers():
    """Patch 165: HyperFrames' auto count = min(cpu-2, RAM/2/1.5 GB) after a 5-frame calibration that sometimes halves it
    (the 2026-11-17 Client C final ran on 2 workers: 197 s vs 150 s on 4). REEL_WORKERS=<n> wins; else the measured best for
    this PC class (see LOCAL_PATCHES 165), 0 = leave it to HyperFrames."""
    v = os.environ.get("REEL_WORKERS", "").strip()
    if v.isdigit():
        return int(v)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--draft", action="store_true", help="internal draft for the critic: 05_build/review_draft.mp4 (not shown to Ziad, no master / QA)")
    ap.add_argument("--require-gpu", action="store_true", help="stop instead of falling back to CPU")
    ap.add_argument("--overlay", action="store_true")
    ap.add_argument("--from-raw", action="store_true", help="skip the render when <name>_raw.mp4 already exists and is valid: only the loudness master + QA run")
    ap.add_argument("--name", default=None)
    a = ap.parse_args()
    P = proj_paths(a.project)
    from gate import require
    require(P, "board", "render.py")
    require(P, "treatment", "render.py")
    if not (a.check or a.preview or a.draft):
        require(P, "preview", "the final render")
    hfdir = os.path.join(P["build"], "hf_overlay" if a.overlay else "hf")
    if not os.path.exists(os.path.join(hfdir, "index.html")):
        die("run build.py first")
    name = a.name or os.path.basename(P["root"].rstrip("/\\"))
    if not a.overlay:
        # patch 128 (finding 6): a behind beat without its full speaker cut-out in the page = the text drawn over him (only the 3
        # board frames have a still matte). Never a preview or final like that; build_all.py makes the cut-out by itself.
        import cutout
        pend = cutout.pending(P)
        if pend:
            msg = (f"NO SPEAKER CUT-OUT for behind-the-speaker text: {cutout.pending_text(pend)}. Run build_all.py (it makes the cut-out "
                   f"after the board gate), or: python cutout.py <project> then build.py")
            if a.check:
                print(f"! {msg} (--check goes on: the preview / final refuse until then)")
            elif a.draft or (a.from_raw and _valid_video(os.path.join(P["out"], f"{name}{'_preview' if a.preview else ''}_raw.mp4"))):
                print(f"! {msg} ({'draft: rendered anyway, the text is over him except on the 3 board frames' if a.draft else '--from-raw: no new render'})")
            elif os.environ.get("REEL_NO_CUTOUT", "") == "1":
                print(f"! {msg}\n! REEL_NO_CUTOUT=1: rendering anyway (the behind text is drawn over him)")
            else:
                die(msg + "\n(REEL_NO_CUTOUT=1 renders anyway: only when Ziad asked for it)")
        # patch 155: a beat with "ae" whose After Effects clip is not in the page shows its fallback html. Never a preview or
        # final like that (the cut-out rule above, copied).
        import ae_scene
        apend = ae_scene.pending(P)
        if apend:
            msg = (f"NO AE SCENE: {ae_scene.pending_text(apend)}. Run: python ae_scene.py <project> (After Effects must be closed), "
                   f"then build.py")
            if a.check:
                print(f"! {msg} (--check goes on: the preview / final refuse until then)")
            elif a.draft or (a.from_raw and _valid_video(os.path.join(P["out"], f"{name}{'_preview' if a.preview else ''}_raw.mp4"))):
                print(f"! {msg} ({'draft: rendered anyway with the fallback html' if a.draft else '--from-raw: no new render'})")
            elif os.environ.get("REEL_NO_AE", "") == "1":
                print(f"! {msg}\n! REEL_NO_AE=1: rendering anyway (the fallback html plays instead of the AE scene)")
            else:
                die(msg + "\n(REEL_NO_AE=1 renders the fallback html: only when Ziad asked for it)")
        # patch 157: the same gate for a beat with "blender"
        import blender_scene
        bpend = blender_scene.pending(P)
        if bpend:
            msg = f"NO BLENDER SCENE: {blender_scene.pending_text(bpend)}. Run: python blender_scene.py <project>, then build.py"
            if a.check:
                print(f"! {msg} (--check goes on: the preview / final refuse until then)")
            elif a.draft or (a.from_raw and _valid_video(os.path.join(P["out"], f"{name}{'_preview' if a.preview else ''}_raw.mp4"))):
                print(f"! {msg} ({'draft: rendered anyway with the fallback html' if a.draft else '--from-raw: no new render'})")
            elif os.environ.get("REEL_NO_BLENDER", "") == "1":
                print(f"! {msg}\n! REEL_NO_BLENDER=1: rendering anyway (the fallback html plays instead of the Blender scene)")
            else:
                die(msg + "\n(REEL_NO_BLENDER=1 renders the fallback html: only when Ziad asked for it)")

    code, out = hf(["lint"], hfdir)
    keep = [l for l in out.splitlines() if ("⚠" in l or "✖" in l or "✗" in l or "error" in l.lower()) and "nested_structure_needs_subcomposition" not in l]
    summ = re.findall(r"\d+ error\(s\), \d+ warning\(s\)", out)
    print("\n".join(keep[:25]))
    print("lint:", summ[-1] if summ else "?", "(nested_structure warnings are expected and hidden)")
    if re.search(r"[1-9]\d* error\(s\)", out):
        die("lint errors: fix them before rendering")

    if a.check:
        rp = os.path.join(P["build"], "plan_resolved.json")
        plan = load(rp if os.path.exists(rp) else os.path.join(P["plan"], "reel.json"))
        ts = sorted({round(float(b["t"]) + min(0.9, float(b.get("dur", 2)) * 0.45), 2) for b in plan.get("beats", [])})
        cuts = load(os.path.join(P["build"], "cuts.json"))
        ts += [round(s + 0.2, 2) for s in cuts["seams"][:6]]
        mp_ = os.path.join(P["build"], "check_times.json")
        if os.path.exists(mp_):
            ts += load(mp_)  # the moment each scene item has landed
        ts = sorted(set(round(x, 2) for x in ts))
        if len(ts) > 24:
            ts = [ts[int(i * (len(ts) - 1) / 23)] for i in range(24)]
        ts = ts or [1.0]
        import safe_check
        import sync_audit
        import read_check
        import face_check
        import overlap_check
        import size_check
        import motion_check
        # patch 184 (Ziad: the render feels slow): the snapshots and every check run AT THE SAME TIME (each opens its own browser and
        # writes its own report), then the sections print in the same order as before. Same checks, same reports (was ~60-80 s in a row)
        from concurrent.futures import ThreadPoolExecutor
        jobs = {"snap": lambda: hf(["snapshot", "--at", ",".join(map(str, ts)), "--describe", "false"], hfdir),   # never a paid Gemini call
                # patch 120: safe_check's own dense sampler (landings, beats, seams, a 1.5 s grid; up to 60 moments); it writes
                # 05_build/safe_report.json every run (ran_at), so a clean run no longer leaves old rows behind
                "safe": lambda: safe_check.run(a.project), "read": lambda: read_check.run(a.project),
                "face": lambda: face_check.run(a.project), "overlap": lambda: overlap_check.run(a.project),
                "size": lambda: size_check.run(a.project)}
        if os.environ.get("REEL_MOTION", "1") != "0":
            jobs["motion"] = lambda: motion_check.run(a.project)
        with ThreadPoolExecutor(max_workers=len(jobs)) as ex:
            futs = {k: ex.submit(f) for k, f in jobs.items()}
        R = {}
        for k, f in futs.items():
            try:
                R[k] = f.result()
            except Exception as e:  # noqa: BLE001  (a check never stops the pipeline: same as a check that could not run)
                R[k] = e
        code, out = R["snap"] if not isinstance(R["snap"], Exception) else (1, f"snapshot failed: {R['snap']}")
        print(out[-800:])

        def _rep(mod, key):
            v = R[key]
            return mod.report(None, f"the check crashed: {v}") if isinstance(v, Exception) else mod.report(*v)
        print("\n# SAFE MARGINS (runtime, real DOM boxes)")
        print("\n".join(_rep(safe_check, "safe")))
        print("\n# READING TIME (on-screen text complete and still long enough to read)")
        print("\n".join(_rep(read_check, "read")))
        print("\n# FACE (graphics, captions, behind items over the speaker's real face position)")
        print("\n".join(_rep(face_check, "face")))
        print("\n# OVERLAP (texts / captions / cards / the pill on top of each other, clipped text, crowded moments; counted since patch 120)")
        print("\n".join(_rep(overlap_check, "overlap")))
        print("\n# SIZE (one big element in every scene, readable text, caption word spacing)")
        print("\n".join(_rep(size_check, "size")))
        if os.environ.get("REEL_DIP_AFTER_PREVIEW") == "1":
            # patch 184: build_all measures the same moments on the preview right after it renders (ffmpeg, seconds) instead of
            # loading the page ~50 times here (46-105 s per build); advisory, not in the verdict either way
            print("\n# LUMA DIPS: measured on the preview after it renders (build_all)")
        elif os.environ.get("REEL_DIP", "1") != "0":
            import dip_check   # patch 125: luma dips at full-scene boundaries / speaker grows / the end (advisory, not in the verdict)
            print("\n# LUMA DIPS (a fade through black, a speaker grow on black, a dark end frame; advisory)")
            _dr, _de, _ = dip_check.run(a.project)
            dip_check.save(a.project, _dr, _de)
            print("\n".join(dip_check.report(_dr, _de)))
        if "motion" in R:   # patch 130: jumps, text overshoot, hard exits, the speaker layer at rest, black edges, face sharpness, judder (advisory)
            print("\n# MOTION (per-frame jumps, text overshoot, one-frame exits, #whip at rest, black edges, speaker sharpness, clip judder; advisory)")
            print("\n".join(motion_check.report(R["motion"]) if not isinstance(R["motion"], Exception) else [f"motion check crashed: {R['motion']}"]))
        print("\n# CAPTION SYNC (word times vs the real voice)")
        cur = float(plan.get("captions", {}).get("sync_offset", 0))
        print("\n".join(sync_audit.report(sync_audit.run(a.project), cur)))
        import check_summary     # patch 120: the open rows of THIS build in one table (build_all exits 4 on them)
        print("\n# CHECKS VERDICT (READING / FACE / SAFE / OVERLAP rows that count; waivers = reel.json accept_warnings)")
        print("\n".join(check_summary.report(check_summary.compute(a.project))))
        print(f"\n-> LOOK AT every {os.path.join(hfdir, 'snapshots', 'contact-sheet*.jpg')}  (faces covered? text wrapping? effects readable?)")
        return

    os.makedirs(P["out"], exist_ok=True)
    nv = any(k in " ".join(video_encoder()) for k in ("nvenc", "amf", "qsv"))   # any hardware encoder (NVIDIA / AMD / Intel)
    smi = shutil.which("nvidia-smi")
    card = ""
    if smi:
        r0 = subprocess.run([smi, "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True)
        card = (r0.stdout or "").strip().split("\n")[0]
    # two separate GPU parts: --gpu = video ENCODING (NVENC); --browser-gpu = Chrome frame CAPTURE (the slow part)
    gpu = (["--gpu"] if nv else []) + ["--browser-gpu"]
    # HyperFrames probes NVENC with a 2s timeout; under load (Chrome starting) it misses it and silently uses libx264.
    os.environ.setdefault("HYPERFRAMES_GPU_PROBE_TIMEOUT_MS", "15000")
    os.environ.setdefault("HYPERFRAMES_DEBUG_GPU_PROBE", "1")
    print("# GPU STATUS")
    print(f"  card:            {card or 'NOT FOUND (nvidia-smi missing)'}")
    print(f"  encoding (NVENC): {'ON' if nv else 'OFF -> CPU libx264 (slow)'}")
    print("  Chrome capture:   forced ON (--browser-gpu); the log below says whether Chrome really got the GPU")
    if not card or not nv:
        print("  !! No usable NVIDIA GPU for this render. Fix: update the NVIDIA driver, use an ffmpeg build with h264_nvenc, "
              "unset REEL_NO_GPU.")
        if a.require_gpu:
            die("--require-gpu set and no GPU available: stopping instead of a slow CPU render")
    if a.draft:   # the critic's evidence BEFORE Ziad's preview: same draft quality, kept out of 06_render (the app lists those as versions)
        dst = os.path.join(P["build"], "review_draft.mp4")
        code, out = hf_render(["-q", "draft", *gpu], hfdir, dst, P=P)
        print(out[-800:])
        if code != 0:
            die("draft render failed (see output above)")
        print(f"-> {dst}")
        return
    if a.overlay:
        dst = os.path.join(P["out"], f"{name}_overlay.mov")
        code, out = hf_render(["--format", "mov", "--quiet"], hfdir, dst, per_frame=5e6)   # PNG frames with alpha
    else:
        # patch 132 (ENG-6): the preview Ziad watches renders at "standard" (x264 medium CRF 18, JPEG q95 capture) instead of "draft"
        # (ultrafast CRF 28, q80): the same frames and timing, but fast moves no longer smear into blocks that read as "not smooth"
        # and skew his notes. REEL_PREVIEW_Q=draft = the old, faster preview. The critic's internal draft (--draft) stays draft.
        q = (os.environ.get("REEL_PREVIEW_Q", "standard").strip().lower() or "standard") if a.preview else "delivery"
        if q not in ("draft", "standard", "looks", "high", "delivery"):
            q = "standard"
        raw = os.path.join(P["out"], f"{name}{'_preview' if a.preview else ''}_raw.mp4")
        if a.from_raw and os.path.exists(raw) and _valid_video(raw):
            print(f"--from-raw: using the existing {os.path.basename(raw)} (no render)")
            code, out = 0, ""
        else:
            code, out = hf_render(["-q", q, *gpu], hfdir, raw, P=P)
    print("\n".join(l for l in out.splitlines() if re.search(r"gpu|swiftshader|software|nvenc|worker|fps", l, re.I))[-1200:])
    print(out[-800:])
    if code != 0:
        die("render failed (see output above)")
    if a.overlay:
        print(f"-> {dst}")
        return

    # final master: a STATIC gain to the -14 LUFS target, then an oversampled (192 kHz) true-peak limiter (-1.5 dBFS, lands <= -1 dBTP).
    # (was: single-pass loudnorm, which re-shapes the dynamics and still landed off target, e.g. -15.0 LUFS on فاطمة IMG_1515)
    # The video is copied untouched; the bitstream gets explicit bt709 tags (HyperFrames encodes with the bt709 matrix, but the
    # delivered mp4 said color_transfer=unknown, so phones / Instagram had to guess).
    final = raw.replace("_raw.mp4", ".mp4")
    i, tp = loudness(raw)
    ff = need("ffmpeg")
    # -1.5 dBFS at 192 kHz: the AAC encode adds ~0.5 dB of inter-sample overshoot (measured: limit -1.0 -> -0.8 dBTP = a QA fail;
    # limit -1.5 -> -1.3 dBTP)
    limiter = "aresample=192000,alimiter=limit=0.841:attack=2:release=60:level=disabled,aresample=48000"
    tags =["-bsf:v", "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]

    def master(dst, gain, lim_db=-1.5):
        lim = limiter if lim_db == -1.5 else limiter.replace("limit=0.841", f"limit={10 ** (lim_db / 20):.4f}")
        chain = ([f"volume={gain:.2f}dB"] if abs(gain) >= 0.05 else []) + [lim]
        r = run([ff, "-v", "error", "-y", "-i", raw, "-c:v", "copy", *tags, "-af", ",".join(chain),
                 "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", dst], check=False, capture=True)
        if r.returncode != 0:   # a non-h264 stream (e.g. h265) refuses the h264 bsf: master without the tag fix
            run([ff, "-v", "error", "-y", "-i", raw, "-c:v", "copy", "-af", ",".join(chain),
                 "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", dst])
        return loudness(dst)[0]

    gain = 0.0 if i is None else max(-12.0, min(12.0, VOICE_LUFS - i))
    print(f"mix at {i} LUFS / TP {tp}: gain {gain:+.2f} dB -> {VOICE_LUFS} LUFS, true-peak limiter -1 dBTP")
    got = master(final, gain)
    g_final = gain
    # the limiter takes a little loudness off when the gain pushes peaks into it: one compensating pass (converges in one step)
    if got is not None and abs(got - VOICE_LUFS) > 0.4:
        gain2 = max(-12.0, min(12.0, gain + (VOICE_LUFS - got)))
        alt = final.replace(".mp4", "_m2.mp4")
        got2 = master(alt, gain2)
        print(f"  master {got} LUFS -> second pass gain {gain2:+.2f} dB -> {got2} LUFS")
        if got2 is not None and abs(got2 - VOICE_LUFS) < abs(got - VOICE_LUFS):
            os.replace(alt, final)
            g_final = gain2
        else:
            os.remove(alt)
    # Client C IMG_9874 2026-11-19: the AAC encode overshot by ~0.7 dB (limit -1.5 dBFS -> -0.8 dBTP = QA P1). Measure the master;
    # over -1.0 dBTP = master once more with the limit lowered by the overshoot + 0.3 dB (same gain).
    tp_out = loudness(final)[1]
    if tp_out is not None and tp_out > -1.0:
        lim2 = round(-1.5 - (tp_out + 1.0) - 0.3, 2)
        alt = final.replace(".mp4", "_tp.mp4")
        master(alt, g_final, lim2)
        tp2 = loudness(alt)[1]
        print(f"  true peak {tp_out} dBTP > -1: limiter {lim2} dBFS -> {tp2} dBTP")
        if tp2 is not None and tp2 <= -1.0:
            os.replace(alt, final)
        else:
            os.remove(alt)
    os.remove(raw)
    print(f"-> {final}")
    subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "qa.py"), a.project, final])


if __name__ == "__main__":
    main()
