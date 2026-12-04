#!/usr/bin/env python3
"""Evidence for the external critic: everything is measured on the RENDERED mp4, never on the HTML.

    python review.py <project> [--round N] [--video path.mp4]

Writes 06_render/review/r<N>/
  contact.jpg       2 fps, 8 across, timestamps            (the whole reel at a glance)
  strip_fast.jpg    12 consecutive frames at the fastest action; strip_fast2.jpg the second one (springs, pops, jumps show here)
  phone.jpg         1 fps at 270 px wide = what a phone feed shows (is every must-read line readable?)
  safe_9x16.jpg     the same with the Reels/TikTok UI zones shaded
  loop_seam.jpg     last 6 + first 6 frames played twice
  edges/eNN_<t>s.jpg  patch 132: 540 px frames at 5 fps over -0.4 .. +0.4 s of every beat edge (full-scene starts / ends first)
  ziad/             patch 132: ziad-rules.md, the client's notes.md, ziad_catches.md (the [mistake] lines of the last 2 reels)
  metrics.json      motion peaks, longest static run, max gap between visual events, blank frames,
                    loop-seam jump, per-hit sync (picture onset minus sound onset), loudness / true peak,
                    "motion" + MOTION (advisory) flags (patch 130: motion_check.py on this video; motion_report.json copied here)
Then give references/critique.md + this folder to a FRESH agent (it did not write the reel).
Rules the numbers enforce: something new every <= 4 s . no static run > 6 s (a held, readable shot is not a fault: 2026-10-07 audit) . no blank frame . hits within +-45 ms.
"""
import argparse
import json
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw

from _common import FPS, die, load, need, proj_paths

TW = 270
EDGE_W, EDGE_FPS, EDGE_SPAN = 540, 5, (-0.4, 0.4)   # patch 132 (REV-6): the critic's close look at every beat edge
EDGE_MAX = 36


def edge_times(P, dur):
    """Beat edges of this build: the full-scene starts / ends / speaker grows (05_build/boundaries.json, patch 125) first, then the
    start of every scene / custom / broll / kinetic beat (plan_resolved.json); merged within 0.35 s, at most EDGE_MAX."""
    first, more = [], []
    try:
        bj = load(os.path.join(P["build"], "boundaries.json"))
        first = [float(x) for k in ("starts", "ends", "grows") for x in (bj.get(k) or []) if not isinstance(x, (list, dict))]
    except Exception:  # noqa: BLE001
        pass
    try:
        for b in load(os.path.join(P["build"], "plan_resolved.json")).get("beats", []):
            if b.get("type") in ("scene", "custom", "broll", "kinetic", "title", "chips", "counter", "cta") and "t" in b:
                more.append(float(b["t"]))
    except Exception:  # noqa: BLE001
        pass
    out = []
    for x in first + more:
        if 0.2 <= x <= dur - 0.2 and all(abs(x - y) > 0.35 for y in out) and len(out) < EDGE_MAX:
            out.append(x)
    return sorted(out)


def edge_sheets(vid, P, out, W0, H0, fps, dur):
    """edges/eNN_<t>s.jpg: 540 px frames at 5 fps over -0.4 .. +0.4 s of each beat edge (5 frames, one row per edge)."""
    ts = edge_times(P, dur)
    d = os.path.join(out, "edges")
    os.makedirs(d, exist_ok=True)
    for f in os.listdir(d):
        if f.endswith(".jpg"):
            os.remove(os.path.join(d, f))
    eh = int(EDGE_W * H0 / W0) // 2 * 2
    nf = int(round(dur * fps))
    offs = [EDGE_SPAN[0] + k / EDGE_FPS for k in range(int(round((EDGE_SPAN[1] - EDGE_SPAN[0]) * EDGE_FPS)) + 1)]
    want = sorted({min(nf - 1, max(0, int(round((t + o) * fps)))) for t in ts for o in offs})
    got = {}
    for i in range(0, len(want), 60):      # one ffmpeg pass per 60 frames (a long select expression is slow to parse)
        idx = want[i:i + 60]
        fr = frames_at(vid, idx, EDGE_W, eh)
        got.update({n: f for n, f in zip(idx, fr)})
    rows = []
    for k, t in enumerate(ts, 1):
        ns = [min(nf - 1, max(0, int(round((t + o) * fps)))) for o in offs]
        ims = [Image.fromarray(got[n]) for n in ns if n in got]
        if not ims:
            continue
        name = f"e{k:02d}_{t:.2f}s.jpg"
        tile(ims, len(ims), [f"{n / fps:.2f}s" + (" EDGE" if abs(n / fps - t) < 0.5 / fps + 1e-6 else "") for n in ns if n in got],
             os.path.join(d, name))
        rows.append({"t": round(t, 2), "file": "edges/" + name})
    return {"count": len(rows), "width_px": EDGE_W, "fps": EDGE_FPS, "span_s": list(EDGE_SPAN), "sheets": rows}


