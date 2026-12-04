#!/usr/bin/env python3
"""What KIND of talk this reel is, so the plan follows the right playbook (references/formats.md) instead of the one that fits
Abu Bakr only. Diagnosis 2026-11-02: Abu Bakr's reels (prices, %, payment plans, maps, real photos) came out great; Client E (a podcast
story), Client H (a handheld vox-pop in a mall) and Client G (abstract advice) came out weak because they were planned the same way:
number cards and built scenes on an empty stage.

    python reel_format.py <reel>                                   signals + the suggested format (Claude confirms it on sheet_raw.jpg)
    python reel_format.py <reel> --set story --why "<one line>"    record it: 03_plan/format.json (gate.py then prints its playbook)

Formats: data (numbers, prices, comparisons said to camera), story (a personal anecdote / podcast moment), street (handheld, on
location, questions to other people), talk (advice, opinion, a pitch: no numbers, no story). Full-motion kinds (meta.json kind
vo / ai / music) follow references/modes-and-styles.md and get no format. Exit 0 (1 only for --set without a --why).
"""
import argparse
import datetime
import json
import os
import re
import statistics

from _common import load, proj_paths, save

FORMATS = {
    "data": "أرقام وبيانات",
    "story": "حكاية / بودكاست",
    "street": "مقابلات في الشارع / المكان",
    "talk": "كلام ونصايح / رأي",
}
ONE_LINE = {   # what gate.py prints with the format (the playbook itself is references/formats.md)
    "data": "every number said becomes a built visual on real material (photo, map, plan, chart); speaker card over full scenes",
    "story": "the speaker's face and the edit carry it (cuts, punch-ins, pauses, sound); scenes = REAL photos / clips of the people and places "
             "named, typography for the punchlines; no metaphor cards, no empty-stage scenes",
    "street": "the place and the people carry it; text never on a face (one slot at the bottom, big things above the heads); scenes live ON "
              "the footage (freeze, cut-out, pin), never a flat full-screen card",
    "talk": "ask for material first (screens, products, photos); speaker-led typography and the viewer's own world; no stock icons",
}
LINE = re.compile(r"^\s*[\d.]+\s+[\d.]+\s+[\d.]+\s*\*?\s*(.*)$")
NUM = re.compile(r"\d+(?:[.,]\d+)?|[٠-٩]+|%|\b(?:مليون|مليار|ألف|الف|آلاف|ميت|مية|مائة|خمسين|عشرين|تلاتين|ثلاثين|أربعين|اربعين|ستين|"
                 r"سبعين|تمانين|ثمانين|تسعين|بالمية|بالمائة|درهم|ريال|جنيه|دولار|يورو)\b")
NARRATIVE = re.compile(r"\b(?:كنت|كان|كانت|كانوا|قلت|قالي|قال|قالوا|قلتلهم|قلت لهم|حسبت|رحت|روحت|جالي|جاني|جه|اتصل|اتصلوا|فاكر|مرة|"
                       r"يومها|ساعتها|وقتها|لقيت|شفت|شفنا|حصل|حكاية|قصة|قعدت|طلعت|دخلت|سألني|سألوني|فجأة|بعدها)\b")
MEDIA = (".png", ".jpg", ".jpeg", ".webp", ".heic", ".mp4", ".mov", ".m4v", ".webm")


def spoken(P):
    """The words said, from the take table (transcript.txt carries start / end / gap columns: those numbers are not speech)."""
    try:
        lines = open(os.path.join(P["analysis"], "transcript.txt"), encoding="utf-8").read().splitlines()
    except OSError:
        return ""
    out = []
    for ln in lines:
        if ln.lstrip().startswith("#"):
            continue
        m = LINE.match(ln)
        out.append(m.group(1) if m else ln)
    return re.sub(r"\?(?=\S)", "", " ".join(out))   # ?word = low confidence, not a question


