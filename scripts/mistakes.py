#!/usr/bin/env python3
"""The learning loop's eyes (patch 129): every `mistake` Ziad had to fix, across ALL reels, grouped by kind.

    python mistakes.py                     # [mistake] kinds seen in >= 2 reels: candidates for an [auto x2] rule
    python mistakes.py --all               # every kind, also the ones seen in one reel only
    python mistakes.py --kind face         # every line of one kind (ids below)
    python mistakes.py --min 3 --json out.json
    python mistakes.py --scope <reel>      # this reel's newest notes block: which lines miss their reading or scope (Chat 3)
    python mistakes.py --root <folder>     # another workspace (default: the one locanda.py knows)

READ-ONLY: it never writes a rule. Handover (references/handover-memory.md step 3) runs it, shows Ziad the candidates with their
quoted lines and reel names, and only the numbers he OKs in one line («اعتمد 1 و 3») become `[auto xN]` rules in ziad-rules.md.
Kinds that already have a fixed rule are listed as "came back after rule N": that is a skill-doctor case (a check or default is
missing), not a new rule.

Reads every `<root>/<client>/reels/<reel>/03_plan/edits.md` (the app's unsent-notes block is skipped) and `memory/edits-log.md`
(blocks of reels with no edits.md of their own). A line counts when it carries the tag in any of the shapes used so far:
`- [mistake] ...`, `... [mistake: reason]`, `... tag: mistake`, `1. [mistake] ...`, or a table row whose last cell is the tag.
Variants of one reel (`<reel> - نسخة N`) count as one reel. Keyword kinds are rough (Arabic + English): the raw lines are always
printed, so Ziad judges the words, not the count.
"""
import argparse
import glob
import json
import os
import re
import sys

from _common import SKILL_DIR

TAGS = ("mistake", "taste", "client", "reel", "general")
TAG_RE = re.compile(r"\[\s*(" + "|".join(TAGS) + r")\b[^\]]*\]|\btag:\s*(" + "|".join(TAGS) + r")\b", re.I)
# scope written with each note since patch 129: (scene) / (kind: <which>) / (all)
SCOPE_RE = re.compile(r"\((scene|kind|all)\b[^)]*\)", re.I)
READING_RE = re.compile(r"(?:=|reading:|يعني)\s*\S")

# kind id, label, keywords (case-insensitive; Arabic and English as Ziad and the logs write them)
KINDS = [
    ("face", "text / graphics over the face or head",
     r"(?<!font-)\bfaces?\b|\bheads?\b|\beyes?\b|ghost head|وش|وشه|وشها|راس|راسه|عينه|عنيه"),
    ("overlap", "text on text, under the captions / pill, crowded",
     r"overlap|on top of (?:the )?(?:text|each other|caption)|text on (?:top of )?text|under the (?:caption|pill)|collid|crowd|clutter|"
     r"فوق بعض|زحم|متداخل"),
    ("blur", "blur / whip / black edges on the video", r"\bblur|بلور|\bwhip|zoomblur|defocus|black edges?"),
    ("reading", "words gone before they can be read", r"reading time|too fast to read|no time to read|fast flashing|ملحقتش|مالحقتش|سريع"),
    ("contrast", "unreadable on the background (contrast)",
     r"contrast|unreadable|dark on dark|white on (?:his |her |a )?white|on the thobe|مش باين|مش واضح"),
    ("safe", "outside the safe area / cut off", r"safe (?:box|area|margin)|outside the (?:safe|frame)|cut off|clipped|مقصوص|اتقص"),
    ("centre", "not centred", r"centr|center|متوسطن|x\s*=?\s*540"),
    ("transcript", "wrong words from the transcript",
     r"transcript|whisper|spelling|misheard|wrote «|اتكتب غلط|يتكتب زي|captions?\.fixes"),
    ("sound", "a sound with nothing visible / AI-sounding / too many SFX",
     r"\bsfx\b|\bsounds?\b|صوت|whoosh|riser|swish|\bglitch sound"),
    ("music", "music level", r"\bmusic\b|مزيك|bed_lu|bed level"),
    ("black", "black / empty dark frame",
     r"black (?:frame|flash|space|screen|gap)|dark empty|empty dark|فراغ|اسود|أسود|يسود|تسود"),
    ("timing", "text before / after its word",
     r"before (?:its|the) word|too early|too late|out of sync|\bsync\b|بدري|متأخر|before he says"),
    ("size", "too small at phone size", r"too small|tiny|at phone size|صغير"),
    ("motion", "motion not smooth (pops, snaps, jumps)",
     r"\bsmooth|\bsnaps?\b|pop(?:s|ped)? in|\bjumps?\b|overshoot|stutter|judder|ناعم|بيرعش"),
    ("ailook", "looks AI / cheap / template", r"\bai\b(?! edit)|cheap|template look|looks? like a slide|stock icon|ستوك"),
    ("repeat", "a repeated idea / scene / another client's look", r"\brepeat|copy ?paste|كوبي|مكرر|نفس المشهد"),
    ("numbers", "a wrong number on screen", r"wrong number|counted up from|counts? from 0|الرقم غلط"),
    ("pill", "name pill / lower third", r"name pill|lower third|\bpill\b"),
    ("build", "build stopped / tool error", r"build stopped|crash|traceback|exit \d"),
]
KIND_RE = [(k, lab, re.compile(rx, re.I)) for k, lab, rx in KINDS]


