#!/usr/bin/env python3
"""Build the SFX kit (~120 sounds, synthesised with ffmpeg: royalty-free by construction).

    python sfx_kit.py            # writes library/sfx/*.wav + manifest.json

Roles (build.py / sound.py pick a VARIANT of a role, so the same sound never repeats back to back):
whoosh (big moves, transitions) . swish (small moves) . pop . thud . impact . tick . click . ui (bells,
notifications) . riser . swell (reverse hit) . glitch . paper . stamp . sparkle . shutter . scribble . sub
These are clean synthetic sounds ("felt, not heard"). For a richer sound, import Ziad's own licensed
packs with `python sfx_import.py <folder>`: they are added to the same roles.
"""
import json
import sys
import os
import re

from _common import SKILL_DIR, need, run

LIB = os.path.join(SKILL_DIR, "library", "sfx")
SR = 48000


def _sparkle():
    tones = [(0.0, 5200), (0.09, 6900), (0.17, 4400), (0.3, 8200), (0.42, 6100), (0.55, 7600)]
    return "+".join(f"0.5*sin(2*PI*{f}*t)*exp(-(t-{s})*38)*gte(t,{s})" for s, f in tones)


N = "(random(0)*2-1)"
KIT = {
    # id: (duration, aevalsrc expression, extra filter, role)
    "whoosh": (0.55, f"{N}*sin(PI*t/0.55)^2", "highpass=f=500,lowpass=f=5200,bandreject=f=900:width_type=o:w=1", "whoosh"),
    "whoosh-b": (0.75, f"{N}*pow(sin(PI*pow(t/0.75,0.8)),2)", "highpass=f=300,lowpass=f=3600", "whoosh"),
    "whoosh-c": (0.4, f"{N}*pow(sin(PI*t/0.4),1.5)", "highpass=f=900,lowpass=f=9000", "whoosh"),
    "whoosh-d": (0.9, f"{N}*pow(sin(PI*t/0.9),3)", "highpass=f=120,lowpass=f=2600", "whoosh"),
    "swish-soft": (0.35, f"{N}*sin(PI*t/0.35)^3", "highpass=f=1500,lowpass=f=7000", "swish"),
    "swish-a": (0.22, f"{N}*pow(sin(PI*t/0.22),2)", "highpass=f=2500,lowpass=f=9000", "swish"),
    "swish-b": (0.3, f"{N}*pow(sin(PI*pow(t/0.3,0.7)),3)", "highpass=f=1800,lowpass=f=8000", "swish"),
    "swish-c": (0.18, f"{N}*sin(PI*t/0.18)", "highpass=f=3200,lowpass=f=12000", "swish"),
    "pop": (0.14, "sin(2*PI*(380+1800*exp(-t*38))*t)*exp(-t*26)", "highpass=f=180", "pop"),
    "pop-b": (0.11, "sin(2*PI*(520+2200*exp(-t*45))*t)*exp(-t*34)", "highpass=f=250", "pop"),
    "pop-c": (0.18, "sin(2*PI*(200+700*exp(-t*28))*t)*exp(-t*20)", "highpass=f=120", "pop"),
    "thud": (0.5, "sin(2*PI*(58+40*exp(-t*22))*t)*exp(-t*9)", "lowpass=f=500", "thud"),
    "thud-b": (0.35, f"0.9*sin(2*PI*(80+60*exp(-t*30))*t)*exp(-t*14)+0.15*{N}*exp(-t*60)", "lowpass=f=900", "thud"),
    "impact": (0.9, f"0.9*sin(2*PI*(48+90*exp(-t*18))*t)*exp(-t*5.5)+0.25*{N}*exp(-t*40)", "lowpass=f=4000", "impact"),
    "impact-b": (1.3, f"0.9*sin(2*PI*(38+70*exp(-t*14))*t)*exp(-t*3.6)+0.2*{N}*exp(-t*22)", "lowpass=f=2500", "impact"),
    "impact-c": (0.3, f"0.9*sin(2*PI*(90+120*exp(-t*40))*t)*exp(-t*16)+0.5*{N}*exp(-t*70)", "lowpass=f=5000", "impact"),
    "tick": (0.05, "sin(2*PI*2600*t)*exp(-t*260)", "highpass=f=800", "tick"),
    "tick-b": (0.04, "sin(2*PI*3400*t)*exp(-t*300)", "highpass=f=1200", "tick"),
    "tick-c": (0.05, f"sin(2*PI*1700*t)*exp(-t*220)+0.3*{N}*exp(-t*400)", "highpass=f=600", "tick"),
    "click": (0.03, f"{N}*exp(-t*500)", "highpass=f=2500", "click"),
    "ui": (0.16, "0.8*sin(2*PI*1320*t)*exp(-t*55)+0.6*sin(2*PI*1980*(t-0.06))*exp(-(t-0.06)*55)*gte(t,0.06)", "", "ui"),
    "ui-ding": (0.55, "0.7*sin(2*PI*1760*t)*exp(-t*9)+0.4*sin(2*PI*2637*t)*exp(-t*12)", "", "ui"),
    "ui-notify": (0.4, "0.7*sin(2*PI*988*t)*exp(-t*20)+0.7*sin(2*PI*1319*(t-0.1))*exp(-(t-0.1)*14)*gte(t,0.1)", "", "ui"),
    "ui-chime": (0.9, "0.5*sin(2*PI*1318*t)*exp(-t*6)+0.4*sin(2*PI*1975*t)*exp(-t*7)+0.3*sin(2*PI*2637*t)*exp(-t*9)", "", "ui"),
    "riser": (1.2, f"{N}*(t/1.2)^2", "highpass=f=700,lowpass=f=8000", "riser"),
    "riser-b": (2.0, f"({N}*0.6+0.5*sin(2*PI*(200+900*pow(t/2,2))*t))*pow(t/2,2)", "highpass=f=300,lowpass=f=9000", "riser"),
    "swell": (1.0, f"0.9*sin(2*PI*(30+120*t)*t)*pow(t,3)+0.3*{N}*pow(t,4)", "lowpass=f=3000", "swell"),
    "glitch": (0.28, f"{N}*gte(sin(2*PI*55*t),0)*gte(sin(2*PI*13*t),-0.2)*exp(-t*6)", "acrusher=bits=6:mix=0.6,highpass=f=400", "glitch"),
    "paper": (0.45, f"{N}*pow(sin(PI*t/0.45),2)*(0.5+0.5*gte(random(1),0.55))", "highpass=f=2500,lowpass=f=8500", "paper"),
    "stamp": (0.45, f"0.9*sin(2*PI*(70+90*exp(-t*35))*t)*exp(-t*12)+0.6*{N}*exp(-t*90)", "lowpass=f=4500", "stamp"),
    "sparkle": (0.7, _sparkle(), "highpass=f=2500", "sparkle"),
    "shutter": (0.2, f"{N}*(exp(-t*140)+0.8*exp(-(t-0.07)*160)*gte(t,0.07))", "highpass=f=900,lowpass=f=7000", "shutter"),
    "scribble": (0.5, f"{N}*pow(sin(PI*t/0.5),1.2)*(0.6+0.4*sin(2*PI*22*t))", "highpass=f=3000,lowpass=f=7500", "scribble"),
    "sub": (0.6, "0.9*sin(2*PI*46*t)*exp(-t*4)", "lowpass=f=200", "sub"),
}


