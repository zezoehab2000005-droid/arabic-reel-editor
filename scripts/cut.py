#!/usr/bin/env python3
"""Step 5 - Cut the chosen takes into one clean A-roll (after Gate 2).

    python cut.py <project>             # uses 03_plan/reel.json -> "takes"
    python cut.py <project> --suggest   # prints pause-trimmed takes for ONE clean take (no retakes)
    python cut.py <project> --hires-only   # patch 150: ONLY 05_build/talk_cut_hi.mp4, with the edges of the cut already made (cuts.json)

takes are ORIGINAL seconds: [{"a": 10.02, "b": 14.80, "note": "sentence 1, 2nd take"}, ...]
  a = first word start - 0.10..0.15 ; b = last word end + 0.20..0.30 (never past the next word)

Smart cut points (new reels): every take edge moves to the QUIETEST 10 ms of the voice within a small window next to the
requested time (never into a word: start before the first word, end after the last word's decay), then onto the 30 fps frame
grid, so a cut lands in the silence between words (no chopped word endings) and the captions cannot drift between takes.
A reel that was already cut the old way keeps its exact timing (cuts.json has no "snap" marker); reel.json "cut": {"snap": true|false}
forces it either way. Fades: 10 ms in / 15 ms out by default (take "fi" / "fo" override).
Writes 05_build/talk_cut.mp4     trim+concat of video AND audio (short fades at every seam: no clicks)
       02_analysis/words_cut.json  words re-timed to EDIT seconds (what reel.json beats use)
       05_build/cuts.json        seam times in edit seconds (build.py snaps zoom on them)
       05_build/talk_cut_hi.mp4  (patch 150) the same cut of 02_analysis/talk_hi.mp4 (prep.py --hires), video only, same edges and
                                 frame count, when reel.json (or the client's style.json) has "hires": true and that file exists
Prints the edit timeline: take -> edit start/end and its first/last words.
Render uses trim+concat, never select (select drifts A/V on long files).
"""
import argparse
import os

from _common import FPS, die, load, need, proj_paths, run, save, video_encoder
from _common import SDR_OUT_FLAGS, color_tags, is_hdr_pixels

SPLIT_GAP = 0.55    # pauses longer than this are removed in --suggest
PAD_IN, PAD_OUT = 0.12, 0.22


def take_map(cuts):
    """[(edit_start, edit_end, src_a, src_b)] per take, with the same frame rounding as main() (patch 118: face_check maps the
    face samples of 02_analysis/talk.mp4 onto edit time). [] when cuts.json is older than the "takes" field."""
    out, edit = [], 0.0
    for t in (cuts or {}).get("takes") or []:
        a0, b0 = float(t["a"]), float(t["b"])
        L = round((b0 - a0) * FPS) / FPS
        out.append((edit, edit + L, a0, b0))
        edit += L
    return out


def edit_to_src(tm, te):
    """Source second of talk.mp4 shown at edit second te (None without a take map). Past the end (outro_hold): the last frame."""
    if not tm:
        return None
    for e0, e1, a0, b0 in tm:
        if te < e1:
            return a0 + max(0.0, te - e0)
    return tm[-1][3]


def wants_hires(P, plan):
    """patch 150: reel.json "hires" (or the client's 03_plan/style.json, like steady_punch)."""
    if "hires" in plan:
        return plan["hires"] is True
    sp = os.path.join(P["plan"], "style.json")
    return (load(sp).get("hires") if os.path.exists(sp) else False) is True


def cut_hires(P, takes):
    """patch 150: 05_build/talk_cut_hi.mp4 = the takes (the exact edges of talk_cut.mp4) cut from 02_analysis/talk_hi.mp4, video
    only. Same trim + fps + concat as the 1080 cut on a file with the same frame times, so the frames match one to one.
    Returns the path, or None (no hi-res source: said once)."""
    src = os.path.join(P["analysis"], "talk_hi.mp4")
    out = os.path.join(P["build"], "talk_cut_hi.mp4")
    if not os.path.exists(src):
        print('HIRES: reel.json asks for "hires" but 02_analysis/talk_hi.mp4 is missing: run prep.py <raw> <reel> --hires-only '
              "(a 1080 source has none: the reel then stays on talk_cut.mp4)")
        return None
    from prep import hi_encoder
    n = len(takes)
    fc = "".join(f"[0:v]trim=start={float(t['a'])}:end={float(t['b'])},setpts=PTS-STARTPTS,fps={FPS}[v{i}];" for i, t in enumerate(takes))
    fc += "".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[v]"
    run([need("ffmpeg"), "-v", "error", "-y", "-i", src, "-filter_complex", fc, "-map", "[v]", "-an",
         *hi_encoder(), "-pix_fmt", "yuv420p", *SDR_OUT_FLAGS, "-g", str(FPS), "-keyint_min", str(FPS), "-movflags", "+faststart", out])
    print(f"-> {out}  (hi-res speaker, {n} takes, video only)")
    return out