def workspace(arg):
    if arg:
        return arg
    try:
        sys.path.insert(0, os.path.join(SKILL_DIR, "scripts"))
        import locanda
        return locanda.root(required=False)
    except Exception:  # noqa: BLE001
        return None


def tag_of(line):
    """The tag of one log line, in any of the shapes used so far; None = not a tagged note."""
    m = TAG_RE.search(line)
    if m:
        return (m.group(1) or m.group(2)).lower()
    s = line.strip()
    if s.startswith("|") and s.count("|") >= 3:      # table row: | # | Ziad said | Fix | Tag guess |
        cells = [c.strip().lower() for c in s.strip("|").split("|")]
        last = cells[-1] if cells else ""
        for t in TAGS:
            if last == t or last.startswith(t + ":") or last.startswith(t + " "):
                return t
    return None


def kinds_of(text):
    return [k for k, _, rx in KIND_RE if rx.search(text)]


def clean(line, n=220):
    s = re.sub(r"\s+", " ", line.strip().lstrip("-*0123456789. ").strip())
    s = s.replace("|", " / ").strip(" /")
    return s if len(s) <= n else s[: n - 1] + "…"


def reel_key(client, reel):
    """Variants of one reel are one reel: '2026-11-02 Trial - نسخة 3' -> '2026-11-02 Trial'."""
    base = re.sub(r"\s*-\s*نسخة\s*\d+\s*$", "", reel).strip()
    return f"{client} / {base}"


def notes_of(text):
    """(line_no, line) of every candidate note line, the app's unsent block left out."""
    out, in_app = [], False
    for i, ln in enumerate(text.splitlines(), 1):
        if "<!-- app -->" in ln:
            in_app = True
        if in_app:
            if "<!-- /app -->" in ln:
                in_app = False
            continue
        s = ln.strip()
        if s.startswith(("-", "*", "|")) or re.match(r"\d+\.\s", s):
            out.append((i, ln))
    return out


