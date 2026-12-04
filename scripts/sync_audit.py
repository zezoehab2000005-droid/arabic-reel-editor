#!/usr/bin/env python3
"""Caption / anchor sync audit against the real audio of the cut.

    python sync_audit.py <project>

1. Measures where the voice actually is in 05_build/talk_cut.mp4 (10 ms energy envelope).
2. Compares it with the word times in 02_analysis/words_cut.json (what captions and @anchors use).
3. Finds the global offset that lines them up best (-0.40..+0.40 s) and the share of words that start
   while the voice is really on.
Output: a verdict + the exact `captions.sync_offset` to put in reel.json if the words are early/late,
and a list of individual words that start in silence (bad transcript timing, fix or re-transcribe).
Writes 05_build/sync_audit.json. Never blocks the pipeline.
"""
import json
import os
import subprocess
import sys

from _common import load, need, proj_paths

HOP = 0.01


def envelope(video):
    """10 ms RMS envelope of the audio (16 kHz mono)."""
    ff = need("ffmpeg")
    r = subprocess.run([ff, "-v", "error", "-i", video, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                       capture_output=True)
    import numpy as np
    a = np.frombuffer(r.stdout[: len(r.stdout) // 2 * 2], dtype=np.int16).astype(np.float32)
    n = int(16000 * HOP)
    m = len(a) // n
    return np.sqrt((a[: m * n].reshape(m, n) ** 2).mean(1)) if m else np.zeros(0)


def measure(env, words, max_lag=0.40):
    """Global offset between the word times and the voice: (lag_s, voice mask, score at 0, best score).
    lag > 0 = the voice comes LATER than the word times say (the words must move later)."""
    import numpy as np
    if not len(env) or not words:
        return 0.0, None, 0, 0
    srt = np.sort(env)
    floor, peak = srt[int(len(srt) * 0.10)], srt[int(len(srt) * 0.95)]
    voice = env > floor + 0.12 * (peak - floor)
    N = len(voice)
    wm = np.zeros(N, dtype=bool)
    for w in words:
        wm[max(0, int(w["s"] / HOP)):min(N, int(w["e"] / HOP))] = True
    L = int(max_lag / HOP)
    scores = {}
    for lag in range(-L, L + 1):
        if lag >= 0:
            scores[lag] = int(np.count_nonzero(voice[lag:] & wm[:N - lag]))
        else:
            scores[lag] = int(np.count_nonzero(voice[:N + lag] & wm[-lag:]))
    top = max(scores.values())
    gain = top - scores[0]
    # the centre of the plateau (lags within 10 % of the best gain), not the first maximum: Whisper words are padded, so the
    # score curve is a broad hump and its argmax wanders along the top
    plateau = [k for k, v in scores.items() if v >= top - 0.1 * max(gain, 1)]
    best_lag = int(round(sum(plateau) / len(plateau))) if gain > 0 else 0
    # a flat curve carries no offset information (the plateau centre of a flat top is a guess): only a clear gain counts
    if gain < max(30, 0.01 * int(np.count_nonzero(wm))):
        best_lag = 0
    return best_lag * HOP, voice, scores[0], scores.get(best_lag, top)


def run(project):
    P = proj_paths(project)
    video = os.path.join(P["build"], "talk_cut.mp4")
    wp = os.path.join(P["root"], "02_analysis", "words_cut.json")
    if not (os.path.exists(video) and os.path.exists(wp)):
        return None
    words = load(wp)
    env = envelope(video)
    if not len(env) or not words:
        return None
    lag_s, voice, _, _ = measure(env, words)
    N = len(voice)

    def voiced_near(t, win=0.08):
        i0, i1 = max(0, int((t - win) / HOP)), min(N, int((t + win + 0.12) / HOP))
        return bool(voice[i0:i1].any())

    late = [w for w in words if not voiced_near(w["s"])]
    ok_share = 1 - len(late) / max(1, len(words))
    res = {"offset_s": round(lag_s, 2), "words": len(words), "words_on_voice": round(ok_share, 3),
           "silent_starts": [{"w": w["w"], "s": w["s"]} for w in late[:20]]}
    json.dump(res, open(os.path.join(P["build"], "sync_audit.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return res


def report(res, current_offset=0.0):
    if not res:
        return ["! sync audit skipped (needs 05_build/talk_cut.mp4 and 02_analysis/words_cut.json)"]
    out = []
    lag = res["offset_s"]  # measured on the raw transcript, so it is the absolute value to use
    if abs(lag - current_offset) <= 0.08:   # <= 80 ms (2-3 frames) is invisible for text; qa.py: P2 at 80-120 ms, P1 above
        out.append(f"caption sync: OK (word times match the voice within {abs(lag) * 1000:.0f} ms; "
                   f"{res['words_on_voice'] * 100:.0f}% of words start on voice)")
    else:
        d = lag - current_offset
        side = "EARLY" if d > 0 else "LATE"
        out.append(f"! CAPTION SYNC: captions/anchors are {abs(d) * 1000:.0f} ms {side} vs the voice. "
                   f"Set captions.sync_offset = {lag:+.2f} in reel.json (anchors, sync text and SFX move with it) and rebuild.")
    if res["silent_starts"] and res["words_on_voice"] < 0.92:
        out.append(f"! {len(res['silent_starts'])} word(s) start where there is no voice (bad transcript timing):")
        out += [f"    {x['s']:6.2f}s  {x['w']}" for x in res["silent_starts"][:10]]
    return out


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    r = run(sys.argv[1])
    plan = os.path.join(proj_paths(sys.argv[1])["plan"], "reel.json")
    cur = float(load(plan).get("captions", {}).get("sync_offset", 0)) if os.path.exists(plan) else 0.0
    print("\n".join(report(r, cur)))
