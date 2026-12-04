#!/usr/bin/env python3
"""Sound engineer: picks the music, trims it to the reel, finds its beats, ducks it under the voice,
places a riser/drop only when the reel asks (sound.risers / music.drop), snaps scene changes to the beat only on request
(music.snap; never one tied to a spoken word), and writes a table Ziad can edit (patch 191).

    python music.py <project> [--folder D:/Music] [--mood energetic] [--file track.mp3] [--apply] [--pick N]

Music folder (first that exists): --folder, reel.json music.folder, env LOCANDA_MUSIC, <project>/04_assets/music_library,
the skill's library/music (licensed tracks only; it ships EMPTY: Ziad fills it).
Level (2026-10-06, measured on 18 reference reels): the bed sits bed_lu (default -13) LU under the voice by MEASURED loudness
(the old fixed -26 dB volume left a mastered track ~25 LU under the voice; the references sit 8-24 LU under, median 15),
ducked only duck_db (default 3) under speech, and it drops out for ~0.3 s right before a hero hit (build.py, music.stops).
Mood comes from the FILE / FOLDER NAME: energetic_hype_01.mp3, calm-lofi.wav, cinematic/epic-build.mp3 ...
  energetic (upbeat hype fast) . calm (chill lofi soft ambient) . dramatic (cinematic epic trailer tension dark)
  corporate (inspiring motivational business clean) . fun (happy playful quirky) . emotional (sad piano warm)
Outputs (never touches the raw files):
  04_assets/music_reel.wav            trimmed to the reel (starts on a downbeat, runs through the end hold, fades out at the end)
  05_build/music_plan.json            bpm, beats, downbeats, duck envelope, snap suggestions, events
  03_plan/sound_table.md              the editable table: track, ducking, drop / risers, beat-snapped scene starts
--apply writes music{...} into reel.json (build.py then adds the ducked music track); with music.snap true (or a music-only
reel) it also snaps numeric beat starts within +-0.15 s to the beat, except starts within 0.25 s of a spoken word.
Without --apply nothing in reel.json changes.
Beat tracking is our own (numpy: onset flux + tempo autocorrelation + phase fit); no extra install.
"""
import argparse
import json
import os
import re
import subprocess
import sys

import numpy as np

from _common import SKILL_DIR, die, load, need, proj_paths, run, save

AUDIO = (".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac")
MOODS = {
    "energetic": ["energetic", "upbeat", "hype", "fast", "drive", "pump", "energy", "dance"],
    "calm": ["calm", "chill", "lofi", "lo-fi", "soft", "ambient", "relax", "smooth"],
    "dramatic": ["dramatic", "cinematic", "epic", "trailer", "tension", "dark", "suspense", "intense"],
    "corporate": ["corporate", "inspiring", "motivational", "business", "clean", "tech", "positive"],
    "fun": ["fun", "happy", "playful", "quirky", "bright", "cheerful"],
    "emotional": ["emotional", "sad", "piano", "warm", "heart", "nostalgic"],
}
STYLE_MOOD = {"A": "energetic", "B": "corporate", "C": "energetic", "D": "corporate"}
SR = 22050
HOP = 256
BED_LU = -13.0      # music bed vs the voice (integrated loudness). References: -8..-24 LU, median -15 (new refs -12.6, Locanda's own -18..-24)
DUCK_DB = 3.0       # references duck the bed 0-3 dB under speech (a 9 dB pump is not what they do)


def mood_of(path):
    name = path.lower().replace("_", " ").replace("\\", "/")
    for m, keys in MOODS.items():
        if any(k in name for k in keys):
            return m
    return None


