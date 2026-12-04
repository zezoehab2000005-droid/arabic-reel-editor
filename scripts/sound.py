"""Sound design planner (v1.0, 2026-10-06): turns the visual events of a reel into an SFX track that is shaped and levelled
the way Ziad's reference reels are (measured on 18 references with stems separated: references/sound-design.md,
_audit/sound-2026-10-06.md).

What the references do, in numbers:
  - MUSIC under the voice in 13 of 18, every Locanda reel among them (bed median 15 LU under the voice, ducked only 0-3 dB); the
    3 short motion pieces without music are scored with dense SFX instead. This module cannot add music; it warns loudly when the
    reel has none (music.py places it).
  - SFX are SHORT and PUNCHY: 0.1-0.35 s within 20 dB of their peak, attack < 0.1 s; whoosh pre-roll ~0.2 s, risers 1-2.5 s.
    (v0.9 played 2-3.5 s files whole: a glitch peaked 3 s after its flash, four whooshes overlapped for 3 s.)
  - a clear LEVEL HIERARCHY: about one strong hit every 3 s at voice level (50 ms peak -3..+3 dB vs the voice), the rest 8-15 dB under.
    (v0.9 had no event within 7 dB of the voice; swishes and sparkles sat 20-30 dB under it = inaudible.)
  - a quarter of the events are BRIGHT (clicks, snaps, air whooshes), half are low thumps; tonal pops are only ~5% of events.
    (v0.9: 11 tonal pops were the loudest thing in the reel, and no bright transient at all.)
  - the sound lands ON the cut (median -10 ms), whoosh peaks on the cut.

This module:
  1. collects every visible event (scene entrances, items, transitions, counters, manual sfx). seam swishes / fill ticks / auto risers stay
     OFF by default (Ziad's rule 1: every sound has something visible behind it)
  2. picks real variants per role (manifest "auto": false = only by id); item pops alternate bright clicks and tonal pops (pop_click)
  3. SHAPES every clip: only a window around the file's peak plays (role pre-roll and tail limits, SHAPE) with fades: no 3 s tails
  4. sets every LEVEL by measurement: the baked clip's 50 ms peak lands at its tier target relative to the measured voice
     (LEVELS: hero 0, hit -3, move -7, detail -11..-14 dB), adds a sub under the hero moments and clears other tails just before them
  5. aligns: whoosh / riser / swell peak on the cue, hits land lead_frames (default 1) after the picture
  6. (the generated drone / air beds were removed 2026-11-02: recorded sounds only, the synth kit never plays)

Configure per reel in reel.json ("sound") or per style in styles/*.json ("sound"):
  {"density": "rich|normal|minimal|<n>", "levels": {"hero": 0, "t1": -3, "t2": -7, "t3": -11, "layer": -6}, "role_db": {"pop": -2},
   "hero_gap": 3.5,
   "pop_click": true, "layers": true, "lead_frames": 1, "pan": true, "pitch_jitter": 0.06, "master_db": 0,
   "bed": "none|drone", "bed_gain_db": -40, "fill": false, "seam_swish": false, "risers": false,
   "sfx_mode": "all|hero"}
"sfx_mode": "hero" (patch 129; the DEFAULT since patch 136, every pace; reel.json "sound" or the client's style.json "sound"):
only the HERO moments sound (cuts into a full scene, the hook hit, big manual hits, hero_gap 5 s apart unless set), plus
entries of reel.json's own "sfx" list marked "hero": true or "keep": true (patch 136: the rest of that list is dropped too), beats
marked "hero": true or "sfx": true, and transitions with their own "sfx"; every other sound is dropped. "sfx_mode": "all" = the old full design (every beat sounds), per reel only.
"""
import json
import os
import re
import subprocess
import wave

from _common import need, run
from _hf import db

