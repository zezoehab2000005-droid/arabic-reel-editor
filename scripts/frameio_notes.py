#!/usr/bin/env python3
"""Client review notes from Frame.io: what the client (or Ziad) asked to change on earlier videos, kept per client so the next
reel does it right the first time (Ziad 2026-10-18: "احط لينك فريم io ... ياخد التعديلات من الفيديوهات للعملاء وينفذها").

    python frameio_notes.py link <client|reel> <frame.io url> [--note "<what it is>"]   remember a Frame.io link for the client
    python frameio_notes.py add  <client|reel> <file> [...]        store comments: the JSON of scripts/frameio_extract.js, or a
                                                                    Frame.io "Export Comments" file (Comma Separated .csv / Plain Text .txt)
    python frameio_notes.py report <client|reel> [--all]           the notes grouped by kind (music, captions, cut ...), repeats first;
                                                                    only the ones not yet written into notes.md unless --all
    python frameio_notes.py done <client|reel>                     after Claude wrote them into notes.md: stop printing them
    python frameio_notes.py summary <client|reel>                  one line for gate.py (empty when nothing is new)

  Official API (frameio_api.py, read-only; setup once: references/frameio.md 2C):
    python frameio_notes.py setup                                  write the private config (%USERPROFILE%\\.locanda\\frameio\\config.json)
    python frameio_notes.py login [--url "<address after Allow>"]  Ziad signs in to Adobe once; the refresh token is cached there
    python frameio_notes.py status                                 config / login state (never prints a secret)
    python frameio_notes.py pull <client|reel> <next.frame.io url> [--note ".."]   read every comment under a project / folder /
                                                                    video link (all versions) and store it like `add`
    python frameio_notes.py changes <reel> [<next.frame.io url>] [--file <file|stack id>]
                                                                    the open comments on the reel's Frame.io versions -> 03_plan/client_frameio.json
                                                                    (the app's tab 7 "client changes"). Without a URL, with the reel's own
                                                                    share / view link, or with --file, it reads ONLY the reel's own stack
                                                                    (03_plan/frameio_upload.json, patch 168), never a whole project
    python frameio_notes.py refs <client|reel> <next.frame.io url> [--max 6] [--quality efficient] [--reuse]
                                                                    pull + choose the version of each video the client liked
                                                                    (approval comment > "بعد التعديل" / final > newest after notes),
                                                                    download them into <client>/refs/ + refs/_frameio/picked.md

Storage: <client>/_learn/frameio/comments.json (one record per comment, deduped) and links.json. <client|reel> = a client name in the
workspace, a client folder, or a reel folder ($P). Without the API set up, Claude reads the link in the in-app browser after Ziad
signs in: references/frameio.md. Exit 0 always except bad arguments (2) and a failed setup / login / pull (3: use the browser way).
"""
import argparse
import csv
import datetime
import hashlib
import io
import json
import os
import re
import sys

from _common import load, save

# kind -> words that name it in a review note (Arabic as clients write it + English)
KINDS = [
    ("music", r"موسيق|ميوزك|مزيك|اغني|أغني|music|song|track|بيت\b|beat"),
    ("sound", r"صوت|sfx|ساوند|sound|audio|نويز|noise|عالي|واطي|volume|مكس|mix|ايكو|صدى|echo"),
    ("captions", r"كابشن|caption|ترجم|subtitle|كتاب[هة]|الكلام المكتوب|خط\b|فونت|font|إملا|املا|غلط|spelling|typo|تصحيح لغوي|"
                 r"^\S+ مش \S+\.?$|\*|[֐-׿]"),   # "word**" = write this word exactly as said (Agency Q/Client B 2026-09); Hebrew words
    ("text-on-screen", r"تايتل|title|عنوان|نص\b|text|جمل[هة] على|lower ?third|اسم"),
    ("cut", r"قص|اقطع|شيل|احذف|cut|trim|remove|اختصر|طويل|قصر|سرع|بطء|بطي|pace|rhythm|ريتم|وقف[هة]|pause|jump"),
    ("color", r"لون|الوان|ألوان|color|colour|grade|جريد|اضاء|إضاء|غامق|فاتح|bright|dark|saturat|سكين|skin"),
    ("brand", r"لوجو|logo|براند|brand|هوي[هة]|identity|handle|cta|كول تو|تابعو|follow"),
    ("motion", r"موشن|motion|انيميشن|animation|ترانزيشن|transition|زوم|zoom|حرك[هة]|افكت|effect|جرافيك|graphic"),
    ("footage", r"لقط[هة]|shot|b-?roll|بي رول|فوتيج|footage|صور[هة]|image|فيديو تاني|كادر|frame|framing|زاوي[هة]"),
    ("approval", r"تمام|حلو|ممتاز|جميل|perfect|great|approved|موافق|عاش|👍|❤|🔥"),
]
KIND_RE = [(k, re.compile(p, re.I)) for k, p in KINDS]
TC = re.compile(r"\b(\d{1,2}):(\d{2}):(\d{2})(?:[:;.](\d{2}))?\b")


