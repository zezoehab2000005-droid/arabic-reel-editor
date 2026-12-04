"""Client delivery (patches 168-172, `_audit/team-batch-2026-11-17/DELIVERY-REVIEW.md`): what goes to the client and what comes back.

Files (per reel, all in 03_plan/):
  delivery.json      {"sends": [{n, kind, file, stamp, name, fio_file, fio_stack, share, download, at, by, msg, phone}], "pending": {...}}
                     ONE writer: the PC that sends. `stamp` (the same id as the app's version stamps) maps every Frame.io version
                     to the exact local render, also after it moved to 06_render/versions/.
  client_status.json {"approved": {at, by, n}, "posted": {at, by}}: Ziad's two manual buttons (patch 172).
  client_inbox.json  the Frame.io watcher's finds (app/fio_watch.py, patch 171): ONE writer, the polling PC.
  frameio_upload.json / client_frameio.json / client_changes.json: as before (frameio_upload.py, frameio_notes.py, server.py).
Per client: client.json "delivery": {"display", "greeting", "tone": "formal|friendly", "template", "phone"} (all optional, patch 170).

Nothing here sends a message: the WhatsApp link only pre-fills the text, Ziad picks the chat and presses send himself.
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse

APP = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(APP), "scripts")
for _d in (SCRIPTS, APP):
    if _d not in sys.path:
        sys.path.insert(0, _d)

from _common import load, save  # noqa: E402
import features as FT  # noqa: E402

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"


def _plan(p, name):
    return os.path.join(p, "03_plan", name)


def _load(path, default):
    try:
        return load(path) if os.path.exists(path) else default
    except Exception:  # noqa: BLE001
        return default


def _now():
    return datetime.datetime.now().isoformat(timespec="minutes")


def _ts(iso):
    """ISO time (local, or UTC with Z / +00:00) -> epoch seconds; 0 when unreadable."""
    if not iso:
        return 0.0
    try:
        d = datetime.datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        return d.timestamp()
    except ValueError:
        try:
            return time.mktime(time.strptime(str(iso)[:16], "%Y-%m-%d %H:%M"))
        except ValueError:
            return 0.0


def client_dir(p):
    return os.path.dirname(os.path.dirname(os.path.normpath(p)))


# ======================================================================================================================
# versions <-> local files
# ======================================================================================================================

def stamp_of(p, rel):
    """The version id of a render (same rule as server.video_stamps): versions/<YYYYMMDD-HHMM>_... keeps the name's stamp, a
    current render = its file time. A preview archived into versions/ keeps the same stamp."""
    if rel.startswith("versions/"):
        return os.path.basename(rel)[:13]
    try:
        return time.strftime("%Y%m%d-%H%M", time.localtime(os.path.getmtime(FT.render_file(p, rel))))
    except OSError:
        return ""


def full_file(p, rel):
    """The FULL render on this PC (not the hub's tiny lite copy), or None."""
    f = os.path.join(p, "06_render", rel)
    return f if os.path.exists(f) else None


def renders(p):
    """[{rel, stamp, full, size, mtime}] newest first (FT.videos order)."""
    out = []
    for rel in FT.videos(p):
        f = FT.render_file(p, rel)
        full = full_file(p, rel)
        try:
            mt = os.path.getmtime(f)
        except OSError:
            continue
        out.append({"rel": rel, "stamp": stamp_of(p, rel), "full": bool(full), "size": os.path.getsize(full) if full else 0, "mtime": mt})
    return out


def video_for_stamp(p, stamp, rs=None):
    """The local render of a version stamp (prefers a full file, then a current file over its archived copy)."""
    if not stamp:
        return None
    hits = [r for r in (rs if rs is not None else renders(p)) if r["stamp"] == stamp]
    hits.sort(key=lambda r: (not r["full"], r["rel"].startswith("versions/")))
    return hits[0]["rel"] if hits else None


def local_for_fio(p, file_id="", size=0, created_at=""):
    """The local render a Frame.io version came from -> (rel, how) or (None, ""). how: send | upload | size | time.
    1. delivery.json (sent from the app: exact stamp); 2. frameio_upload.json (patch 165 uploads); 3. same byte size (an upload by
    hand: Frame.io keeps the exact bytes); 4. the newest render made before that upload (a guess, said in the UI)."""
    rs = renders(p)
    if file_id:
        for s in reversed(deliveries(p).get("sends", [])):
            if s.get("fio_file") == file_id:
                rel = video_for_stamp(p, s.get("stamp"), rs) or (s.get("file") if any(r["rel"] == s.get("file") for r in rs) else None)
                if rel:
                    return rel, "send"
        for v in (_load(_plan(p, "frameio_upload.json"), {}) or {}).get("versions") or []:
            if v.get("file_id") == file_id:
                rel = video_for_stamp(p, v.get("stamp"), rs)
                if rel:
                    return rel, "upload"
                size = size or v.get("size") or 0
    if size:
        for r in rs:
            if r["full"] and r["size"] == size:
                return r["rel"], "size"
    t = _ts(created_at)
    if t:
        before = [r for r in rs if r["mtime"] <= t + 60]
        if before:
            return max(before, key=lambda r: r["mtime"])["rel"], "time"
    return None, ""


# ======================================================================================================================
# 168: Frame.io comments -> the client-changes draft
# ======================================================================================================================

def fio_link(p):
    """The link to pre-fill in tab 7: the last one read, else the share the client got, else the reel's Frame.io view link."""
    got = _load(_plan(p, "client_frameio.json"), {}) or {}
    rec = _load(_plan(p, "frameio_upload.json"), {}) or {}
    return got.get("url") or rec.get("share") or rec.get("view") or ""


def merge_fio(p, got, items):
    """client_frameio.json (frameio_notes.py changes) -> the draft list (client_changes.json items). Returns (items, added).
    - new = neither Frame.io's comment id nor the old hash key is in the list (any round): an item for the draft (round 0); a
      timed one becomes a frame note ON THE VERSION THE CLIENT SAW (local_for_fio), not on the final (Nissan: the client
      commented on a preview, no final existed, frames were empty).
    - a comment edited in Frame.io updates its draft item while Ziad has not changed that text himself.
    - a comment resolved in Frame.io marks its draft item fio_done (the UI says it; Ziad decides)."""
    have = {}
    for n in items:
        for k in (n.get("fio"), n.get("fio_h")):
            if k:
                have[k] = n
    closed = set(got.get("closed") or [])
    multi = len(got.get("files") or []) > 1
    added = 0
    for n in items:
        if not n.get("round") and (n.get("fio") in closed or n.get("fio_h") in closed):
            n["fio_done"] = True
    vids = {}
    for cm in got.get("comments", []):
        text = cm.get("text", "").strip() + "".join(f" | رد: {x}" for x in cm.get("replies") or [])
        if multi:
            text = f"[{cm.get('asset', '')}] " + text
        old = have.get(cm.get("key")) or have.get(cm.get("hkey"))
        if old is not None:
            if not old.get("round") and old.get("fio_text") and old.get("text") == old["fio_text"] and text != old["fio_text"]:
                old["text"] = old["fio_text"] = text          # edited in Frame.io, untouched here
            old.pop("fio_done", None) if not old.get("round") else None
            continue
        it = {"kind": "general", "text": text, "source": "frameio", "rule": False, "round": 0, "fio": cm.get("key") or cm.get("hkey"),
              "fio_h": cm.get("hkey", ""), "fio_text": text, "author": cm.get("author", ""), "added": _now()}
        if cm.get("file_id"):
            it["fio_file"] = cm["file_id"]
        if cm.get("drawing"):
            it["fio_drawing"] = True
        sec = cm.get("sec")
        if sec is not None:
            it.update(kind="frame", t=f"{int(sec // 60)}:{int(sec % 60):02d}", sec=round(float(sec), 2))
            key = (cm.get("file_id"), cm.get("file_size"), cm.get("file_at"))
            if key not in vids:
                vids[key] = local_for_fio(p, cm.get("file_id", ""), cm.get("file_size") or 0, cm.get("file_at", ""))
            rel, how = vids[key]
            if rel:
                it["video"] = rel
                if how == "time":
                    it["video_guess"] = True
        items.append(it)
        have[it["fio"]] = it
        added += 1
    return items, added


# ======================================================================================================================
# 169: send any version to the client (Frame.io) + the delivery log
# ======================================================================================================================

def deliveries(p):
    d = _load(_plan(p, "delivery.json"), {}) or {}
    return d if isinstance(d, dict) else {}


def _save_deliveries(p, d):
    os.makedirs(os.path.join(p, "03_plan"), exist_ok=True)
    save(d, _plan(p, "delivery.json"))


def sends(p):
    """The sends, oldest first. A reel uploaded by patch 165 (before delivery.json) counts its frameio_upload.json versions."""
    s = deliveries(p).get("sends") or []
    if s:
        return s
    rec = _load(_plan(p, "frameio_upload.json"), {}) or {}
    out = []
    for i, v in enumerate(rec.get("versions") or [], 1):
        out.append({"n": i, "kind": v.get("kind") or "final", "file": v.get("video", ""), "stamp": v.get("stamp", ""), "name": v.get("name", ""),
                    "fio_file": v.get("file_id", ""), "fio_stack": rec.get("stack_id") or "", "share": rec.get("share", ""),
                    "at": (v.get("at") or "").replace(" ", "T"), "by": "", "legacy": True})
    return out


def client_conf(cdir):
    cj = _load(os.path.join(cdir, "client.json"), {}) or {}
    dv = cj.get("delivery") if isinstance(cj.get("delivery"), dict) else {}
    return cj, dv


def display_name(p):
    cdir = client_dir(p)
    cj, dv = client_conf(cdir)
    return str(dv.get("display") or cj.get("name") or os.path.basename(cdir)).strip()


def title(p):
    meta = _load(_plan(p, "meta.json"), {}) or {}
    t = str(meta.get("title") or "").strip()
    return t or re.sub(r"^\d{4}-\d{2}-\d{2}\s+", "", os.path.basename(os.path.normpath(p)))


def final_rel(p):
    return os.path.basename(os.path.normpath(p)) + ".mp4"


def kind_of(p, rel):
    return "final" if rel == final_rel(p) or (rel.startswith("versions/") and rel.endswith("_delivered.mp4")) else "preview"


def next_n(p):
    """The client-facing version number: one more than every version the client has seen (app sends, patch-165 uploads, and a
    hand upload named '... - v2.mp4' that the client commented on)."""
    rec = _load(_plan(p, "frameio_upload.json"), {}) or {}
    ss = sends(p)
    seen = [len(ss), len(rec.get("versions") or [])] + [int(s.get("n") or 0) for s in ss]
    got = _load(_plan(p, "client_frameio.json"), {}) or {}
    for name in list(got.get("files") or []) + [v.get("name", "") for v in rec.get("versions") or []]:
        m = re.search(r"\bv(\d+)\.\w+$", str(name))
        if m:
            seen.append(int(m.group(1)))
    return max(seen) + 1


def safe_name(s):
    return re.sub(r'[<>:"/\\|?*]+', "-", s).strip(" .")[:120]


def client_file_name(p, n):
    return safe_name(f"{display_name(p)} - {title(p)} - v{n}") + ".mp4"


def qa_block(p, rel):
    """P0 / P1 lines of 06_render/qa.md when that QA is about this video (the newest render); [] otherwise."""
    qa = os.path.join(p, "06_render", "qa.md")
    if not os.path.exists(qa):
        return []
    try:
        txt = open(qa, encoding="utf-8").read()
    except OSError:
        return []
    m = re.match(r"#\s*QA\s+(.+)", txt)
    if not m or m.group(1).strip() != os.path.basename(rel):
        return []
    bad = [ln[2:].strip() for ln in txt.splitlines() if ln.startswith(("- **P0**", "- **P1**"))]
    if not bad and "FAIL" in txt.split("## Result:")[-1][:40]:
        bad = ["QA: FAIL"]
    return bad


JOBS = {}                 # reel path -> {"state": running|done|error, "step", "done", "total", "err", "result", "file"}
_LOCK = threading.Lock()


def check_send(p, rel):
    """Why this version cannot go to the client now (Arabic, for the UI), or ""."""
    if (JOBS.get(p) or {}).get("state") == "running":
        return "في إرسال شغّال للريل ده بالفعل"
    if not rel or not os.path.exists(FT.render_file(p, rel)):
        return "النسخة دي مش موجودة"
    if not full_file(p, rel):
        return "النسخة الكاملة مش على الجهاز ده (عندك النسخة الخفيفة بس): اسحب الريل كامل الأول، أو خلّي الإيديتور يبعته"
    bad = qa_block(p, rel)
    if bad:
        return "الـ QA فيه أخطاء لازم تتصلح قبل ما تتبعت للعميل: " + " | ".join(bad[:3])
    return ""


def send_start(p, rel, pid, new_name="", by="", upload=True, phone=True, uploader=None):
    """Ziad pressed «ابعت النسخة دي للعميل»: in a thread, upload the version to the client's Frame.io project (stacked on the
    reel's earlier uploads, client-facing name, one share per reel, downloads on for every version (patch 194)), log it in delivery.json, then
    make the phone copy (+ cover) in 06_render/client/. upload=False = only the phone copy + the log (no Frame.io).
    uploader = frameio_upload module (tests pass a fake one). Returns the job dict."""
    why = check_send(p, rel)
    if why:
        raise ValueError(why)
    kind = kind_of(p, rel)
    stamp = stamp_of(p, rel)
    n = next_n(p)
    name = client_file_name(p, n)
    video = full_file(p, rel)
    st = {"state": "running", "step": "upload" if upload else "phone", "done": 0, "total": os.path.getsize(video), "err": "",
          "result": None, "file": rel, "n": n, "kind": kind, "started": time.time()}
    with _LOCK:
        JOBS[p] = st
        d = deliveries(p)
        d["pending"] = {"file": rel, "stamp": stamp, "n": n, "kind": kind, "at": _now(), "by": by}
        _save_deliveries(p, d)

    def go():
        entry = {"n": n, "kind": kind, "file": rel, "stamp": stamp, "name": name, "fio_file": "", "fio_stack": "", "share": "",
                 "download": True, "at": _now(), "by": by, "msg": "", "phone": ""}
        try:
            if upload:
                FU = uploader
                if FU is None:
                    import frameio_upload as FU
                proj = pid
                if not proj:
                    proj = FU.create_project((new_name or display_name(p)).strip()[:80])["id"]
                res = FU.upload_reel(p, video, proj, progress=lambda a, b: st.update(done=a, total=b), log=lambda m: print(m, flush=True),
                                     kind=kind, display_name=name, extra={"stamp": stamp, "kind": kind, "file": rel})
                entry.update(fio_file=res.get("file_id", ""), fio_stack=res.get("stack_id") or "", share=res.get("share", ""),
                             download=bool(res.get("share_download", True)), project=res.get("project", ""))
            if phone:
                st["step"] = "phone"
                try:
                    entry["phone"] = make_phone(p, rel, n)
                except Exception as e:  # noqa: BLE001   the phone copy never fails the send
                    entry["phone_err"] = str(e)[:200]
            entry["msg"] = message(p, entry)["text"]
            with _LOCK:
                d = deliveries(p)
                d.setdefault("sends", []).append(entry)
                d.pop("pending", None)
                _save_deliveries(p, d)
            st.update(state="done", step="done", result=entry)
        except Exception as e:  # noqa: BLE001
            st.update(state="error", err=str(e)[:400])
            print("delivery send:", repr(e), flush=True)
    threading.Thread(target=go, daemon=True).start()
    return st


def send_state(p):
    """Tab 6 / 7 card state: the running job, the sends (newest first), an interrupted send (the app closed mid-upload)."""
    d = deliveries(p)
    job = JOBS.get(p)
    pend = d.get("pending")
    out = {"job": {k: v for k, v in job.items() if k != "started"} if job else None, "sends": list(reversed(sends(p))),
           "interrupted": pend if pend and not (job and job.get("state") == "running") else None,
           "next_n": next_n(p), "status": status(p)}
    return out


# ======================================================================================================================
# 170: the WhatsApp message + the phone copy
# ======================================================================================================================

TEMPLATES = {
    "formal": "{greeting}\n{kind_word} من فيديو «{title}» جاهزة (v{n}):\n{link}\n{changes}{ask}",
    "friendly": "{greeting} 👋\n{kind_word} «{title}» (v{n}) جاهزة 🎬\n{link}\n{changes}{ask}",
}
KIND_WORD = {"preview": "نسخة المراجعة", "final": "النسخة النهائية"}
ASK = {"preview": "أي ملاحظة اكتبها على الفيديو نفسه عند اللحظة بتاعتها في الرابط، أو ابعتها هنا.",
       "final": "لو كله تمام قولّنا 🙏 ولو في أي ملاحظة اكتبها على الفيديو في الرابط."}
ASK_PHONE = {"preview": "أي ملاحظة ابعتها هنا ومعاها الثانية بتاعتها في الفيديو.", "final": "لو كله تمام قولّنا 🙏"}


def round_changes(p, since_at=""):
    """The newest client round sent after `since_at` (the previous send): the client's own words for the Frame.io comments,
    a count for the rest (those texts are Ziad's notes to Claude, not client-facing)."""
    items = _load(_plan(p, "client_changes.json"), []) or []
    rounds = sorted({int(n.get("round") or 0) for n in items if n.get("round")})
    if not rounds:
        return [], 0, 0
    rd = rounds[-1]
    grp = [n for n in items if int(n.get("round") or 0) == rd]
    sent = max((str(n.get("sent_at") or "") for n in grp), default="")
    if since_at and sent and _ts(sent) <= _ts(since_at):
        return [], 0, rd
    words, other = [], 0
    for n in grp:
        t = re.sub(r"\s*\|\s*رد:.*$", "", re.sub(r"^\[[^\]]*\]\s*", "", str(n.get("text") or ""))).strip()
        if n.get("source") == "frameio" and t:
            words.append(t if len(t) <= 70 else t[:67].rstrip() + "…")
        elif t or n.get("file"):
            other += 1
    return words, other, rd


def message(p, send=None):
    """The ready WhatsApp text for a send (default: the newest one) + the wa.me link that only PRE-FILLS it (no phone number =
    WhatsApp asks which chat; client.json delivery.phone = that chat). Returns {text, wa, template, n}."""
    ss = sends(p)
    send = send or (ss[-1] if ss else None)
    cdir = client_dir(p)
    cj, dv = client_conf(cdir)
    tone = dv.get("tone") if dv.get("tone") in TEMPLATES else "formal"
    tpl = str(dv.get("template") or TEMPLATES[tone])
    kind = (send or {}).get("kind") or "preview"
    n = (send or {}).get("n") or next_n(p)
    prev = [s for s in ss if s is not send and _ts(s.get("at")) < _ts((send or {}).get("at") or _now())]
    words, other, _ = round_changes(p, prev[-1].get("at", "") if prev else "")
    ch = ""
    if words or other:
        ch = "اللي اتعدّل في النسخة دي:\n" + "\n".join(f"- {w}" for w in words)
        if other:
            many = {1: "تعديل واحد", 2: "تعديلين"}.get(other) or (f"{other} تعديلات" if other <= 10 else f"{other} تعديل")
            ch += ("\n" if words else "") + f"- {'كمان ' if words else ''}{many} من اللي اتفقنا عليه"
        ch += "\n"
    greeting = str(dv.get("greeting") or "").strip() or ("أهلاً" if tone == "friendly" else "السلام عليكم")
    ask = ASK.get(kind, "")
    if send and not send.get("share") and not send.get("legacy"):
        link = "الفيديو مرفق هنا 👇"          # sent on WhatsApp only (the phone copy), no Frame.io link
        ask = ASK_PHONE.get(kind, "")
    else:
        link = (send or {}).get("share") or (_load(_plan(p, "frameio_upload.json"), {}) or {}).get("share") or "(اللينك)"
    vals = {"greeting": greeting, "title": title(p), "n": n, "link": link, "changes": ch,
            "kind_word": KIND_WORD.get(kind, KIND_WORD["preview"]), "ask": ask, "client": display_name(p)}
    try:
        text = tpl.format(**vals)
    except (KeyError, IndexError, ValueError):
        text = TEMPLATES[tone].format(**vals)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return {"text": text, "wa": wa_link(text, dv.get("phone") or ""), "template": tpl, "n": n}


def wa_link(text, phone=""):
    """https://wa.me/[phone]?text=...: opens WhatsApp with the text typed in; it never sends by itself."""
    digits = re.sub(r"\D", "", str(phone or ""))
    return "https://wa.me/" + digits + "?text=" + urllib.parse.quote(text, safe="")


def phone_dir(p):
    return os.path.join(p, "06_render", "client")


def make_phone(p, rel, n=None, ffmpeg=None):
    """06_render/client/<client> - <title> - v<N>.mp4: H.264 1080 wide, CRF 23 capped at 3.5 Mb/s, AAC 128k, +faststart (the
    copy for WhatsApp; replaces the hand-made *_phone.mp4) + the reel's cover next to it. Returns the rel path (06_render/...)."""
    src = full_file(p, rel) or FT.render_file(p, rel)
    if not os.path.exists(src):
        raise ValueError("النسخة دي مش موجودة")
    n = n or next_n(p)
    d = phone_dir(p)
    os.makedirs(d, exist_ok=True)
    name = client_file_name(p, n)
    dst = os.path.join(d, name)
    part = dst[:-4] + ".part.mp4"
    r = subprocess.run([ffmpeg or FFMPEG, "-v", "error", "-y", "-i", src, "-map", "0:v:0", "-map", "0:a:0?",
                        "-vf", "scale='min(1080,iw)':-2", "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-maxrate", "3500k",
                        "-bufsize", "7000k", "-profile:v", "high", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                        "-movflags", "+faststart", part], capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NOWIN)
    if r.returncode or not os.path.exists(part):
        raise RuntimeError("نسخة الموبايل فشلت: " + (r.stderr or "")[-300:])
    os.replace(part, dst)
    cov = os.path.join(p, "06_render", "cover", os.path.basename(os.path.normpath(p)) + "_cover.png")
    if os.path.exists(cov):
        shutil.copy2(cov, os.path.join(d, safe_name(f"{display_name(p)} - {title(p)} - cover") + ".png"))
    return "06_render/client/" + name


# ======================================================================================================================
# 172: the client status of a reel
# ======================================================================================================================

STATUS_AR = {"internal": "لسه ما اتبعتش للعميل", "sent": "اتبعت v{n}", "commented": "العميل علّق ({open})",
             "fixes": "جولة {round} في التعديلات", "approved": "العميل وافق", "posted": "اتنشر"}


def marks(p):
    m = _load(_plan(p, "client_status.json"), {}) or {}
    return m if isinstance(m, dict) else {}


def mark(p, what, by="", undo=False):
    """Ziad's buttons «العميل وافق» / «اتنشر» (undo = take it back)."""
    if what not in ("approved", "posted"):
        raise ValueError("approved | posted")
    m = marks(p)
    if undo:
        m.pop(what, None)
    else:
        ss = sends(p)
        m[what] = {"at": _now(), "by": by, "n": ss[-1].get("n") if ss else None}
    os.makedirs(os.path.join(p, "03_plan"), exist_ok=True)
    save(m, _plan(p, "client_status.json"))
    return status(p)


def open_client_notes(p):
    """Client notes not dealt with yet: watcher finds (not resolved, not in the list yet) + draft items (round 0) from the client.
    Returns [(at_epoch, text)]."""
    items = _load(_plan(p, "client_changes.json"), []) or []
    in_list = {k for n in items for k in (n.get("fio"), n.get("fio_h")) if k}
    out = []
    inbox = _load(_plan(p, "client_inbox.json"), {}) or {}
    for it in inbox.get("items") or []:
        if it.get("done") or it.get("approval") or it.get("fio_id") in in_list:
            continue
        out.append((_ts(it.get("at")) or _ts(it.get("got")), it.get("text", "")))
    for n in items:
        if not n.get("round") and not n.get("fio_done") and (str(n.get("text") or "").strip() or n.get("file")):
            out.append((_ts(n.get("added") or "") or 0.0, n.get("text", "")))
    return out


def status(p, now=None):
    """Derived, no manual work: internal -> sent vN -> client commented (n open) -> round N in fixes -> sent vN+1 -> approved ->
    posted. waiting = "client" | "us" | None, days = since when. {key, label, n, since, days, waiting, open}."""
    now = now or time.time()
    ss = sends(p)
    m = marks(p)
    items = _load(_plan(p, "client_changes.json"), []) or []
    rounds = {}
    for n in items:
        if n.get("round"):
            rounds.setdefault(int(n["round"]), []).append(n)
    last_round = max(rounds) if rounds else 0
    round_at = max((_ts(n.get("sent_at")) for n in rounds.get(last_round, [])), default=0.0)
    last = ss[-1] if ss else None
    last_at = _ts(last.get("at")) if last else 0.0
    opn = open_client_notes(p)

    def out(key, since, waiting, **kw):
        days = int(max(0, now - since) // 86400) if since else None
        d = {"key": key, "n": (last or {}).get("n"), "since": time.strftime("%Y-%m-%d %H:%M", time.localtime(since)) if since else "",
             "days": days, "waiting": waiting, "open": len(opn), "round": last_round, **kw}
        d["label"] = STATUS_AR[key].format(**{k: (v if v is not None else "") for k, v in d.items()})
        return d

    if m.get("posted"):
        return out("posted", _ts(m["posted"].get("at")), None)
    if m.get("approved") and _ts(m["approved"].get("at")) >= last_at:
        return out("approved", _ts(m["approved"].get("at")), None)
    if last_round and round_at > last_at:
        return out("fixes", round_at, "us")
    rel = [t for t, _ in opn if not t or t >= last_at]      # a draft item (no time) or a comment after the last send
    if rel:
        opn[:] = [x for x in opn if not x[0] or x[0] >= last_at]
        return out("commented", min((t for t in rel if t), default=last_at), "us")
    if last:
        return out("sent", last_at, "client")
    return out("internal", 0.0, None)


if __name__ == "__main__":
    print(json.dumps(status(sys.argv[1]), ensure_ascii=False, indent=1) if len(sys.argv) > 1 else "use: python delivery.py <reel>")