def ziad_inputs(P, out):
    """review/rN/ziad/: what Ziad always catches, for the critic (patch 132, REV-6): ziad-rules.md, the client's notes.md and
    ziad_catches.md = the [mistake] lines of the last 2 reels (this client's first; other clients' newest fill up to 2)."""
    import shutil
    from _common import SKILL_DIR
    zd = os.path.join(out, "ziad")
    os.makedirs(zd, exist_ok=True)
    got = {}
    zr = os.path.join(SKILL_DIR, "memory", "ziad-rules.md")
    if os.path.exists(zr):
        shutil.copy2(zr, os.path.join(zd, "ziad-rules.md"))
        got["rules"] = "ziad/ziad-rules.md"
    root = os.path.abspath(P["root"])
    cdir = os.path.dirname(os.path.dirname(root))
    cn = os.path.join(cdir, "notes.md")
    if os.path.basename(os.path.dirname(root)) == "reels" and os.path.exists(cn):
        shutil.copy2(cn, os.path.join(zd, "client_notes.md"))
        got["client_notes"] = "ziad/client_notes.md"
    try:
        import glob
        import mistakes
        me = mistakes.reel_key(os.path.basename(cdir), os.path.basename(root))
        def reels_in(pattern):
            fs = [f for f in glob.glob(pattern) if os.path.abspath(f) != os.path.join(root, "03_plan", "edits.md")]
            return sorted(fs, key=os.path.getmtime, reverse=True)
        cands = reels_in(os.path.join(cdir, "reels", "*", "03_plan", "edits.md"))
        cands += [f for f in reels_in(os.path.join(os.path.dirname(cdir), "*", "reels", "*", "03_plan", "edits.md")) if f not in cands]
        picked, lines = [], []
        for f in cands:
            parts = os.path.normpath(f).split(os.sep)
            key = mistakes.reel_key(parts[-5], parts[-3])
            if key == me or key in picked:
                continue
            try:
                txt = open(f, encoding="utf-8").read()
            except OSError:
                continue
            ms = [mistakes.clean(ln, 260) for _, ln in mistakes.notes_of(txt) if mistakes.tag_of(ln) == "mistake"]
            if not ms:
                continue
            picked.append(key)
            lines += ["", f"## {key} ({len(ms)} mistake line(s))"] + [f"- {m}" for m in ms[:40]]
            if len(picked) == 2:
                break
        if picked:
            with open(os.path.join(zd, "ziad_catches.md"), "w", encoding="utf-8") as fh:
                fh.write("# What Ziad had to fix himself on the last 2 reels: check THIS draft for every one of them" + chr(10)
                         + "(review.py, from each reel's 03_plan/edits.md [mistake] lines; the same kind again = a problem to list)" + chr(10)
                         + chr(10).join(lines) + chr(10))
            got["catches"] = {"file": "ziad/ziad_catches.md", "reels": picked}
    except Exception as e:  # noqa: BLE001  (the critic evidence never fails on this)
        got["catches_error"] = str(e)[:160]
    return got