def _root():
    from locanda import root
    return root(required=False)


def client_dir(target):
    """client name | client folder | reel folder -> the client folder (made if it is a known workspace client)."""
    t = os.path.abspath(target)
    if os.path.isdir(os.path.join(t, "03_plan")):              # a reel: <client>/reels/<reel>
        up = os.path.dirname(t)
        return os.path.dirname(up) if os.path.basename(up) == "reels" else t
    if os.path.isdir(t):
        return t
    r = _root()
    if r:
        for d in os.listdir(r):
            if d.lower() == target.strip().lower() and os.path.isdir(os.path.join(r, d)):
                return os.path.join(r, d)
    sys.exit(f"'{target}' is not a client, client folder or reel folder (new client: locanda.py new-client <name> first)")


def store(cdir):
    d = os.path.join(cdir, "_learn", "frameio")
    os.makedirs(d, exist_ok=True)
    return d


def _load(p, default):
    try:
        return load(p) if os.path.exists(p) else default
    except Exception:  # noqa: BLE001
        return default


FPS = 30            # every Locanda render is 30 fps (_common.FPS)


def tc_seconds(tc, fps=None):
    """HH:MM:SS:FF -> seconds. Patch 168: the frames are read at the reel's fps (30), not 25: Nissan 00:00:57:27 was 58.08 s
    (the truth 57.90). A client's old videos of unknown fps use 30 too (there it only orders the notes)."""
    m = TC.search(tc or "")
    if not m:
        return None
    h, mi, s, f = (int(x) if x else 0 for x in m.groups())
    return round(h * 3600 + mi * 60 + s + f / float(fps or FPS), 3)


def reel_fps(reel):
    """The fps of the reel's renders: 06_render/qa.md says it ('1080x1920, 30.00 fps'); else 30."""
    try:
        m = re.search(r"([\d.]+)\s*fps", open(os.path.join(reel, "06_render", "qa.md"), encoding="utf-8").read(2000))
        v = float(m.group(1)) if m else 0
        return v if 10 <= v <= 120 else FPS
    except (OSError, ValueError):
        return FPS


def kinds_of(text):
    ks = [k for k, rx in KIND_RE if rx.search(text or "")]
    if "approval" in ks and len(ks) > 1:
        ks.remove("approval")          # "حلو بس غيروا الموسيقى" is a music note, not an approval
    return ks or ["other"]


def rec_id(r):
    return hashlib.sha1("|".join([r.get("asset", ""), str(r.get("tc", "")), r.get("author", ""), r.get("text", "")]).encode("utf-8")).hexdigest()[:12]


def loose_key(r):
    """Same comment read two ways (browser vs API): the API often has no author for guest reviewers, so match without it."""
    return "|".join([r.get("asset", ""), str(r.get("tc", "")), re.sub(r"\s+", " ", r.get("text", "")).strip()])


def from_extract(d):
    """scripts/frameio_extract.js output (one asset or a list of assets)."""
    out = []
    for a in (d if isinstance(d, list) else [d]):
        for c in a.get("comments", []):
            out.append({"asset": a.get("asset", ""), "version": a.get("version", ""), "folder": a.get("folder_path", ""),
                        "url": a.get("url", ""), "author": c.get("author", ""), "tc": c.get("tc", ""), "text": c.get("text", ""),
                        "replies": c.get("replies", []), "done": bool(c.get("done")), "n": c.get("n")})
            if c.get("id"):
                out[-1]["fio_id"] = c["id"]             # patch 168: Frame.io's own comment id (an edit is the same comment)
    return out


