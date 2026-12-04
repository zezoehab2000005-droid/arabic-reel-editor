#!/usr/bin/env python3
"""Checks that count (patch 120, P6 of the 2026-11-04 review): one verdict from the check reports of THIS build.

    python check_summary.py <reel>            # print the verdict, write 05_build/check_summary.json (exit 0)

Reads the JSON every check writes on every run (05_build/read_report.json, face_report.json, safe_report.json,
overlap_report.json, size_report.json; each with `ran_at`) and counts the OPEN rows:
  READING   read_check `! READING TIME` rows (ziad-rules 3)
  FACE      face_check graphic rows (`! FACE`); FACE CAPTION / FACE BEHIND are notes until P9 / P13
  SAFE      safe_check rows more than 24 px past the safe box (the same line qa.py uses for a P1); smaller = notes
  OVERLAP / CLIPPED / CROWDED   overlap_check rows; CROSSING is a note
  (SIZE rows, NOT SMOOTH and WORD ORDER are listed as notes, never counted; patch 132: LOW CONTRAST from contrast_check.py is a
  note too, and its rows are listed on the storyboard for Ziad's eye)
  WORD-BY-WORD (patch 124, Ziad: «شكلها بيكون حلو اوقات مش شرط تكون قاعده، المهم يكون ذوق حلو»): a READING row on a 1-2 word
  block that is one word of a line revealed word by word (numbered sibling ids of one beat: b00-a1, b00-a2, b00-f1 ...) is a NOTE, not an open row: judge it by
  eye (each word lands on its spoken word, the whole line is readable together at the end); keep it if it looks good.
A report older than the built page (05_build/hf/index.html) or one that says it did not run = NOT CHECKED (listed, never a pass,
but it does not make build_all exit 4: a reel with no face in the footage would be stuck forever).

Waivers: reel.json "accept_warnings": [{"check": "OVERLAP", "id": "b06-st", "at": 43.5, "reason": "the stamp is meant to hit the cards"}]
  check   READING | FACE | SAFE | OVERLAP | CLIPPED | CROWDED (or read / face / safe / overlap = every kind of that check)
  id      the element id the row names (for SAFE: the text / label the row prints); an overlap pair matches either side;
          "offer:b06-st" or just "b06-st"; a glob like "b00-L*" covers a group (every word of a hand-made caption layer).
          CROWDED rows have no id: give "at" instead.
  at      optional second inside the row's time span (+-0.5 s): only that moment is accepted
  reason  REQUIRED (8+ characters). A waiver without a reason is ignored and listed.
A waived row is not open (no exit 4) but it is NEVER a pass: it is listed to Ziad on the storyboard (the app's board tab and
storyboard.html) and in qa.md with its reason; a waiver that matches nothing is listed as unused (delete it).
build_all.py exits 4 when any row is open (the app shows it amber, like QA's exit 3). REEL_CHECKS=advisory = the old behaviour (exit 0).
"""
import fnmatch
import html
import json
import os
import sys
import time

from _common import load, proj_paths

REPORTS = [("read", "read_report.json"), ("face", "face_report.json"), ("safe", "safe_report.json"), ("overlap", "overlap_report.json"),
           ("size", "size_report.json"), ("contrast", "contrast_report.json")]
REQUIRED = ("read", "face", "safe", "overlap")       # size never counts (notes only)
COUNTED = ("READING", "FACE", "SAFE", "OVERLAP", "CLIPPED", "CROWDED")
CHECK_OF = {"READING": "read", "FACE": "face", "SAFE": "safe", "OVERLAP": "overlap", "CLIPPED": "overlap", "CROWDED": "overlap"}
SAFE_PX = 24          # qa.py: > 24 px past the safe box = P1; up to 24 px is a note
AR = {"READING": "وقت القراية", "FACE": "على الوش", "SAFE": "برا المساحة الآمنة", "OVERLAP": "فوق بعض", "CLIPPED": "مقصوص",
      "CROWDED": "زحمة"}
CAP = 1               # patch 124 (Ziad: «يشتغل مرة يكتشف كل الغلطات ويعملها»): ONE automatic pass that finds every mistake and
                      # fixes them all together; after it the rows still open go to Ziad as they are


def _stamp(s):
    try:
        return time.mktime(time.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError):
        return 0.0


