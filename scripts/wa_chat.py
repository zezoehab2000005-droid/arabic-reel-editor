#!/usr/bin/env python3
"""The client's WhatsApp chat for one reel: brief, voice notes, links, references, assets (SKILL.md Intake step 0).

    python wa_chat.py import <chat dir> <file|zip|txt>... [--text pasted.txt]   (test / manual import)
    python wa_chat.py transcribe <reel>      voice notes -> text (faster-whisper, local), then client_brief.md again
    python wa_chat.py brief <reel>           03_plan/client_brief.md from 03_plan/client_chat/chat.json

Store   <reel>/03_plan/client_chat/chat.json   [{id, t, who, kind, text, file, urls, secs, tag, note, tr}, ...]
        <reel>/03_plan/client_chat/media/      the voice notes / photos / videos / files from the export
Writes  <reel>/03_plan/client_brief.md         what Claude reads: the brief in order, the references, the assets, what is missing

kind = text | voice | link | image | video | file | missing (media not in the export) | system
tag  = brief | ref | asset | ignore  (the app guesses one, Ziad changes it on the screen)
Accepts the "Export chat" zip (Android or iPhone, Arabic or English phone), its .txt, loose voice notes / photos, and messages
copied from WhatsApp Web / Desktop ("[3:45 PM, 10/28/2026] Name: ...").
"""
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import load, save  # noqa: E402

VOICE = (".opus", ".ogg", ".oga", ".m4a", ".aac", ".mp3", ".amr", ".wav", ".wma", ".flac", ".weba", ".caf", ".mpeg", ".mpga", ".3gpp")
IMAGE = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".gif")
VIDEO = (".mp4", ".mov", ".3gp", ".m4v", ".webm", ".mkv")
DOCS = (".pdf", ".docx", ".doc", ".pptx", ".xlsx", ".svg", ".ai", ".psd", ".eps", ".zip", ".ttf", ".otf", ".vcf")
MEDIA = VOICE + IMAGE + VIDEO + DOCS
TAGS = ("brief", "ref", "asset", "ignore")

BIDI = dict.fromkeys(map(ord, "‎‏‪‫‬‭‮⁦⁧⁨⁩﻿"), None)
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_D = r"\d{1,4}[/.\-]\d{1,2}(?:[/.\-]\d{1,4})?"     # the year is optional: several messages copied on the phone = "[28/10, 3:45 م] Name: ..."
_T = r"\d{1,2}:\d{2}(?::\d{2})?(?:\s*(?:[AaPp]\.?\s?[Mm]\.?|ص|م))?"
HDR = [  # (regex, date group, time group): Android "28/10/2026, 3:45 pm - ", iPhone "[28/10/2026, 3:45:12 PM] ", Web copy "[3:45 PM, 28/10/2026] "
    (re.compile(rf"^({_D}),?\s+({_T})\s+[-–]\s+(.*)$"), 1, 2),
    (re.compile(rf"^\[({_D}),?\s+({_T})\]\s*(.*)$"), 1, 2),
    (re.compile(rf"^\[({_T}),\s*({_D})\]\s*(.*)$"), 2, 1),
]
ATTACHED = [re.compile(r"^(.+?\.[A-Za-z0-9]{2,5})\s*\((?:file attached|الملف مرفق|ملف مرفق)\)\s*(.*)$", re.S),
            re.compile(r"<(?:attached|مرفق|مُرفق):\s*([^>]+)>\s*(.*)$", re.S)]
OMITTED = re.compile(r"<\s*(?:Media omitted|الوسائط غير مضمنة|الوسائط غير مُضمّنة|تم استبعاد الوسائط)\s*>|\b(image|audio|video|sticker|document|GIF) omitted\b|"
                     r"تم استبعاد (الصورة|الصوت|المقطع الصوتي|الفيديو|الملصق|المستند)|(صورة|صوت|فيديو|ملصق|مستند) (?:غير مضمن|محذوف)", re.I)