def signals(P):
    t = spoken(P)
    w = max(1, len(t.split()))
    s = {"words": len(t.split()), "numbers": round(100 * len(NUM.findall(t)) / w, 1),
         "narrative": round(100 * len(NARRATIVE.findall(t)) / w, 1), "questions": round(100 * len(re.findall(r"[؟?]", t)) / w, 1)}
    f = {}
    fj = os.path.join(P["analysis"], "face.json")
    if os.path.exists(fj):
        try:
            f = load(fj)
        except ValueError:
            f = {}
    smp = [x for x in (f.get("samples") or []) if len(x) >= 5]
    W, H = f.get("w") or 1080, f.get("h") or 1920
    s["face_h"] = round(statistics.median([x[2] - x[1] for x in smp]) / H, 2) if smp else 0.0
    s["face_moves"] = round(max(statistics.pstdev([(x[3] + x[4]) / 2 for x in smp]) / W,
                                 statistics.pstdev([(x[1] + x[2]) / 2 for x in smp]) / H), 3) if len(smp) > 2 else 0.0
    mat = 0
    for d in (P["assets"], os.path.join(P["plan"], "client_chat")):
        for _, _, fs in os.walk(d):
            mat += sum(1 for x in fs if x.lower().endswith(MEDIA))
    s["material"] = mat
    return s


def suggest(s):
    """Scores, not rules: the strongest kind wins, the runner-up is printed when it is close (a reel can switch for one section)."""
    sc = {
        "street": (2.0 if s["face_h"] and s["face_h"] < 0.2 else 0) + (2.0 if s["face_moves"] > 0.12 else 1.0 if s["face_moves"] > 0.08 else 0)
                  + (1.5 if s["questions"] >= 5 else 0),
        "story": (3.0 if s["narrative"] >= 4 else 1.5 if s["narrative"] >= 2.5 else 0) + (0.5 if s["questions"] < 2 else 0),
        "data": (3.0 if s["numbers"] >= 8 else 1.5 if s["numbers"] >= 5 else 0) + (0.5 if s["narrative"] < 2 else 0),
        "talk": 1.5,
    }
    order = sorted(sc, key=lambda k: -sc[k])
    return order[0], (order[1] if sc[order[1]] >= sc[order[0]] - 0.5 and order[1] != "talk" else None), sc


def kind(P):
    mp = os.path.join(P["plan"], "meta.json")
    try:
        return (load(mp).get("kind") if os.path.exists(mp) else "") or ""
    except ValueError:
        return ""


def summary(P):
    """gate.py's lines: the recorded format and its one-line playbook, or the suggestion to confirm."""
    if kind(P) in ("vo", "ai", "music"):
        return ""
    fj = os.path.join(P["plan"], "format.json")
    if os.path.exists(fj):
        d = load(fj)
        fm = d.get("format", "")
        return (f"REEL FORMAT: {fm} ({FORMATS.get(fm, '?')}){' + ' + d['second'] + ' for one section' if d.get('second') else ''}: "
                f"{ONE_LINE.get(fm, '')}. Playbook: references/formats.md '{fm}'")
    s = signals(P)
    if not s["words"]:
        return ""
    best, close, _ = suggest(s)
    return (f"REEL FORMAT: not set. Suggested {best}{' (or ' + close + ')' if close else ''} from numbers {s['numbers']} / narrative "
            f"{s['narrative']} / questions {s['questions']} per 100 words, face {s['face_h']} of the height moving {s['face_moves']}, "
            f"{s['material']} material files. LOOK at 02_analysis/sheet_raw.jpg, read references/formats.md for that format, then "
            f"`reel_format.py $P --set <format> --why \"<one line>\"` BEFORE the first scene idea")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--set", choices=list(FORMATS))
    ap.add_argument("--second", choices=list(FORMATS), help="a section in another format (e.g. a story reel with one price comparison)")
    ap.add_argument("--why", default="")
    a = ap.parse_args()
    P = proj_paths(a.project)
    s = signals(P)
    best, close, sc = suggest(s)
    if a.set:
        if len(a.why.strip()) < 5:
            raise SystemExit("--why: one line on what you saw (the frames and the talk), not just the signals")
        d = {"format": a.set, "why": a.why.strip(), "suggested": best, "signals": s, "at": datetime.datetime.now().isoformat(timespec="seconds")}
        if a.second and a.second != a.set:
            d["second"] = a.second
        save(d, os.path.join(P["plan"], "format.json"))
        print(f"[OK] format {a.set} ({FORMATS[a.set]}) -> 03_plan/format.json")
    print(json.dumps(s, ensure_ascii=False))
    print("scores: " + ", ".join(f"{k} {v:g}" for k, v in sorted(sc.items(), key=lambda kv: -kv[1])))
    line = summary(P)
    if line:
        print(line)
    elif kind(P):
        print(f"full-motion reel (kind {kind(P)}): no format, follow references/modes-and-styles.md")


if __name__ == "__main__":
    main()