def from_csv(txt, name):
    """Frame.io Export Comments -> Comma Separated. Column names differ between versions: match loosely."""
    rows = list(csv.DictReader(io.StringIO(txt)))
    out = []
    for row in rows:
        low = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        def pick(*keys):
            for key in keys:                       # exact column name first, then a column that contains the word
                if low.get(key):
                    return low[key]
            for key in keys:
                for k, v in low.items():
                    if key in k and v and not re.search(r"number|no|#|id$|count", k):
                        return v
            return ""
        text = pick("comment", "text", "body", "note")
        if not text:
            continue
        out.append({"asset": pick("asset", "file", "clip", "name") or name, "version": pick("version"), "folder": "", "url": "",
                    "author": pick("commenter", "author", "user", "owner"), "tc": pick("timecode", "timestamp", "time", "frame"),
                    "text": text, "replies": [], "done": pick("complete", "status").lower() in ("true", "yes", "1", "completed", "done")})
    return out


def from_txt(txt, name):
    """Frame.io Export Comments -> Plain Text: blocks with a timecode, a name and the comment (format varies; be forgiving)."""
    out, cur = [], None
    for line in txt.splitlines():
        s = line.strip()
        if not s:
            continue
        m = TC.search(s)
        if m and (s.startswith(m.group(0)) or re.match(r"^#?\d+[\s.:-]", s)):
            if cur and cur["text"]:
                out.append(cur)
            rest = s[m.end():].strip(" -–:|\t")
            cur = {"asset": name, "version": "", "folder": "", "url": "", "author": "", "tc": m.group(0), "text": rest, "replies": [], "done": False}
        elif cur is not None:
            if not cur["author"] and not cur["text"] and len(s) < 40:
                cur["author"] = s
            else:
                cur["text"] = (cur["text"] + " " + s).strip()
    if cur and cur["text"]:
        out.append(cur)
    return out


def read_file(f):
    raw = open(f, "rb").read()
    txt = raw.decode("utf-8-sig", errors="replace")
    name = os.path.splitext(os.path.basename(f))[0]
    if f.lower().endswith(".json"):
        return from_extract(json.loads(txt))
    if f.lower().endswith(".csv"):
        return from_csv(txt, name)
    return from_txt(txt, name)


def cmd_add(cdir, files):
    p = os.path.join(store(cdir), "comments.json")
    have = _load(p, [])
    ids = {r["id"] for r in have}
    loose = {loose_key(r) for r in have}
    by_fio = {r["fio_id"]: r for r in have if r.get("fio_id")}
    new = upd = 0
    for f in files:
        for r in read_file(f):
            r["text"] = re.sub(r"\s+", " ", r.get("text", "")).strip()
            if not r["text"]:
                continue
            old = by_fio.get(r.get("fio_id") or "")
            if old is not None:            # patch 168: the same Frame.io comment again: an edited text / a resolve updates it
                if old.get("text") != r["text"]:
                    old["text"], old["learned"] = r["text"], False
                    old["kinds"] = kinds_of(r["text"] + " " + " ".join(x.get("text", "") for x in r.get("replies", [])))
                    upd += 1
                if bool(old.get("done")) != bool(r.get("done")):
                    old["done"] = bool(r.get("done"))
                    upd += 1
                continue
            r["id"] = rec_id(r)
            if r["id"] in ids or loose_key(r) in loose:
                if r.get("fio_id"):        # stored before ids were kept: remember the id from now on
                    for o in have:
                        if not o.get("fio_id") and (o["id"] == r["id"] or loose_key(o) == loose_key(r)):
                            o["fio_id"] = r["fio_id"]
                            by_fio[r["fio_id"]] = o
                            break
                continue
            loose.add(loose_key(r))
            r["sec"] = tc_seconds(r.get("tc"))
            r["kinds"] = kinds_of(r["text"] + " " + " ".join(x.get("text", "") for x in r.get("replies", [])))
            r["added"] = datetime.date.today().isoformat()
            r["learned"] = False
            have.append(r)
            ids.add(r["id"])
            new += 1
    save(have, p)
    print(f"[frameio] {new} new comment(s) stored{f', {upd} updated (edited / resolved)' if upd else ''}, {len(have)} in total -> {p}")


def cmd_link(cdir, url, note):
    p = os.path.join(store(cdir), "links.json")
    links = _load(p, [])
    for l in links:
        if l["url"] == url:
            l["note"] = note or l.get("note", "")
            break
    else:
        links.append({"url": url, "note": note, "added": datetime.date.today().isoformat()})
    save(links, p)
    print(f"[frameio] {len(links)} link(s) for {os.path.basename(cdir)}")


def grouped(recs):
    g = {}
    for r in recs:
        for k in r["kinds"]:
            g.setdefault(k, []).append(r)
    order = [k for k, _ in KINDS] + ["other"]
    return sorted(g.items(), key=lambda kv: (-len({x["asset"] for x in kv[1]}), order.index(kv[0])))


