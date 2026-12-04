#!/usr/bin/env python3
"""A new client's trial reel, handed over by the locanda-client-proposal skill (Cowork).

    python from_proposal.py [<Handoff_*.zip | handoff folder | handoff.json>] [--video <raw file> ...] [--move] [--title "<reel title>"]

The proposal skill (run by Ziad or anyone on the team, from any Claude account) gives ONE file: Handoff_<Client>_<date>.zip
(handoff.json, proposal.json, trial_brief.json, avatar, logo, the PDFs). Ziad gets it (WhatsApp / Drive) and says «كمل مونتاج».
A zip is unpacked into <root>/_inbox/<zip name>/. No argument = the newest handoff (zip or folder) in <root>/_inbox/ not imported yet.
This script:
  1. creates the client like the app's new-client form (client.json identity, Google fonts via npm, style.json,
     notes.md with Likes / Rejects / Client rules from the proposal). An existing client keeps its client.json:
     the proposal identity goes only into notes.md and the reel's 03_plan/proposal/.
  2. creates the trial reel (reels/<date> <title>/) with the raw footage if given (--video, or a local path in handoff.json).
  3. writes the reel's plan files the skill already reads: brief.md, vision.md (the musts: binding), client_brief.md,
     proposal_handoff.md (identity mode, options, covers, what goes back), meta.json (pace, source).
  4. marks the handoff imported and prints the reel path and the line to paste in Claude.
"""
import argparse
import datetime
import glob
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "app"))
from _common import die, load, save  # noqa: E402
import locanda  # noqa: E402


def unzip(z):
    """Handoff zip -> <root>/_inbox/<zip name>/ (safe: no path escapes). Returns the folder that holds handoff.json."""
    import zipfile
    dest = os.path.join(locanda.root(), "_inbox", os.path.splitext(os.path.basename(z))[0])
    os.makedirs(dest, exist_ok=True)
    with zipfile.ZipFile(z) as zf:
        for m in zf.infolist():
            out = os.path.realpath(os.path.join(dest, m.filename))
            if not out.startswith(os.path.realpath(dest) + os.sep) and out != os.path.realpath(dest):
                die(f"bad path in zip: {m.filename}")
        zf.extractall(dest)
    found = glob.glob(os.path.join(dest, "**", "handoff.json"), recursive=True)
    if not found:
        die(f"no handoff.json inside {z}")
    return os.path.dirname(min(found, key=len))


def newest_inbox():
    box = os.path.join(locanda.root(), "_inbox")
    os.makedirs(box, exist_ok=True)
    for z in glob.glob(os.path.join(box, "*.zip")):  # a zip dropped in the inbox: unpack once
        if not os.path.isdir(os.path.splitext(z)[0]):
            unzip(z)
    found = [f for f in glob.glob(os.path.join(box, "**", "handoff.json"), recursive=True)
             if not os.path.exists(os.path.join(os.path.dirname(f), "IMPORTED.txt"))]
    if not found:
        die(f"no new handoff in {box}: give the Handoff_*.zip path (python from_proposal.py \"<zip>\")")
    return max(found, key=os.path.getmtime)


def lines(items):
    return "\n".join(f"- {x}" for x in items if str(x).strip())


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.rstrip() + "\n")


def form_from(h, hdir):
    c, idn = h.get("client", {}), h.get("identity", {})
    logo = (h.get("files") or {}).get("logo")
    st = h.get("style") or {}
    return {
        "name": c["name"], "handle": c.get("handle", ""), "tone": c.get("tone", ""),
        "english_subline": bool(c.get("english_subline")), "about": c.get("about", ""),
        "colors": {k: v for k, v in (idn.get("colors") or {}).items() if v},
        "likes": "\n".join(h.get("likes", [])), "rejects": "\n".join(h.get("rejects", [])),
        "logo": os.path.join(hdir, logo) if logo and os.path.exists(os.path.join(hdir, logo)) else "",
        "fonts": idn.get("fonts") or {},
        "style": {"preset": st.get("preset", "auto"), "mode": st.get("mode", "auto"),
                  "workflow": st.get("workflow", "plan"), "music_mood": st.get("music_mood", "")},
    }


def make_client(h, hdir):
    """New client through the app's own setup (same files as the new-client form). Fonts fall back to bundled."""
    import client_setup
    form = form_from(h, hdir)
    try:
        cname, _ = client_setup.create(form, locanda.cmd_new_client, None)
    except RuntimeError as ex:  # a Google font not found / no npm: keep going with the bundled fonts
        print(f"! fonts: {ex} -> using the bundled fonts (fix later with get_font.py)")
        form["fonts"] = {}
        cname, _ = client_setup.create(form, locanda.cmd_new_client, None)
    return cname