# ---------------------------------------------------------------- v0.5: parametric families (~120 sounds)
def _fam():
    """Generated variants. Every id is deterministic: same code -> same wav."""
    out = {}
    L = "abcdefghijklmnopqrstuvwxyz"
    # whoosh: (dur, skew, power, hp, lp, tone sweep)
    for i, (d, sk, p, hp, lp, tn) in enumerate([
            (0.5, 1.0, 2, 400, 6000, 0), (0.65, 0.85, 2, 250, 4200, 0), (0.35, 1.0, 1.5, 700, 9500, 0), (0.8, 0.75, 3, 150, 3000, 0),
            (0.45, 1.2, 2, 500, 7000, 1), (0.6, 0.9, 2.5, 300, 5000, 1), (1.0, 0.7, 3, 100, 2400, 0), (0.3, 1.0, 1, 900, 12000, 0)]):
        e = f"{N}*pow(sin(PI*pow(t/{d},{sk})),{p})"
        if tn:
            e = f"({e})*0.85+0.25*sin(2*PI*(180+900*t/{d})*t)*pow(sin(PI*t/{d}),2)"
        out[f"whoosh-{L[4 + i]}"] = (d, e, f"highpass=f={hp},lowpass=f={lp}", "whoosh")
    # swish
    for i, (d, p, hp, lp) in enumerate([(0.25, 2, 2000, 8500), (0.16, 1.5, 3500, 12000), (0.4, 3, 1200, 6000), (0.2, 2.5, 2800, 10000),
                                        (0.28, 1, 2200, 9000), (0.14, 2, 4200, 13000)]):
        out[f"swish-{L[3 + i]}"] = (d, f"{N}*pow(sin(PI*t/{d}),{p})", f"highpass=f={hp},lowpass=f={lp}", "swish")
    # pop (pitch-drop bubbles)
    for i, (f0, f1, k, dec, hp) in enumerate([(300, 1500, 32, 24, 150), (450, 2600, 50, 30, 220), (240, 900, 24, 18, 100), (600, 3000, 55, 40, 300),
                                              (350, 1200, 30, 22, 140), (700, 2000, 45, 36, 260)]):
        d = round(3.2 / dec, 2)
        out[f"pop-{L[3 + i]}"] = (max(d, 0.09), f"sin(2*PI*({f0}+{f1}*exp(-t*{k}))*t)*exp(-t*{dec})", f"highpass=f={hp}", "pop")
    # thud / impact
    for i, (f0, f1, k, dec, ln) in enumerate([(50, 60, 18, 8, 450), (70, 90, 26, 11, 700), (44, 50, 12, 6, 350)]):
        out[f"thud-{L[2 + i]}"] = (0.55, f"sin(2*PI*({f0}+{f1}*exp(-t*{k}))*t)*exp(-t*{dec})", f"lowpass=f={ln}", "thud")
    for i, (f0, f1, k, dec, nz, ln, d) in enumerate([(42, 100, 20, 5, 0.3, 3500, 1.0), (55, 80, 30, 7, 0.4, 6000, 0.7), (35, 120, 12, 3.2, 0.2, 2200, 1.6),
                                                      (65, 140, 35, 9, 0.6, 8000, 0.5), (45, 60, 15, 4.5, 0.25, 3000, 1.1)]):
        out[f"impact-{L[3 + i]}"] = (d, f"0.9*sin(2*PI*({f0}+{f1}*exp(-t*{k}))*t)*exp(-t*{dec})+{nz}*{N}*exp(-t*45)", f"lowpass=f={ln}", "impact")
    # tick / click
    for i, (f, dec, nz) in enumerate([(2100, 220, 0), (3000, 280, 0.2), (1400, 200, 0), (3800, 320, 0.1), (2500, 240, 0.4)]):
        out[f"tick-{L[3 + i]}"] = (0.05, f"sin(2*PI*{f}*t)*exp(-t*{dec})+{nz}*{N}*exp(-t*450)", "highpass=f=700", "tick")
    for i, (hp, dec) in enumerate([(1800, 420), (3200, 600), (1200, 350), (4500, 700), (2200, 480)]):
        out[f"click-{L[1 + i]}"] = (0.03, f"{N}*exp(-t*{dec})", f"highpass=f={hp}", "click")
    # ui: two/three note bells
    scales = [(1046, 1568), (880, 1320, 1760), (1174, 1568, 2349), (784, 1175), (1318, 1760, 2093), (988, 1480), (1568, 2093), (659, 988, 1318)]
    for i, nt in enumerate(scales):
        step = 0.07 + 0.02 * (i % 3)
        e = "+".join(f"0.6*sin(2*PI*{f}*(t-{j * step:.2f}))*exp(-(t-{j * step:.2f})*{14 + 3 * (i % 4)})*gte(t,{j * step:.2f})" for j, f in enumerate(nt))
        out[f"ui-{L[4 + i]}"] = (0.45 + step * len(nt), e, "", "ui")
    # riser
    for i, (d, lo, hi, tn) in enumerate([(1.5, 500, 8000, 0), (2.0, 250, 9000, 1), (1.0, 900, 10000, 0), (2.5, 200, 7000, 1), (1.8, 400, 9500, 1)]):
        e = f"{N}*pow(t/{d},2)" if not tn else f"({N}*0.55+0.5*sin(2*PI*(160+1100*pow(t/{d},2))*t))*pow(t/{d},2)"
        out[f"riser-{L[2 + i]}"] = (d, e, f"highpass=f={lo},lowpass=f={hi}", "riser")
    for i, (d, f0, f1) in enumerate([(0.8, 28, 110), (1.3, 32, 150), (0.6, 40, 200)]):
        out[f"swell-{L[1 + i]}"] = (d, f"0.9*sin(2*PI*({f0}+{f1}*t)*t)*pow(t/{d},3)+0.3*{N}*pow(t/{d},4)", "lowpass=f=3000", "swell")
    # glitch
    for i, (a, b, bits) in enumerate([(70, 17, 5), (40, 9, 7), (90, 23, 4), (55, 31, 6), (120, 11, 5)]):
        out[f"glitch-{L[1 + i]}"] = (0.26, f"{N}*gte(sin(2*PI*{a}*t),0)*gte(sin(2*PI*{b}*t),-0.2)*exp(-t*5)", f"acrusher=bits={bits}:mix=0.6,highpass=f=350", "glitch")
    for i, (d, hp, lp) in enumerate([(0.35, 2000, 8000), (0.55, 3000, 9500), (0.25, 1500, 7000), (0.4, 2500, 8800)]):
        out[f"paper-{L[1 + i]}"] = (d, f"{N}*pow(sin(PI*t/{d}),2)*(0.5+0.5*gte(random({i + 2}),0.5))", f"highpass=f={hp},lowpass=f={lp}", "paper")
    for i, (f0, f1, dec) in enumerate([(60, 100, 10), (90, 70, 14), (50, 120, 8)]):
        out[f"stamp-{L[1 + i]}"] = (0.42, f"0.9*sin(2*PI*({f0}+{f1}*exp(-t*35))*t)*exp(-t*{dec})+0.6*{N}*exp(-t*100)", "lowpass=f=4000", "stamp")
    for i, tones in enumerate([[(0, 4800), (0.1, 6200), (0.2, 7800)], [(0, 6000), (0.07, 4500), (0.14, 8000), (0.25, 5200)],
                               [(0, 3900), (0.12, 5900), (0.24, 7900), (0.36, 9100)], [(0, 7000), (0.05, 8800), (0.1, 6500)]]):
        e = "+".join(f"0.5*sin(2*PI*{f}*t)*exp(-(t-{s})*32)*gte(t,{s})" for s, f in tones)
        out[f"sparkle-{L[1 + i]}"] = (0.6, e, "highpass=f=2500", "sparkle")
    for i, gap in enumerate([0.05, 0.09]):
        out[f"shutter-{L[1 + i]}"] = (0.22, f"{N}*(exp(-t*150)+0.8*exp(-(t-{gap})*170)*gte(t,{gap}))", "highpass=f=800,lowpass=f=7500", "shutter")
    for i, (r, hp) in enumerate([(16, 2500), (30, 3500), (9, 2000)]):
        out[f"scribble-{L[1 + i]}"] = (0.45, f"{N}*pow(sin(PI*t/0.45),1.2)*(0.6+0.4*sin(2*PI*{r}*t))", f"highpass=f={hp},lowpass=f=8000", "scribble")
    for i, (f, dec) in enumerate([(40, 3.2), (55, 5), (32, 2.4)]):
        out[f"sub-{L[1 + i]}"] = (0.7, f"0.9*sin(2*PI*{f}*t)*exp(-t*{dec})", "lowpass=f=180", "sub")
    # NEW roles
    for i, (f0, f1, d) in enumerate([(70, 10, 1.4), (55, 8, 1.8), (85, 14, 1.1)]):  # bass drop: pitch falls, tail rings
        out[f"drop-{L[i]}"] = (d, f"0.95*sin(2*PI*({f1}+{f0}*exp(-t*3.2))*t)*exp(-t*1.4)", "lowpass=f=260", "drop")
    for i, (f0, f1, dec) in enumerate([(3200, 300, 12), (2400, 200, 9), (4500, 500, 16), (1800, 120, 7)]):  # zap / laser
        out[f"zap-{L[i]}"] = (0.3, f"0.7*sin(2*PI*({f1}+{f0}*exp(-t*{dec}))*t)*exp(-t*7)", "highpass=f=250", "zap")
    for i, (d, lo) in enumerate([(0.5, 300), (0.75, 200), (0.35, 500)]):  # rewind: noise + falling tone
        out[f"rewind-{L[i]}"] = (d, f"({N}*0.4+0.5*sin(2*PI*(1800-1500*t/{d})*t))*pow(sin(PI*t/{d}),0.6)", f"highpass=f={lo},lowpass=f=6000,tremolo=f=28:d=0.6", "rewind")
    return out