def cmd_report(cdir, all_):
    recs = _load(os.path.join(store(cdir), "comments.json"), [])
    links = _load(os.path.join(store(cdir), "links.json"), [])
    todo = recs if all_ else [r for r in recs if not r.get("learned")]
    print(f"# Frame.io notes: {os.path.basename(cdir)}  ({len(todo)} {'in total' if all_ else 'not in notes.md yet'}, "
          f"{len({r['asset'] for r in recs})} video(s), {len(links)} link(s))")
    for l in links:
        print(f"  link: {l['url']}  {l.get('note', '')}")
    if not todo:
        print("nothing new.")
        return
    for k, rs in grouped(todo):
        vids = {r["asset"] for r in rs}
        tag = "  << REPEATED on %d videos: a client rule" % len(vids) if len(vids) >= 2 and k not in ("approval", "other") else ""
        print(f"\n## {k} ({len(rs)}){tag}")
        for r in sorted(rs, key=lambda r: (r["asset"], r.get("sec") or 0)):
            rep = " | replies: " + " / ".join(f"{x.get('author', '')}: {x.get('text', '')}" for x in r.get("replies", [])) if r.get("replies") else ""
            print(f"- [{r['asset']}{' ' + r['version'] if r.get('version') else ''} @ {r.get('tc') or '?'}] {r.get('author') or '?'}: "
                  f"{r['text']}{' (done)' if r.get('done') else ''}{rep}")
    print("\nNEXT: write the lasting ones into the client's notes.md (Client rules = asked on 2+ videos or said as a rule; Rejects; Likes "
          "= approvals), one short line each with the video name, then: frameio_notes.py done <client>. Notes tied to one moment of an old "
          "video (a typo, one cut) are not rules: skip them unless they show a habit.")


def cmd_done(cdir):
    p = os.path.join(store(cdir), "comments.json")
    recs = _load(p, [])
    n = sum(1 for r in recs if not r.get("learned"))
    for r in recs:
        r["learned"] = True
    save(recs, p)
    print(f"[frameio] {n} comment(s) marked as written into notes.md")


def summary(cdir):
    """One line for gate.py: unlearned comments and links never read."""
    if not cdir:
        return ""
    d = os.path.join(cdir, "_learn", "frameio")
    recs = _load(os.path.join(d, "comments.json"), [])
    links = _load(os.path.join(d, "links.json"), [])
    new = [r for r in recs if not r.get("learned")]
    read_urls = {r.get("url", "") for r in recs}
    unread = [l["url"] for l in links if not any(u.startswith(l["url"].split("?")[0]) for u in read_urls if u) and not l.get("read")]
    parts = []
    if new:
        parts.append(f"{len(new)} review comment(s) from {len({r['asset'] for r in new})} earlier video(s) not yet in notes.md: "
                     f"python $S/scripts/frameio_notes.py report \"{cdir}\"")
    if unread:
        parts.append(f"{len(unread)} Frame.io link(s) not read yet (references/frameio.md): " + " | ".join(unread[:3]))
    return ("FRAME.IO (the client's old review notes: what they asked to change; apply them from the first cut): " + " ; ".join(parts)) if parts else ""


FALLBACK = ("FALL BACK: read the link in the in-app browser (references/frameio.md 2A) or ask Ziad for Export Comments files (2B). "
            "Setting up the API: references/frameio.md 2C.")


def only_this_client(cdir, assets):
    """A Frame.io project is often an agency's (Agency Q: Client B, Shade up, Rosalina, مخبز ... in one project): pulling the project link
    into Client B stored 106 other clients' comments (2026-10-18). When some folders / files carry the client's name, keep only those
    and save the rest aside; when none do (folders named by month only), keep all and warn to paste the client's own folder link."""
    name = os.path.basename(cdir.rstrip("\\/")).strip().lower()
    hit = [a for a in assets if name and (name in (a.get("folder_path") or "").lower() or name in (a.get("asset") or "").lower())]
    if hit and len(hit) < len(assets):
        rest = [a for a in assets if a not in hit]
        save(rest, os.path.join(store(cdir), f"other_clients_in_link_{datetime.date.today().isoformat()}.json"))
        print(f"[frameio] the link covers other clients too: kept {len(hit)} file(s) whose folder / name says '{name}', set aside "
              f"{len(rest)} (other_clients_in_link_*.json). Next time paste the client's own folder link.")
        return hit
    tops = {" / ".join((a.get("folder_path") or "").split(" / ")[:3]) for a in assets}
    if not hit and len(tops) > 3:
        print(f"[frameio] WARNING: {len(tops)} different folders and none says '{name}': if this project has other clients, paste "
              f"{os.path.basename(cdir)}'s own folder link instead.")
    return assets