DENSITY = {"minimal": (0.45, 0.10), "normal": (0.9, 0.25), "rich": (1.25, 0.40)}  # (scene, bare) events per second: information only
FPS = 30
PEAKED = {"whoosh", "riser", "swell", "rewind"}   # the loudest point of the file must land on the cue (pre-roll = its peak time)
HITS = {"impact", "thud", "stamp", "sub", "drop", "pop", "click", "tick", "zap", "shutter"}  # picture leads: sound lands lead_frames after
PAN_SWEEP = {"whoosh", "swish", "rewind", "zap"}   # not risers: a 2 s sweep wanders, and it skews the measured peak (sync check)
NO_JITTER = {"ui", "sparkle", "sub", "drop"}     # pitch jitter would make notes sound out of tune
TIER = {"impact": 1, "stamp": 1, "drop": 1, "thud": 1, "sub": 1, "whoosh": 2, "riser": 2, "swell": 2, "rewind": 2, "glitch": 2}  # 1 hit, 2 move, 3 detail
# 50 ms peak of the clip relative to the median 50 ms level of the voice (dB). References: strong hits -3..+3, moves -8, details -10..-15
LEVELS = {"hero": 0.0, "hero_move": -3.0, "t1": -3.0, "t2": -7.0, "t3": -11.0, "layer": -6.0}
# details are not all equal: the references spread them from -10 to -18 dB (a third of their events sit under -12)
ROLE_DB = {"click": -2.0, "tick": -2.5, "sparkle": -3.0, "scribble": -2.0, "paper": -2.0, "swish": -1.0, "shutter": -1.0}
DETAIL_PAN = {"click", "tick", "pop", "ui", "sparkle", "shutter", "paper", "scribble"}   # placed a little left / right, never hard
# how much of the file may play around its peak: (max pre-roll before the peak, max tail after it), seconds. References: events are
# 0.1-0.35 s long within 20 dB of the peak (p80 0.4-0.7 s), whoosh pre-roll ~0.2 s, risers 1-2.5 s and they stop at the hit
SHAPE = {"whoosh": (0.40, 0.45), "swish": (0.20, 0.30), "riser": (1.80, 0.10), "swell": (1.20, 0.35), "rewind": (0.50, 0.25),
         "impact": (0.06, 0.90), "stamp": (0.04, 0.50), "thud": (0.04, 0.60), "sub": (0.06, 1.10), "drop": (0.30, 1.40),
         "pop": (0.03, 0.30), "click": (0.02, 0.15), "tick": (0.02, 0.25), "zap": (0.06, 0.30), "shutter": (0.04, 0.40),
         "ui": (0.12, 0.70), "sparkle": (0.30, 0.80), "glitch": (0.06, 0.40), "paper": (0.10, 0.40), "scribble": (0.20, 0.60)}
ALIAS = {"swish-soft": "swish", "whoosh-soft": "swish", "hit": "impact", "boom": "sub", "type": "tick", "ding": "ui",
         "notify": "ui", "chime": "ui", "bell": "ui", "flash": "whoosh", "camera": "shutter"}
# roles that have no real recorded sound since the synth kit was retired (2026-11-02): the nearest real role plays instead
NO_REAL = {"stamp": "impact", "paper": "swish", "zap": "glitch",
           # patch 137: the Pixabay / Mixkit library (2026-11-06) has no drop / thud / tick / sparkle / scribble / swell yet
           "drop": "sub", "thud": "impact", "tick": "click", "sparkle": "ui", "scribble": "swish", "swell": "riser"}
FILL_ROLES = ["tick", "swish", "pop", "click", "tick", "swish"]
VOICE_FALLBACK = -20.0
MUSIC_MSG = ("NO MUSIC under this reel: 13 of Ziad's 18 reference reels, and every Locanda reel among them, run a music bed under "
             "the voice (median 15 LU below it, ducked only 0-3 dB). library/music is empty: put licensed tracks there (any file names) and run "
             "python scripts/music.py <reel> --apply. Until then the SFX carry the reel alone")