def _read(P, name, fn, page_t):
    """(report or None, why-not-checked or None)"""
    f = os.path.join(P["build"], fn)
    if not os.path.exists(f):
        return None, "no report (the check did not run on this build)"
    try:
        d = load(f)
    except Exception as e:  # noqa: BLE001
        return None, f"unreadable report ({e})"
    if not isinstance(d, dict) or "ran_at" not in d:
        return None, "old report without ran_at (written before patch 120): run the check again"
    if page_t and _stamp(d["ran_at"]) < page_t - 2:
        return None, f"stale: ran {d['ran_at']}, before the last build of the page"
    if d.get("ran") is False:
        return d, f"did not run: {d.get('reason') or '?'}"
    return d, None


def rows_of(name, d):
    """(counted rows, notes) as flat dicts {kind, t, t1, ids, text, line}."""
    out, notes = [], {}

    def note(k, n=1):
        notes[k] = notes.get(k, 0) + n
    if name == "read":
        # patch 124: word-by-word reveals (sibling ids that differ only by a trailing number) are a taste call, not a rule
        import re
        stem = lambda i: re.sub(r"[a-z]?\d+$", "", str(i or ""))  # noqa: E731  (b00-a1, b00-f2 -> b00-: one hook line split in groups)
        num = [r for r in d.get("rows", []) if re.search(r"\d$", str(r.get("id", "")))]
        fam = {}
        for r in num:
            fam.setdefault(stem(r["id"]), []).append(int(r.get("words", 9) or 9))
        # a word-by-word line = 3+ numbered siblings, almost all single words (a list of 2-word items is not one: it still counts)
        wbw = lambda r: (r in num and int(r.get("words", 9) or 9) <= 2 and len(fam[stem(r["id"])]) >= 3  # noqa: E731
                         and sum(fam[stem(r["id"])]) / len(fam[stem(r["id"])]) <= 1.4)
        for r in d.get("rows", []):
            if r.get("short") and wbw(r):
                note("READING WORD-BY-WORD (taste: judge by eye)")
                continue
            if r.get("short"):
                out.append({"kind": "READING", "t": r.get("at", 0), "t1": r.get("at", 0) + r.get("need", 0), "ids": [r.get("id", "")],
                            "text": r.get("text", ""), "line": f"{r.get('have', 0):.2f}s of {r.get('need', 0):.2f}s needed"})
            if r.get("pass") and r.get("snaps"):
                note("NOT SMOOTH")
        if d.get("bidi"):
            note("WORD ORDER", len(d["bidi"]))
    elif name == "face":
        for r in d.get("rows", []):
            if r.get("kind") == "graphic":
                out.append({"kind": "FACE", "t": r.get("t", 0), "t1": r.get("t1", r.get("t", 0)), "ids": [r.get("id", "")],
                            "text": r.get("text", ""), "line": f"{r.get('pct', 0)}% of the face box, {r.get('core', 0)}% of eyes-mouth"})
            else:
                note("FACE " + str(r.get("kind", "")).upper())
    elif name == "safe":
        seen = {}
        for r in d.get("rows", []):
            if float(r.get("px", 0)) <= SAFE_PX:
                note("SAFE <= 24px")
                continue
            k = (r.get("what"), r.get("edge"))
            g = seen.get(k)
            if g:      # one row per element and edge, with its time span and the worst overflow
                g["t1"] = max(g["t1"], r.get("t", 0))
                g["px"] = max(g["px"], r.get("px", 0))
                g["line"] = f"{g['edge']} +{g['px']}px"
                continue
            seen[k] = {"kind": "SAFE", "t": r.get("t", 0), "t1": r.get("t", 0), "ids": [r.get("what", "")], "text": r.get("what", ""),
                       "edge": r.get("edge"), "px": r.get("px", 0), "line": f"{r.get('edge')} +{r.get('px')}px"}
        out += list(seen.values())
    elif name == "overlap":
        for r in d.get("rows", []):
            k = r.get("kind")
            if k not in COUNTED:
                note(k or "?")
                continue
            ids = [x for x in (r.get("a"), r.get("b"), r.get("by")) if x]
            if k == "CROWDED":
                text, line = " | ".join(r.get("blocks", [])[:5]), f"{r.get('count')} blocks (limit {r.get('limit')})"
            elif k == "CLIPPED":
                text, line = r.get("ta", ""), f"cut {r.get('edge')} {r.get('px')}px by [{r.get('by')}]"
            else:
                text, line = f"{r.get('ta', '')} x {r.get('tb', '')}", f"{r.get('what')} {r.get('pct')}%"
            row = {"kind": k, "t": r.get("t", 0), "t1": r.get("t1", r.get("t", 0)), "ids": ids, "text": text, "line": line}
            # overlap_check can name one collision twice (text x caption, then caption x text as "caption-card"): count it once
            dup = next((o for o in out if o["kind"] == k == "OVERLAP" and set(o["ids"]) == set(ids)
                        and o["t"] <= row["t1"] + 0.25 and row["t"] <= o["t1"] + 0.25), None)
            if dup:
                dup["t"], dup["t1"] = min(dup["t"], row["t"]), max(dup["t1"], row["t1"])
                continue
            out.append(row)
    elif name == "contrast":     # patch 132 (advisory): text that does not stand out from what is behind it
        if d.get("rows"):
            note("LOW CONTRAST", len(d["rows"]))
    elif name == "size":
        for k in ("nohero", "small", "glue"):
            if d.get(k):
                note({"nohero": "NO HERO", "small": "SMALL TEXT", "glue": "CAPTION GLUE"}[k], len(d[k]))
    return out, notes