def cmd_pull(cdir, url, note):
    """Official API: every comment under the link -> raw_api_<date>.json in the store -> cmd_add (same records as the browser way)."""
    import frameio_api
    print(f"[frameio] reading {url} through the Frame.io API (read-only) ...")
    assets = frameio_api.pull(url)
    assets = only_this_client(cdir, assets)
    raw = os.path.join(store(cdir), f"raw_api_{datetime.date.today().isoformat()}.json")
    save(assets, raw)
    n = sum(len(a["comments"]) for a in assets)
    print(f"[frameio] {len(assets)} file(s), {n} comment(s), {sum(1 for a in assets if a['comments'])} file(s) with notes -> {raw}")
    cmd_link(cdir, url, note)
    p = os.path.join(store(cdir), "links.json")
    links = _load(p, [])
    for l in links:
        if l["url"] == url:
            l["read"] = datetime.date.today().isoformat()
            l["via"] = "api"
    save(links, p)
    cmd_add(cdir, [raw])


def upload_record(reel):
    try:
        return load(os.path.join(reel, "03_plan", "frameio_upload.json"))
    except Exception:  # noqa: BLE001
        return {}


def own_link(rec, url):
    """True when url is one of the reel's own Frame.io links (the share the client got, the view link, a file / stack of it)."""
    if not url:
        return True
    u = url.strip().strip('"').rstrip("/")
    if rec.get("share") and u == rec["share"].strip().rstrip("/"):
        return True
    ids = {x for x in [rec.get("stack_id"), rec.get("file_id")] + [v.get("file_id") for v in rec.get("versions") or []] if x}
    return any(i in u for i in ids)


def changes_from(assets, fps=None):
    """The open comments to work on: for each stack (or loose file) the newest version's, plus comments the client left on an
    OLDER version after the newest was uploaded (they still had the old link open). Each comment: key = Frame.io's comment id
    (patch 168), hkey = the old hash key (drafts made before ids were kept carry it). closed = keys of resolved comments."""
    groups = {}
    for a in assets:
        groups.setdefault(a.get("stack_id") or a.get("file_id") or a.get("asset", ""), []).append(a)
    out, closed, files = [], [], []
    for _, vs in groups.items():
        vs = sorted(vs, key=lambda a: (_vnum(a), a.get("created_at") or ""))
        newest = vs[-1]
        files.append(newest)
        for a in vs:
            for c in a.get("comments", []):
                hk = rec_id({"asset": a.get("asset", ""), "tc": c.get("tc", ""), "author": c.get("author", ""), "text": c.get("text", "")})
                key = c.get("id") or hk
                if c.get("done"):
                    closed += [k for k in (key, hk) if k]
                    continue
                if a is not newest and not (c.get("created_at") and newest.get("created_at") and c["created_at"] > newest["created_at"]):
                    continue
                fr = c.get("frame")
                sec = round(fr / float(fps or FPS), 3) if isinstance(fr, int) and not isinstance(fr, bool) else tc_seconds(c.get("tc", ""), fps)
                out.append({"key": key, "hkey": hk, "asset": a.get("asset", ""), "version": a.get("version", ""),
                            "file_id": a.get("file_id", ""), "file_size": a.get("file_size") or 0, "file_at": a.get("created_at", ""),
                            "author": c.get("author", ""), "tc": c.get("tc", ""), "sec": sec, "text": c.get("text", ""),
                            "at": c.get("created_at", ""), "edited": c.get("updated_at", ""), "drawing": bool(c.get("drawing")),
                            "replies": [r.get("text", "") for r in c.get("replies", []) if r.get("text")]})
    return out, sorted(set(closed)), files


