#!/usr/bin/env python3
"""The client's direction in one place (patch 173, DELIVERY-REVIEW.md #7): what every new reel for this client starts from, how
complete it is, and what the client said that is not merged into notes.md yet.

    python client_direction.py <client folder | reel folder>          the direction + the meter + what is not merged (text)
    python client_direction.py <client folder | reel folder> --json   the same as JSON (the app's «اتجاه العميل» card)

Read-only: never writes anything. gate.py prints line() as "CLIENT DIRECTION: ..." at the chat start.
"""
import json
import os
import re
import sys

from _common import load

SECTIONS = [("rules", r"client rules"), ("spelling", r"caption spelling"), ("rejects", r"rejects"), ("likes", r"likes"),
            ("locked", r"locked from old work"), ("signature", r"signature")]
VIDEO = (".mp4", ".mov", ".m4v", ".webm", ".mkv")


def _load(p, default):
    try:
        return load(p) if os.path.exists(p) else default
    except Exception:  # noqa: BLE001
        return default


def client_of(path):
    """A reel folder -> its client folder; a client folder stays."""
    t = os.path.abspath(path)
    if os.path.isdir(os.path.join(t, "03_plan")):
        up = os.path.dirname(t)
        return os.path.dirname(up) if os.path.basename(up) == "reels" else t
    return t


def notes_sections(cdir):
    """notes.md bullets per known section ({key: [lines]}), placeholder bullets ('-', '(none yet)') left out."""
    out = {k: [] for k, _ in SECTIONS}
    f = os.path.join(cdir, "notes.md")
    if not os.path.exists(f):
        return out
    cur = None
    for ln in open(f, encoding="utf-8"):
        t = ln.strip()
        if t.startswith("## "):
            h = t[3:].lower()
            cur = next((k for k, rx in SECTIONS if re.match(rx, h)), None)
        elif cur and t.startswith(("-", "*")):
            b = t.lstrip("-* ").strip()
            if b and not re.fullmatch(r"\(?(none|nothing|empty)[^)]*\)?|\.\.\.|-|—", b, re.I):
                out[cur].append(b)
    return out


def look(cdir):
    st = _load(os.path.join(cdir, "style.json"), {}) or {}
    lk = st.get("look")
    if isinstance(lk, str):
        return {"approved": bool(lk.strip()), "text": lk.strip()}
    if not isinstance(lk, dict):
        return {"approved": False, "text": ""}
    txt = lk.get("summary") or "; ".join(f"{k}: {v}" for k, v in lk.items() if k not in ("approved", "_about", "approved_said") and isinstance(v, str))
    return {"approved": bool(lk.get("approved")), "text": str(txt)[:400]}


def cover_style(cdir):
    cv = _load(os.path.join(cdir, "cover.json"), {}) or {}
    styles = sorted(f[:-5] for f in os.listdir(os.path.join(cdir, "cover_styles")) if f.endswith(".html") and not f.startswith("_")) \
        if os.path.isdir(os.path.join(cdir, "cover_styles")) else []
    return {"style": cv.get("style") or "", "shortlist": cv.get("shortlist") or [], "styles": styles}


def refs_info(cdir):
    d = os.path.join(cdir, "refs")
    files = sorted(f for f in os.listdir(d) if f.lower().endswith(VIDEO)) if os.path.isdir(d) else []
    st = os.path.join(d, "_study")
    studied = os.path.isdir(st) and any(f.endswith((".json", ".md")) for f in os.listdir(st))
    return {"files": len(files), "studied": studied, "frameio_picked": os.path.exists(os.path.join(d, "_frameio", "picked.md"))}


def reels_of(cdir):
    rd = os.path.join(cdir, "reels")
    return [os.path.join(rd, r) for r in sorted(os.listdir(rd)) if os.path.isdir(os.path.join(rd, r, "03_plan"))] if os.path.isdir(rd) else []