def _idmatch(w, ids):
    """Exact id, the id without its "section:" prefix, or a glob ("b00-L*": every word of a hand-made caption layer)."""
    if not w:
        return False
    glob = any(ch in w for ch in "*?[")
    for i in ids:
        i = str(i)
        short = i.split(":", 1)[-1]
        if i == w or short == w or (glob and (fnmatch.fnmatchcase(i, w) or fnmatch.fnmatchcase(short, w))):
            return True
    return False


def waivers(plan):
    """reel.json accept_warnings -> (valid, invalid) lists."""
    raw = plan.get("accept_warnings") or []
    if isinstance(raw, dict):
        raw = [raw]
    good, bad = [], []
    for w in raw if isinstance(raw, list) else []:
        if not isinstance(w, dict):
            bad.append({"waiver": w, "why": "not an object {check, id, at, reason}"})
            continue
        chk = str(w.get("check", "")).strip()
        kinds = [k for k in COUNTED if k == chk.upper() or CHECK_OF[k] == chk.lower()]
        if not kinds:
            bad.append({"waiver": w, "why": f"unknown check '{chk}' (READING / FACE / SAFE / OVERLAP / CLIPPED / CROWDED)"})
        elif len(str(w.get("reason", "")).strip()) < 8:
            bad.append({"waiver": w, "why": "no reason: a waiver must say why the row is meant (Ziad reads it)"})
        elif not w.get("id") and w.get("at") is None:
            bad.append({"waiver": w, "why": "needs an id or an at"})
        elif w.get("id") and not str(w["id"]).strip("*?[]:. ") and w.get("at") is None:
            bad.append({"waiver": w, "why": "a blanket waiver (id '*' with no at) would accept every row: name the element"})
        else:
            good.append(dict(w, _kinds=kinds, _used=0))
    return good, bad


def _waived(r, ws):
    for w in ws:
        if r["kind"] not in w["_kinds"]:
            continue
        if w.get("id") and not _idmatch(str(w["id"]), r["ids"]):
            continue
        if w.get("at") is not None:
            try:
                at = float(w["at"])
            except (TypeError, ValueError):
                continue
            if not (r["t"] - 0.5 <= at <= r["t1"] + 0.5):
                continue
        w["_used"] += 1
        return w
    return None