def peak_time(path):
    """Seconds from the file start to its loudest smoothed point (the moment that must land on the cue)."""
    import wave
    import numpy as np
    with wave.open(path) as w:
        n, ch, sw, sr = w.getnframes(), w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(n)
    a = np.frombuffer(raw, dtype={1: np.int8, 2: np.int16, 4: np.int32}[sw]).astype(float)
    a = np.abs(a.reshape(-1, ch).mean(axis=1))
    k = max(1, int(sr * 0.006))
    env = np.convolve(a, np.ones(k) / k, mode="same")
    return round(float(np.argmax(env)) / sr, 3)


def render_one(ff, k, d, expr, filt):
    tmp = os.path.join(LIB, f"_{k}.wav")
    out = os.path.join(LIB, f"{k}.wav")
    chain = f"aevalsrc='{expr}':s={SR}:d={d}" + (f",{filt}" if filt else "")
    run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", chain, "-ac", "2", tmp])
    r = run([ff, "-hide_banner", "-i", tmp, "-af", "volumedetect", "-f", "null", "-"], capture=True, check=False)
    pk = float((re.findall(r"max_volume: (-?[\d.]+) dB", r.stderr) or ["0"])[0])
    run([ff, "-v", "error", "-y", "-i", tmp, "-af", f"volume={-3 - pk}dB,afade=t=out:st={max(0, d - 0.02)}:d=0.02", out])
    os.remove(tmp)
    return k, peak_time(out)


