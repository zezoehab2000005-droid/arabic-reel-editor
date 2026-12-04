#!/usr/bin/env python3
"""Import Ziad's own sound packs into the SFX library (same roles as the synth kit).

    python sfx_import.py <folder> [--dry-run] [--max-len 3.5]

Scans wav/mp3/flac/ogg/m4a files (sub-folders too), guesses the role from the file and folder name,
trims leading silence, caps the length, normalises the peak to -3 dBFS, converts to 48 kHz stereo wav,
copies into library/sfx/ as imp-<role>-<n>.wav and adds them to manifest.json. sound.py then rotates
between synth and imported variants. Files whose role cannot be guessed are listed, not imported:
rename them with the role in the name (whoosh_big.wav) or pass --role <role> for the whole folder.
Only import sounds you are licensed to use in client work.
"""
import argparse
import json
import os
import re

from _common import SKILL_DIR, die, need, probe, run

LIB = os.path.join(SKILL_DIR, "library", "sfx")
ROLES = [  # (role, keywords in the file or folder name); first match wins, so put specific ones first
    ("riser", ["riser", "rise", "build", "uplift", "tension"]),
    ("swell", ["swell", "reverse", "reversed", "rev "]),
    ("glitch", ["glitch", "digital", "data", "static", "distort"]),
    ("stamp", ["stamp", "seal"]),
    ("shutter", ["shutter", "camera", "photo"]),
    ("paper", ["paper", "page", "cloth", "fabric", "flip"]),
    ("scribble", ["scribble", "pencil", "marker", "draw", "write", "sketch"]),
    ("sparkle", ["sparkle", "shimmer", "magic", "twinkle", "glitter"]),
    ("sub", ["sub", "boom", "808", "bass drop"]),
    ("impact", ["impact", "hit", "slam", "cinematic", "smash", "punch", "explosion"]),
    ("thud", ["thud", "thump", "drop", "bump"]),
    ("whoosh", ["whoosh", "swoosh", "transition", "sweep", "fly", "air"]),
    ("swish", ["swish", "swipe", "slide", "zip", "flick"]),
    ("pop", ["pop", "bubble", "blip", "bloop", "boing"]),
    ("click", ["click", "mouse", "button", "switch"]),
    ("tick", ["tick", "type", "typing", "key", "tap"]),
    ("ui", ["ui", "ding", "bell", "notification", "notify", "chime", "success", "alert", "ping"]),
]
EXT = (".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aiff")


# patch 138 (Ziad 2026-11-06: «المهم انك تستخدم الاصوات صح»): every imported sound is MEASURED, not trusted by its file name.
HIT_ROLES = ("impact", "sub", "thud", "drop", "pop", "click", "stamp", "shutter")   # roles that must be ONE hit
SHORT_MAX, LONG_MIN = 0.45, 0.80      # a "whoosh" shorter than 0.45 s plays as a swish, a "swish" longer than 0.8 s as a whoosh