class Pool:
    def __init__(self, lib):
        self.lib = lib
        self.by_role = {}
        for k, v in lib.items():
            self.by_role.setdefault(v.get("role", k), []).append(k)
        self.turn = {}
        self.last = {}

    def role_of(self, name):
        name = ALIAS.get(name, name)
        if name in self.lib and name not in self.by_role:
            return self.lib[name].get("role", name)
        return name

    def lost_role(self, name):
        """patch 152: the role inside an id the library no longer has ('imp-thud-4' -> 'thud'), or None for a real id / a role /
        any other name. Old reels name the retired packs' ids; the role is the part between 'imp-' and the number."""
        name = ALIAS.get(name, name)
        if name in self.lib or name in self.by_role:
            return None
        m = re.match(r"imp-([a-z]+)(?:-\d+)?$", str(name))
        return m.group(1) if m else None

    def real(self, k):
        """Recorded sounds only: the synthesised kit (sfx_kit.py) never plays (Ziad 2026-11-02: «الساوند ديزاين وحش جدا ... يتشال اي
        اصوات ai»), even if someone re-runs sfx_kit.py or a reel asks for a synth id."""
        return k in self.lib and "synth" not in str(self.lib[k].get("source", ""))

    @staticmethod
    def fit_of(lib, role, e):
        """patch 138 (Ziad 2026-11-06: «المهم انك تستخدم الاصوات صح»): which measured variant suits THIS moment (sfx_import.py
        measure(): eff = audible length, weight heavy = deep and long enough). A filter that would leave fewer than 2 sounds is skipped."""
        hero = bool(e.get("hero"))
        tr = str(e.get("src", "")).startswith("tr")
        if role in TIER and TIER[role] == 1:              # hits: the deep ones for the hero moments, the lighter ones elsewhere
            return lambda v: (v.get("weight") == "heavy") == hero
        if role == "whoosh":                              # a cut between scenes gets a full pass-by, a single element a short one
            return (lambda v: v.get("eff", 1) >= 0.8) if (tr or hero) else (lambda v: v.get("eff", 1) <= 1.1)
        if role in ("swish", "pop", "click", "tick", "ui") and not hero:
            return lambda v: v.get("eff", 0) <= 0.35      # an item landing: a short, clean detail, never a long tail under words
        return None

    def entry(self, name, fit=None):
        """A library id (exact) or a role (rotates through its variants). Real recorded sounds only. fit(entry) -> bool narrows the
        variants to the ones that suit the moment (patch 138) when at least 2 remain."""
        name = ALIAS.get(name, name)
        if name in self.lib and name not in self.by_role:
            return name if self.real(name) else self.entry(self.lib[name].get("role", ""))   # an old synth id: a real sound of its role
        ids = [k for k in self.by_role.get(name, []) if self.real(k)] or [k for k in self.by_role.get(NO_REAL.get(name, ""), []) if self.real(k)]
        if not ids:  # prefix match: 'ui-ding' -> ui...
            ids = [k for k in self.lib if k.startswith(name) and self.real(k)] if name and name != "imp" else []
            if not ids:   # a retired synth id an old reel still names ('click-b', 'drop-a'): a real sound of that role
                # patch 152: a retired id 'imp-<role>-<n>' whose role has no 'imp-<role>-*' file left (imp-thud-4, imp-tick-2,
                # imp-drop-3) resolves by its ROLE (then NO_REAL: thud -> impact, tick -> click, drop -> sub), with the fit of the
                # moment. Before, the walk below went imp-thud-4 -> imp-thud -> imp and the bare prefix matched the WHOLE library:
                # the first sounds in the alphabet played (clicks), whatever was asked. The bare prefix 'imp' never matches now.
                lost = self.lost_role(name)
                if lost and not any(k.startswith(f"imp-{lost}-") and self.real(k) for k in self.lib):
                    return self.entry(lost, fit)
                base = name.rsplit("-", 1)[0] if "-" in name else ""
                return self.entry(base) if base and base != name and base != "imp" else None
        # "auto": false in the manifest = a misfit for automatic use (a 2 s line draw filed as a swish, a meme sting as ui ...):
        # it still plays when asked for by its id
        ok = [k for k in ids if self.lib[k].get("auto", True) is not False]
        if not ok and name in NO_REAL and any(self.lib[k].get("set") for k in ids):
            # 2026-11-15: a role filled ONLY by a by-id test set (Sonniss: paper / thud / tick / sparkle) keeps its old
            # automatic fallback (paper -> swish ...), so no other reel changes sound until Ziad judges the set
            alt = self.entry(NO_REAL[name], fit)
            if alt:
                return alt
        if fit and ok:
            fitting = [k for k in ok if fit(self.lib[k])]
            if len(fitting) >= 2:
                ok = fitting
        ids = sorted(ok or ids)
        i = self.turn.get(name, 0)
        pick = ids[i % len(ids)]
        if len(ids) > 1 and pick == self.last.get(name):
            i += 1
            pick = ids[i % len(ids)]
        self.turn[name] = i + 1
        self.last[name] = pick
        return pick


def speech_overlap(words, t, d):
    e = t + d
    tot = sum(max(0.0, min(w["e"], e) - max(w["s"], t)) for w in words if w["e"] > t and w["s"] < e)
    return tot / max(d, 0.01)


def in_windows(t, wins):
    return any(a <= t < b for a, b in wins)


def _pcm(path, sr=16000):
    """mono float samples of any audio/video file (ffmpeg)."""
    import numpy as np
    p = subprocess.run([need("ffmpeg"), "-v", "error", "-i", path, "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"], capture_output=True)
    return np.frombuffer(p.stdout, np.float32)


def _env50(x, sr):
    """50 ms RMS in dB every 10 ms."""
    import numpy as np
    w, h = int(sr * 0.05), int(sr * 0.01)
    if len(x) <= w:
        return np.array([20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-9)]) if len(x) else np.array([-120.0])
    c = np.cumsum(np.r_[0.0, x.astype(np.float64) ** 2])
    idx = np.arange(0, len(x) - w, h)
    return 10 * np.log10((c[idx + w] - c[idx]) / w + 1e-12)


def voice_level(assets_dir, words):
    """Median 50 ms level of the voice while words are spoken (dBFS), from the talk track this build uses."""
    import numpy as np
    build = os.path.dirname(os.path.dirname(assets_dir))
    for p in (os.path.join(assets_dir, "talk.mp4"), os.path.join(build, "hf", "assets", "talk.mp4"),
              os.path.join(build, "talk_graded.mp4"), os.path.join(build, "talk_cut.mp4")):
        if os.path.exists(p):
            x = _pcm(p)
            if not len(x):
                continue
            e = _env50(x, 16000)
            t = np.arange(len(e)) * 0.01 + 0.025
            sp = np.zeros(len(e), bool)
            for w in words or []:
                sp |= (t >= w["s"]) & (t <= w["e"])
            if sp.sum() < 50:
                sp = e > np.percentile(e, 90) - 20
            return round(float(np.median(e[sp])), 1), p
    return None, None