def decode(path, start=0.0, dur=None):
    ff = need("ffmpeg")
    cmd = [ff, "-v", "error", "-ss", str(start), "-i", path]
    if dur:
        cmd += ["-t", str(dur)]
    cmd += ["-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    r = subprocess.run(cmd, capture_output=True)
    return np.frombuffer(r.stdout, dtype=np.float32)


def onset_env(x):
    n_fft = 1024
    if len(x) < n_fft * 4:
        return np.zeros(1), np.zeros(1)
    win = np.hanning(n_fft)
    fr = np.lib.stride_tricks.sliding_window_view(x, n_fft)[::HOP]
    S = np.abs(np.fft.rfft(fr * win, axis=1))
    S = np.log1p(30 * S)
    d = np.maximum(0, np.diff(S, axis=0))
    lo = d[:, :24].sum(1)                     # kick / bass region (bins 0-24 ~ 0-500 Hz)
    full = d.sum(1)
    env = full / (full.max() + 1e-9)
    low = lo / (lo.max() + 1e-9)
    return np.concatenate([[0], env]), np.concatenate([[0], low])


def beats_of(path, max_s=90):
    """-> dict(bpm, beats[s], downbeats[s], dur). Fixed-tempo grid fitted to the onset envelope."""
    x = decode(path, 0, max_s)
    dur_full = float(subprocess.run([need("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                                    capture_output=True, text=True).stdout.strip() or 0)
    if len(x) < SR * 4:
        return {"bpm": 0, "beats": [], "downbeats": [], "dur": dur_full}
    env, low = onset_env(x)
    fps = SR / HOP
    e = env - np.convolve(env, np.ones(int(fps)) / int(fps), mode="same")
    e = np.maximum(e, 0)
    ac = np.correlate(e, e, "full")[len(e) - 1:]
    lags = np.arange(len(ac))
    bpm = 60.0 * fps / np.maximum(lags, 1)
    prior = np.exp(-0.5 * (np.log2(np.maximum(bpm, 1) / 118.0) / 0.55) ** 2)
    score = ac * prior
    score[(bpm < 65) | (bpm > 180)] = 0
    lag = int(np.argmax(score))
    comb = env + low

    def grid_score(L_, coarse=True):
        step_ = 1.0 if coarse else 0.5
        bp, bs = 0.0, -1.0
        for p in np.arange(0, L_, step_):
            idx_ = np.arange(p, len(comb) - 1, L_)
            v = np.interp(idx_, np.arange(len(comb)), comb).mean()
            if v > bs:
                bp, bs = p, v
        return bs, bp
    # candidates: the autocorrelation lag and its metric relatives; the grid that hits the most energy per beat wins
    best, L, ph = -1, lag, 0.0
    for m in (0.5, 2 / 3, 1.0, 1.5, 2.0):
        c = lag * m
        b_ = 60.0 * fps / c
        if b_ < 70 or b_ > 175:
            continue
        for Lf in np.arange(c - 1.5, c + 1.51, 0.1):
            sc_, p_ = grid_score(Lf)
            sc_ *= np.exp(-0.5 * (np.log2(60.0 * fps / Lf / 118.0) / 0.9) ** 2)
            if sc_ > best:
                best, L, ph = sc_, Lf, p_
    ph = grid_score(L, coarse=False)[1]
    idx = np.arange(ph, len(e) - 1, L)
    beats = (idx * HOP / SR).tolist()
    # downbeat: the phase (0..3) with the strongest low-band energy
    sc = [np.interp(idx[k::4], np.arange(len(low)), low).sum() for k in range(4)]
    k0 = int(np.argmax(sc))
    down = beats[k0::4]
    bpm_v = 60.0 * fps / L
    # extend the grid over the whole file
    step = 60.0 / bpm_v
    if dur_full > max_s:
        t = beats[-1] + step
        while t < dur_full:
            beats.append(t)
            t += step
        down = beats[k0::4]
    return {"bpm": round(bpm_v, 1), "beats": [round(b, 3) for b in beats], "downbeats": [round(b, 3) for b in down], "dur": dur_full}


def audio_features(path):
    """bpm, loudness (RMS dBFS), brightness (spectral centroid Hz) and onset density of a 45 s slice (skips a long intro)."""
    dur = float(subprocess.run([need("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                               capture_output=True, text=True).stdout.strip() or 0)
    x = decode(path, 20.0 if dur > 80 else 0.0, 45)
    if len(x) < SR * 5:
        return None
    rms = 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-9)
    fr = np.lib.stride_tricks.sliding_window_view(x[: SR * 45], 2048)[::1024]
    S = np.abs(np.fft.rfft(fr * np.hanning(2048), axis=1))
    hz = np.fft.rfftfreq(2048, 1 / SR)
    cen = float(np.mean((S * hz).sum(1) / (S.sum(1) + 1e-9)))
    env, _ = onset_env(x)
    dens = float(np.mean(env > 0.25))
    return {"bpm": beats_of(path, 45)["bpm"], "rms_db": round(float(rms), 1), "centroid": round(cen), "onsets": round(dens, 3), "dur": dur}


def mood_from(ft):
    if not ft:
        return None
    bpm, rms, cen, dens = ft["bpm"], ft["rms_db"], ft["centroid"], ft["onsets"]
    if rms < -24 or (dens < 0.04 and bpm < 100):
        return "calm"
    if bpm >= 118 and rms > -17:
        return "energetic"
    if cen < 1400 and rms > -20:
        return "dramatic"
    if bpm < 92:
        return "emotional"
    if cen > 2600 and 98 <= bpm <= 135:
        return "fun"
    return "corporate"


def list_tracks(folder):
    """Every audio file with its mood: from the name when it says one, else from the sound (cached in <folder>/.locanda_moods.json)."""
    cache_p = os.path.join(folder, ".locanda_moods.json")
    try:
        cache = json.load(open(cache_p, encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    out, changed = [], False
    for dp, _, fs in os.walk(folder):
        for f in sorted(fs):
            if f.lower().endswith(AUDIO):
                p = os.path.join(dp, f)
                rel = os.path.relpath(p, folder)
                m, how = mood_of(rel), "name"
                if not m:
                    key = f"{rel}|{int(os.path.getmtime(p))}"
                    if key not in cache:
                        print(f"   listening to {rel} ...", flush=True)
                        ft = audio_features(p)
                        cache[key] = {"features": ft, "mood": mood_from(ft)}
                        changed = True
                    m, how = cache[key]["mood"], "sound"
                out.append({"path": p, "name": rel, "mood": m, "how": how})
    if changed:
        try:
            json.dump(cache, open(cache_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except OSError:
            pass
    return out


def speech_windows(words, gap=0.35):
    w = []
    for x in words:
        if w and x["s"] - w[-1][1] <= gap:
            w[-1][1] = max(w[-1][1], x["e"])
        else:
            w.append([x["s"], x["e"]])
    return w


def loudness(path):
    """Integrated loudness (LUFS) of a file, or None."""
    r = subprocess.run([need("ffmpeg"), "-hide_banner", "-nostats", "-i", path, "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="ignore")
    s = r.stderr[r.stderr.rfind("Summary"):]
    m = re.search(r"I:\s+(-?[\d.]+) LUFS", s)
    return float(m.group(1)) if m else None


def match_gain(voice_path, music_path, bed_lu=BED_LU):
    """(volume dB that puts the music bed_lu LU under the voice, voice LUFS, music LUFS); gain None when either cannot be measured."""
    v = loudness(voice_path) if voice_path and os.path.exists(voice_path) else None
    m = loudness(music_path) if music_path and os.path.exists(music_path) else None
    if v is None or m is None or m < -60:
        return None, v, m
    return round(max(-40.0, min(6.0, v + float(bed_lu) - m)), 1), v, m


def voice_file(P):
    for p in (os.path.join(P["build"], "talk_graded.mp4"), os.path.join(P["build"], "talk_cut.mp4"), os.path.join(P["analysis"], "talk.mp4")):
        if os.path.exists(p):
            return p
    return None


def pick_stops(heroes, D, every=12.0):
    """Music drop-outs before hero hits (references: 0-4 per minute, 0.2-0.7 s): the first hero after 2 s, then one per `every` s."""
    out = []
    for h in sorted(heroes or []):
        if 2.0 <= h <= D - 1.0 and (not out or h - out[-1] >= every):
            out.append(round(h, 3))
    return out


def duck_points(words, D, cfg=None):
    """Sidechain ducking as a volume automation lane: music sits duck_db lower under speech (attack 0.12 s, release 0.5 s), comes back
    between phrases, fades in at the start and out at the end, and drops out (-18 dB) for stop_len s before each time in cfg["stops"]
    so a hero hit lands out of a short silence. Levels are relative (1.0 = music gain_db).
    The lane is the MINIMUM of every phrase's own ramp, sampled at all corners (was: one point list that started at full level even
    when the voice starts at 0.15 s, rose 9 dB under the last words, and left phrases 0.35-0.4 s apart unducked)."""
    cfg = cfg or {}
    depth = 10 ** (-float(cfg.get("duck_db", DUCK_DB)) / 20.0)
    att, rel = float(cfg.get("duck_attack", 0.12)), float(cfg.get("duck_release", 0.5))
    stops = [float(x) for x in (cfg.get("stops") or [])]
    slen = float(cfg.get("stop_len", 0.3))
    wins = speech_windows(words, gap=0.45)
    last_b = wins[-1][1] if wins else 0.0
    fade_in = 0.5
    out_start = max(D - 1.2, min(D - 0.6, last_b + rel))      # the end fade never starts inside the last phrase if it can help it

    def duck(t):
        v = 1.0
        for a, b in wins:
            if a - att <= t <= b + rel:
                if t < a:
                    v = min(v, 1 - (1 - depth) * (t - (a - att)) / att)
                elif t <= b:
                    v = min(v, depth)
                else:
                    v = min(v, depth + (1 - depth) * (t - b) / rel)
        return v

    def env(t):
        e = min(1.0, t / fade_in) if fade_in else 1.0
        if t > out_start:
            e = min(e, max(0.0, (D - t) / max(0.01, D - out_start)))
        for h in stops:                      # out for slen s before the hit (-18 dB, 40 ms ramp), back on the hit
            if h - slen <= t < h:
                e = min(e, 0.12 + 0.88 * max(0.0, 1 - (t - (h - slen)) / 0.04))
        return e

    ts = {0.0, fade_in, out_start, D}
    for a, b in wins:
        ts |= {a - att, a, b, b + rel}
    for h in stops:
        ts |= {h - slen, h - slen + 0.04, h - 0.01, h}
    ts = sorted(round(min(max(t, 0.0), D), 3) for t in ts)
    out, last = [], -1.0
    for t in ts:
        if t <= last:
            continue
        out.append({"t": t, "v": round(env(t) * duck(t), 3)})
        last = t
    return out


def nearest(seq, t):
    return min(seq, key=lambda b: abs(b - t)) if seq else t


def near_word(wstarts, t, tol=0.25):
    """True when t sits within tol s of a spoken word's start: the beat was placed on that word, so it must not move (patch 191)."""
    return any(abs(w - t) <= tol for w in wstarts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--folder")
    ap.add_argument("--mood")
    ap.add_argument("--file")
    ap.add_argument("--pick", type=int, default=1, help="1 = best match, 2 = runner-up ...")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    P = proj_paths(a.project)
    rp = os.path.join(P["plan"], "reel.json")
    plan = load(rp)
    words = load(os.path.join(P["analysis"], "words_cut.json"))
    cuts = load(os.path.join(P["build"], "cuts.json")) if os.path.exists(os.path.join(P["build"], "cuts.json")) else {}
    D = float(cuts.get("duration") or (words[-1]["e"] + 0.6))
    # patch 191 (2026-12-02, Client A 628/629/630): the reel runs past the footage by outro_hold (build.py: D = cuts + outro_hold),
    # and beats (CTA, end card) can run to the end of it. The excerpt used to stop with the footage: a silent end hold every time.
    D_foot = D
    D = D + float(plan.get("outro_hold", 0) or 0)
    _rpj = os.path.join(P["build"], "plan_resolved.json")
    _rp = load(_rpj) if os.path.exists(_rpj) else plan
    _ends = [float(b["t"]) + float(b.get("dur", 0) or 0) for b in _rp.get("beats", []) if isinstance(b.get("t"), (int, float))]
    if _ends and max(_ends) > D + 0.05:
        D = max(_ends)
    D = round(D, 3)
    if D > D_foot + 0.05:
        print(f"   reel length {D:.2f}s = footage {D_foot:.2f}s + end hold: the music runs under the end hold too")
    mus = plan.get("music") or {}
    snd = plan.get("sound") or {}
    mood = a.mood or mus.get("mood") or STYLE_MOOD.get(plan.get("style", "A"), "energetic")

    if a.file:
        tracks = [{"path": a.file, "name": os.path.basename(a.file), "mood": mood_of(a.file) or mood}]
    else:
        lib_music = os.path.join(SKILL_DIR, "library", "music")
        folder = a.folder or mus.get("folder") or os.environ.get("LOCANDA_MUSIC")
        if not folder:
            loc = os.path.join(P["assets"], "music_library")
            folder = loc if os.path.isdir(loc) and os.listdir(loc) else lib_music
        if not os.path.isdir(folder):
            die(f"music folder not found: {folder}. Pass --folder, set music.folder in reel.json or the LOCANDA_MUSIC env var")
        tracks = list_tracks(folder)
        if not tracks:
            die(f"no audio files in {folder}. 13 of 18 reference reels (every Locanda reel) carry music: put licensed tracks in {lib_music} (any names)")
    ranked = sorted(tracks, key=lambda t: (t["mood"] != mood, t["mood"] is None, t.get("how") != "name", t["name"]))
    print(f"# MUSIC LIBRARY: {len(tracks)} tracks, wanted mood '{mood}' ({sum(1 for t in tracks if t['mood'] == mood)} match: "
          f"{sum(1 for t in tracks if t['mood'] == mood and t.get('how') == 'name')} by name, the rest by their sound)")
    for t in ranked[:6]:
        print(f"  {t['mood'] or '?':10s} ({t.get('how', 'name')}) {t['name']}")
    if ranked[0]["mood"] != mood and not a.file:
        print("! no track has that mood (by name or by sound): picking the closest one. Add tracks of that mood to the folder.")
    pick = ranked[min(a.pick, len(ranked)) - 1]
    print(f"\n-> chosen: {pick['name']}")

    bt = beats_of(pick["path"])
    beats, downs = bt["beats"], bt["downbeats"]
    print(f"   {bt['bpm']} BPM, {len(beats)} beats, {len(downs)} bars, {bt['dur']:.0f}s long")
    # start the excerpt on a downbeat (the first one >= 0 that leaves enough track), skip long silent intros
    start = 0.0
    if downs:
        cand = [d for d in downs[::4] if d + D + 0.5 <= bt["dur"]] or downs[:1]     # phrase starts (every 4 bars) that leave enough track
        if "start" in mus:
            start = float(mus["start"])
        elif len(cand) > 1:
            # the section with the most energy across the reel and no quiet first 2 s (the hook must have music under it);
            # earlier wins a near-tie, so a track that is strong from its first bar starts there
            x = decode(pick["path"], 0, min(bt["dur"], cand[-1] + D + 1))
            def rms(a_, b_):
                seg = x[int(a_ * SR):int(b_ * SR)]
                return float(np.sqrt(np.mean(seg ** 2))) if len(seg) else 0.0
            scores = [(rms(c, c + D) + 0.5 * rms(c, c + 2.0) - 0.002 * c, c) for c in cand[:24]]
            start = max(scores)[1]
        else:
            start = cand[0] if cand[0] <= 8 else 0.0
    os.makedirs(P["assets"], exist_ok=True)
    dst = os.path.join(P["assets"], "music_reel.wav")
    fade = 1.2
    loop = []
    if bt["dur"] and bt["dur"] - start < D + 0.3:
        print(f"! the track is shorter than the reel ({bt['dur'] - start:.1f}s from the start point vs {D:.1f}s): looped. A longer track sounds better.")
        loop = ["-stream_loop", "-1"]
    run([need("ffmpeg"), "-v", "error", "-y", *loop, "-ss", f"{start:.3f}", "-t", f"{D + 0.3:.3f}", "-i", pick["path"],
         "-af", f"afade=t=in:st=0:d=0.25,afade=t=out:st={max(0, D - fade):.3f}:d={fade}", "-ar", "48000", "-ac", "2", dst])
    print(f"   excerpt from {start:.2f}s, {D:.1f}s, fade-out {fade}s -> {dst}")
    ebeats = [round(b - start, 3) for b in beats if start <= b <= start + D]
    edowns = [round(b - start, 3) for b in downs if start <= b <= start + D]

    duck_db = float(mus.get("duck_db", DUCK_DB))
    duck = duck_points(words, D, {"duck_db": duck_db})
    bed_lu = float(mus.get("bed_lu", BED_LU))
    gain_db, v_lufs, m_lufs = match_gain(voice_file(P), dst, bed_lu)
    if gain_db is None:
        gain_db = float(mus.get("gain_db", -15 if not words else -20))
        print(f"   ! could not measure the loudness of the voice or the track: level stays {gain_db} dB")
    else:
        print(f"   level: voice {v_lufs:.1f} LUFS, track {m_lufs:.1f} LUFS -> {gain_db:+.1f} dB = bed {bed_lu:g} LU under the voice "
              f"({bed_lu - duck_db:g} under speech)")

    # scene windows / drop: the strongest entrance = first full motion scene or the biggest 'hit'
    rpj = os.path.join(P["build"], "plan_resolved.json")
    rplan = load(rpj) if os.path.exists(rpj) else plan
    num = lambda b: isinstance(b.get("t"), (int, float))       # no build yet: "@word" times are not resolved, skip them
    rplan = {**rplan, "beats": [b for b in rplan.get("beats", []) if num(b)]}
    scenes = sorted([b for b in rplan.get("beats", []) if b.get("type") in ("scene", "custom", "kinetic")], key=lambda b: float(b["t"]))
    events, snaps = [], []
    drop_t = None
    for b in scenes:
        t = float(b["t"])
        if float(b.get("dur", 2)) >= 2.0 and t >= 1.5:
            drop_t = t
            break
    # patch 191: a drop + riser only when the reel asks for risers. They used to be added to every reel, also when sound.risers is false
    # and the client bans subs / risers (Client A 628, 629, 630: removed by hand each time). Opt in: sound.risers true or music.drop true.
    want_drop = bool(mus.get("drop")) or (snd.get("risers") is True and snd.get("density") != "minimal")
    if drop_t is not None and not want_drop:
        print("   no drop / riser: sound.risers is off for this reel (set music.drop true to add one)")
    if drop_t is not None and ebeats and want_drop:
        bt_ = nearest(edowns or ebeats, drop_t)
        if abs(bt_ - drop_t) <= 0.35:
            drop_t = bt_
        events.append({"t": round(drop_t, 3), "role": "drop", "why": "first full motion scene: low drop on the bar", "gain_db": -12})
        events.append({"t": round(drop_t, 3), "role": "riser", "why": "riser peaks on the drop (2 s pre-roll baked in sound.py)", "gain_db": -20})
    wstarts = [float(w["s"]) for w in words if isinstance(w, dict) and isinstance(w.get("s"), (int, float))]
    for i, b in enumerate(rplan.get("beats", [])):
        t = float(b["t"])
        nb = nearest(ebeats, t)
        d = nb - t
        anchored = isinstance(plan.get("beats", [{}] * (i + 1))[i].get("t", 0), str) if i < len(plan.get("beats", [])) else False
        anchored = anchored or near_word(wstarts, t)
        snaps.append({"i": i, "type": b.get("type"), "t": round(t, 3), "beat": round(nb, 3), "delta_ms": int(round(d * 1000)), "anchored": anchored})

    mplan = {"track": pick["name"], "src": pick["path"], "mood": mood, "bpm": bt["bpm"], "start": round(start, 3), "file": "04_assets/music_reel.wav",
             "beats": ebeats, "downbeats": edowns, "duck_db": duck_db, "duck": duck, "events": events, "snaps": snaps, "D": D,
             "gain_db": gain_db, "bed_lu": bed_lu, "voice_lufs": v_lufs, "music_lufs": m_lufs}
    save(mplan, os.path.join(P["build"], "music_plan.json"))

    # -- the editable table
    L = ["# Sound table (edit the values, then tell Claude what to change)", "",
         f"**Track:** {pick['name']}  |  **mood:** {mood}  |  **BPM:** {bt['bpm']}  |  **excerpt from:** {start:.1f}s  |  **level:** bed {bed_lu:g} LU under the voice ({gain_db:+.1f} dB)  |  **ducking under speech:** -{duck_db:g} dB",
         "", "## Events (drops and risers)", "", "| t (s) | role | gain dB | why |", "|---|---|---|---|"]
    L += [f"| {e['t']:.2f} | {e['role']} | {e['gain_db']} | {e['why']} |" for e in events] or ["| - | - | - | no full motion scene: no drop |"]
    L += ["", "## Scene starts vs the beat (snap only the ones that are not tied to a spoken word)", "",
          "| beat # | type | t | nearest beat | delta ms | tied to a word | suggestion |", "|---|---|---|---|---|---|---|"]
    for s in snaps:
        sug = "snap" if (not s["anchored"] and 0 < abs(s["delta_ms"]) <= 150) else ("ok" if abs(s["delta_ms"]) <= 60 else "keep (speech leads)")
        L.append(f"| {s['i']} | {s['type']} | {s['t']:.2f} | {s['beat']:.2f} | {s['delta_ms']:+d} | {'yes' if s['anchored'] else 'no'} | {sug} |")
    L += ["", "## Ducking", f"Music sits {duck_db:g} dB lower while anyone speaks (attack 0.12 s, release 0.5 s), and comes back up between phrases and under full scenes. "
          "build.py drops it out for 0.3 s before the first hero hit after 2 s, then at most one hero hit every 12 s (reel.json music.stops: false or a list of times).",
          "", "## Other candidates (say `--pick 2` to try the runner-up)", ""]
    L += [f"- {t['name']} ({t['mood'] or 'mood unknown'})" for t in ranked[:5] if t is not pick]
    tp = os.path.join(P["plan"], "sound_table.md")
    os.makedirs(P["plan"], exist_ok=True)
    open(tp, "w", encoding="utf-8").write("\n".join(L) + "\n")
    print(f"   {len(ebeats)} beats in the reel, {len(events)} drop/riser events, {sum(1 for s in snaps if s['delta_ms'] and abs(s['delta_ms']) <= 150 and not s['anchored'])} snappable scene starts")
    print(f"-> {tp}")

    if a.apply:
        no_voice = not words      # a music-only reel: the music IS the sound track (not a bed under a voice), nothing to duck under
        mus_new = {**mus, "src": "04_assets/music_reel.wav", "mood": mood, "gain_db": -15 if no_voice else gain_db, "bed_lu": bed_lu,
                   "duck": not no_voice, "duck_db": duck_db,
                   "prepared": True, "track": pick["name"]}
        plan["music"] = mus_new
        sfx = [x for x in plan.get("sfx", []) if isinstance(x, dict) and x.get("by") != "music.py"]
        for e in events:
            sfx.append({"t": e["t"], "id": e["role"], "by": "music.py"})
        plan["sfx"] = sfx
        # patch 191: scene starts are timed to his words (Ziad: «time everything by the words»). Snapping them to the beat pulled
        # object scenes off the word that names them (628, 630). Now: a talk reel never snaps unless music.snap is true, and even
        # then a start within 0.25 s of a spoken word stays where it is.
        do_snap = bool(mus.get("snap")) or no_voice
        n = 0
        if do_snap:
            for b in plan.get("beats", []):
                if isinstance(b.get("t"), (int, float)) and float(b["t"]) >= 0.5 and not near_word(wstarts, float(b["t"])):
                    nb = nearest(ebeats, float(b["t"]))
                    if 0 < abs(nb - float(b["t"])) <= 0.15:
                        b["t"] = round(nb, 3)
                        n += 1
        save(plan, rp)
        how = f"{n} scene start(s) snapped to the beat" if do_snap else "scene starts left on the words (music.snap true to snap free ones)"
        print(f"applied: music block written to reel.json, {how}. Run build.py.")
    else:
        print("(dry run: reel.json untouched; add --apply to use it)")


if __name__ == "__main__":
    main()