def last_approved(cdir):
    """The newest reel whose preview Ziad approved (or the client approved): its name + contact sheet (06_render)."""
    best = None
    for p in reels_of(cdir):
        g = _load(os.path.join(p, "03_plan", "approvals.json"), {}) or {}
        cs = _load(os.path.join(p, "03_plan", "client_status.json"), {}) or {}
        at = (g.get("preview") or {}).get("at") or ((g.get("reopened") or [{}])[-1].get("was") or {}).get("at") or (cs.get("approved") or {}).get("at") or ""
        if not at:
            continue
        sheets = []
        for d in (os.path.join(p, "06_render"), os.path.join(p, "06_render", "lite")):
            if os.path.isdir(d):
                sheets += [os.path.join(d, f) for f in os.listdir(d) if f.endswith("_contact.jpg")]
        if best is None or at > best["at"]:
            best = {"reel": os.path.basename(p), "at": at,
                    "sheet": os.path.relpath(max(sheets, key=os.path.getmtime), cdir).replace("\\", "/") if sheets else ""}
    return best


def top_asks(cdir, n=6):
    """The kinds the client asks for most in Frame.io comments (frameio_notes kinds), by the number of videos."""
    recs = _load(os.path.join(cdir, "_learn", "frameio", "comments.json"), []) or []
    by = {}
    for r in recs:
        for k in r.get("kinds") or []:
            if k in ("approval", "other"):
                continue
            by.setdefault(k, {"videos": set(), "n": 0, "example": ""})
            by[k]["videos"].add(r.get("asset", ""))
            by[k]["n"] += 1
            by[k]["example"] = by[k]["example"] or str(r.get("text", ""))[:80]
    top = sorted(by.items(), key=lambda kv: (-len(kv[1]["videos"]), -kv[1]["n"]))[:n]
    return [{"kind": k, "videos": len(v["videos"]), "comments": v["n"], "example": v["example"]} for k, v in top]


def _norm(s):
    return re.sub(r"[\sً-ْـ«»\"'.,،:;!?()\[\]-]+", "", str(s or "")).lower()


def not_merged(cdir):
    """What the client said that notes.md does not have yet:
    frameio = Frame.io comments not written into notes.md (frameio_notes done not run);
    rules = client-change items ticked "client rule" whose words are not in notes.md;
    handovers = this client's reels whose Handover (the round's lessons) is pending / queued."""
    recs = _load(os.path.join(cdir, "_learn", "frameio", "comments.json"), []) or []
    fio = sum(1 for r in recs if not r.get("learned"))
    notes = _norm(open(os.path.join(cdir, "notes.md"), encoding="utf-8").read()) if os.path.exists(os.path.join(cdir, "notes.md")) else ""
    rules, hand = [], []
    for p in reels_of(cdir):
        for it in _load(os.path.join(p, "03_plan", "client_changes.json"), []) or []:
            if not it.get("rule"):
                continue
            t = _norm(it.get("text"))
            if t and t[:24] not in notes:
                rules.append({"reel": os.path.basename(p), "text": str(it.get("text", ""))[:120]})
        h = _load(os.path.join(p, "03_plan", "handover.json"), {}) or {}
        if h.get("state") in ("pending", "queued"):
            hand.append(os.path.basename(p))
    return {"frameio": fio, "rules": rules, "handovers": hand}


METER = [("identity", "الهوية (ألوان + خطوط)"), ("look", "الستايل العام معتمد"), ("rules", "قواعد العميل في الملاحظات"),
         ("signature", "توقيع العميل (اللي بيخلي ريلزه سلسلة)"), ("cover", "ستايل الكافر"), ("refs", "الريفرنسات متدرسة"),
         ("frameio", "مشروع Frame.io")]