def cmd_changes(reel, url="", file_id="", client=None):
    """The app's tab 7 (client changes): the open comments on the reel's Frame.io versions -> <reel>/03_plan/client_frameio.json
    (the app adds them to the draft). Also stored with the client's other comments (learning).
    Patch 168: with no URL, with the reel's own share / view link, or with --file, only the reel's own stack is read
    (03_plan/frameio_upload.json); a pasted project / folder link still works as before (other clients' files set aside).
    client = a frameio_api.Client (tests pass one with recorded answers)."""
    import frameio_api
    cdir = client_dir(reel)
    rec = upload_record(reel)
    fps = reel_fps(reel)
    if rec.get("project_id") and (file_id or own_link(rec, url)):
        if file_id and file_id not in (rec.get("stack_id"), rec.get("file_id")):
            rec = {"project_id": rec["project_id"], "project": rec.get("project", ""), "any_id": file_id}
        print(f"[frameio] reading the reel's own Frame.io upload ({rec.get('project', '')}) for the client's changes ...")
        assets = frameio_api.pull_record(rec, client)
        src = url or rec.get("share") or rec.get("view") or ""
    elif url:
        print(f"[frameio] reading {url} for the client's changes ...")
        assets = only_this_client(cdir, frameio_api.pull(url, client))
        src = url
    else:
        raise frameio_api.FrameioError("no link: this reel was not uploaded from the app yet, paste its Frame.io link")
    raw = os.path.join(store(cdir), f"raw_api_{datetime.date.today().isoformat()}_changes.json")
    save(assets, raw)
    if src:
        cmd_link(cdir, src, f"client changes: {os.path.basename(reel)}")
    cmd_add(cdir, [raw])
    out, closed, files = changes_from(assets, fps)
    save({"url": src, "at": datetime.datetime.now().isoformat(timespec="minutes"), "fps": fps,
          "files": [a.get("asset", "") for a in files],
          "files_info": [{k: a.get(k) for k in ("asset", "version", "file_id", "stack_id", "file_size", "created_at")} for a in files],
          "comments": out, "closed": closed}, os.path.join(reel, "03_plan", "client_frameio.json"))
    print(f"[frameio] {len(out)} open comment(s) on {len(files)} file(s), {len(closed)} resolved -> 03_plan/client_frameio.json")


# ---------- refs: the videos the client liked, downloaded into <client>/refs/ (Ziad 2026-10-18) ----------
FINAL_WORDS = re.compile(r"بعد\s*ا*ل*\s*تعديل|نهائي|final|approved|موافق", re.I)
STEM_DROP = re.compile(r"\.(mp4|mov|m4v|mkv|webm)$|\s*\(\d+\)$|بعد\s*ا*ل*\s*تعديل|نهائي|\bfinal\b|\bapproved\b|[\s_-]*v\d+\b|_\d+$|\bcopy\b",
                       re.I)


def stem_of(name):
    """'client-b 2 v4.mp4', 'client-b 2_1.mp4' -> 'client-b 2'; '7 بعد التعديل.mp4' -> '7': the versions of one video share it."""
    s = name.strip().lower()
    for _ in range(3):
        s = STEM_DROP.sub("", s).strip(" _-.")
    return s or name.lower()


def _vnum(rec):
    m = re.match(r"(\d+) of (\d+)", rec.get("version") or "")
    return int(m.group(1)) if m else 0


def is_approval(text):
    """A short "this is good" comment ("هذا الفيديو ممتاز", "👍", "تمام كدا"): a long note with "حلو" inside is an edit, not a yes."""
    t = (text or "").strip()
    return bool(t) and kinds_of(t) == ["approval"] and len(t.split()) <= 6


def pick_liked(assets, recs=None, max_n=6):
    """Group the versions of each video (folder + name stem), choose the one to study and say why.
    Liked signals, strongest first: an approval comment on a version (that version is taken), a final file named "بعد التعديل" /
    final, the newest version of a video the client reviewed (their notes were applied), else the newest version.
    recs = stored comment records (kinds known); assets = the raw API / browser assets (file ids, versions, comments)."""
    groups = {}
    for a in assets:
        if a.get("media_type") and not str(a["media_type"]).startswith("video"):
            continue
        if not a.get("file_id") and not a.get("url"):
            continue
        groups.setdefault((a.get("folder_path", ""), stem_of(a.get("asset", ""))), []).append(a)
    out = []
    for (folder, stem), vs in groups.items():
        vs = sorted(vs, key=lambda r: (r.get("created_at") or "", _vnum(r), r.get("asset", "")))
        liked = [v for v in vs if any(is_approval(c.get("text", "")) for c in v.get("comments", []))]
        finals = [v for v in vs if FINAL_WORDS.search(v.get("asset", ""))]
        reviewed = sum(len(v.get("comments", [])) for v in vs)
        if liked:
            pick, why, score = liked[-1], "the client approved this version: " + " / ".join(
                c["text"] for c in liked[-1]["comments"] if is_approval(c.get("text", "")))[:120], 3
        elif finals:
            pick, why, score = finals[-1], "the final version after the client's notes (named as final)", 2
        elif reviewed and len(vs) > 1:
            pick, why, score = vs[-1], "the newest version after the client's notes (no notes left on it)" if not vs[-1].get("comments") \
                else "the newest version (the client still had notes on it)", 1.5 if not vs[-1].get("comments") else 1
        else:
            pick, why, score = vs[-1], "the newest version (no review notes on this video)", 0.5
        edits = [{"version": v.get("asset", ""), "tc": c.get("tc", ""), "text": c.get("text", ""),
                  "replies": [r.get("text", "") for r in c.get("replies", [])]}
                 for v in vs if v is not pick or v.get("comments") for c in v.get("comments", [])
                 if not is_approval(c.get("text", ""))]
        out.append({"group": f"{folder} / {stem}".strip(" /"), "folder": folder, "versions": [v.get("asset", "") for v in vs],
                    "pick": pick.get("asset", ""), "file_id": pick.get("file_id", ""), "url": pick.get("url", ""),
                    "created_at": pick.get("created_at", ""), "size_mb": round((pick.get("file_size") or 0) / 1e6, 1),
                    "why": why, "score": score, "client_edits": edits})
    out.sort(key=lambda g: (-g["score"], g["created_at"] or ""), reverse=False)
    top = sorted(out, key=lambda g: (g["score"], g["created_at"] or ""), reverse=True)
    return top[:max_n], top