def measure(path):
    """Shape of one sound file: eff (s above -30 dB of its peak), hits (separate attacks), bright (spectral centroid Hz),
    low (share of energy under 150 Hz). Used by sound.py to pick the variant that fits the moment."""
    import subprocess
    import numpy as np
    raw = subprocess.run([need("ffmpeg"), "-v", "error", "-i", path, "-ac", "1", "-ar", "48000", "-f", "f32le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, np.float32)
    w = 480
    n = len(x) // w
    if n < 2:
        return {"eff": 0.0, "hits": 0, "bright": 0, "low": 0.0}
    env = np.sqrt((x[:n * w].reshape(n, w) ** 2).mean(1) + 1e-12)
    db = 20 * np.log10(env / env.max())
    above = np.where(db > -30)[0]
    on = []
    for i in range(3, n):       # an attack: > 12 dB rise within 30 ms, above -20 dB, >= 120 ms after the last one
        if db[i] > -20 and db[i] - db[i - 3:i].min() > 12 and (not on or i - on[-1] >= 12):
            on.append(i)
    X = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    f = np.fft.rfftfreq(len(x), 1 / 48000)
    return {"eff": round((above[-1] - above[0] + 1) * 0.01, 2) if len(above) else 0.0, "hits": len(on),
            "bright": int((X * f).sum() / (X.sum() + 1e-9)), "low": round(float((X[f < 150] ** 2).sum() / ((X ** 2).sum() + 1e-9)), 2)}


def tag(ent, ms):
    """Store the measures, fix a role the sound does not behave like, and keep messy files out of automatic use."""
    ent.update(ms)
    notes = []
    role = ent["role"]
    if role == "whoosh" and ms["eff"] < SHORT_MAX:
        ent["role"] = "swish"; notes.append(f"whoosh -> swish ({ms['eff']} s)")
    elif role == "riser" and ms["eff"] < 0.6:
        ent["role"] = "swish"; notes.append(f"riser -> swish ({ms['eff']} s: too short to build)")
    elif role == "swish" and ms["eff"] > LONG_MIN:
        ent["role"] = "whoosh"; notes.append(f"swish -> whoosh ({ms['eff']} s)")
    if ent["role"] in HIT_ROLES and ms["hits"] >= 3:
        ent["auto"] = False; notes.append(f"{ms['hits']} attacks: not one hit")
    elif ent["role"] in ("whoosh", "swish", "riser") and ms["hits"] >= 2:
        ent["auto"] = False; notes.append(f"{ms['hits']} attacks inside a move sound")
    elif ent["role"] == "glitch" and ms["eff"] > 1.5:
        ent["auto"] = False; notes.append(f"{ms['eff']} s glitch: a cut-down pack")
    ent["weight"] = "heavy" if ms["low"] >= 0.9 and ms["eff"] >= 0.5 else "light"
    if notes:
        ent["tag_note"] = "; ".join(notes)
    return notes


def guess(path):
    name = path.lower().replace("_", " ").replace("-", " ")
    for role, keys in ROLES:
        if any(re.search(r"(^|[^a-z])" + re.escape(k), name) for k in keys):
            return role
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--role", default=None, help="force one role for every file")
    ap.add_argument("--max-len", type=float, default=3.5)
    ap.add_argument("--retag", action="store_true", help="measure every sound already in library/sfx (folder ignored)")
    a = ap.parse_args()
    if a.retag:
        manp = os.path.join(LIB, "manifest.json")
        man = json.load(open(manp, encoding="utf-8"))
        for k, ent in man.items():
            if "synth" in str(ent.get("source", "")) or not os.path.exists(os.path.join(LIB, ent["file"])):
                continue
            ent["role"] = ent.get("role_import", ent["role"])      # re-measure from the role it was imported as
            ent["role_import"] = ent["role"]
            for f_ in ("auto", "tag_note", "weight"):
                ent.pop(f_, None)
            notes = tag(ent, measure(os.path.join(LIB, ent["file"])))
            print(f"{k:16s} {ent['role']:7s} {ent['weight']:5s} eff {ent['eff']:4.2f} hits {ent['hits']} "
                  f"{'(not automatic) ' if ent.get('auto') is False else ''}{'; '.join(notes)}")
        json.dump(man, open(manp, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        return
    if not os.path.isdir(a.folder):
        die(f"folder not found: {a.folder}")
    ff = need("ffmpeg")
    manp = os.path.join(LIB, "manifest.json")
    man = json.load(open(manp, encoding="utf-8")) if os.path.exists(manp) else {}
    counts, skipped, done = {}, [], 0
    for k in man:  # continue numbering after earlier imports (never overwrite a previous pack)
        m_ = re.match(r"imp-([a-z]+)-(\d+)$", k)
        if m_:
            counts[m_.group(1)] = max(counts.get(m_.group(1), 0), int(m_.group(2)))
    start = dict(counts)
    files = sorted(os.path.join(dp, f) for dp, _, fs in os.walk(a.folder) for f in fs if f.lower().endswith(EXT))
    for p in files:
        role = a.role or guess(os.path.relpath(p, a.folder))
        if not role:
            skipped.append(p)
            continue
        counts[role] = counts.get(role, 0) + 1
        idn = f"imp-{role}-{counts[role]}"
        if a.dry_run:
            print(f"{role:9s} <- {os.path.relpath(p, a.folder)}")
            continue
        out = os.path.join(LIB, idn + ".wav")
        try:
            dur = float(probe(p)["format"]["duration"])
        except Exception:
            skipped.append(p)
            continue
        d = min(dur, a.max_len)
        af = ("silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.02,"
              f"atrim=0:{d},afade=t=out:st={max(0, d - 0.05)}:d=0.05,loudnorm=I=-20:TP=-3:LRA=7")
        run([ff, "-v", "error", "-y", "-i", p, "-af", af, "-ar", "48000", "-ac", "2", out])
        from sfx_kit import peak_time
        man[idn] = {"file": idn + ".wav", "role": role, "dur": round(d, 3), "trim_db": 0, "peak": peak_time(out),
                    "source": "import: " + os.path.basename(p), "license": "user-supplied", "role_import": role}
        for n_ in tag(man[idn], measure(out)):
            print(f"  {idn}: {n_}")
        done += 1
    if not a.dry_run:
        json.dump(man, open(manp, "w", encoding="utf-8"), indent=1)
    new = {r: n - start.get(r, 0) for r, n in counts.items() if n - start.get(r, 0) > 0}
    print(f"{'would import' if a.dry_run else 'imported'} {sum(new.values()) if a.dry_run else done} sounds "
          f"({', '.join(f'{r} x{n}' for r, n in sorted(new.items())) or 'none'})")
    if skipped:
        print(f"skipped {len(skipped)} (role not recognised; rename with the role in the name, or use --role):")
        print("\n".join("  " + os.path.relpath(s, a.folder) for s in skipped[:30]))


if __name__ == "__main__":
    main()