def main():
    # retired 2026-11-02 (Ziad: «الساوند ديزاين وحش جدا في التول خليه يتشال اي اصوات ai»): the generated kit is out of library/sfx
    # (library/sfx/_synth_retired_20261102) and sound.py never plays a synth entry. peak_time() above is still used by the importers.
    if "--i-know-synth-is-retired" not in sys.argv:
        raise SystemExit("sfx_kit.py is retired: the reels use recorded sounds only. Add real ones with sfx_import.py <folder> --role <role>")
    from concurrent.futures import ThreadPoolExecutor
    os.makedirs(LIB, exist_ok=True)
    ff = need("ffmpeg")
    man = {}
    old = os.path.join(LIB, "manifest.json")
    if os.path.exists(old):  # keep imported (non-synth) entries
        try:
            man = {k: v for k, v in json.load(open(old, encoding="utf-8")).items() if not str(v.get("source", "")).startswith("synth")}
        except Exception:
            man = {}
    allk = {**KIT, **_fam()}
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(render_one, ff, k, d, expr, filt) for k, (d, expr, filt, role) in allk.items()]
        peaks = dict(f.result() for f in futs)
    roles = {}
    for k, (d, expr, filt, role) in allk.items():
        man[k] = {"file": f"{k}.wav", "role": role, "dur": d, "trim_db": 0, "peak": peaks[k], "source": "synth (sfx_kit.py)", "license": "own"}
        roles[role] = roles.get(role, 0) + 1
    with open(old, "w", encoding="utf-8") as f:
        json.dump(man, f, indent=1)
    print(f"-> {old}  ({len(man)} sounds)  " + " ".join(f"{r}x{n}" for r, n in sorted(roles.items())))


if __name__ == "__main__":
    main()