DELETED = re.compile(r"^(This message was deleted|You deleted this message|تم حذف هذه الرسالة|لقد حذفت هذه الرسالة|null)\.?$", re.I)
EDITED = re.compile(r"\s*<(?:This message was edited|تم تعديل هذه الرسالة)>\s*$")
URL = re.compile(r"(?:https?://|www\.)[^\s<>\"']+")
SOCIAL = re.compile(r"instagram\.com|instagr\.am|tiktok\.com|youtube\.com|youtu\.be|facebook\.com|fb\.watch|behance\.net|pinterest\.|pin\.it|vimeo\.com|"
                    r"(?:^|//|\.)x\.com|twitter\.com|snapchat\.com|threads\.net|dribbble\.com|linkedin\.com", re.I)
FILES = re.compile(r"drive\.google|docs\.google|dropbox\.com|wetransfer\.com|we\.tl|mega\.nz|onedrive|1drv\.ms|icloud\.com|frame\.io|f\.io/", re.I)
ASSET_WORDS = re.compile(r"لوجو|لوغو|شعار|logo|فونت|خط |font|منيو|menu|المنتج|صور المنتج|استخدم|حط ده|حطه|حطها|use this", re.I)   # a caption that says "put this in"
ACK = re.compile(r"^(تمام|تمم|اوك|اوكي|أوك|أوكي|ok|okay|okk|k|تسلم|تسلمي|تسلم ايدك|شكرا|شكراً|متشكر|حاضر|ماشي|اكيد|أكيد|جميل|حلو|يب|اه|آه|ايوه|أيوه|"
                 r"ربنا يخليك|الله|تمام يا [\w ]{1,12}|thanks|thank you|great|perfect|nice|done|سلام|السلام عليكم|وعليكم السلام|صباح الخير|مساء الخير)[\s!.؟?]*$", re.I)
WA_NAME = [re.compile(r"(?:PTT|IMG|VID|AUD|DOC|STK)-(\d{4})(\d{2})(\d{2})-WA(\d+)", re.I),       # phone: date only
           re.compile(r"\d+-(?:AUDIO|PHOTO|VIDEO|STICKER|DOCUMENT)-(\d{4})-(\d{2})-(\d{2})-(\d{2})-(\d{2})", re.I),   # iPhone export
           # downloaded from WhatsApp Web / Desktop: "WhatsApp Ptt 2026-10-28 at 3.45.12 PM.ogg", "WhatsApp Image 2026-10-28 at 15.45.12.jpeg"
           re.compile(r"WhatsApp \w+ (\d{4})-(\d{2})-(\d{2}) at (\d{1,2})\.(\d{2})(?:\.\d{2})?\s*([AaPp][Mm])?", re.I)]
KIND_AR = {"voice": "فويس", "image": "صورة", "video": "فيديو", "file": "ملف", "link": "لينك", "text": "رسالة", "missing": "مش في التصدير", "system": "سيستم"}


def chat_dir(reel):
    return os.path.join(reel, "03_plan", "client_chat")


def norm(s):
    return s.translate(BIDI).translate(DIGITS).replace(" ", " ").replace("\xa0", " ").replace("،", ",")