def direction(path):
    """Everything the app's «اتجاه العميل» card shows (read-only)."""
    cdir = client_of(path)
    cj = _load(os.path.join(cdir, "client.json"), {}) or {}
    sec = notes_sections(cdir)
    lk = look(cdir)
    cv = cover_style(cdir)
    rf = refs_info(cdir)
    fio = _load(os.path.join(cdir, "frameio.json"), {}) or {}
    st = _load(os.path.join(cdir, "style.json"), {}) or {}
    tdir = os.path.join(cdir, "templates")
    templates = sorted(t for t in os.listdir(tdir) if os.path.exists(os.path.join(tdir, t, "meta.json"))) if os.path.isdir(tdir) else []
    have = {"identity": bool(cj.get("colors")) and bool(cj.get("fonts")), "look": lk["approved"], "rules": bool(sec["rules"] or sec["rejects"] or sec["likes"]),
            "signature": bool(sec["signature"]), "cover": bool(cv["style"]), "refs": rf["studied"], "frameio": bool(fio.get("project_id"))}
    return {"client": os.path.basename(cdir), "name": cj.get("name") or os.path.basename(cdir), "handle": cj.get("handle", ""),
            "notes": sec, "look": lk, "cover": cv, "template": st.get("template") or "", "templates": templates,
            "frameio": {"project": fio.get("project", ""), "project_id": fio.get("project_id", "")}, "refs": rf,
            "last_approved": last_approved(cdir), "top_asks": top_asks(cdir), "not_merged": not_merged(cdir),
            "meter": {"have": sum(have.values()), "of": len(METER),
                      "items": [{"key": k, "label": lbl, "ok": have[k]} for k, lbl in METER]}}


def line(path):
    """One line for gate.py at the chat start ("" when the direction is complete and everything is merged)."""
    try:
        d = direction(path)
    except Exception as e:  # noqa: BLE001   a check never blocks the chat start
        return f"(client direction skipped: {e})"
    m, nm = d["meter"], d["not_merged"]
    parts = []
    if m["have"] < m["of"]:
        miss = [i["key"] for i in m["items"] if not i["ok"]]
        parts.append(f"{m['have']}/{m['of']} set up (missing: {', '.join(miss)})")
    if nm["frameio"]:
        parts.append(f"{nm['frameio']} Frame.io comment(s) not in notes.md yet (see the FRAME.IO line)")
    if nm["rules"]:
        parts.append(f"{len(nm['rules'])} client change(s) ticked 'client rule' not in notes.md: "
                     + " | ".join(f"{r['reel']}: {r['text'][:60]}" for r in nm["rules"][:4]) + " -> add each under '## Client rules' first")
    if nm["handovers"]:
        parts.append(f"Handover pending on {len(nm['handovers'])} reel(s) ({', '.join(nm['handovers'][:4])}): their lessons are not in "
                     "notes.md yet; read their 03_plan/edits.md + client_changes.md before planning")
    return ("CLIENT DIRECTION (patch 173; the app's «اتجاه العميل»): " + " ; ".join(parts)) if parts else ""


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    d = direction(sys.argv[1])
    if "--json" in sys.argv:
        print(json.dumps(d, ensure_ascii=False, indent=1))
        return
    print(f"# Client direction: {d['name']} {d['handle']}  ({d['meter']['have']}/{d['meter']['of']})")
    for i in d["meter"]["items"]:
        print(f"  [{'x' if i['ok'] else ' '}] {i['key']}")
    for k, v in d["notes"].items():
        if v:
            print(f"## {k}\n" + "\n".join(f"- {x}" for x in v[:12]))
    print(f"look: {'approved' if d['look']['approved'] else 'NOT approved'}: {d['look']['text'][:200]}")
    print(f"cover style: {d['cover']['style'] or '-'} (shortlist {d['cover']['shortlist']}); template: {d['template'] or '-'}; "
          f"Frame.io project: {d['frameio']['project'] or '-'}; refs: {d['refs']['files']} ({'studied' if d['refs']['studied'] else 'not studied'})")
    if d["last_approved"]:
        print(f"last approved reel: {d['last_approved']['reel']} ({d['last_approved']['sheet'] or 'no contact sheet'})")
    for a in d["top_asks"]:
        print(f"client asks: {a['kind']} on {a['videos']} video(s) ({a['comments']}x), e.g. {a['example']}")
    ln = line(sys.argv[1])
    if ln:
        print(ln)


if __name__ == "__main__":
    main()