def compute(project, write=True):
    P = proj_paths(project)
    idx = os.path.join(P["build"], "hf", "index.html")
    page_t = os.path.getmtime(idx) if os.path.exists(idx) else 0
    rp = os.path.join(P["plan"], "reel.json")
    plan = load(rp) if os.path.exists(rp) else {}
    good, bad = waivers(plan)
    rows, notes, not_run, ran, low = [], {}, [], {}, []
    for name, fn in REPORTS:
        d, why = _read(P, name, fn, page_t)
        if why:
            if name in REQUIRED:
                not_run.append({"check": name, "why": why})
            continue
        ran[name] = d.get("ran_at")
        if name == "contrast":
            low = [{"t": r.get("t", 0), "t1": r.get("t1", r.get("t", 0)), "id": f"{r.get('sec', '')}:{r.get('id', '')}", "text": r.get("text", ""),
                    "ratio": r.get("ratio"), "need": r.get("need")} for r in d.get("rows", [])]
        rs, ns = rows_of(name, d)
        rows += rs
        for k, v in ns.items():
            notes[k] = notes.get(k, 0) + v
    open_, waived = [], []
    for r in sorted(rows, key=lambda x: (x["t"], x["kind"])):
        w = _waived(r, good)
        if w:
            waived.append(dict(r, reason=str(w["reason"]).strip()))
            w.setdefault("_rows", []).append(r)
        else:
            open_.append(r)
    unused = [{k: v for k, v in w.items() if not k.startswith("_")} for w in good if not w["_used"]]
    # one line per waiver (a glob can cover 40 caption words): what it covers, when, and the reason Ziad reads
    used = []
    for w in good:
        rs = w.get("_rows") or []
        if rs:
            used.append({"check": w.get("check"), "id": w.get("id"), "at": w.get("at"), "reason": str(w["reason"]).strip(),
                         "kind": rs[0]["kind"], "rows": len(rs), "t": rs[0]["t"], "t1": max(x["t1"] for x in rs),
                         "texts": [str(x["text"])[:30] for x in rs[:4]]})
    counts = {k: sum(1 for r in open_ if r["kind"] == k) for k in COUNTED}
    S = {"ran_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "page_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(page_t)) if page_t else None,
         "checks_ran": ran, "open_total": len(open_), "open": {k: v for k, v in counts.items() if v}, "rows": open_[:80],
         "waivers": used, "waived": waived[:80], "waived_total": len(waived), "bad_waivers": bad, "unused_waivers": unused, "not_run": not_run, "notes": notes,
         "contrast": low[:30]}
    S["state"] = ("OPEN" if open_ else "NOT CHECKED" if not_run else "ACCEPTED" if waived else "PASS")
    S["pass"] = S["state"] == "PASS"
    if write and os.path.isdir(P["build"]):
        try:
            with open(os.path.join(P["build"], "check_summary.json"), "w", encoding="utf-8") as f:
                json.dump(S, f, ensure_ascii=False, indent=1)
        except OSError:
            pass
    return S


def _span(r):
    s = f"{r['t']:6.2f}s" + (f"-{r['t1']:.2f}s" if r["t1"] > r["t"] + 0.01 else "")
    return f"{s:16s}"


def report(S):
    o = S["open"]
    head = (f"checks: {S['state']}  open {S['open_total']}" + (f" ({', '.join(f'{k} {v}' for k, v in o.items())})" if o else "")
            + f", accepted by waiver {S.get('waived_total', len(S['waived']))}, not checked {len(S['not_run'])}")
    out = [head]
    for r in S["rows"][:30]:
        out.append(f"  ! {r['kind']:<8s} {_span(r)} {r['line']}  [{', '.join(map(str, r['ids']))}] {str(r['text'])[:40]}")
    if S["open_total"] > 30:
        out.append(f"  ... {S['open_total'] - 30} more in 05_build/check_summary.json")
    if S.get("waivers"):
        out.append(f"ACCEPTED BY WAIVER (reel.json accept_warnings; NOT a pass, Ziad sees each one on the board): "
                   f"{S.get('waived_total', 0)} row(s) by {len(S['waivers'])} waiver(s)")
        out += [f"  ~ {w['check']} {w['id'] or ''}{' @' + str(w['at']) if w.get('at') is not None else ''}: {w['rows']} row(s) {_span(w)}"
                f"{' | '.join(w['texts'])}  reason: {w['reason']}" for w in S["waivers"][:20]]
    for b in S["bad_waivers"]:
        out.append(f"! WAIVER IGNORED: {json.dumps(b['waiver'], ensure_ascii=False)[:120]}: {b['why']}")
    for u in S["unused_waivers"]:
        out.append(f"  (unused waiver, matches no row now: delete it) {json.dumps(u, ensure_ascii=False)[:120]}")
    for n in S["not_run"]:
        out.append(f"! NOT CHECKED: {n['check']}: {n['why']} (not a pass: look at that part by eye)")
    if S["notes"]:
        out.append("notes (never counted): " + ", ".join(f"{k} {v}" for k, v in sorted(S["notes"].items())))
    return out


# ---- the fix-pass counter (capped at CAP): build_all and the app both read it
def rounds(P, mode, S):
    """Consecutive builds of this mode that ended with open rows. A clean result resets it. Returns the new count."""
    f = os.path.join(P["build"], ".check_rounds.json")
    try:
        st = load(f) if os.path.exists(f) else {}
    except Exception:  # noqa: BLE001
        st = {}
    n = (int(st.get(mode, {}).get("n", 0)) + 1) if S["open_total"] else 0
    st[mode] = {"n": n, "at": S["ran_at"], "open": S["open_total"]}
    try:
        with open(f, "w", encoding="utf-8") as fh:
            json.dump(st, fh, indent=1)
    except OSError:
        pass
    return n