def read_text(path):
    raw = open(path, "rb").read()
    for enc in (("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ()) + ("utf-8-sig", "cp1256"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def kind_of(name):
    e = os.path.splitext(name)[1].lower()
    return "voice" if e in VOICE else "image" if e in IMAGE else "video" if e in VIDEO else "file"


def parse(text):
    """WhatsApp export text -> [{t, who, text, attach}] in order. A line with no header continues the message above.
    No header anywhere (a brief typed or pasted by hand): one message per paragraph."""
    msgs = []
    for raw in str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        ln = norm(raw)
        hit = None
        for rx, di, ti in HDR:
            m = rx.match(ln.strip())
            if m:
                hit = (m.group(di), m.group(ti), m.group(3))
                break
        if not hit:
            if msgs:
                msgs[-1]["text"] += "\n" + raw.translate(BIDI)
            elif raw.strip():
                msgs.append({"t": "", "who": "", "text": raw.translate(BIDI), "free": True})
            continue
        d, t, rest = hit
        who, body = ("", rest)
        m = re.match(r"^([^:]{1,60}?):\s(.*)$", rest, re.S) or re.match(r"^([^:]{1,60}?):$", rest)
        if m:
            who, body = m.group(1).strip(), (m.group(2) if m.lastindex and m.lastindex >= 2 else "")
        msgs.append({"t": f"{d} {t.strip()}", "who": who, "text": body})
    if msgs and all(m.get("free") for m in msgs):      # free text: paragraphs
        paras = [p.strip() for p in re.split(r"\n\s*\n", "\n".join(m["text"] for m in msgs)) if p.strip()]
        return [{"t": "", "who": "", "text": p} for p in paras]
    for m in msgs:
        m.pop("free", None)
        m["text"] = EDITED.sub("", m["text"]).strip()
    return msgs


def dayfirst(msgs):
    """28/10 or 10/28? A first number > 12 anywhere = day first, a second one > 12 = month first; Egyptian phones: day first."""
    pairs = [tuple(int(x) for x in re.findall(r"\d+", m["t"])[:2]) for m in msgs if re.match(r"\d{1,2}[/.\-]\d{1,2}", m.get("t") or "")]
    if any(a > 12 for a, _ in pairs):
        return True
    return not any(b > 12 for _, b in pairs)


def when(t, df=True):
    """'28/10/2026 3:45 م' -> '2026-10-28 15:45' (sorts as text); '' when unreadable. No year (copied on the phone) = this year."""
    m = re.match(r"(\d{1,4})[/.\-](\d{1,2})(?:[/.\-](\d{1,4}))?\s+(\d{1,2}):(\d{2})(?::\d{2})?\s*(.*)$", t or "")
    if not m:
        return ""
    a, b, y, H, M, ap = m.groups()
    a, b, H = int(a), int(b), int(H)
    if a > 31:                     # 2026-10-28
        y, mo, d = a, b, int(y or 0)
    else:
        d, mo = (a, b) if df else (b, a)
        y = int(y) if y else time.localtime().tm_year
    y += 2000 if y < 100 else 0
    ap = ap.strip().lower().replace(".", "").replace(" ", "")
    H += 12 if ap in ("pm", "م") and H < 12 else 0
    H = 0 if ap in ("am", "ص") and H == 12 else H
    return f"{y:04d}-{mo:02d}-{d:02d} {H:02d}:{M}" if 1 <= mo <= 12 and 1 <= d <= 31 else ""


SHOT = re.compile(r"(shot-|screenshot|screen shot|سكرين|لقطة شاشة|Screenshot_)", re.I)   # pasted from the app (shot-*.png) or Windows / phone names


def guess_tag(it):
    k, text = it["kind"], (it.get("text") or "").strip()
    if k in ("system", "missing") or DELETED.match(text):
        return "ignore"
    if k == "voice":
        return "brief"
    if k in ("image", "video"):
        if os.path.basename(it.get("file") or "").upper().startswith("STK-"):
            return "ignore"
        if k == "image" and SHOT.match(os.path.basename(it.get("file") or "")):    # patch 175: a screenshot of the chat = the brief itself
            return "brief"
        return "asset" if ASSET_WORDS.search(text) else "ref"
    if k == "file":
        return "asset"
    if k == "link":
        u = " ".join(it.get("urls") or [])
        return "ref" if SOCIAL.search(u) else "asset" if FILES.search(u) else "brief"
    plain = URL.sub("", text).strip()
    if not plain or ACK.match(plain) or not re.search(r"[\w؀-ۿ]", plain) or len(plain) <= 2:
        return "ignore"
    return "brief"


def secs(f):
    ffp = shutil.which("ffprobe") or "ffprobe"
    try:
        r = subprocess.run([ffp, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", f], capture_output=True, text=True,
                           timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return round(float(r.stdout.strip()), 1)
    except (ValueError, OSError, subprocess.SubprocessError):
        return 0.0


def _put(src_name, data_or_path, media):
    """Copy one file into media/ (by base name only: a zip member never writes outside). Same name + same size = already there."""
    name = os.path.basename(src_name.replace("\\", "/")).strip() or f"file_{int(time.time())}"
    dst = os.path.join(media, name)
    size = len(data_or_path) if isinstance(data_or_path, bytes) else os.path.getsize(data_or_path)
    if os.path.exists(dst) and os.path.getsize(dst) == size:
        return name
    if os.path.exists(dst):
        b, e = os.path.splitext(name)
        name = f"{b}_{time.strftime('%H%M%S')}{e}"
        dst = os.path.join(media, name)
    if isinstance(data_or_path, bytes):
        with open(dst, "wb") as f:
            f.write(data_or_path)
    else:
        shutil.copy2(data_or_path, dst)
    return name


def gather(paths, media):
    """The picked files -> (chat texts, media names copied). A zip gives its .txt and its media (nothing else, no folders)."""
    os.makedirs(media, exist_ok=True)
    texts, names = [], []
    for p in paths or []:
        if not os.path.isfile(p):
            raise ValueError(f"الملف مش موجود: {p}")
        ext = os.path.splitext(p)[1].lower()
        if ext == ".zip" and zipfile.is_zipfile(p):
            with zipfile.ZipFile(p) as z:
                txts = [zi.filename for zi in z.infolist() if zi.filename.lower().endswith(".txt")]
                chat_txt = [n for n in txts if re.search(r"chat|محادثة|دردشة", os.path.basename(n), re.I)] or txts   # the chat, not a .txt the client sent
                for zi in z.infolist():
                    n = zi.filename
                    e = os.path.splitext(n)[1].lower()
                    if zi.is_dir() or "__MACOSX" in n or os.path.basename(n).startswith("."):
                        continue
                    if e == ".txt" and n in chat_txt:
                        raw = z.read(zi)
                        texts.append(raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig", errors="replace"))
                    elif e in MEDIA and zi.file_size < 1024 ** 3:
                        names.append(_put(n, z.read(zi), media))
        elif ext == ".txt":
            texts.append(read_text(p))
        else:
            names.append(_put(p, p, media))
    return texts, names


def build_items(texts, names, media):
    """Messages + media -> items (not yet numbered). A media file no message names becomes its own item, dated from its WhatsApp name."""
    items, used = [], set()
    have = {n.lower(): n for n in names} | {n.lower(): n for n in (os.listdir(media) if os.path.isdir(media) else [])}
    for text in texts:
        msgs = parse(text)
        df = dayfirst(msgs)
        for m in msgs:
            it = {"t": m["t"], "who": m["who"], "kind": "text" if m["who"] or not m["t"] else "system", "text": m["text"], "file": "", "urls": [],
                  "at": when(m["t"], df)}
            for rx in ATTACHED:
                a = rx.search(m["text"])
                if a:
                    fn = os.path.basename(a.group(1).strip())
                    real = have.get(fn.lower())
                    it.update(kind=kind_of(fn) if real else "missing", file=f"media/{real}" if real else "", text=a.group(2).strip(), want=fn)
                    if real:
                        used.add(real.lower())
                    break
            else:
                o = OMITTED.search(m["text"]) if len(m["text"]) < 80 else None
                if o:
                    w = (o.group(1) or o.group(2) or o.group(3) or "").lower()
                    it.update(kind="missing", text="", want={"audio": "voice", "صوت": "voice", "المقطع الصوتي": "voice", "الصوت": "voice", "image": "image",
                                                             "صورة": "image", "الصورة": "image", "video": "video", "فيديو": "video", "الفيديو": "video",
                                                             "sticker": "sticker", "ملصق": "sticker", "الملصق": "sticker"}.get(w, "media"))
            urls = URL.findall(it["text"])
            if urls:
                it["urls"] = urls
                if it["kind"] == "text":
                    it["kind"] = "link"
            items.append(it)
    for n in names:
        if n.lower() in used:
            continue
        t = at = ""
        for k, rx in enumerate(WA_NAME):
            m = rx.search(n)
            if m:
                g = m.groups()
                if k == 0:             # PTT-20261028-WA0003: the day only -> after that day's messages
                    t, at = f"{g[2]}/{g[1]}/{g[0]}", f"{g[0]}-{g[1]}-{g[2]} ~{int(g[3]):05d}"
                else:
                    H, ap = int(g[3]), (g[5] or "").lower() if k == 2 else ""
                    H += 12 if ap == "pm" and H < 12 else 0
                    H = 0 if ap == "am" and H == 12 else H
                    t, at = f"{g[2]}/{g[1]}/{g[0]} {H}:{g[4]}", f"{g[0]}-{g[1]}-{g[2]} {H:02d}:{g[4]}"
                break
        items.append({"t": t, "who": "", "kind": kind_of(n), "text": "", "file": f"media/{n}", "urls": [], "at": at})
        used.add(n.lower())
    for it in items:
        if it["kind"] in ("voice", "video") and it["file"]:
            it["secs"] = secs(os.path.join(os.path.dirname(media), it["file"]))
        it["tag"] = guess_tag(it)
    return items


def _key(it):
    return (it.get("t", ""), it.get("who", ""), (it.get("text") or "")[:200], os.path.basename(it.get("file") or "") or it.get("want", ""))


def merge(cdir, new):
    """Add new items to chat.json (the same message imported twice is added once; a 'missing' voice that now arrived is filled in)."""
    f = os.path.join(cdir, "chat.json")
    old = load(f) if os.path.exists(f) else []
    keys = {_key(x): x for x in old}
    n = max([int(x["id"][1:]) for x in old if str(x.get("id", "")).startswith("m") and x["id"][1:].isdigit()] or [0])
    added = 0
    for it in new:
        if _key(it) in keys:
            continue
        if it.get("file"):        # this file was 'missing' in an earlier export (Without media): fill that line instead of a new one
            bn = os.path.basename(it["file"]).lower()
            hole = next((x for x in old if x.get("kind") == "missing" and str(x.get("want", "")).lower() == bn), None)
            if hole:
                hole.update(kind=it["kind"], file=it["file"], secs=it.get("secs"), tag=guess_tag(it))
                added += 1
                continue
        n += 1
        it["id"] = f"m{n}"
        # in time order: voice notes uploaded on their own (a copy-paste never carries them) land where they were said, and messages
        # pasted after the voice notes go around them (after the last item at or before the same time)
        ats = [(j, x["at"]) for j, x in enumerate(old) if x.get("at")]
        if it.get("at") and ats:
            le = [j for j, a in ats if a <= it["at"]]
            old.insert(le[-1] + 1 if le else ats[0][0], it)
        else:
            old.append(it)
        keys[_key(it)] = it
        added += 1
    os.makedirs(cdir, exist_ok=True)
    save(old, f)
    return old, added


def import_chat(cdir, paths=(), text=""):
    """The app's import: files and / or pasted text -> chat.json. Returns (items, added, warnings)."""
    media = os.path.join(cdir, "media")
    texts, names = gather(paths, media)
    if str(text or "").strip():
        texts.append(str(text))
    if not texts and not names:
        raise ValueError("مفيش شات ولا ملفات")
    items, added = merge(cdir, build_items(texts, names, media))
    return items, added, warnings(items)


def add_refs(cdir, text):
    """The app's "لينكات الريفرنسات" box: one link per line, a line with no link = what Ziad wants from the link above it.
    Each link -> a 'ref' item (who = ريفرنس); the same link twice is added once. Returns how many were added."""
    new = []
    for ln in str(text or "").replace("\r", "").split("\n"):
        ln = ln.strip()
        if not ln:
            continue
        urls = URL.findall(ln)
        if urls:
            new += [{"t": "", "who": "ريفرنس", "kind": "link", "text": ln if len(urls) == 1 else u, "file": "", "urls": [u], "tag": "ref", "at": ""}
                    for u in urls]
        elif new:
            new[-1]["text"] += "\n" + ln
    if not new:
        raise ValueError("مفيش لينك: حط لينك في كل سطر")
    f = os.path.join(cdir, "chat.json")
    have = {u for x in (load(f) if os.path.exists(f) else []) for u in x.get("urls") or []}
    _, added = merge(cdir, [x for x in new if x["urls"][0] not in have])
    return added


def warnings(items):
    w = []
    miss = [x for x in items if x.get("kind") == "missing" and x.get("want") != "sticker"]
    if miss:
        w.append(f"{len(miss)} فويس/صورة/فيديو مش في التصدير (الشات اتصدّر Without media): صدّره تاني With media أو ارفع الملفات دي لوحدها")
    return w


def save_tags(cdir, edits):
    """Ziad's choices from the screen: tag / note per id (the transcripts on disk are kept: the voice job may be writing them)."""
    f = os.path.join(cdir, "chat.json")
    items = load(f) if os.path.exists(f) else []
    by = {str(e.get("id")): e for e in edits or []}
    for it in items:
        e = by.get(it.get("id"))
        if not e:
            continue
        if e.get("tag") in TAGS:
            it["tag"] = e["tag"]
        if "note" in e:
            it["note"] = str(e.get("note") or "").strip()
        if "tr" in e and str(e["tr"] or "").strip() and e["tr"] != it.get("tr"):   # Ziad corrected a transcript by hand
            it["tr"] = str(e["tr"]).strip()
            it["tr_fixed"] = True
    save(items, f)
    return items


def _fmt_secs(s):
    s = int(round(float(s or 0)))
    return f"{s // 60}:{s % 60:02d}"


def brief(reel):
    """03_plan/client_brief.md from chat.json (written again after every change from the app and after the voice notes)."""
    cd = chat_dir(reel)
    f = os.path.join(cd, "chat.json")
    out = os.path.join(reel, "03_plan", "client_brief.md")
    items = load(f) if os.path.exists(f) else []
    if not items:
        if os.path.exists(out):
            os.remove(out)
        return ""
    rel = "03_plan/client_chat/"

    def head(it):
        bits = [x for x in (it.get("t"), it.get("who")) if x]
        if it["kind"] not in ("text", "link"):
            bits.append(KIND_AR.get(it["kind"], it["kind"]) + (f" {_fmt_secs(it['secs'])}" if it.get("secs") else ""))
        return f"[{it['id']} · " + " · ".join(bits) + "]" if bits else f"[{it['id']}]"

    def body(it):
        lines = []
        if it["kind"] == "voice":
            tr = (it.get("tr") or "").strip()
            lines.append(("«" + tr + "»" + ("" if it.get("tr_fixed") or tr.startswith("(") else " (تفريغ Whisper: الأسماء ممكن تكون غلط)")) if tr
                         else "(لسه ما اتفرّغش: wa_chat.py transcribe)")
        if (it.get("text") or "").strip():
            lines.append(it["text"].strip().replace("\n", " / "))
        if it.get("file"):
            lines.append(f"`{rel}{it['file']}`")
        return " ".join(lines) or "(فاضي)"

    def block(tag):
        rows = []
        for it in items:
            if it.get("tag") != tag:
                continue
            rows.append(f"- {head(it)} {body(it)}")
            if it.get("note"):
                rows.append(f"  - ملاحظة زياد: {it['note']}")
        return rows

    L = ["# بريف العميل من شات الواتساب (اتجهز من البرنامج)", "",
         "> كلام العميل نفسه، بالترتيب. كل سطر في البريف لازم يبان في reel_map.md (عمود Vision) أو سطر واحد ليه لأ.",
         "> لو فيه تعارض مع 03_plan/vision.md: كلام زياد هو اللي يمشي. ملاحظة زياد تحت أي سطر ملزمة.", ""]
    if any(it.get("tag") == "brief" and it.get("kind") == "image" for it in items):
        L += ["> الصور اللي في البريف سكرينشوتات من شات العميل: افتح كل واحدة واقرا الكلام اللي فيها، هو جزء من البريف زي الرسايل بالظبط.", ""]
    for tag, title, empty in (("brief", "## البريف والطلبات", "مفيش"), ("ref", "## الريفرنسات (اتفرج عليها / افهم المطلوب منها)", "مفيش"),
                              ("asset", "## أصول للفيديو (لوجو، صور، ملفات، لينكات ملفات)", "مفيش")):
        L += [title] + (block(tag) or [f"- {empty}"]) + [""]
    miss = [x for x in items if x.get("kind") == "missing" and x.get("want") != "sticker"]
    todo = [x for x in items if x.get("kind") == "voice" and x.get("tag") != "ignore" and not (x.get("tr") or "").strip()]
    if miss or todo:
        L.append("## ناقص")
        if miss:
            L.append(f"- {len(miss)} ميديا مش في التصدير ({', '.join(x['id'] for x in miss[:12])}): اسأل زياد عليها لو مهمة")
        if todo:
            L.append(f"- {len(todo)} فويس لسه ما اتفرّغوش ({', '.join(x['id'] for x in todo[:12])})")
        L.append("")
    ign = sum(1 for x in items if x.get("tag") == "ignore")
    L.append(f"_{len(items)} رسالة · {ign} اتجاهلت (ردود قصيرة / سيستم / ستيكرز). الأصل: {rel}chat.json_")
    text = "\n".join(L) + "\n"
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(text)
    return text


def transcribe(reel, model_name=None):
    """Every voice note not ignored and not transcribed yet -> text. chat.json is read again before each save (the app may change tags meanwhile)."""
    cd = chat_dir(reel)
    f = os.path.join(cd, "chat.json")
    items = load(f) if os.path.exists(f) else []
    todo = [x for x in items if x.get("kind") == "voice" and x.get("file") and x.get("tag") != "ignore" and not (x.get("tr") or "").strip()]
    print(f"######## voice notes")
    if not todo:
        print("no voice notes to transcribe")
        brief(reel)
        return 0
    from transcribe import whisper_model     # patch 179: turbo + all cores on a PC with no NVIDIA card
    os.environ["REEL_WHISPER_LOG"] = os.path.join(cd, "whisper.log")
    print(f"whisper: loading (the first time it downloads the model): {len(todo)} voice notes", flush=True)
    model, label = whisper_model(model_name)
    print(f"whisper {label}: {len(todo)} voice notes", flush=True)
    for n, it in enumerate(todo, 1):
        src = os.path.join(cd, it["file"])
        try:
            segs, _ = model.transcribe(src, language="ar", vad_filter=True, beam_size=5, condition_on_previous_text=False)
            tr = " ".join(s.text.strip() for s in segs).strip()
        except Exception as e:  # noqa: BLE001  (one broken file must not stop the rest)
            print(f"  {it['id']}: failed: {e}")
            continue
        cur = load(f)
        for x in cur:
            if x.get("id") == it["id"] and not (x.get("tr") or "").strip():
                x["tr"] = tr or "(مفيش كلام واضح)"
        save(cur, f)
        print(f"{round(100 * n / len(todo))}%  {it['id']} ({_fmt_secs(it.get('secs'))}): {tr[:90]}", flush=True)
    brief(reel)
    print("######## voice notes: exit 0 in 0s")
    return 0


def summary(P):
    """gate.py: one block for Chat 1 when the reel has the client's chat."""
    f = os.path.join(P["plan"], "client_brief.md")
    if not os.path.exists(f):
        return ""
    items = load(os.path.join(P["plan"], "client_chat", "chat.json")) if os.path.exists(os.path.join(P["plan"], "client_chat", "chat.json")) else []
    c = {t: sum(1 for x in items if x.get("tag") == t) for t in TAGS}
    todo = sum(1 for x in items if x.get("kind") == "voice" and x.get("tag") != "ignore" and not (x.get("tr") or "").strip())
    if not items:      # patch 190: a brief written by hand (no chat export): still binding
        return ("CLIENT BRIEF (03_plan/client_brief.md, written by hand from the client's messages + script: read it before any idea). "
                "Its lines are binding like vision.md (Ziad's vision wins on conflict); its «ناقص» part = ask Ziad.")
    return (f"CLIENT CHAT (WhatsApp, 03_plan/client_brief.md: read it before any idea; {c['brief']} brief lines, {c['ref']} references, {c['asset']} assets"
            + (f"; {todo} voice notes NOT transcribed yet: python wa_chat.py transcribe <reel>" if todo else "")
            + "). Brief lines are binding like vision.md (Ziad's vision wins on conflict); open every reference (link / photo / video) and say "
              "in one line what you take from each; assets go into the scenes or 04_assets.")


def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ("import", "transcribe", "brief"):
        sys.exit(__doc__)
    cmd = sys.argv[1]
    if cmd == "import":
        args, text = sys.argv[2:], ""
        if "--text" in args:
            i = args.index("--text")
            text = read_text(args[i + 1])
            args = args[:i] + args[i + 2:]
        items, added, warn = import_chat(os.path.abspath(args[0]), args[1:], text)
        for it in items:
            print(f"{it['id']:>4} {it['tag']:<6} {it['kind']:<7} {it.get('t', ''):<20} {it.get('who', '')[:14]:<14} "
                  f"{(it.get('text') or it.get('file') or it.get('want') or '')[:70]!r}")
        print(f"added {added}; " + "; ".join(warn))
        return 0
    reel = os.path.abspath(sys.argv[2])
    if cmd == "transcribe":
        return transcribe(reel, sys.argv[3] if len(sys.argv) > 3 else None)
    print(brief(reel) or "(no chat)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