def _safe(s):
    return re.sub(r'[<>:"/\\|?*]+', "-", s).strip(" .")[:80]


def cmd_refs(cdir, url, note, max_n=6, quality="efficient", reuse=False):
    """Pull the comments (unless --reuse and today's API read of this link exists), choose the videos the client liked, download
    them into <client>/refs/ ("FIO <video> - <file>.mp4"), write refs/_frameio/picked.json + picked.md (why each one, and the edits
    the client asked for on its earlier versions). The app then runs ref_study on refs/ (study once per client)."""
    import frameio_api
    raw = os.path.join(store(cdir), f"raw_api_{datetime.date.today().isoformat()}.json")
    if not (reuse and os.path.exists(raw)):
        cmd_pull(cdir, url, note)
    assets = _load(raw, [])
    picked, allg = pick_liked(assets, max_n=max_n)
    refs = os.path.join(cdir, "refs")
    meta_dir = os.path.join(refs, "_frameio")
    os.makedirs(meta_dir, exist_ok=True)
    old = {g.get("file_id"): g for g in _load(os.path.join(meta_dir, "picked.json"), {}).get("picked", [])}
    print(f"[frameio] {len(allg)} video(s) in the link; taking {len(picked)} the client liked most (max {max_n}):")
    c, acc = frameio_api.account_for(url)
    for g in picked:
        name = _safe(f"FIO {g['group'].split(' / ')[-1]} - {os.path.splitext(g['pick'])[0]}") + ".mp4"
        dest = os.path.join(refs, name)
        g["file"] = name
        print(f"- {g['group']}: {g['pick']}  ({g['why']})")
        if os.path.exists(dest) and old.get(g["file_id"], {}).get("file") == name:
            print("  already in refs/")
            continue
        try:
            frameio_api.download(c, acc, g["file_id"], dest, quality=quality)
        except Exception as e:  # noqa: BLE001   one video failing must not stop the others
            g["file"] = ""
            g["error"] = str(e)[:200]
            print(f"  could not download: {str(e)[:200]}")
    save({"url": url, "made": datetime.datetime.now().isoformat(timespec="seconds"), "quality": quality,
          "picked": picked, "not_picked": [{k: g[k] for k in ("group", "pick", "why", "score")} for g in allg if g not in picked]},
         os.path.join(meta_dir, "picked.json"))
    L = [f"# What the client liked on Frame.io ({datetime.date.today().isoformat()})", f"Link: {url}", "",
         "Each video below is a version the client liked (why), saved in refs/ for ref_study, with the edits they asked for on the way.",
         "Read this WITH the study sheets: the final look = what to keep; the edits = what the client fixed (apply them from the first cut).", ""]
    for g in picked:
        L.append(f"## {g['group']} -> {g['file'] or '(not downloaded: ' + g.get('error', '') + ')'}")
        L.append(f"- picked: {g['pick']} ({g['why']}); versions: {' > '.join(g['versions'])}")
        for e in g["client_edits"][:25]:
            rep = f" (team: {' / '.join(e['replies'])})" if e["replies"] else ""
            L.append(f"- edit on {e['version']} @ {e['tc'] or '?'}: {e['text']}{rep}")
        L.append("")
    write_path = os.path.join(meta_dir, "picked.md")
    with open(write_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))
    print(f"[frameio] -> {write_path}\nNEXT: ref_study.py \"{refs}\" --out \"{os.path.join(refs, '_study')}\" (the app does it), then "
          f"identity_from_refs.py \"{cdir}\" if the client has no approved identity yet.")