def probe(p):
    r = subprocess.run([need("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,r_frame_rate:format=duration", "-of", "json", p], capture_output=True, text=True)
    j = json.loads(r.stdout)
    s = j["streams"][0]
    n, d = map(int, s["r_frame_rate"].split("/"))
    return s["width"], s["height"], n / d, float(j["format"]["duration"])


def frames(path, w, h, fps=None, gray=False):
    vf = (f"fps={fps}," if fps else "") + f"scale={w}:{h}:flags=area"
    raw = subprocess.run([need("ffmpeg"), "-v", "error", "-i", path, "-vf", vf, "-f", "rawvideo", "-pix_fmt", "gray" if gray else "rgb24", "-"],
                         capture_output=True).stdout
    a = np.frombuffer(raw, np.uint8)
    return a.reshape(-1, h, w) if gray else a.reshape(-1, h, w, 3)


def frames_at(path, idx, w, h):
    sel = "+".join(f"eq(n\\,{i})" for i in idx)
    raw = subprocess.run([need("ffmpeg"), "-v", "error", "-i", path, "-vf", f"select='{sel}',scale={w}:{h}:flags=area", "-fps_mode", "passthrough",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)


def tile(ims, cols, labels, out, pad=6, lab=20, bg=(20, 20, 20)):
    w, h = ims[0].size
    rows = (len(ims) + cols - 1) // cols
    S = Image.new("RGB", (cols * (w + pad) + pad, rows * (h + lab + pad) + pad), bg)
    d = ImageDraw.Draw(S)
    for i, (im, l) in enumerate(zip(ims, labels)):
        x = pad + (i % cols) * (w + pad)
        y = pad + (i // cols) * (h + lab + pad)
        S.paste(im, (x, y + lab))
        d.text((x + 2, y + 4), l, fill=(235, 235, 235))
    S.save(out, quality=86)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--round", default="1")
    ap.add_argument("--video")
    a = ap.parse_args()
    P = proj_paths(a.project)
    vid = a.video
    if not vid:
        cands = sorted([os.path.join(P["out"], f) for f in os.listdir(P["out"]) if f.endswith(".mp4") and "_raw" not in f],
                       key=os.path.getmtime, reverse=True) if os.path.isdir(P["out"]) else []
        if not cands:
            die("no mp4 in 06_render: render a preview first (render.py --preview)")
        vid = cands[0]
    out = os.path.join(P["out"], "review", f"r{a.round}")
    os.makedirs(out, exist_ok=True)
    W0, H0, fps, dur = probe(vid)
    th = int(TW * H0 / W0) // 2 * 2
    M = {"round": a.round, "video": os.path.basename(vid), "fps": round(fps, 2), "duration": round(dur, 2)}

    fr = frames(vid, TW, th, fps=2)
    tile([Image.fromarray(f) for f in fr], 8, [f"{i / 2:.1f}s" for i in range(len(fr))], os.path.join(out, "contact.jpg"))

    g = frames(vid, 240, int(240 * H0 / W0) // 2 * 2, gray=True).astype(np.float32)
    NF = len(g)
    energy = np.abs(np.diff(g, axis=0)).mean(axis=(1, 2))
    win = np.convolve(energy, np.ones(12), "valid")
    peaks = []
    for i in np.argsort(win)[::-1]:
        if all(abs(int(i) - p) > int(0.5 * fps) for p in peaks):
            peaks.append(int(i))
        if len(peaks) == 5:
            break
    for k, c in enumerate(peaks[:2]):
        s = max(0, min(NF - 12, c))
        idx = list(range(s, s + 12))
        st = frames_at(vid, idx, 300, int(300 * H0 / W0) // 2 * 2)
        tile([Image.fromarray(x) for x in st], 6, [f"f{i} {i / fps:.2f}s" for i in idx], os.path.join(out, f"strip_fast{'' if k == 0 else '2'}.jpg"))
    M["motion_peaks_s"] = [round(p / fps, 2) for p in peaks]

    still = energy < 0.35
    run = best = bi = 0
    for i, s_ in enumerate(still):
        run = run + 1 if s_ else 0
        if run > best:
            best, bi = run, i
    M["longest_static_s"] = {"seconds": round(best / fps, 2), "from_s": round((bi - best + 1) / fps, 2), "rule": "<= 6 s outside the end card"}
    thr = max(1.0, 2.5 * float(np.median(energy)))
    ev = np.where((energy > thr) & (np.r_[0, energy[:-1]] <= energy) & (np.r_[energy[1:], 0] <= energy))[0]
    et = np.r_[0.0, ev / fps, dur]
    gaps = np.diff(et)
    gi = int(np.argmax(gaps))
    M["max_gap_between_visual_events_s"] = {"seconds": round(float(gaps[gi]), 2), "from_s": round(float(et[gi]), 2), "rule": "something new every <= 4 s"}
    fast = int((energy > 2.5 * max(1.0, float(np.median(energy)))).sum())
    M["fast_frames"] = fast

    lum = g.reshape(NF, -1)
    blank = np.where(lum.std(1) < 4)[0]
    runs = []
    for i in blank:
        if runs and i == runs[-1][1] + 1:
            runs[-1][1] = int(i)
        else:
            runs.append([int(i), int(i)])
    M["near_blank_frames"] = [{"from_s": round(x / fps, 3), "frames": y - x + 1, "mean_luma": int(lum[x].mean())} for x, y in runs]

    ph = frames(vid, 216, int(216 * H0 / W0) // 2 * 2, fps=1)
    tile([Image.fromarray(x) for x in ph], 9, [f"{i}s" for i in range(len(ph))], os.path.join(out, "phone.jpg"))
    ims = []
    hh = ph.shape[1]
    for x in ph:
        im = Image.fromarray(x).convert("RGBA")
        o = Image.new("RGBA", im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(o)
        d.rectangle([0, 0, 216, int(hh * 0.13)], fill=(255, 0, 80, 80))
        d.rectangle([0, int(hh * 0.78), 216, hh], fill=(255, 0, 80, 80))
        d.rectangle([int(216 * 0.86), int(hh * 0.13), 216, int(hh * 0.78)], fill=(255, 0, 80, 80))
        ims.append(Image.alpha_composite(im, o).convert("RGB"))
    tile(ims, 9, [f"{i}s" for i in range(len(ims))], os.path.join(out, "safe_9x16.jpg"))

    tail = frames_at(vid, list(range(NF - 6, NF)), 270, th)
    head = frames_at(vid, list(range(6)), 270, th)
    tile([Image.fromarray(x) for x in list(tail) + list(head)], 6, [f"end f{NF - 6 + i}" for i in range(6)] + [f"start f{i}" for i in range(6)],
         os.path.join(out, "loop_seam.jpg"))
    M["loop_seam_jump"] = {"value": round(float(np.abs(head[0].astype(float) - tail[-1].astype(float)).mean()), 1),
                           "note": "hard cut is typically 40-80; under 10 reads as continuous. Only matters if the reel is meant to loop"}

    # ---- per-hit sync: picture onset near the cue vs sound onset near the hit
    sp = os.path.join(P["build"], "sound_plan.json")
    if os.path.exists(sp):
        raw = subprocess.run([need("ffmpeg"), "-v", "error", "-i", vid, "-ac", "1", "-ar", "48000", "-f", "f32le", "-"], capture_output=True).stdout
        au = np.frombuffer(raw, np.float32)
        if len(au):
            hop = int(48000 / fps)
            env = np.array([np.sqrt(np.mean(au[i:i + hop] ** 2)) for i in range(0, len(au) - hop, hop)])
            flux = np.maximum(0, np.diff(np.log(env + 1e-4)))
            rows = []
            for c in load(sp)["clips"]:
                if c["role"] not in ("impact", "stamp", "thud", "drop") or c.get("src") == "layer":
                    continue
                t0 = c["cue"]
                if t0 >= dur - 0.1:
                    continue

                def near(sig, t, w=0.15, first=False):
                    c0 = int(round(t * fps))
                    lo, hi = max(0, c0 - int(w * fps)), max(1, min(len(sig), c0 + int(w * fps)))
                    seg = sig[lo:hi]
                    if not len(seg):
                        return 0.0
                    k = int(np.argmax(seg >= 0.5 * seg.max())) if first else int(np.argmax(seg))
                    return (lo + k + 1) / fps - t
                v_on, a_on = near(energy, t0, first=True), near(flux, c["want"] if c.get("want") else t0)
                rows.append({"cue": round(t0, 2), "role": c["role"], "sound_late_vs_plan_ms": int(round((a_on - v_on) * 1000))})
            ab = [abs(r["sound_late_vs_plan_ms"]) for r in rows]
            M["sync"] = {"hits": rows, "within_45ms": f"{sum(v <= 45 for v in ab)}/{len(ab)}", "mean_abs_ms": round(float(np.mean(ab)), 1) if ab else None,
                         "note": "sound_late_vs_plan = (sound peak error vs its planned moment) - (picture onset error vs the cue). Planned: picture first, sound lead_frames later, so 0 = exactly as planned; positive = sound later than planned. Picture onset is estimated from frame-difference energy (rough, +-33 ms)"}
    lo = subprocess.run([need("ffmpeg"), "-hide_banner", "-nostats", "-i", vid, "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr
    summ = lo[lo.rfind("Summary"):]
    M["loudness"] = {l.split(":")[0].strip(): l.split(":")[1].strip() for l in summ.splitlines() if l.strip().startswith(("I:", "Peak:"))} or "no audio"

    # ---- verdict lines the critic must address
    flags = []
    if M["max_gap_between_visual_events_s"]["seconds"] > 4:
        flags.append(f"GAP {M['max_gap_between_visual_events_s']['seconds']}s from {M['max_gap_between_visual_events_s']['from_s']}s: nothing new for > 4 s (caps Variety at 7)")
    if M["longest_static_s"]["seconds"] > 6:
        flags.append(f"STATIC {M['longest_static_s']['seconds']}s from {M['longest_static_s']['from_s']}s (caps Variety at 7)")
    for b in M["near_blank_frames"]:
        if b["from_s"] > 0.05:
            flags.append(f"BLANK frame(s) at {b['from_s']}s x{b['frames']} (caps Polish at 7)")
        else:
            flags.append("frame 0 near blank (caps Hook at 6)")
    # patch 130: the motion check on THIS video (black edges, the speaker's sharpness vs talk.mp4) + the page (jumps, text overshoot,
    # one-frame exits, #whip at rest, clip judder). Advisory: its rows reach the critic as notes, they cap no score by themselves.
    if os.environ.get("REEL_MOTION", "1") != "0":
        try:
            import motion_check
            mres = motion_check.run(a.project, video=vid)
            M["motion"] = {"rows": len(mres.get("rows", [])), "kinds": sorted({r["kind"] for r in mres.get("rows", [])}),
                           "errors": mres.get("errors") or None, "report": "motion_report.json"}
            for kd in motion_check.ORDER:      # one flag per kind: the count + its first row
                rs = [r for r in mres.get("rows", []) if r["kind"] == kd]
                if rs:
                    flags.append(f"MOTION (advisory) {kd} x{len(rs)}: " + " ".join(motion_check._fmt(rs[0]).split()))
        except Exception as e:  # noqa: BLE001  (the critic evidence never fails on a check)
            M["motion"] = {"error": str(e)[:160]}
    # patch 132 (REV-6): the close look at every beat edge (540 px, 5 fps) + what Ziad always catches
    try:
        M["edges"] = edge_sheets(vid, P, out, W0, H0, fps, dur)
    except Exception as e:  # noqa: BLE001
        M["edges"] = {"error": str(e)[:160]}
    M["ziad"] = ziad_inputs(P, out)
    M["flags"] = flags
    json.dump(M, open(os.path.join(out, "metrics.json"), "w"), indent=1)
    import shutil
    # the critic judges reading time and sizes too (the contact sheet cannot show it); patch 120: and the face / safe / overlap rows +
    # the one verdict (check_summary.json: open rows, waivers with their reasons, checks that did not run)
    for rep in ("read_report.json", "size_report.json", "face_report.json", "safe_report.json", "overlap_report.json", "check_summary.json",
                "motion_report.json", "contrast_report.json"):
        rr = os.path.join(P["build"], rep)
        if os.path.exists(rr):
            shutil.copy2(rr, os.path.join(out, rep))
    print(json.dumps({k: v for k, v in M.items() if k not in ("sync",)}, indent=1, ensure_ascii=False))
    if "sync" in M:
        print("sync:", M["sync"]["within_45ms"], "hits within 45 ms of plan, mean", M["sync"]["mean_abs_ms"], "ms")
    print(f"-> {out}: " + " ".join(sorted(os.listdir(out))))


if __name__ == "__main__":
    main()
