#!/usr/bin/env python3
"""Check the AI scene prompts (03_plan/ai_scenes.json) before Ziad sees them.

Ziad 2026-10-07: "the prompts and the AI pictures are not smart or creative enough"; 2026-10-18: a short description must become a
prompt that gives a clearly better clip. Rules: references/nano-banana-prompts.md (stills) and references/omni-flash-prompts.md
(clips). Every scene needs a concept, a runner-up with its own prompt, one shared look line, a lens, room for the Arabic text, a short
avoid line and no filler; a motion prompt is one shot, one camera move, timed beats inside the clip length, an audio line, and from
his frame the fixed face sentences.

Usage: prompt_check.py <reel folder>      exit 1 when an ERROR is found
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import load  # noqa: E402

FILLER = ["cinematic", "epic", "stunning", "beautiful", "amazing", "breathtaking", "gorgeous", "masterpiece", "4k", "8k",
          "ultra realistic", "ultra-realistic", "hyper detailed", "hyper-detailed", "highly detailed", "trending", "award winning",
          "award-winning", "moody", "vibrant", "professional", "dramatic", "dynamic"]   # empty adjectives: say what is on screen
VAGUE = ["something", "stuff", "things", "various", "some kind of", "nice", "cool", "aesthetic", "etc"]
MULTI_SHOT = ["cut to", "next shot", "montage", "multiple angles", "then cuts", "scene changes", "fast-paced"]
LENS = re.compile(r"\b(\d{2,3}\s?mm|macro|wide[- ]angle|telephoto|top-down|flat lay|overhead|eye level|low angle|high angle|tilt-shift|"
                  r"chest height)\b", re.I)
SPACE = re.compile(r"(empty|plain|clear|negative space|room for|space for|open).{0,40}(third|half|top|bottom|side|headline|text|number)|"
                   r"(top|bottom|upper|lower) (third|half) is (empty|plain|clear|open)", re.I)
NEG = re.compile(r"\b(no|avoid:?[^.]{0,40}?)\s*(text|letters|logos?)\b", re.I)
# whole words only: "company" is not a pan, "food truck" is not a truck move, "tilted" is not a tilt
CAMERA = re.compile(r"\b(push(es|ing)?[- ]in|pull(s|ing)?[- ]out|dolly|dollies|dollying|truck(s|ing)? (left|right|in|out)|trucking|"
                    r"cranes?|orbit(s|ing)?|rack focus|locked[- ]off|static camera|handheld|zoom(s|ing)?|pan(s|ning)?|tilt(s|ing)?|"
                    r"camera (holds|stays|moves|rises|drops|does not move)|locked camera|no camera movement)\b", re.I)
# one family per kind of move: two families in one 4 s prompt = two shots
MOVES = {"push": r"push(es|ing)?[- ]in|dolly[- ]in", "pull": r"pull(s|ing)?[- ]out|dolly[- ]out", "truck": r"truck(s|ing)? (left|right)|dolly (left|right)",
         "crane": r"\bcranes?\b", "orbit": r"\borbit", "pan": r"\bpan(s|ning)?\b", "tilt": r"\btilt(s|ing)? (up|down)", "zoom": r"\bzoom",
         "handheld": r"handheld", "rotate": r"\brotat(e|es|ing)\b"}
TIME = re.compile(r"(?<![\d.])(\d{1,2}(?:\.\d)?)\s?(?:s|sec|seconds)\b", re.I)   # "2 s", "[1-3s]"; not "1990s"
TIMELINE = re.compile(r"((?<![\d.])\d(\.\d)?\s?(s|sec|seconds)\b|by the end|at the end|over the \d)", re.I)
BEATS = re.compile(r"\[\s*\d+(\.\d)?\s*-\s*\d+(\.\d)?\s*s\s*\]", re.I)            # the template's [0-1s] beats
AUDIO = re.compile(r"\baudio\b|no dialogue|no music|room tone|silent", re.I)
NO_SPEAK = re.compile(r"does not speak|doesn't speak|mouth (stays )?(relaxed|closed)|lips? (stay|stays|remain)|no lip", re.I)
FACE_KEEP = re.compile(r"(keep|preserve)[^.]{0,40}\bface\b[^.]{0,60}exactly", re.I)
FIRST_FRAME = re.compile(r"(attached|this) image is the first frame|first frame is the attached", re.I)
EDIT = re.compile(r"^\s*(using the attached|edit the attached|turn this exact image)", re.I)
REDESCRIBE = re.compile(r"\b(9:16|vertical) (photograph|render|image|photo)\b|\bphotograph of\b|\brender of\b", re.I)
FAST = re.compile(r"\b(fast|quick(ly)?|rapid(ly)?|whip|snap)\b", re.I)
HANDS = re.compile(r"\bhands? (typing|writing|sewing|cutting|tying|drawing|counting|pressing buttons|holding a pen)", re.I)
ARABIC = re.compile(r"[؀-ۿ]")
QUOTED = re.compile(r"[\"“”']([A-Za-z][^\"“”']{1,30})[\"“”']")
FRAME_BLENDS = ("morph", "object", "portal", "restyle")
# AI transitions (patch 104, references/ai-transitions.md): "tx": "<from>><to>", each end one of these
TX_ENDS = ("speaker", "card", "ai", "broll")
LANDS = re.compile(r"(ends?|ending|settles?|settling|lands?|landing|arriv\w*|finish\w*|resolves?|resolving)[^.]{0,40}(exactly|precisely)?[^.]{0,20}\b(last|end|final) (frame|image)", re.I)
TX_SLOT = (0.5, 2.2)     # seconds on screen: shorter is a glitch, longer stops being a transition


def words(s):
    return len(re.findall(r"[A-Za-z0-9']+", s or ""))


def duration(x):
    """Clip length in seconds from 'duration' or 'settings' ('9:16 · 1080p · 4s'); 4 when unknown."""
    if x.get("duration"):
        try:
            return float(x["duration"])
        except (TypeError, ValueError):
            pass
    m = re.search(r"(?<![\d.:])(\d{1,2})\s?s\b", x.get("settings") or "")
    return float(m.group(1)) if m else 4.0


def common(i, name, p, errs, warns):
    low = p.lower()
    bad = [w for w in FILLER if re.search(r"\b" + re.escape(w) + r"\b", low)]
    if bad:
        errs.append(f"{i} {name}: filler words {bad}: replace each with what it means on screen")
    vague = [w for w in VAGUE if re.search(r"\b" + re.escape(w) + r"\b", low)]
    if vague:
        warns.append(f"{i} {name}: vague words {vague}: name the object, its material, the action")
    if ARABIC.search(p):
        errs.append(f"{i} {name}: Arabic inside the prompt: prompts are English (the model letters the Arabic); text is code on top")
    nos = len(re.findall(r"\bno\s+\w+", low))
    if nos > 8:
        warns.append(f"{i} {name}: {nos} 'no ...' items: say the wanted state ('the background stays still') + 'Avoid:' max 6")


def check_image(i, name, p, x, errs, warns):
    low = p.lower()
    common(i, name, p, errs, warns)
    if "9:16" not in p and "vertical" not in low:
        errs.append(f"{i} {name}: no 9:16 / vertical")
    if not NEG.search(p):
        errs.append(f"{i} {name}: no avoid line ('Avoid: text, letters, logos ...')")
    q = [m for m in QUOTED.findall(p) if len(m.split()) <= 4 and m[0].isupper()]
    if q:
        warns.append(f"{i} {name}: quoted words {q} will be lettered into the picture: text is code on top")
    if EDIT.search(p):   # an edit of his frame: the frame fixes lens, look and composition
        if not FACE_KEEP.search(p) and x.get("blend") in FRAME_BLENDS:
            errs.append(f"{i} {name}: an edit of his frame must say \"Keep the man's face, identity, hair, clothes, expression and "
                        "pose exactly the same\" (nano-banana-prompts.md 'From his frame')")
        if not re.search(r"\b(change only|turn this exact image|same composition|exactly the same)\b", low):
            warns.append(f"{i} {name}: an edit names the ONE change and what stays ('change only ...; keep the room ... the same')")
        return
    if not re.match(r"\s*(create|generate|make|a |an |vertical|photograph|render)", low):
        warns.append(f"{i} {name}: open with the verb and the subject ('Create a vertical 9:16 photograph of ...')")
    if not LENS.search(p):
        errs.append(f"{i} {name}: no lens / angle (e.g. '85mm, eye level', 'top-down flat lay', 'macro 100mm')")
    if not re.search(r"\blight\b|sunlight|softbox|backlit|daylight|lamp", low):
        warns.append(f"{i} {name}: no light (direction, quality, colour; matched to his A-roll)")
    if not SPACE.search(p):
        warns.append(f"{i} {name}: no room for the Arabic text ('the top third is empty plain background for a headline')")
    if re.search(r"\b(sign|poster|label|book cover|headline|billboard|menu|newspaper)\b", low) and not NEG.search(p):
        errs.append(f"{i} {name}: a sign / poster / label without 'no text': the model fills it with gibberish")
    if HANDS.search(p):
        warns.append(f"{i} {name}: hands doing fine work: one hand simply posed, or none")
    n = words(p)
    if n < 45:
        warns.append(f"{i} {name}: {n} words: too thin (60-120: subject + material, light, lens, look, composition)")
    elif n > 150:
        warns.append(f"{i} {name}: {n} words: too long, parts will fight each other")
    if x.get("look") and x["look"].strip().lower()[:40] not in low:
        warns.append(f"{i} {name}: the reel's look line is not in the prompt (copy it word for word)")


def check_motion(i, name, p, x, has_still, errs, warns):
    low = p.lower()
    common(i, name, p, errs, warns)
    multi = [w for w in MULTI_SHOT if w in low]
    if multi:
        errs.append(f"{i} {name}: more than one shot {multi}: Omni makes ONE continuous shot, split it into clips")
    if not CAMERA.search(p):
        errs.append(f"{i} {name}: no camera move (push-in, orbit, rack focus, locked-off ...)")
    fams = [k for k, r in MOVES.items() if re.search(r, low)]
    if len(fams) > 1:
        warns.append(f"{i} {name}: {len(fams)} camera moves {fams}: one move per clip (two moves = two clips)")
    if not TIMELINE.search(p):
        errs.append(f"{i} {name}: no timing: write the beats '[0-1s] ... [1-3s] ... [3-4s] ...' (omni-flash-prompts.md template)")
    elif not BEATS.search(p):
        warns.append(f"{i} {name}: timing as prose: use the '[0-1s] / [1-3s] / [3-4s]' beats so the used 1.5-2 s is predictable")
    d = duration(x)
    times = [float(t) for t in TIME.findall(p)]
    if times and max(times) > d + 0.5:
        errs.append(f"{i} {name}: timed at {max(times):g} s but the clip is {d:g} s (settings / duration)")
    if low.count(" then ") > 2:
        warns.append(f"{i} {name}: {low.count(' then ')} 'then's: too many actions for one clip")
    if "no cuts" not in low and "one continuous" not in low:
        warns.append(f"{i} {name}: say 'one continuous shot, no cuts'")
    if not AUDIO.search(p):
        warns.append(f"{i} {name}: no audio line ('Audio: soft room tone only, no dialogue, no music'): the model invents a voice")
    if x.get("use") == "speed" and FAST.search(p):
        warns.append(f"{i} {name}: use 'speed' plays it 1.5-2.5x: a fast move sped up looks broken, describe a slow smooth move")
    if HANDS.search(p):
        warns.append(f"{i} {name}: hands doing fine work break in motion: move the action to an object")
    if has_still and REDESCRIBE.search(p):
        warns.append(f"{i} {name}: re-describes the picture: the first frame fixes it, describe only what moves")
    if not has_still:   # text to video: the prompt must carry the picture too
        if not LENS.search(p):
            errs.append(f"{i} {name}: text-to-video with no lens / framing: add the still half (subject, setting, light, lens, look)")
        if x.get("look") and x["look"].strip().lower()[:40] not in low:
            warns.append(f"{i} {name}: text-to-video without the reel's look line")
    n = words(p)
    if n < 40:
        warns.append(f"{i} {name}: {n} words: too thin (50-110: camera, beats, keep, audio, avoid)")
    elif n > 140:
        warns.append(f"{i} {name}: {n} words: too long for one 4 s shot")


def check_tx(i, x, mot, errs, warns):
    """An AI TRANSITION clip: starts ON the shot before it, lands ON the shot after it (references/ai-transitions.md)."""
    ends = [z.strip() for z in str(x.get("tx")).split(">")]
    if len(ends) != 2 or any(z not in TX_ENDS for z in ends):
        errs.append(f"{i}: tx '{x.get('tx')}' must be '<from>><to>' with each end one of {'/'.join(TX_ENDS)} (e.g. 'speaker>card')")
        return
    fr, to = ends
    if fr in ("speaker", "card") and not x.get("frame"):
        errs.append(f"{i}: tx from the {fr}: its first frame IS that shot: frame.py <reel> {i} <t>" + (" --src build" if fr == "card" else "")
                    + " and set 'frame'")
    if to in ("speaker", "card") and not x.get("end_frame"):
        errs.append(f"{i}: tx into the {to}: its last frame IS that shot: frame.py <reel> {i} <t0> --end <t1>"
                    + (" --end-src build" if to == "card" else "") + " and set 'end_frame'")
    for name in ("prompt", "alt_prompt"):
        p = x.get(name) or ""
        if p and x.get("end_frame") and not LANDS.search(p):
            errs.append(f"{i} {name}: a transition with a last frame must say it 'ends exactly on the last frame' (or the model "
                        "drifts away from it and the join to the next shot shows)")
    if not x.get("move"):
        warns.append(f"{i}: no 'move' (push-through, match-morph, unfold, pull-out, whip, ink / particle wipe, object hand-off ...): "
                     "ai-transitions.md; never the same move twice in a row")
    try:
        sl = float(x.get("slot") or 0)
    except (TypeError, ValueError):
        sl = 0
    if not sl:
        warns.append(f"{i}: no 'slot' (seconds on screen after the ramp, usually 0.8-1.6)")
    elif not TX_SLOT[0] <= sl <= TX_SLOT[1]:
        warns.append(f"{i}: slot {sl:g} s: a transition lives {TX_SLOT[0]}-{TX_SLOT[1]} s on screen (longer = an AI scene, plan it as one)")
    if "speaker" in ends and sl > 1.5 and not x.get("no_lips"):
        warns.append(f"{i}: {sl:g} s on screen with his face while he talks: the generated mouth does not follow the voice: <= 1.5 s, "
                     "on a pause, or the change happens while his face is small / turned ('no_lips')")
    if x.get("use") not in (None, "", "ramp", "trim", "speed", "full"):
        warns.append(f"{i}: use '{x.get('use')}': ramp / trim / speed / full")
    tool = str(x.get("tool") or "").lower()
    if not tool:
        warns.append(f"{i}: no 'tool' (Omni Flash / Seedance 2.0 / Seedance 2.5 / Veo 3.1): the prompt shape differs per tool")
    for name in ("prompt", "alt_prompt"):
        p = x.get(name) or ""
        if not p:
            continue
        if "seedance" in tool:
            # BytePlus: Seedance 2.x refuses input images with a real human face (since 2026-02-10); portrait clips grow subtitles
            if "speaker" in ends and not x.get("no_face"):
                errs.append(f"{i} {name}: Seedance refuses a frame with a real face: pin the speaker side on a crop without his face "
                            "(object, hand, background; set 'no_face': true) or make this one with Omni Flash")
            if not re.search(r"no subtitles|subtitle-free|without subtitles", p, re.I):
                warns.append(f"{i} {name}: Seedance in 9:16 adds subtitles by itself: end with 'No subtitles, no text, no dialogue, no BGM.'")
        elif not re.search(r"one continuous shot|single continuous shot|no (scene |jump )?cuts", p, re.I):
            # Omni Flash / Veo: Omni makes a few shots by default; a transition is ONE shot
            errs.append(f"{i} {name}: Omni Flash makes a few shots by default: say 'One continuous shot, no scene cuts.'")


def check(scenes):
    errs, warns = [], []
    looks = set()
    for x in scenes:
        i = x.get("id", "?")
        img, mot = x.get("image_prompt") or "", x.get("prompt") or ""
        bl = x.get("blend")
        tx = str(x.get("tx") or "")
        from_frame = bool(x.get("frame")) or bl in FRAME_BLENDS
        if tx:
            check_tx(i, x, mot, errs, warns)
            if "speaker" not in tx:     # card / AI world on both ends: no face to keep
                from_frame = False
        if not x.get("concept"):
            errs.append(f"{i}: no 'concept' (write 3 concepts: literal / metaphor / bold look, pick one; nano-banana-prompts.md step 1)")
        if not (x.get("alt_image_prompt") or x.get("alt_prompt")):
            errs.append(f"{i}: no alternative ('alt_concept' + 'alt_image_prompt' / 'alt_prompt'): Ziad gets a second try without asking")
        if x.get("look"):
            looks.add(x["look"].strip().lower())
        else:
            warns.append(f"{i}: no 'look' (the reel's one shared look line)")
        for name, p in (("image_prompt", img), ("alt_image_prompt", x.get("alt_image_prompt") or "")):
            if p:
                check_image(i, name, p, x, errs, warns)
        for name, p in (("prompt", mot), ("alt_prompt", x.get("alt_prompt") or "")):
            if not p or (name == "prompt" and x.get("animate") is False):   # a still (animate:false): no motion prompt to check
                continue
            check_motion(i, name, p, x, bool(img or x.get("frame")), errs, warns)
            if from_frame and bl != "behind":
                if not FACE_KEEP.search(p) and not x.get("no_face"):
                    errs.append(f"{i} {name}: from his frame: \"Keep the man's face, identity, hair, clothes and expression exactly as "
                                "in the first frame.\" (or 'no_face': true when he is not in the frame)")
                if not NO_SPEAK.search(p) and not x.get("no_face"):
                    errs.append(f"{i} {name}: from his frame: \"His mouth stays relaxed and closed; he does not speak.\" (no lip-sync)")
                if not FIRST_FRAME.search(p) and "seedance" not in str(x.get("tool") or "").lower():   # Seedance: frames set in its UI
                    warns.append(f"{i} {name}: say 'The attached image is the first frame.' (and 'The second image is the last frame.')")
                if x.get("end_frame") and "last frame" not in p.lower() and not tx:     # tx: check_tx makes it an error
                    warns.append(f"{i} {name}: an end_frame is set: say 'it settles exactly on the last frame'")
                if re.search(r"\b(orbit|crane|whip|fast)\b", p, re.I):
                    warns.append(f"{i} {name}: a big / fast move around his face redraws it: locked-off or a very slow push")
            if bl == "behind" and not re.search(r"locked[- ]off|static camera|does not move", p, re.I):
                warns.append(f"{i} {name}: 'behind' plate: lock the camera ('Locked-off camera ... the frame does not move'): his "
                             "cut-out does not move")
        if not bl and not tx:
            warns.append(f"{i}: no 'blend' (morph / object / behind / build / portal / chain / hero / element / restyle / broll): "
                         "ai-reality-blend.md, plain B-roll is the last choice")
        elif bl in FRAME_BLENDS and not x.get("frame") and not tx:
            errs.append(f"{i}: blend '{bl}' starts from his real frame: cut it with frame.py and set 'frame'")
        elif bl == "behind" and not re.search(r"(no|avoid:?[^.]{0,30}?)\s*(people|person)|empty space", img, re.I):
            warns.append(f"{i}: blend 'behind': the image must have no people and empty space where he stands, light from his side")
        if bl in FRAME_BLENDS and x.get("use") == "full" and not x.get("no_lips") and not x.get("no_face"):
            warns.append(f"{i}: a 4 s seamless clip of his face while he talks: keep it <= 1.5 s, on a pause, or 'no_lips' / use behind")
        if mot and x.get("animate") is not False and not x.get("use") and not tx:
            warns.append(f"{i}: no 'use' (trim / speed / full: how the clip fits its slot)")
        if x.get("redo") and not (x.get("reason") and (x.get("redo_prompt") or mot)):
            errs.append(f"{i}: 'redo' needs a 'reason' and a 'redo_prompt' (\"Keep everything the same, but ...\") or a new prompt")
    mv = [str(x.get("move")).split()[0] for x in scenes if x.get("tx") and x.get("move")]
    for a_, b_ in zip(mv, mv[1:]):
        if a_ == b_:
            warns.append(f"two transitions in a row use '{a_}': change one (a viewer reads a repeated AI move as a template)")
            break
    if len(looks) > 1:
        warns.append(f"{len(looks)} different look lines in one reel: the shots will not match")
    check_order(scenes, errs, warns)
    return errs, warns


def check_order(scenes, errs, warns):
    """Every picture a prompt needs must be made before it, no loop (Ziad 2026-10-29: "اول برومت معتمد علي تاني صورة اللي هي مطلعتش
    ومعتمده علي البرومت التاني": A02's still was an edit of A01 while A01 was an edit of A02)."""
    ids = {str(x.get("id")) for x in scenes}
    stem = lambda f: os.path.splitext(os.path.basename(f))[0] if f else ""
    needs = {}
    for x in scenes:
        i, img = str(x.get("id")), x.get("image_prompt") or ""
        dep = set()
        if re.search(r"\battached image\b", img, re.I):
            if "image_from" not in x:
                errs.append(f"{i}: image_prompt edits 'the attached image': say which picture in 'image_from' (\"A01\", or \"\" for his frame)")
            elif x["image_from"]:
                dep.add(str(x["image_from"]))
        if x.get("style_ref"):
            dep.add(str(x["style_ref"]))
        for f in (x.get("frame"), x.get("end_frame")):   # a clip starts / lands on these stills
            if stem(f) and stem(f) != i:
                dep.add(stem(f))
        for d in sorted(dep - ids):
            if not re.match(r"[A-Z]\d{2,}$", d):
                continue    # his frame (04_assets/refs/...), not a scene
            errs.append(f"{i}: needs {d}, which is not a scene in ai_scenes.json")
        needs[i] = dep & ids
    state = {}
    def walk(i, path):
        if state.get(i) == 1:
            errs.append("loop: " + " -> ".join(path[path.index(i):] + [i]) + ": one of them must be made first from scratch (image_from \"\")")
            return
        if state.get(i) == 2:
            return
        state[i] = 1
        for d in sorted(needs.get(i, ())):
            walk(d, path + [i])
        state[i] = 2
    for i in needs:
        walk(i, [])


def run(project):
    f = os.path.join(project, "03_plan", "ai_scenes.json")
    if not os.path.exists(f):
        return [], [], 0
    scenes = load(f)
    scenes = scenes if isinstance(scenes, list) else scenes.get("scenes", [])
    e, w = check(scenes)
    return e, w, len(scenes)


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    e, w, n = run(sys.argv[1])
    if not n:
        print("PROMPTS: no ai_scenes.json")
        return
    for m in e:
        print("  ✗ " + m)
    for m in w:
        print("  ⚠ " + m)
    print(f"PROMPTS: {n} scene(s), {len(e)} error(s), {len(w)} warning(s)" + ("" if e else ": OK"))
    sys.exit(1 if e else 0)


if __name__ == "__main__":
    main()