def api_cmd(a):
    import frameio_api
    try:
        if a.cmd == "setup":
            frameio_api.ask_credentials() if a.ask else frameio_api.setup()
        elif a.cmd == "status":
            frameio_api.status()
        elif a.cmd == "login":
            redirect = a.url or (a.target if a.target and "code=" in a.target else "")
            if not redirect:
                print("[frameio] 1. this opens Adobe's sign-in page; Ziad signs in himself and clicks Allow.")
                print("          2. the browser then lands on a localhost page that may say 'can't be reached': that is expected.")
                print("          3. copy the WHOLE address bar from that page and give it to: frameio_notes.py login --url \"<address>\"")
                url = frameio_api.login_url()
                print(f"\n{url}\n")
                try:
                    import webbrowser
                    webbrowser.open(url)
                except Exception:  # noqa: BLE001
                    pass
                if sys.stdin and sys.stdin.isatty():
                    redirect = input("paste the address here (or Enter to stop): ").strip()
                if not redirect:
                    return
            frameio_api.finish_login(redirect)
            print("[frameio] logged in. The token is cached in %s (not in the skill). Next: frameio_notes.py pull <client> <url>"
                  % frameio_api.conf_dir())
        else:
            if not a.target or (len(a.rest) < 1 and a.cmd != "changes"):
                sys.exit(f"{a.cmd} needs <client|reel> <next.frame.io url>")
            if a.cmd == "refs":
                cmd_refs(client_dir(a.target), a.rest[0], a.note, max_n=a.max, quality=a.quality, reuse=a.reuse)
            elif a.cmd == "changes":
                if not os.path.isdir(os.path.join(a.target, "03_plan")):
                    sys.exit("changes needs a reel folder")
                cmd_changes(os.path.abspath(a.target), a.rest[0] if a.rest else "", a.file)
            else:
                cmd_pull(client_dir(a.target), a.rest[0], a.note)
    except frameio_api.FrameioError as e:
        print(f"[frameio] API: {e}\n{FALLBACK}")
        sys.exit(3)
    except Exception as e:  # noqa: BLE001   network down, Frame.io changed ...: never leave Ziad stuck
        print(f"[frameio] API failed ({e.__class__.__name__}: {str(e)[:200]})\n{FALLBACK}")
        sys.exit(3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["link", "add", "report", "done", "summary", "pull", "refs", "changes", "setup", "login", "status"])
    ap.add_argument("target", nargs="?")
    ap.add_argument("rest", nargs="*")
    ap.add_argument("--note", default="")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--read", action="store_true", help="link: mark the link as fully read (also links whose comments were all empty)")
    ap.add_argument("--ask", action="store_true", help="setup: ask for client id / secret in the terminal and save them privately")
    ap.add_argument("--url", default="", help="login: the address the browser landed on after Allow")
    ap.add_argument("--max", type=int, default=6, help="refs: how many liked videos to download (one per video, its best version)")
    ap.add_argument("--quality", default="efficient", choices=["efficient", "high_quality", "original"], help="refs: download size")
    ap.add_argument("--reuse", action="store_true", help="refs: use today's API read of the link instead of reading it again")
    ap.add_argument("--file", default="", help="changes: read only this Frame.io file / version stack (default: the reel's own upload)")
    a = ap.parse_args()
    if a.cmd in ("pull", "refs", "changes", "setup", "login", "status"):
        return api_cmd(a)
    if not a.target:
        ap.error(f"{a.cmd} needs <client|reel>")
    cdir = client_dir(a.target)
    if a.cmd == "link":
        if not a.rest:
            sys.exit("link needs the Frame.io url")
        cmd_link(cdir, a.rest[0], a.note)
        if a.read:
            p = os.path.join(store(cdir), "links.json")
            links = _load(p, [])
            for l in links:
                if l["url"] == a.rest[0]:
                    l["read"] = datetime.date.today().isoformat()
            save(links, p)
    elif a.cmd == "add":
        if not a.rest:
            sys.exit("add needs at least one file (extract .json, export .csv or .txt)")
        cmd_add(cdir, a.rest)
    elif a.cmd == "report":
        cmd_report(cdir, a.all)
    elif a.cmd == "done":
        cmd_done(cdir)
    else:
        print(summary(cdir))


if __name__ == "__main__":
    main()