def _wav_levels(path):
    """(50 ms peak dBFS, sample peak dBFS) of a baked wav."""
    import numpy as np
    with wave.open(path) as w:
        n, ch, sw, sr = w.getnframes(), w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(n)
    a = np.frombuffer(raw, dtype={1: np.int8, 2: np.int16, 4: np.int32}[sw]).astype(float) / {1: 128.0, 2: 32768.0, 4: 2147483648.0}[sw]
    a = a.reshape(-1, ch)
    m = a.mean(axis=1)
    return float(_env50(m, sr).max()), float(20 * np.log10(np.abs(a).max() + 1e-9))


def make_bed(kind, D, out_dir, seed=11):
    """Deterministic ambience bed rendered by ffmpeg: 'air' (soft pink-noise room tone) or 'drone' (low pad).
    NOT used since 2026-11-02 (a generated sound, Ziad: no AI sounds): plan() refuses "bed" and warns; kept for the record."""
    ff = need("ffmpeg")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"bed-{kind}.wav")
    d = round(D + 0.5, 2)
    if kind == "drone":
        src = (f"aevalsrc='0.5*sin(2*PI*55*t)+0.35*sin(2*PI*82.5*t+sin(2*PI*0.11*t))+0.25*sin(2*PI*110.4*t)':s=48000:d={d},"
               f"lowpass=f=420,tremolo=f=0.18:d=0.25")
    else:
        src = (f"anoisesrc=color=pink:amplitude=0.6:seed={seed}:sample_rate=48000:d={d},"
               f"highpass=f=90,lowpass=f=1500,tremolo=f=0.13:d=0.3")
    run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", src, "-af", "loudnorm=I=-24:TP=-3:LRA=7", "-ac", "2", "-ar", "48000", path])
    return path