def suggest(words):
    takes, a = [], None
    for i, w in enumerate(words):
        if a is None:
            a = max(0.0, w["s"] - PAD_IN)
        nxt = words[i + 1] if i + 1 < len(words) else None
        if not nxt or nxt["s"] - w["e"] > SPLIT_GAP:
            b = w["e"] + PAD_OUT
            if nxt:
                b = min(b, nxt["s"] - 0.05)
            takes.append({"a": round(a, 2), "b": round(b, 2)})
            a = None
    return takes


def voice_env(src):
    """10 ms RMS envelope of the voice (16 kHz mono); index i = i * 10 ms."""
    import subprocess
    import numpy as np
    r = subprocess.run([need("ffmpeg"), "-v", "error", "-i", src, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True)
    a = np.frombuffer(r.stdout[: len(r.stdout) // 2 * 2], dtype=np.int16).astype(np.float32)
    m = len(a) // 160
    return np.sqrt((a[: m * 160].reshape(m, 160) ** 2).mean(1)) if m else np.zeros(1)


def snap_takes(takes, words, src):
    """Move each take edge out of the speech it clips and onto the frame grid (in place). Returns report rows.

    Whisper's word edges are often 50-150 ms off (measured on فاطمة IMG_1515: a cut at a Whisper word start clipped the real onset
    of "بجد" and "احنا"), so the edges follow the voice ENERGY, not the word times:
      start: if the requested start sits inside a voiced run that began <= 0.25 s earlier, the take starts 20 ms before that onset
      end:   if the requested end sits inside a voiced run that stops <= 0.30 s later (the word's tail/decay), it ends 40 ms after it
    A run that goes on longer is continuous speech (a mid-sentence cut): that edge stays. Edges never change which words the take
    contains."""
    import numpy as np
    env = voice_env(src)
    d = 20 * np.log10(env + 1.0)
    p10, p90 = np.percentile(d, 10), np.percentile(d, 90)
    quiet = d <= p10 + 0.35 * (p90 - p10)          # quiet = noise floor + a third of the voice range
    N = len(d)
    ix = lambda t: max(0, min(N - 1, int(round(t * 100))))
    words_in = lambda a, b: [k for k, w in enumerate(words) if w["s"] >= a - 0.02 and w["e"] <= b + 0.05]
    rows = []
    for i, t in enumerate(takes):
        if t.get("snap") is False:
            continue
        a0, b0 = float(t["a"]), float(t["b"])
        orig = words_in(a0, b0)
        if not orig:
            continue
        a1, b1 = a0, b0
        k = ix(a0 + 0.02)                           # start
        if not quiet[k]:
            j = k
            while j > 0 and not quiet[j - 1] and k - j < 26:
                j -= 1
            if k - j < 26 and j > 0:                # onset found within 0.25 s: start just before it, in the gap
                a1 = max(0.0, (j - 2) / 100)
        else:                                       # already in a gap: the quietest frame within +-50 ms
            lo, hi = ix(a0 - 0.05), ix(a0 + 0.05)
            a1 = (lo + int(np.argmin(d[lo:hi + 1]))) / 100
        k = ix(b0 - 0.02)                           # end
        if not quiet[k]:
            j = k
            while j < N - 1 and not quiet[j + 1] and j - k < 31:
                j += 1
            if j - k < 31 and j < N - 1:            # the tail ends within 0.30 s: keep the decay, end 40 ms after it
                b1 = (j + 4) / 100
        else:
            lo, hi = ix(b0 - 0.04), ix(b0 + 0.08)
            b1 = (lo + int(np.argmin(d[lo:hi + 1]))) / 100
        a1 = int(a1 * FPS + 1e-6) / FPS             # frame grid: starts round down, ends round up (never into the word)
        b1 = -int(-b1 * FPS + 1e-6) / FPS
        if words_in(a1, b0) != orig:
            a1 = int(a0 * FPS + 1e-6) / FPS if words_in(int(a0 * FPS + 1e-6) / FPS, b0) == orig else a0
        if words_in(a1, b1) != orig:
            b1 = -int(-b0 * FPS + 1e-6) / FPS if words_in(a1, -int(-b0 * FPS + 1e-6) / FPS) == orig else b0
        if b1 - a1 < 0.2:
            continue
        if abs(a1 - a0) >= 0.005 or abs(b1 - b0) >= 0.005:
            rows.append(f"take {i:2d}: a {a0:.3f} -> {a1:.3f} ({(a1 - a0) * 1000:+.0f} ms)   b {b0:.3f} -> {b1:.3f} ({(b1 - b0) * 1000:+.0f} ms)")
        t["a"], t["b"] = a1, b1          # exact frame times (n / 30): rounding them would drop a frame at a trim edge
    return rows


GRID = 3   # patch 165: take lengths in whole 0.1 s (3 frames at 30 fps)


def grid_takes(takes, words, src):
    """Patch 165: every take's length becomes a multiple of 3 frames (0.1 s), so every take starts on a 0.1 s edit time and a
    trim shifts the rest of the reel by a whole 0.1 s. build.py prints its times in ms: a 0.1 s shift keeps every printed time
    exactly shifted, so the render frame cache (frame_cache.py) finds the frames after a trim again (a 0.967 s shift gave every
    caption / card animation a 0-1 ms different timing = a new frame everywhere after the trim).
    Per take: 0-2 frames added or removed at the quietest edge that keeps the same words (never into a word); a take where no
    option is quiet and word-safe stays as it was. In place; returns report rows."""
    import numpy as np
    env = voice_env(src)
    d = 20 * np.log10(env + 1.0)
    N = len(d)
    end = N / 100.0
    p10, p90 = np.percentile(d, 10), np.percentile(d, 90)
    quiet = p10 + 0.35 * (p90 - p10)          # the same "quiet" as snap_takes: what is added or dropped must be below it
    words_in = lambda a, b: [k for k, w in enumerate(words) if w["s"] >= a - 0.02 and w["e"] <= b + 0.05]   # noqa: E731
    loud = lambda a, b: float(d[max(0, int(a * 100)):max(int(a * 100) + 1, min(N, int(round(b * 100))))].max())   # noqa: E731
    rows = []
    for i, t in enumerate(takes):
        a, b = float(t["a"]), float(t["b"])
        n = round((b - a) * FPS)
        e = (-n) % GRID
        if not e:
            continue
        orig = words_in(a, b)
        outside = [w for k, w in enumerate(words) if k not in set(orig)]
        f = 1.0 / FPS
        # in this order, the first that is word-safe and silent wins: add at the end, add at the start (pre-roll), then only if
        # neither is possible drop frames (the dropped span + 40 ms toward the speech must be silent: never clip an onset / a tail)
        opts = [(a, b + e * f), (a - e * f, b), (a, b - (GRID - e) * f), (a + (GRID - e) * f, b)]
        best = None
        for a1, b1 in opts:
            if best is not None:
                break
            if a1 < 0 or b1 > end or b1 - a1 < 0.3 or words_in(a1, b1) != orig:
                continue
            if (b1 > b and any(w["s"] < b1 + 0.01 and w["e"] > b for w in outside)) or \
               (a1 < a and any(w["e"] > a1 - 0.01 and w["s"] < a for w in outside)):
                continue   # an added edge must not reach into a word outside the take
            span = (b, b1) if b1 > b else (b1 - 0.04, b) if b1 < b else (a1, a) if a1 < a else (a, a1 + 0.04)
            sc = loud(*span)
            if sc > quiet:
                continue   # never add or drop voice
            best = (sc, a1, b1)
        if best is None:
            rows.append(f"take {i:2d}: {n} frames, no word-safe 0.1 s length: left as is (a trim before it re-renders what follows)")
            continue
        _, a1, b1 = best
        t["a"], t["b"] = round(a1 * FPS) / FPS, round(b1 * FPS) / FPS
        rows.append(f"take {i:2d}: {n} -> {round((t['b'] - t['a']) * FPS)} frames (a {(t['a'] - a) * 1000:+.0f} ms, b {(t['b'] - b) * 1000:+.0f} ms)")
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--suggest", action="store_true")
    ap.add_argument("--hires-only", action="store_true")
    a = ap.parse_args()
    P = proj_paths(a.project)
    if a.hires_only:   # patch 150: the cut is already made; only its hi-res twin is written (talk_cut.mp4 / words_cut.json untouched)
        cj = os.path.join(P["build"], "cuts.json")
        tk = (load(cj).get("takes") if os.path.exists(cj) else None) or die("--hires-only needs the cut first (05_build/cuts.json with takes): run cut.py <project>")
        if not os.path.exists(os.path.join(P["build"], "talk_cut.mp4")):
            die("--hires-only needs 05_build/talk_cut.mp4: run cut.py <project>")
        cut_hires(P, tk)
        return
    words = load(os.path.join(P["analysis"], "words.json"))
    if a.suggest:
        t = suggest(words)
        import json
        print(json.dumps(t, ensure_ascii=False))
        print(f"{len(t)} takes, {sum(x['b'] - x['a'] for x in t):.1f}s of speech")
        return
    plan = load(os.path.join(P["plan"], "reel.json"))
    takes = plan.get("takes") or die("reel.json has no takes")
    src = os.path.join(P["analysis"], "talk.mp4")
    out = os.path.join(P["build"], "talk_cut.mp4")
    os.makedirs(P["build"], exist_ok=True)

    # smart edges: on for a fresh reel, off for one already cut the old way (its numeric times must not move), reel.json can force it
    cj = os.path.join(P["build"], "cuts.json")
    prev = load(cj) if os.path.exists(cj) else None
    snap = (plan.get("cut") or {}).get("snap")
    if snap is None:
        snap = prev is None or bool(prev.get("snap"))
    takes = [dict(t) for t in takes]
    if snap:
        moved = snap_takes(takes, words, src)
        if moved:
            print("# SMART CUT EDGES (quietest point next to each requested edge, then the frame grid; ms vs reel.json)")
            print("\n".join(moved))
        g = grid_takes(takes, words, src)   # patch 165: take lengths on the 0.1 s grid (a trim shifts the rest by whole 0.1 s)
        if g:
            print("# 0.1 s TAKE GRID (patch 165: so a trim keeps the rest of the reel's rendered frames)")
            print("\n".join(g))

    parts, maps = [], []
    for i, t in enumerate(takes):
        a0, b0 = float(t["a"]), float(t["b"])
        if b0 <= a0:
            die(f"take {i}: b <= a")
        d = b0 - a0
        dfi, dfo = (0.010, 0.015) if snap else (0.006, 0.006)
        fi = min(float(t.get("fi", dfi)), d / 4)   # per-take audio fades (reel.json take "fi"/"fo", seconds)
        fo = min(float(t.get("fo", dfo)), d / 4)
        parts.append(f"[0:v]trim=start={a0}:end={b0},setpts=PTS-STARTPTS,fps={FPS}[v{i}];"
                     f"[0:a]atrim=start={a0}:end={b0},asetpts=PTS-STARTPTS,afade=t=in:d={fi},afade=t=out:st={d - fo}:d={fo}[a{i}];")
    n = len(takes)
    fc = "".join(parts) + "".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[v][a]"
    run([need("ffmpeg"), "-v", "error", "-y", "-i", src, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
         *video_encoder(), "-pix_fmt", "yuv420p", *SDR_OUT_FLAGS, "-g", str(FPS), "-keyint_min", str(FPS), "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out])
    if wants_hires(P, plan):   # patch 150: the hi-res twin, same edges (takes are already snapped / on the frame grid here)
        cut_hires(P, takes)
    if is_hdr_pixels(color_tags(src)):
        print("WARNING: the cut's source is still HDR (HLG/PQ). Re-run prep.py (it tone-maps to SDR bt709) before trusting any colour.")

    # re-time words into edit seconds (frame-accurate offsets)
    wc, seams, edit = [], [], 0.0
    print("\n# EDIT TIMELINE (edit seconds)")
    for i, t in enumerate(takes):
        a0, b0 = float(t["a"]), float(t["b"])
        ins = [w for w in words if w["s"] >= a0 - 0.02 and w["e"] <= b0 + 0.05]
        for w in ins:
            wc.append({**w, "s": round(edit + w["s"] - a0, 3), "e": round(edit + min(w["e"], b0) - a0, 3), "take": i})
        first = ins[0]["w"] if ins else "-"
        last = ins[-1]["w"] if ins else "-"
        print(f"take {i:2d}: {edit:6.2f} -> {edit + b0 - a0:6.2f}   orig {a0:.2f}-{b0:.2f}   «{first} … {last}»  {t.get('note', '')}")
        if i:
            seams.append(round(edit, 3))
        edit += round((b0 - a0) * FPS) / FPS
    save(wc, os.path.join(P["analysis"], "words_cut.json"))
    # patch 165: "seed": "take" = build.py draws the camera (drift / punch strength / jump-cut framing) per take instead of
    # from the reel length, so a later trim keeps the other takes' camera (and their rendered frames, frame_cache.py)
    save({"seams": seams, "duration": round(edit, 3), "snap": bool(snap), "seed": "take",
          "takes": [{"a": round(float(t["a"]), 3), "b": round(float(t["b"]), 3)} for t in takes]}, os.path.join(P["build"], "cuts.json"))
    print(f"\n-> {out}  ({edit:.2f}s, {n} takes, {len(seams)} seams)")
    print("Next: plan beats against words_cut.json (edit seconds), then build.py")


if __name__ == "__main__":
    main()