def advice(S, n, rerun):
    if n > CAP:
        return (f"build_all: {S['open_total']} check row(s) still open after {CAP} fix pass(es): STOP fixing on your own. Show Ziad the "
                "board / preview with these rows listed (the app shows them on the storyboard tab); he decides. Never hide them.")
    return (f"build_all: {S['open_total']} open check row(s) ({', '.join(f'{k} {v}' for k, v in S['open'].items())}): "
            f"05_build/check_summary.json. Fix pass {n} of {CAP}: find EVERY mistake (these rows AND anything else you see on the board) "
            f"and fix them all in reel.json in ONE pass, then run {rerun} again. "
            "A row that is meant by design: reel.json accept_warnings [{check, id, at, reason}] (Ziad sees every waiver with its "
            "reason; it is never a pass). Do not show Ziad this board / preview as clean.")


# ---- the storyboard: the open rows and every waiver, for Ziad
def board_html(S):
    if S["state"] == "PASS":
        body = '<p class="ok">الفحوصات: كله تمام (وقت القراية، الوش، المساحة الآمنة، التداخل).</p>'
    else:
        parts = []
        if S["open_total"]:
            parts.append(f'<p class="bad">لسه في {S["open_total"]} حاجة مفتوحة في الفحوصات: '
                         + "، ".join(f"{AR.get(k, k)} {v}" for k, v in S["open"].items()) + "</p><ul>"
                         + "".join(f'<li><span class="t">{r["t"]:.1f}s</span> {html.escape(AR.get(r["kind"], r["kind"]))}: '
                                   f'{html.escape(str(r["text"])[:50])}</li>' for r in S["rows"][:15]) + "</ul>")
        if S.get("waivers"):
            parts.append(f'<p class="warn">كلود سايب {S.get("waived_total", 0)} حاجة على إنها مقصودة (مش نجاح، القرار ليك):</p><ul>'
                         + "".join(f'<li><span class="t">{w["t"]:.1f}–{w["t1"]:.1f}s</span> {html.escape(AR.get(w["kind"], w["kind"]))} '
                                   f'({w["rows"]}): {html.escape(" | ".join(w["texts"]))}: <b>السبب</b> {html.escape(w["reason"])}</li>'
                                   for w in S["waivers"][:20])
                         + "</ul>")
        if S["not_run"]:
            parts.append('<p class="warn">ما اتفحصش (بصّ عليه بعينك): ' + "، ".join(html.escape(n["check"]) for n in S["not_run"]) + "</p>")
        body = "".join(parts)
    if S.get("contrast"):     # patch 132: advisory, shown even on a PASS (crops in 05_build/contrast_rows.jpg)
        body += (f'<p class="warn">كلام ممكن ميبانش على اللي وراه (تباين ضعيف، بصّ عليه بعينك): {len(S["contrast"])}</p><ul>'
                 + "".join(f'<li><span class="t">{c["t"]:.1f}s</span> {html.escape(str(c["text"])[:40])} '
                           f'({c.get("ratio") or 0:.1f}:1)</li>' for c in S["contrast"][:12]) + "</ul>")
    return ('<!-- checks --><section class="checks"><h2>الفحوصات</h2>' + body
            + '<style>.checks .bad{color:#ffb347}.checks .warn{color:#ffd27a}.checks .ok{color:#7fd69a}.checks li{margin:3px 0}</style>'
              '</section><!-- /checks -->')


def inject_board(P, S):
    """Put the checks block into storyboard.html (after the build_all --board checks), keeping the file's time: the app's
    storyboard round logic follows the frames, not this block."""
    hp = os.path.join(P["build"], "storyboard", "storyboard.html")
    if not os.path.exists(hp):
        return False
    try:
        st = os.stat(hp)
        with open(hp, encoding="utf-8") as f:
            doc = f.read()
        a, b = doc.find("<!-- checks -->"), doc.find("<!-- /checks -->")
        if a >= 0 and b > a:
            doc = doc[:a] + doc[b + len("<!-- /checks -->"):]
        blk = board_html(S)
        i = doc.rfind("</body>")
        if i < 0:
            i = doc.rfind("</html>")
        doc = doc[:i] + blk + doc[i:] if i >= 0 else doc + blk
        with open(hp, "w", encoding="utf-8") as f:
            f.write(doc)
        os.utime(hp, (st.st_atime, st.st_mtime))
        return True
    except OSError:
        return False


def advisory():
    return os.environ.get("REEL_CHECKS", "").lower() == "advisory"


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    S = compute(sys.argv[1])
    print("\n".join(report(S)))


if __name__ == "__main__":
    main()
