#!/usr/bin/env python3
"""Clients and reels: the Locanda workspace (shared by Claude and the app).

    python locanda.py root [<folder>]                 show / set the workspace root
    python locanda.py clients                         every client, its reels and where each one stands
    python locanda.py new-client <name>               <root>/<name>/ with client.json, style.json, notes.md, assets/, reels/
    python locanda.py new-reel <client> <title> [--video <file> ...] [--move]
                                                      <root>/<client>/reels/<date> <title>/ with the client's identity + style
    python locanda.py find "<client> / <reel>"        print the reel folder (any part of the names is enough)
    python locanda.py status <reel folder | "client / reel">
                                                      stage, what Claude reads in this stage, and the line to paste in Claude
    python locanda.py learn <reel>                    after Handover (Ziad agreed): reel brand/style -> the client's files

Layout:
    <root>/<client>/client.json   identity (brand.json schema)      style.json  default style + editing choices
                    notes.md      likes / rejects / client rules    assets/     logo, fonts
                    reels/<YYYY-MM-DD title>/   a normal reel project ($P): 01_raw ... 06_render, 03_plan/meta.json
A reel's 03_plan/brand.json and 03_plan/style.json start as copies of the client's; build.py merges style.json over
the preset named in reel.json. Changes flow back only through `learn`, with Ziad's OK.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import sys

from _common import SKILL_DIR, die, load, proj_paths, save

CFG = os.path.join(SKILL_DIR, "memory", "workspace.json")
SUBDIRS = ["01_raw", "02_analysis", "03_plan", "04_assets", "05_build", "06_render"]
VIDEO = (".mp4", ".mov", ".mxf", ".m4v", ".mkv", ".avi")

STAGES = {  # key: (Arabic label, chat, what Claude reads first)
    "new":       ("جديد: التحليل لسه ماشتغلش", "-", "شغّل analyze.py (أو analyze.bat من بره كلود)"),
    "ideas":     ("الأفكار", "Chat 1", "02_analysis/SUMMARY.md, brief.md, brand.json, notes.md of the client"),
    "build":     ("البناء", "Chat 2", "03_plan/NEXT_CHAT.md, then what it lists"),
    "fixes":     ("التعديلات", "Chat 3", "03_plan/FIX_CHAT.md, reel.json, edits.md"),
    "final":     ("الريندر النهائي", "Chat 3", "03_plan/FIX_CHAT.md: run finish.py"),
    "delivered": ("اتسلّم", "-", "nothing: Handover + learn if not done"),
}


def root(required=True):
    r = os.environ.get("LOCANDA_WORKSPACE") or (load(CFG) if os.path.exists(CFG) else {}).get("root")   # env: test servers only
    if required and not (r and os.path.isdir(r)):
        die(f"no workspace root yet: python locanda.py root \"<folder>\"  ({CFG})")
    return r


def safe(name):
    return re.sub(r'[<>:"/\\|?*]+', "-", name).strip(" .")


def clients():
    r = root()
    return sorted(d for d in os.listdir(r) if os.path.isdir(os.path.join(r, d, "reels")))


def reels(client):
    d = os.path.join(root(), client, "reels")
    return sorted((x for x in os.listdir(d) if os.path.isdir(os.path.join(d, x, "03_plan"))), reverse=True)


def find(q):
    """'client / reel' (parts may be fragments) or a path -> reel folder."""
    if os.path.isdir(os.path.join(q, "03_plan")):
        return os.path.abspath(q)
    c, _, rl = (s.strip().lower() for s in q.partition("/"))
    hits = []
    for cl in clients():
        if c and c not in cl.lower():
            continue
        for x in reels(cl):
            if not rl or rl in x.lower():
                hits.append(os.path.join(root(), cl, "reels", x))
    if len(hits) != 1:
        die(f"'{q}': {len(hits)} reels match" + "".join(f"\n  {h}" for h in hits[:12]))
    return hits[0]


def stage(p):
    P = proj_paths(p)
    gates = load(os.path.join(P["plan"], "approvals.json")) if os.path.exists(os.path.join(P["plan"], "approvals.json")) else {}
    outs = os.listdir(P["out"]) if os.path.isdir(P["out"]) else []
    lite = os.path.join(P["out"], "lite")       # patch 166: Locanda's PC sees an editor's renders only as tiny copies (team sync)
    if os.path.isdir(lite):
        outs = sorted(set(outs) | {f for f in os.listdir(lite) if f.endswith(".mp4") and ".sync-conflict-" not in f})
    final = [f for f in outs if f.endswith(".mp4") and "_preview" not in f and "overlay" not in f]
    if final and "preview" in gates:
        return "delivered"
    if "preview" in gates:
        return "final"
    if "treatment" in gates:
        return "fixes" if any("_preview" in f for f in outs) else "build"
    if "board" in gates:
        return "build"
    if not os.path.exists(os.path.join(P["analysis"], "transcript.txt")):
        return "new"
    return "ideas"


def where(p):
    """('client', 'reel') for a reel folder inside the workspace."""
    meta = os.path.join(p, "03_plan", "meta.json")
    if os.path.exists(meta):
        m = load(meta)
        return m.get("client", "?"), os.path.basename(p)
    parts = os.path.normpath(p).split(os.sep)
    return (parts[-3] if len(parts) >= 3 and parts[-2] == "reels" else "?"), parts[-1]


# full-motion reels made from the app's "ريل موشن كامل" (meta.json "kind"); SKILL.md "Full-motion reels" has the rules
KIND_NOTE = {
    "vo": "ريل موشن كامل على فويس أوفر (الشخص مش ظاهر)",
    "ai": "ريل أنيميشن AI: صور مولّدة تتحرك بالموشن أو بـ Omni",
    "music": "ريل موشن على مزيكا من غير كلام (النص في 03_plan/script.md)",
}


PACE_NOTE = {
    "calm": "الرتم: هادي (المتكلم لوحده معظم الريل، لعب بالنص والكابشن، موشن جرافيك في 2-3 لحظات بس)",
    "balanced": "الرتم: متوازن (نص الريل متكلم مع لعب بالنص، والنص التاني مشاهد موشن)",
    "motion": "الرتم: موشن كتير (مشاهد موشن معظم الريل)",
}


# AI edit (patch 104, references/ai-transitions.md): Ziad picks it per reel in the app (meta.json "ai_edit"), the client's style.json is the default
AI_EDIT_NOTE = {
    "transitions": "مونتاج AI: ترانزشنات AI (2-4 كليبات سيدانس / أومني فلاش بتدخل وتطلع من المتكلم ومشاهد الموشن، references/ai-transitions.md)",
    "heavy": "مونتاج AI قوي: كل انتقال بين الأجزاء كليب AI (سيدانس / أومني فلاش) داخل وخارج من المتكلم والموشن + مشاهد AI كبيرة، references/ai-transitions.md",
}


def ai_edit(p):
    """off | transitions | heavy: the reel's meta.json "ai_edit", else the client's style.json "ai_edit", else off."""
    mp = os.path.join(p, "03_plan", "meta.json")
    v = (load(mp).get("ai_edit") if os.path.exists(mp) else None) or ""
    if not v:
        c = os.path.dirname(os.path.dirname(os.path.normpath(p)))
        sp = os.path.join(c, "style.json")
        v = (load(sp).get("ai_edit") if os.path.isfile(sp) else None) or ""
    return v if v in AI_EDIT_NOTE else "off"


def paste_line(p):
    c, r = where(p)
    s = stage(p)
    line = f"/locanda-reel-editor كمل ريل {c} / {r}"
    mp = os.path.join(p, "03_plan", "meta.json")
    kind = (load(mp).get("kind") if os.path.exists(mp) else None) or ""
    if kind in KIND_NOTE and s in ("new", "ideas"):
        line += "، " + KIND_NOTE[kind]
    pace = (load(mp).get("pace") if os.path.exists(mp) else None) or ""
    if pace in PACE_NOTE and s in ("new", "ideas"):
        line += "، " + PACE_NOTE[pace]
    ae = ai_edit(p)
    if ae in AI_EDIT_NOTE and s in ("new", "ideas") and kind not in ("ai", "music"):
        line += "، " + AI_EDIT_NOTE[ae]
    if s == "fixes":
        line += "، تعديلاتي النهائية: ..."
    return line


def cmd_root(a):
    if a.folder:
        os.makedirs(os.path.dirname(CFG), exist_ok=True)
        cfg = load(CFG) if os.path.exists(CFG) else {}
        cfg["root"] = os.path.abspath(a.folder)
        save(cfg, CFG)
    print(root())


def cmd_clients(a):
    for c in clients():
        rs = reels(c)
        print(f"{c}  ({len(rs)} reels)")
        for x in rs:
            print(f"   {STAGES[stage(os.path.join(root(), c, 'reels', x))][0]:<28} {x}")


CLAUDE_MD = """# {name}: Locanda Reels client folder
This folder is the Claude Code project of the client **{name}**. Every reel of this client is its own chat (Chat 1 ideas, Chat 2 build, Chat 3 fixes of THAT reel); never mix two reels in one chat, never touch another client's folder.
Talk to Ziad in simple Egyptian Arabic. Code, file names and design terms in English.