def scan(root):
    """[{reel, file, line, tag, text, kinds, scope}] of every tagged line in the workspace + memory/edits-log.md."""
    rows, seen = [], set()
    files = sorted(glob.glob(os.path.join(root, "*", "reels", "*", "03_plan", "edits.md"))) if root else []
    for f in files:
        parts = os.path.normpath(f).split(os.sep)
        client, reel = parts[-5], parts[-3]
        key = reel_key(client, reel)
        seen.add(reel.split(" - ")[0].strip().lower())
        try:
            text = open(f, encoding="utf-8").read()
        except OSError:
            continue
        for no, ln in notes_of(text):
            t = tag_of(ln)
            if t:
                rows.append({"reel": key, "file": f, "line": no, "tag": t, "text": clean(ln), "kinds": kinds_of(ln),
                             "scope": (SCOPE_RE.search(ln).group(1).lower() if SCOPE_RE.search(ln) else "")})
    log = os.path.join(SKILL_DIR, "memory", "edits-log.md")
    if os.path.exists(log):
        cur = None
        for no, ln in enumerate(open(log, encoding="utf-8").read().splitlines(), 1):
            m = re.match(r"##\s+\d{4}-\d\d-\d\d\s+(.+?)\s*/\s*(.+?)(?:\s{2,}|\s*\(|$)", ln)
            if m:
                c_, r_ = m.group(1).strip(), m.group(2).strip()
                cur = None if any(r_.lower().startswith(s) or s.startswith(r_.lower()) for s in seen) else reel_key(c_, r_)
                continue
            t = tag_of(ln) if cur else None
            if t:
                rows.append({"reel": cur, "file": log, "line": no, "tag": t, "text": clean(ln), "kinds": kinds_of(ln),
                             "scope": (SCOPE_RE.search(ln).group(1).lower() if SCOPE_RE.search(ln) else "")})
    return rows, len(files)


def rules_by_kind():
    """kind -> [rule numbers of ziad-rules.md about that kind]. A rule's kind = the FIRST kind named in its first clause (its
    subject: rule 5 "The name pill / lower third never sits over the opening face shot" is a pill rule, not a face rule); a later
    "Also ..." sentence of a rule adds its own subject (rule 6: "Also no dark empty frame at the end" -> black)."""
    f = os.path.join(SKILL_DIR, "memory", "ziad-rules.md")
    out = {}
    if not os.path.exists(f):
        return out
    for ln in open(f, encoding="utf-8").read().splitlines():
        m = re.match(r"\s*(\d+)\.\s+(.*)", ln)
        if not m:
            continue
        body = m.group(2)
        parts = [re.split(r":\s|\.\s|;\s", body, maxsplit=1)[0]] + re.findall(r"\bAlso ([^.]+)", body)
        for part in parts:
            hits = sorted((rx.search(part).start(), k) for k, _, rx in KIND_RE if rx.search(part))
            if hits:
                out.setdefault(hits[0][1], []).append(int(m.group(1)))
    return out


def group(rows, tag="mistake"):
    by = {}
    for r in rows:
        if r["tag"] != tag:
            continue
        for k in (r["kinds"] or ["other"]):
            by.setdefault(k, []).append(r)
    return by