def plan(events, D, words, seams, windows, lib, style, cfg, assets_dir):
    """events: [(role_or_id, t, src, prio)] -> dict(clips, bed, rows, stats, warnings, voice_db)"""
    warns = []
    cfg = dict(cfg or {})
    has_music = cfg.pop("_music", None)
    pace = str(cfg.pop("_pace", "") or "")
    keep_src = set(cfg.pop("_keep_src", None) or [])     # beats "hero": true / "sfx": true, transitions with their own "sfx"
    sc = {**style.get("sound", {}), **cfg}
    # patch 136 (Ziad 2026-11-06: «الساوند افيكتات بتاعت السكيل كلها مش عجباني» -> hero moments only until a new library is in):
    # the default is now "hero" in EVERY pace (motion too); "sfx_mode": "all" in reel.json / style.json brings back the full design.
    hero_only = str(sc.get("sfx_mode", "hero")).lower() == "hero"
    dens = sc.get("density", "rich")
    if isinstance(dens, str):
        tgt_scene, tgt_bare = DENSITY.get(dens, DENSITY["rich"])
    else:
        tgt_scene = float(dens)
        tgt_bare = min(0.4, tgt_scene * 0.3)
    pool = Pool(lib)
    lv = {**LEVELS, **{k: float(v) for k, v in (sc.get("levels") or {}).items()}}
    # per-role trims (dB) on top of the tier targets: reel.json sound.role_db {"pop": -2}. The style's old absolute "sfx_gain_db"
    # numbers were guesses for the v0.9 mix and are not used for the level any more (the targets are measured against the references)
    trims = {**ROLE_DB, **{r: max(-6.0, min(6.0, float(g))) for r, g in (sc.get("role_db") or {}).items()}}
    master = float(sc.get("master_db", 0))
    if has_music:   # over a bed the SFX sit 1.5 dB lower (references with music: music + SFX layer -8.8 LU vs the voice)
        master -= float(sc.get("music_trim_db", 1.5))
    lead = float(sc.get("lead_frames", 1)) / FPS
    pan_on, jit = sc.get("pan", True), float(sc.get("pitch_jitter", 0.06))
    hero_gap = float(sc.get("hero_gap", 5.0 if hero_only else 3.5))   # hero only: about one hero every 5 s (skeptic: 4-6 s)
    ev = [{"name": n, "t": round(max(0.0, t), 3), "src": s, "prio": p} for n, t, s, p in events]

    # Every sound needs a visible cause (Ziad corrected sounds with nothing on screen in 2 reels: Client A metro P1 and فاطمة IMG_1515):
    # seam swishes, auto risers and fill ticks are OFF unless reel.json / the client's style turns them on.
    if sc.get("seam_swish", False):
        for s in seams:
            if not any(abs(e["t"] - s) < 0.2 and ALIAS.get(e["name"], e["name"]) in ("swish", "whoosh") for e in ev):
                ev.append({"name": "swish", "t": round(max(0, s - 0.04), 3), "src": "seam", "prio": 1})
    if sc.get("risers", False):
        last_r = -99
        for e in sorted([x for x in ev if x["prio"] >= 2 and pool.role_of(x["name"]) in ("impact", "stamp")], key=lambda x: x["t"]):
            if e["t"] >= 1.2 and e["t"] - last_r >= 6:
                ev.append({"name": "riser", "t": round(e["t"] - 0.02, 3), "src": "auto-riser", "prio": 1})
                last_r = e["t"]
    if sc.get("fill", False):
        cand = []
        prev_e = 0.0
        for w in words:
            if w["s"] - prev_e >= 0.2 or w["s"] < 0.05 or len(w["w"]) >= 4:
                cand.append(w["s"])
            prev_e = w["e"]
        for (a, b) in windows:
            need_n = int(tgt_scene * (b - a) + 0.5) - len([e for e in ev if a <= e["t"] < b])
            k = 0
            for c in cand:
                if need_n <= 0:
                    break
                if not (a + 0.3 <= c <= b - 0.35) or any(abs(c - e["t"]) < 0.45 for e in ev):
                    continue
                ev.append({"name": FILL_ROLES[k % len(FILL_ROLES)], "t": round(c - 0.02, 3), "src": "fill", "prio": 0, "gain": -2})
                k += 1
                need_n -= 1

    # -- hero moments: the few strong hits a listener should feel (references: ~1 strong hit every 3 s). Scene changes into a full
    #    scene and the hook hit first, then the manual big hits, never two within hero_gap seconds
    for e in ev:
        r = pool.role_of(e["name"])
        sc_ = 0
        if str(e["src"]).startswith("tr") and r in ("whoosh", "glitch", "impact", "swell", "rewind", "zap"):
            sc_ = 3 if in_windows(e["t"] + 0.15, windows) else 2     # a cut INTO a full motion scene beats a cut back to the speaker
        elif TIER.get(r) == 1 and e["prio"] >= 3:
            sc_ = 3 if e["t"] < 1.2 else 2
        e["hs"] = sc_
    heroes = []
    for e in sorted([x for x in ev if x["hs"] >= 2], key=lambda x: (-x["hs"], x["t"])):
        if all(abs(e["t"] - h) >= hero_gap for h in heroes):
            e["hero"] = True
            heroes.append(e["t"])
    heroes.sort()
    # the same moment asked twice (the scene's own whoosh 60 ms before the transition's whoosh): the hero one stays
    for h in [x for x in ev if x.get("hero")]:
        rh = pool.role_of(h["name"])
        ev = [x for x in ev if x is h or x.get("hero") or not (pool.role_of(x["name"]) == rh and abs(x["t"] - h["t"]) < 0.22)]
    n_asked = len(ev)
    if hero_only:   # patch 129 (finding 18, TASTE opt-in): calm / balanced = the hero moments + what reel.json asked for by name
        # patch 136: a hand-written reel.json "sfx" list is thinned too (Client I Palm Springs had 44 manual sounds, all kept): a manual
        # sound stays only when it is a hero moment or its entry says "hero": true / "keep": true (src "manual_keep" from build.py)
        ev = [x for x in ev if x.get("hero") or x["src"] in ("manual_keep", "layer") or x["src"] in keep_src]
    n_kept = len(ev)
    if sc.get("layers", True):   # weight under the hero moments: a sub on the cue (v0.9 put one under every impact: mud)
        for h in [x for x in ev if x.get("hero")]:
            move = TIER.get(pool.role_of(h["name"]), 3) != 1
            ev.append({"name": "sub", "t": h["t"], "src": "layer", "prio": 1, "layer": True, "under_move": move})

    # -- order, spacing, variants, shape, level
    ev.sort(key=lambda e: (e["t"], -e["prio"], -e.get("hs", 0)))   # on a tie the hero survives the spacing rules
    clips, last_role, taken = [], {}, []
    blend = 0
    pop_click = sc.get("pop_click", True) and len([k for k, v in lib.items() if v.get("role") == "click" and k.startswith("imp-")]) >= 2
    for e in ev:
        name = e["name"]
        t = e["t"]
        if t >= D - 0.03:                         # an item anchored past the end of the reel (seen on CUTS1 at 34 s of 27)
            continue
        req = pool.role_of(name)                  # spacing is judged on the role ASKED for (8 tiles popping in 0.4 s = one sound)
        if not e.get("layer") and req in last_role and t - last_role[req] < 0.22:
            continue
        if not e.get("layer") and e["src"] != "auto-riser" and taken and e["prio"] < 2 and any(abs(t - x) < 0.09 for x in taken):
            continue
        if pop_click and req == "pop" and name == "pop" and not e.get("layer"):
            # a quarter of the reference events are bright clicks / snaps, only ~5% tonal pops: 2 of 3 item pops are bright clicks
            blend += 1
            if blend % 3 != 2:
                name = "click"
        _r = pool.role_of(name)
        _r = pool.lost_role(_r) or _r             # patch 152: a retired id is fitted as its role ('imp-thud-4' -> thud -> impact)
        _r = NO_REAL.get(_r, _r) if not any(v.get("role") == _r for v in lib.values()) else _r
        cid = pool.entry(name, Pool.fit_of(lib, _r, e))
        if not cid:
            warns.append(f"no sound for '{name}' in library/sfx/manifest.json (role or id)")
            continue
        ent = lib[cid]
        role = ent.get("role", pool.role_of(name))
        last_role[req] = t
        taken.append(t)
        pk = float(ent.get("peak", 0.0))
        fdur = float(ent["dur"])
        pre, post = SHAPE.get(role, (0.10, 0.60))
        trim0 = max(0.0, pk - pre)                # only `pre` seconds of the file play before its peak
        end = min(fdur, pk + post)                # and only `post` after it
        cue = t
        if role in PEAKED:                        # peak on the cue
            start = t - (pk - trim0)
        elif role in HITS and e["src"] != "layer":
            start = t + lead - (pk - trim0)       # the picture lands first, the hit follows lead_frames later
        else:
            start = t
        if start < 0:
            trim0 += -start
            start = 0.0
        d = min(end - trim0, max(0.05, D - start))
        if d < 0.02:
            continue
        tier = 1 if e.get("hero") else TIER.get(role, 3)
        if e.get("layer"):          # under a hero whoosh the boom carries the weight, under a hero hit it only adds body
            target = lv["hero_move"] if e.get("under_move") else lv["layer"]
        elif e.get("hero"):
            target = lv["hero"] if TIER.get(role, 3) == 1 else lv["hero_move"]
        else:
            target = lv[f"t{TIER.get(role, 3)}"]
        target += trims.get(role, 0) + float(e.get("gain", 0)) + master
        if not e.get("hero") and not e.get("layer"):
            ov = speech_overlap(words, start, min(d, 0.3))
            if ov > 0.5:                          # keep the words on top: small trims, the references do not duck SFX much
                target -= 1.5 if TIER.get(role, 3) <= 2 else 1.0
        clips.append({"id": cid, "file": ent["file"], "role": role, "t": round(start, 3), "dur": round(d, 3), "cue": round(cue, 3),
                      "peak": round(max(0.0, pk - trim0), 3), "trim0": round(trim0, 3), "target_db": round(target, 1),
                      "gain_db": round(target - 10, 1), "src": e["src"], "prio": e["prio"], "tier": tier,
                      "hero": bool(e.get("hero")), "layer": bool(e.get("layer")),
                      "fade_in": round(min(0.6 * (pk - trim0), 0.25) if trim0 > 0 and role in PEAKED else (0.004 if trim0 > 0 else 0.0), 3),
                      "fade_out": round(max(0.02, 0.6 * (d - (pk - trim0))) if end < fdur - 0.01 else 0.02, 3)})

    # -- polyphony: never more than 5 at once (drop the weakest)
    def overlap_count(c):
        return sum(1 for o in clips if o is not c and o["t"] < c["t"] + c["dur"] and c["t"] < o["t"] + o["dur"])
    for c in sorted(clips, key=lambda x: x["prio"]):
        if overlap_count(c) > 4 and c["prio"] == 0:
            clips.remove(c)

    # -- at most 2 sounds may start on the same frame (weakest go; a hero's sub layer does not count), jitter + pan sweep
    byf = {}
    for c in clips:
        if not c["layer"]:
            byf.setdefault(int(round(c["t"] * FPS)), []).append(c)
    for fr, cs in byf.items():
        cs.sort(key=lambda x: (not x["hero"], -x["prio"], TIER.get(x["role"], 3)))
        for c in cs[2:]:
            clips.remove(c)
    for i, c in enumerate(sorted(clips, key=lambda x: x["t"])):
        c["want"] = c["cue"] if c["role"] in PEAKED else (round(c["cue"] + lead, 3) if c["role"] in HITS and c["src"] != "layer" else None)
        r = ((i * 2654435761) % 1000) / 1000.0          # deterministic pseudo-random 0..1
        c["pitch"] = 1.0 if c["role"] in NO_JITTER or c["src"] == "layer" else round(1 + (r * 2 - 1) * jit, 4)
        c["pan"] = ("lr" if i % 2 == 0 else "rl") if pan_on and c["role"] in PAN_SWEEP and c["dur"] >= 0.18 else None
        if pan_on and not c["pan"] and c["role"] in DETAIL_PAN and not c["hero"]:
            c["pan"] = ("L" if (i // 2) % 2 == 0 else "R")    # static: references spread small UI sounds across the stereo field
        if c["pitch"] != 1.0:
            c["peak"] = round(c["peak"] / c["pitch"], 3)   # asetrate: higher pitch = shorter, peak comes earlier
            c["dur"] = round(c["dur"] / c["pitch"], 3)
            c["fade_in"] = round(c["fade_in"] / c["pitch"], 3)
            c["fade_out"] = round(c["fade_out"] / c["pitch"], 3)
        if c.get("want") is not None:            # start = intended peak moment - peak position inside the (pitched, trimmed) file
            c["t"] = round(max(0.0, c["want"] - c["peak"]), 3)

    # -- clear the stage before each hero: other tails stop 0.1 s before it lands (the hit reads bigger out of a short gap)
    hero_cl = [c for c in clips if c["hero"]]
    for h in hero_cl:
        hit = h.get("want") or h["cue"]
        for c in clips:
            if c is h or c["layer"] or c["hero"] or c["t"] >= hit - 0.12 or abs(c["cue"] - h["cue"]) <= 0.15:
                continue                          # (a riser or drop aimed at the same moment is part of the hit, not in its way)
            if c["t"] + c["dur"] > hit - 0.1:
                c["dur"] = round(max(0.06, hit - 0.1 - c["t"]), 3)
                c["fade_out"] = round(min(0.12, c["dur"] * 0.5), 3)
                c["cleared"] = True

    # -- tracks: first free lane (HyperFrames wants one clip per lane at a time)
    lanes = []
    for c in sorted(clips, key=lambda x: x["t"]):
        for i, end in enumerate(lanes):
            if end <= c["t"] + 0.001:
                lanes[i] = c["t"] + c["dur"]
                c["track"] = 20 + i
                break
        else:
            lanes.append(c["t"] + c["dur"])
            c["track"] = 20 + len(lanes) - 1

    # -- bed
    bed = None
    kind = sc.get("bed", "none")
    if kind and kind != "none":   # 'air' (v0.4: a hiss) and 'drone' (2026-11-02: no generated sounds at all) are both gone
        warns.append(f"sound.bed '{kind}' is a generated tone and was removed (Ziad 2026-11-02: no AI sounds); no bed. Under the scenes "
                     "use a real music track (music.py) or nothing")
        kind = "none"
    if kind and kind != "none":
        path = make_bed(kind, D, os.path.join(assets_dir, "sfx"), 11)
        pts = [{"t": 0, "v": 0}]  # the drone plays ONLY under full motion scenes, silent under the speaker
        for a, b in windows:
            pts += [{"t": round(max(0.0, a - 0.05), 2), "v": 0}, {"t": round(a + 0.3, 2), "v": 1},
                    {"t": round(max(a + 0.35, b - 0.3), 2), "v": 1}, {"t": round(b, 2), "v": 0}]
        pts += [{"t": D, "v": 0}]
        pts = sorted({p["t"]: p for p in pts}.values(), key=lambda p: p["t"])
        bed = {"file": os.path.basename(path), "kind": kind, "gain_db": float(sc.get("bed_gain_db", -40)), "points": pts}

    # -- the voice the levels hang on
    vdb, vsrc = voice_level(assets_dir, words) if words else (None, None)
    if vdb is None:
        if words:
            warns.append(f"sound: no talk track found to measure the voice: SFX levels assume a voice at {VOICE_FALLBACK} dBFS")
        vdb = VOICE_FALLBACK                      # a music-only reel: the levels hang on a nominal voice level

    # -- stats
    n = len(clips)
    by = {}
    for c in clips:
        by[c["role"]] = by.get(c["role"], 0) + 1
    win_len = sum(b - a for a, b in windows)
    in_win = sum(1 for c in clips if in_windows(c["t"], windows))
    dens_scene = in_win / win_len if win_len else 0
    dens_bare = (n - in_win) / max(0.01, D - win_len)
    if win_len >= 3 and dens_scene < tgt_scene * 0.7 and sc.get("fill", False):
        warns.append(f"scene sound density {dens_scene:.2f}/s is under the target {tgt_scene:.2f}/s: add `sfx` to the beats or raise density")
    if n / max(D, 1) > 2.4:
        warns.append(f"overall sound density {n / D:.2f}/s is above 2.4/s: it will feel noisy (lower density or drop some item sounds)")
    if has_music is False:
        warns.append(MUSIC_MSG)
    hero_t = [round(c.get("want") or c["cue"], 3) for c in sorted(clips, key=lambda x: x["t"]) if c["hero"]]
    stats = {"clips": n, "per_sec": round(n / max(D, 1), 2), "scene_per_sec": round(dens_scene, 2), "bare_per_sec": round(dens_bare, 2),
             "target_scene": tgt_scene, "by_role": by, "bed": kind, "fill": bool(sc.get("fill", False)), "voice_db": vdb,
             "heroes": hero_t, "heroes_per_min": round(len(hero_t) / max(D, 1) * 60, 1), "levels": lv,
             "music": has_music, "version": "1.0"}
    if hero_only:
        stats["sfx_mode"] = {"mode": "hero", "pace": pace or "unset", "asked": n_asked, "kept": n_kept, "hero_gap": hero_gap}
    rows = [f"{c['t']:6.2f}  {c['role']:8s} T{c['tier']}{'*' if c['hero'] else ' '} {c['target_db']:+5.1f} dB re voice  {c['id']:14s} "
            f"cue {c['cue']:6.2f} {c['dur']:4.2f}s pan={c.get('pan') or '-':2s} x{c.get('pitch', 1):.3f} ({c['src']})"
            for c in sorted(clips, key=lambda x: x["t"])]
    return {"clips": clips, "bed": bed, "rows": rows, "stats": stats, "warnings": warns, "voice_db": vdb}


def render_variants(res, src_dir, out_dir):
    """Bake every clip: the window around the file's peak (trim), pitch jitter, fades, stereo pan sweep, then MEASURE the baked
    file and set its gain so its 50 ms peak lands on its target relative to the voice (positive gain is baked into the file up to
    -1 dBFS sample peak, the rest goes to data-volume, which HyperFrames allows up to +12 dB)."""
    ff = need("ffmpeg")
    os.makedirs(out_dir, exist_ok=True)
    V = float(res.get("voice_db") or res.get("stats", {}).get("voice_db") or VOICE_FALLBACK)
    for i, c in enumerate(sorted(res["clips"], key=lambda x: x["t"])):
        name = f"v{i:03d}-{c['id']}.wav"
        pitch = float(c.get("pitch", 1.0))
        dur = max(c["dur"], 0.03)
        ch = [f"atrim=start={c.get('trim0', 0)}:duration={dur * pitch:.4f}", "asetpts=PTS-STARTPTS"]
        if pitch != 1.0:
            ch.append(f"asetrate={int(48000 * pitch)},aresample=48000")
        if c.get("fade_in"):
            ch.append(f"afade=t=in:st=0:d={max(0.002, c['fade_in']):.3f}")
        fo = min(max(0.01, c.get("fade_out", 0.02)), dur * 0.9)
        ch.append(f"afade=t=out:st={max(0.0, dur - fo):.3f}:d={fo:.3f}")
        pre = ",".join(ch)
        out = os.path.join(out_dir, name)
        if c.get("pan"):
            a, b = {"lr": (0.12, 0.88), "rl": (0.88, 0.12), "L": (0.32, 0.32), "R": (0.68, 0.68)}[c["pan"]]   # equal-power, never hard
            p = f"({a}+({b}-{a})*min(1,t/{dur}))"
            fg = (f"[0:a]{pre},pan=mono|c0=0.5*c0+0.5*c1,asplit[m1][m2];"
                  f"[m1]volume='sqrt(1-{p})':eval=frame[l];[m2]volume='sqrt({p})':eval=frame[r];"
                  f"[l][r]join=inputs=2:channel_layout=stereo[o]")
            run([ff, "-v", "error", "-y", "-i", os.path.join(src_dir, c["file"]), "-filter_complex", fg, "-map", "[o]", "-ar", "48000", out])
        else:
            run([ff, "-v", "error", "-y", "-i", os.path.join(src_dir, c["file"]), "-af", pre, "-ar", "48000", "-ac", "2", out])
        pk50, spk = _wav_levels(out)
        g = c["target_db"] + V - pk50
        baked = 0.0
        if g > 0.05:
            baked = round(max(0.0, min(g, -1.0 - spk)), 2)
            if baked > 0.05:
                tmp = out[:-4] + "_g.wav"
                run([ff, "-v", "error", "-y", "-i", out, "-af", f"volume={baked}dB", "-ar", "48000", tmp])
                os.replace(tmp, out)
        c["gain_db"] = round(min(12.0, g - baked), 1)
        c["baked_db"] = baked
        c["pk50_dbfs"] = round(pk50, 1)
        c["out"] = name


def sync_check(res, out_dir, tol=0.045):
    """Measure the REAL baked wav: its loudest moment must land within +-45 ms of the intended moment
    (the cue for whoosh/riser/swell, cue + lead for hits). Returns (checked, [bad rows])."""
    from sfx_kit import peak_time
    bad, n = [], 0
    for c in res["clips"]:
        if c.get("want") is None:
            continue
        p = os.path.join(out_dir, c.get("out", c["file"]))
        if not os.path.exists(p):
            continue
        got = c["t"] + peak_time(p)
        n += 1
        if abs(got - c["want"]) > tol:
            bad.append(f"{c['id']} @cue {c['cue']:.2f}: peak lands {1000 * (got - c['want']):+.0f} ms off")
    return n, bad


def audio_html(res, D):
    """<audio> tags for the SFX clips and the bed (attribute order is parsed by premiere.py: keep it)."""
    out = []
    for i, c in enumerate(sorted(res["clips"], key=lambda x: x["t"])):
        out.append(f'<audio id="sfx{i:03d}" src="assets/sfx/{c.get("out", c["file"])}" data-start="{c["t"]:.3f}" data-duration="{c["dur"]}" '
                   f'data-track-index="{c["track"]}" data-volume="{db(c["gain_db"])}"></audio>')
    b = res.get("bed")
    if b:
        auto = {"version": 1, "lanes": [{"target": "volume", "points": b["points"]}]}
        out.append(f'<audio id="bed" src="assets/sfx/{b["file"]}" data-start="0" data-duration="{D}" data-track-index="18" '
                   f'data-volume="{db(b["gain_db"])}" data-automation=\'{json.dumps(auto)}\'></audio>')
    return out