- Start or continue a reel with: `/locanda-reel-editor كمل ريل {name} / <reel folder name>` (the skill loads the workflow, the memory and the gates). To change an old reel: the same line plus `، تعديلاتي: ...`.
- Read `notes.md` (likes, rejects, client rules, Signature) at the start of every chat, with `client.json` (identity) and `style.json` (fixed style or auto).
- If `assets/brand_files/` has files (the client's identity guide: PDF, images, slides), read them at the start of the FIRST reel chat, treat them as the source of the identity (colours, fonts, tone, logo rules, do / don't), and when `client.json` is still the empty template fill it from them and ask Ziad to approve it in the app's "الهوية" tab BEFORE any editing starts.
- Reels live in `reels/<date title>/`. `python ~/.claude/skills/locanda-reel-editor/scripts/locanda.py status "{name} / <reel>"` prints a reel's path, stage and next step.
"""


def write_client_claude_md(d, name, force=False):
    p = os.path.join(d, "CLAUDE.md")
    if force or not os.path.exists(p):
        with open(p, "w", encoding="utf-8") as f:
            f.write(CLAUDE_MD.format(name=name))
        return True
    return False


def cmd_claude_md(a):
    """Backfill CLAUDE.md into every existing client folder (never overwrites)."""
    for c in clients():
        print(("written  " if write_client_claude_md(os.path.join(root(), c), c) else "has one  ") + c)


def cmd_new_client(a):
    if not safe(a.name):  # ".", "..", spaces -> "" would make d the workspace root itself
        die("bad name")
    d = os.path.join(root(), safe(a.name))
    if os.path.exists(os.path.join(d, "client.json")):
        die(f"client exists: {d}")
    for s in ("reels", "assets"):
        os.makedirs(os.path.join(d, s), exist_ok=True)
    b = load(os.path.join(SKILL_DIR, "brand", "_template", "brand.json"))
    b.pop("_about", None)
    b["name"] = a.name
    save(b, os.path.join(d, "client.json"))
    save({"_about": "Merged over styles/<preset>.json by build.py. Only keys you set here override the preset.",
          "preset": "auto", "mode": "auto", "workflow": "ask", "captions": {}, "sound": {}, "music_mood": "", "motion_styles": []},
         os.path.join(d, "style.json"))
    with open(os.path.join(d, "notes.md"), "w", encoding="utf-8") as f:
        f.write(f"# {a.name}\n\n## Likes\n\n## Rejects\n\n## Client rules (from Ziad's edits)\n\nRefs use: spirit\n\n## Locked from old work (Ziad picked these; kept in every reel)\n\n## Signature (what keeps this client's reels one series)\n\n## Reels so far\n")
    write_client_claude_md(d, a.name)
    print(d)
    return d


def cmd_new_reel(a):
    c = next((x for x in clients() if x.lower() == a.client.lower()), None) or die(f"no client '{a.client}': {clients()}")
    cd = os.path.join(root(), c)
    p = os.path.join(cd, "reels", f"{datetime.date.today():%Y-%m-%d} {safe(a.title)}")
    if os.path.exists(p):
        die(f"reel exists: {p}")
    for s in SUBDIRS:
        os.makedirs(os.path.join(p, s))
    shutil.copy2(os.path.join(cd, "client.json"), os.path.join(p, "03_plan", "brand.json"))
    if os.path.exists(os.path.join(cd, "style.json")):
        shutil.copy2(os.path.join(cd, "style.json"), os.path.join(p, "03_plan", "style.json"))
    tpl = (load(os.path.join(cd, "style.json")) if os.path.exists(os.path.join(cd, "style.json")) else {}).get("template")
    tsrc = os.path.join(cd, "templates", tpl or "", "reel.json")
    if tpl and os.path.exists(tsrc):  # the client's default template: Claude starts from it (re-anchored to the new words)
        shutil.copy2(tsrc, os.path.join(p, "03_plan", "template_reel.json"))
    save({"client": c, "title": a.title, "created": datetime.datetime.now().isoformat(timespec="seconds"),
          "template": tpl if tpl and os.path.exists(tsrc) else None}, os.path.join(p, "03_plan", "meta.json"))
    for v in a.video or []:
        (shutil.move if a.move else shutil.copy2)(v, os.path.join(p, "01_raw", os.path.basename(v)))
    print(p)
    return p


def cmd_find(a):
    print(find(a.query))


def cmd_status(a):
    p = find(a.reel)
    s = stage(p)
    c, r = where(p)
    label, chat, reads = STAGES[s]
    print(f"client: {c}\nreel:   {r}\npath:   {p}\nstage:  {s}  ({label}, {chat})\nread:   {reads}")
    print(f"paste in Claude: {paste_line(p)}")


def cmd_learn(a):
    p = find(a.reel)
    c, r = where(p)
    cd = os.path.join(root(), c)
    hist = os.path.join(cd, "_history", f"{datetime.datetime.now():%Y%m%d-%H%M%S}")
    os.makedirs(hist)
    for src, dst in (("brand.json", "client.json"), ("style.json", "style.json")):
        s, d = os.path.join(p, "03_plan", src), os.path.join(cd, dst)
        if os.path.exists(s):
            if os.path.exists(d):
                shutil.copy2(d, os.path.join(hist, dst))
            shutil.copy2(s, d)
            print(f"{src} -> {d}  (old one in {hist})")
    with open(os.path.join(cd, "notes.md"), "a", encoding="utf-8") as f:
        f.write(f"- {datetime.date.today()} {r}: identity/style saved from this reel\n")


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    x = sp.add_parser("root"); x.add_argument("folder", nargs="?"); x.set_defaults(f=cmd_root)
    x = sp.add_parser("clients"); x.set_defaults(f=cmd_clients)
    x = sp.add_parser("claude-md"); x.set_defaults(f=cmd_claude_md)
    x = sp.add_parser("new-client"); x.add_argument("name"); x.set_defaults(f=cmd_new_client)
    x = sp.add_parser("new-reel"); x.add_argument("client"); x.add_argument("title")
    x.add_argument("--video", nargs="*"); x.add_argument("--move", action="store_true"); x.set_defaults(f=cmd_new_reel)
    x = sp.add_parser("find"); x.add_argument("query"); x.set_defaults(f=cmd_find)
    x = sp.add_parser("status"); x.add_argument("reel"); x.set_defaults(f=cmd_status)
    x = sp.add_parser("learn"); x.add_argument("reel"); x.set_defaults(f=cmd_learn)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