def proposal_notes(h):
    idn = h.get("identity", {})
    out = [f"## From the proposal ({h.get('date', '')})",
           f"- Identity: {idn.get('mode', '?')}" + (f" · recommended option {idn.get('recommended')}" if idn.get("recommended") else "")
           + (f" · {idn.get('source_note')}" if idn.get("source_note") else ""),
           f"- Project file: {h.get('project_file', '')}"]
    if h.get("account_notes"):
        out += ["- Account study:"] + [f"  - {x}" for x in h["account_notes"]]
    if idn.get("rules"):
        out += ["- Identity rules:"] + [f"  - {x}" for x in idn["rules"]]
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("handoff", nargs="?")
    ap.add_argument("--video", nargs="*", default=None)
    ap.add_argument("--move", action="store_true")
    ap.add_argument("--title")
    ap.add_argument("--root", help=argparse.SUPPRESS)  # tests only: a temporary workspace
    a = ap.parse_args()
    if a.root:
        locanda.CFG = os.path.join(a.root, "_workspace.json")
        save({"root": a.root}, locanda.CFG)

    hp = a.handoff or newest_inbox()
    if hp.lower().endswith(".zip"):
        if not os.path.isfile(hp):
            die(f"no such file: {hp}")
        hp = unzip(hp)
    if os.path.isdir(hp):
        hp = os.path.join(hp, "handoff.json")
    if not os.path.exists(hp):
        die(f"no handoff.json: {hp}")
    hdir = os.path.dirname(os.path.abspath(hp))
    h = load(hp)
    c = h.get("client") or die("handoff.json has no client")
    if not locanda.safe(c.get("name", "")):
        die("client.name must be a folder-safe name (Latin letters are safest)")

    existing = next((x for x in locanda.clients() if x.lower() == locanda.safe(c["name"]).lower()), None)
    if existing:
        cname = existing
        print(f"client exists: {cname} (client.json kept; the proposal identity is in the reel's 03_plan/proposal/)")
    else:
        cname = make_client(h, hdir)
        print(f"client created: {cname}")
    cdir = os.path.join(locanda.root(), cname)

    files = h.get("files") or {}
    av = files.get("avatar")
    if av and os.path.exists(os.path.join(hdir, av)):
        shutil.copy2(os.path.join(hdir, av), os.path.join(cdir, "assets", "avatar" + os.path.splitext(av)[1].lower()))
    with open(os.path.join(cdir, "notes.md"), "a", encoding="utf-8") as f:
        f.write("\n" + proposal_notes(h))
    st = h.get("style") or {}
    sp = os.path.join(cdir, "style.json")
    if not existing and os.path.exists(sp):
        s = load(sp)
        for k in ("pace", "ai_edit"):
            if st.get(k):
                s[k] = st[k]
        save(s, sp)

    r = h.get("reel") or {}
    vids = a.video if a.video is not None else [v for v in r.get("raw", []) if os.path.isfile(v)]
    links = [v for v in r.get("raw", []) if not os.path.isfile(v)]
    title = a.title or r.get("title") or "Trial"
    p = locanda.cmd_new_reel(argparse.Namespace(client=cname, title=title, video=vids, move=a.move))
    plan = os.path.join(p, "03_plan")

    mp = os.path.join(plan, "meta.json")
    m = load(mp)
    m.update({"source": "proposal", "trial": True, "handoff": hp})
    for k in ("pace", "ai_edit", "kind"):
        if st.get(k) or r.get(k):
            m[k] = r.get(k) or st.get(k)
    save(m, mp)

    write(os.path.join(plan, "brief.md"), f"""# Brief: {cname} / {title}   (from the proposal, {h.get('date', '')})
- Goal (one sentence): {r.get('goal', '')}
- Platform: {r.get('platform', 'Instagram Reels')}        - Target length: {r.get('length', '')}
- CTA: {r.get('cta', '')}                       - Deadline: {r.get('deadline', '')}
- Must-say lines / must-show items: see vision.md (the proposal's musts, binding)
- Client kit: {os.path.join(cdir, 'client.json')}  (exists? y)
- Reference reels (if any): {', '.join(r.get('refs', [])) or '-'}
- Notes from the client: see client_brief.md
- Raw footage: {', '.join(vids) or ', '.join(links) or 'MISSING: ask Ziad for the raw (Drive link / file)'}
- Language on screen: {r.get('language', c.get('tone', ''))}
""")

    musts = h.get("musts", [])
    vis = [f"# Vision: {cname} / {title}   (from the proposal skill, {h.get('date', '')}: Ziad approved the proposal; every line is binding)",
           "> The proposal PDF promises these to the client. Each one must be visible in the video, at the place given.",
           "> In the FIRST preview, write the timecode of each M-line into 06_render/proposal_return.json (see proposal_handoff.md)."]
    vis += [f"- {x.get('id', f'M{i}')}: {x.get('what', '')} ({x.get('where', '')})" for i, x in enumerate(musts, 1)]
    if h.get("hook"):
        vis.append(f"- Hook (first 3 s): {h['hook']}")
    vis += [f"- never: {x}" for x in h.get("dont", [])]
    write(os.path.join(plan, "vision.md"), "\n".join(vis))

    reqs = h.get("client_requests", [])
    write(os.path.join(plan, "client_brief.md"), f"""# Client brief: {cname} (from the proposal skill)
## What the client asked for
{lines(reqs) or '- nothing yet'}
## Who decides / tone
- {c.get('display_name', cname)} · {c.get('handle', '')} · {c.get('tone', '')}
""")

    idn = h.get("identity", {})
    opts = idn.get("options", [])
    opt_txt = "\n".join(f"- {o.get('key')}: {o.get('name', '')} · " + " · ".join(f"{k} {v}" for k, v in (o.get('colors') or {}).items())
                        + ("  (RECOMMENDED: the trial video uses it)" if o.get("key") == idn.get("recommended") else "") for o in opts)
    cv = h.get("covers") or {}
    write(os.path.join(plan, "proposal_handoff.md"), f"""# From the proposal: {cname} / {title}
Source: {hp}
Project file: {h.get('project_file', '')}

## What this reel is
The client's FREE TRIAL video. The proposal PDF (03_plan/proposal/) promises what it shows, so every must in vision.md is binding.
Goal: {r.get('goal', '')}

## Identity ({idn.get('mode', '?')})
{idn.get('source_note', '')}
{('Options (the client will pick one; the reel is built on the recommended one, the covers show every option):' + chr(10) + opt_txt) if opts else 'One identity: client.json (already approved in the proposal). Show the 5-line summary, no full brand intake.'}
Fonts: {', '.join(f"{k}: {(v or {}).get('name', '')}" for k, v in (idn.get('fonts') or {}).items())}
Rules:
{lines(idn.get('rules', [])) or '-'}
Caption:
{lines(idn.get('caption', [])) or '-'}

## Covers ({cv.get('count', 3)})
{lines(cv.get('ideas', []))}
{lines(cv.get('rules', []))}
{"One cover idea in EACH option's colours (labels " + ", ".join(o.get('key', '') for o in opts) + ")." if opts else ''}

## Deliver
{lines(h.get('deliver', []))}

## What goes back to the proposal skill (after the first preview, again after the final)
Write `06_render/proposal_return.json`:
{{"client": "{cname}", "reel": "{title}", "video": "<abs path of the preview/final mp4>", "stage": "preview|final",
  "musts": [{{"id": "M1", "t": "0:01", "done": true, "note": ""}}],
  "covers": [{{"label": "<key or 1>", "file": "<abs path>"}}], "before_frames": [], "notes": ""}}
Then run `python $S/scripts/proposal_return.py $P`: it packs `06_render/Return_<client>_<date>.zip` (the json, a 720p copy of the video, the covers, and 03_plan/proposal/ with proposal.json + trial_brief.json). Tell Ziad in one line: «ابعت الملف ده للي عمل البروبوزال (أو ارجع بيه لسكيل البروبوزال) وقوله الفيديو التجريبي خلص» + the zip path.
""")

    pdir = os.path.join(plan, "proposal")  # everything from the handoff (PDFs, proposal.json, trial_brief.json): goes back in the return zip
    os.makedirs(pdir, exist_ok=True)
    for f in os.listdir(hdir):
        if os.path.isfile(os.path.join(hdir, f)) and f != "IMPORTED.txt":
            shutil.copy2(os.path.join(hdir, f), pdir)

    write(os.path.join(hdir, "IMPORTED.txt"), f"{datetime.datetime.now():%Y-%m-%d %H:%M} -> {p}")
    print(f"reel:   {p}")
    if not vids:
        print("! no raw footage yet: put the raw video in 01_raw (the brief has the link)")
    print(f"paste in Claude: {locanda.paste_line(p)}")


if __name__ == "__main__":
    main()