def report(rows, n_files, root, min_reels=2, show_all=False, only=None):
    rk = rules_by_kind()
    lab = {k: l for k, l, _ in KINDS} | {"other": "no keyword matched (read these by hand)"}
    by = group(rows)
    mis = [r for r in rows if r["tag"] == "mistake"]
    gen = [r for r in rows if r["tag"] == "general"]
    print(f"# mistakes.py: Ziad's [mistake] notes grouped by kind (read-only: nothing becomes a rule without his one-line OK)")
    print(f"scanned {n_files} edits.md under {root or '(no workspace)'} + memory/edits-log.md: {len(mis)} mistake lines in "
          f"{len({r['reel'] for r in mis})} reels; tags: " + ", ".join(f"{t} {sum(1 for r in rows if r['tag'] == t)}" for t in TAGS))
    items = []
    for k, rs in by.items():
        reels = sorted({r["reel"] for r in rs})
        if only and k != only:
            continue
        if not only and not show_all and (len(reels) < min_reels or k == "other"):
            continue
        items.append((k, reels, rs))
    items.sort(key=lambda x: (-len(x[1]), -len(x[2]), x[0]))
    if not items:
        print(f"\nno kind seen in {min_reels}+ reels" + (" (use --all to see every kind)" if not show_all else ""))
    for i, (k, reels, rs) in enumerate(items, 1):
        rules = rk.get(k, [])
        state = (f"ziad-rules {', '.join(map(str, rules))} already covers this kind: if these lines are newer than the rule it came "
                 "back = a skill-doctor case (a check / default is missing), not a new rule"
                 if rules else ("CANDIDATE for an [auto x2] rule" if len(reels) >= 2 else "one reel only: a ✗ lesson for now"))
        print(f"\n{i}. [{k}] {lab.get(k, k)}: {len(reels)} reel(s), {len(rs)} line(s)  -> {state}")
        cap = 40 if only else 6
        for r in rs[:cap]:
            loc = "edits.md" if r["file"].endswith("edits.md") else "edits-log.md"
            print(f"   - {r['reel']}  ({loc}:{r['line']}): {r['text']}")
        if len(rs) > cap:
            print(f"   ... +{len(rs) - cap} more (--kind {k})")
    if gen and not only:
        print(f"\n(old tag 'general' (before 2026-10-05): {len(gen)} line(s) in {len({r['reel'] for r in gen})} reel(s): not counted; "
              "Ziad re-tags them if he wants)")
    if items and not only:
        print("\nAsk Ziad in ONE line: «اعتمد <أرقام> كقواعد ثابتة؟» -> each OK'd CANDIDATE goes into ziad-rules.md as `[auto xN]` "
              "(handover-memory.md step 3, rewrite any line it contradicts in the same patch); a 'came back' item goes to the "
              "skill doctor instead.")
    return [{"kind": k, "label": lab.get(k, k), "reels": reels, "rules": rk.get(k, []),
             "lines": [{kk: r[kk] for kk in ("reel", "file", "line", "text", "scope")} for r in rs]} for k, reels, rs in items]


def scope_check(p):
    """Chat 3: every note line of the reel's newest block (not the app's) has a reading and a scope. Prints the ones that miss."""
    f = os.path.join(p, "03_plan", "edits.md")
    if not os.path.exists(f):
        print(f"scope: no 03_plan/edits.md in {p}")
        return 0
    text = open(f, encoding="utf-8").read()
    text = re.sub(r"<!-- app -->.*?<!-- /app -->", "", text, flags=re.S)
    blocks = [b for b in re.split(r"(?m)^(?=## )", text) if b.startswith("## ")]
    if not blocks:
        print("scope: no '## ' block yet")
        return 0
    b = blocks[-1]
    head = b.splitlines()[0]
    miss = []
    for no, ln in notes_of(b):
        if not tag_of(ln):
            continue
        need = []
        if not SCOPE_RE.search(ln):
            need.append("scope (scene) / (kind: ...) / (all)")
        if not READING_RE.search(ln):
            need.append("reading (= what he means)")
        if need:
            miss.append((clean(ln, 140), need))
    print(f"scope check of «{head[3:].strip()}»: {len(miss)} note line(s) without a reading or a scope")
    for t, need in miss:
        print(f"   ! {t}  -> add: {', '.join(need)}")
    return len(miss)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", help="workspace folder with <client>/reels/<reel> (default: locanda.py root)")
    ap.add_argument("--min", type=int, default=2, help="a kind is a candidate from this many different reels (default 2)")
    ap.add_argument("--all", action="store_true", help="list every kind, also single-reel ones")
    ap.add_argument("--kind", help="every line of one kind: " + ", ".join(k for k, _, _ in KINDS) + ", other")
    ap.add_argument("--json", help="also write the list as JSON to this file")
    ap.add_argument("--scope", metavar="REEL", help="check one reel's newest notes block for a reading + scope per line")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    if a.scope:
        try:
            from locanda import find
            p = find(a.scope)
        except SystemExit:
            p = a.scope
        scope_check(p)
        return
    root = workspace(a.root)
    rows, n = scan(root)
    out = report(rows, n, root, a.min, a.all, a.kind)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        print(f"\n-> {a.json}")


if __name__ == "__main__":
    main()
