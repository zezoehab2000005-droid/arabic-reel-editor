"""Patch 149: a finished reel -> BA Studio (Before/After) -> the website folder or the Instagram queue with a date.

BA Studio (E:\\Locanda_BA_Studio_v1\\Locanda_BA_Studio, its own app on http://127.0.0.1:4545) takes one folder per video in
its INBOX: the raw files + the edited video named "FINAL - ...". Here:
  request()  01_raw (video + audio) and 06_render/<reel>.mp4 are hard-linked (same drive: no space) into
             INBOX\\<client> - <reel>\\ with _locanda.json, BA Studio is started if closed, and /api/run queues it.
  status()   what BA Studio says about it (working / done / in the queue / posted), for the tab 7 card.
  website()  the B/A goes to OUTPUT\\_WEBSITE (a hard link + the cover): nothing is uploaded anywhere.
  schedule() /api/approve-post (READY_TO_POST -> POST_QUEUE) then /api/posts/move to the date and time Ziad picked.
             Posting itself stays BA Studio's: nothing goes up while its auto-post is paused.
The reel remembers it in 03_plan/ba.json.
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.request

from _common import load, save

BA_DIR_DEFAULT = r"E:\Locanda_BA_Studio_v1\Locanda_BA_Studio"
BA_URL = "http://127.0.0.1:4545"
MEDIA = (".mp4", ".mov", ".mxf", ".m4v", ".mkv", ".avi", ".mts", ".mp3", ".wav", ".m4a", ".aac", ".flac")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
BUSY = {}      # reel folder -> the request thread's step (preparing / starting BA Studio / sending)


def ba_dir(st=None):
    return (st or {}).get("ba_studio_dir") or BA_DIR_DEFAULT


def ba_config(st=None):
    f = os.path.join(ba_dir(st), "config.json")
    if not os.path.exists(f):
        raise FileNotFoundError(f"مش لاقي BA Studio في {ba_dir(st)}")
    with open(f, encoding="utf-8-sig") as fh:
        return json.load(fh)


def safe(s):
    """BA Studio's safeName (studio/server.mjs): the name of the job folder, the output and the queue file."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(s or "")).strip()


def job_name(c, r):
    return safe(f"{c} - {r}")


def rec_file(p):
    return os.path.join(p, "03_plan", "ba.json")


def rec(p):
    try:
        return load(rec_file(p)) if os.path.exists(rec_file(p)) else {}
    except ValueError:
        return {}


def mark(p, **kv):
    d = {**rec(p), **kv}
    save(d, rec_file(p))
    return d


# ── BA Studio's HTTP API ──
def api(path, body=None, timeout=8):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(BA_URL + path, data=data, method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8") or "{}")


def ba_up():
    try:
        api("/api/busy", timeout=5)
        return True
    except Exception:  # noqa: BLE001
        return False


def ba_start(st=None, wait=150):
    """BA Studio closed: open it the way its desktop icon does (BA Studio.vbs), then wait for its server."""
    if ba_up():
        return True
    d = ba_dir(st)
    vbs = os.path.join(d, "BA Studio.vbs")
    if os.path.exists(vbs):
        subprocess.Popen(["wscript.exe", vbs], cwd=d, creationflags=NOWIN)
    else:
        subprocess.Popen(["node", os.path.join("studio", "server.mjs")], cwd=d, creationflags=NOWIN)
    t0 = time.time()
    while time.time() - t0 < wait:
        time.sleep(2)
        if ba_up():
            return True
    return False


# ── files ──
def _link(a, b):
    if os.path.exists(b):
        os.remove(b)
    try:
        os.link(a, b)
    except OSError:          # another drive: a real copy
        shutil.copy2(a, b)


def job_dir(cfg, name):
    """Where BA Studio keeps that job now: the INBOX, INBOX\\_DONE or INBOX\\_ARCHIVE (None = never sent)."""
    for sub in ("", "_DONE", "_ARCHIVE"):
        d = os.path.join(cfg["inbox"], sub, name) if sub else os.path.join(cfg["inbox"], name)
        if os.path.isdir(d):
            return d
    return None


def raw_files(p):
    out, seen = [], set()
    root = os.path.join(p, "01_raw")
    for d, _, fs in os.walk(root):
        for f in sorted(fs):
            if not f.lower().endswith(MEDIA) or "final" in f.lower():   # a raw named *final* would be taken as the FINAL
                continue
            n = f
            while n.lower() in seen:
                n = "_" + n
            seen.add(n.lower())
            out.append((os.path.join(d, f), n))
    return out


def request(p, c, r, st=None):
    """The button: starts in the background (linking + opening BA Studio may take a minute), the card polls status()."""
    final = os.path.join(p, "06_render", os.path.basename(p) + ".mp4")
    if not os.path.exists(final):
        raise ValueError("الـ Before/After بيتعمل بعد الريندر النهائي")
    raws = raw_files(p)
    if not raws:
        raise ValueError("مفيش خام في 01_raw")
    if p in BUSY:
        raise ValueError("الطلب شغال بالفعل")
    cfg = ba_config(st)
    name = job_name(c, r)
    # made again while it waits in the queue / sits in the website folder: the new one takes the same date and place
    after = {"website": bool(rec(p).get("website"))}
    if ba_up():
        try:
            it = next((x for x in api("/api/posts").get("items", []) if x.get("name") == name), None)
            if it and not re.match(r"^(yes|y|1|✓|done)$", str(it.get("status") or ""), re.I):
                res = api("/api/posts/remove", {"day": it["day"], "file": it["file"]}, timeout=30)
                if res.get("ok", True):
                    after["queue"] = {"date": it["date"], "time": it["time"]}
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(f"ما قدرتش أشيل القديم من الطابور: {e}")
    BUSY[p] = "بجهز الملفات"
    d0 = rec(p)
    d0.pop("queued", None)
    save({**d0, "name": name, "requested": time.strftime("%Y-%m-%d %H:%M"), "error": "", "final_mtime": int(os.path.getmtime(final)),
          "after": after if (after.get("queue") or after["website"]) else None}, rec_file(p))

    def go():
        try:
            d = job_dir(cfg, name)
            again = bool(d)
            if not d:
                d = os.path.join(cfg["inbox"], name)
                os.makedirs(d)
            for f in os.listdir(d):                   # a new final (client round) replaces the old one
                if f.startswith("FINAL - ") and f.lower().endswith(MEDIA):
                    os.remove(os.path.join(d, f))
            for src, n in raws:
                if not os.path.exists(os.path.join(d, n)):
                    _link(src, os.path.join(d, n))
            _link(final, os.path.join(d, f"FINAL - {safe(r)}.mp4"))
            with open(os.path.join(d, "_locanda.json"), "w", encoding="utf-8") as fh:
                json.dump({"client": c, "reel": r, "reel_path": p, "sent": time.strftime("%Y-%m-%d %H:%M")}, fh, ensure_ascii=False, indent=1)
            BUSY[p] = "بفتح BA Studio"
            if not ba_start(st):
                raise RuntimeError("BA Studio ما فتحش (افتحه من الأيقونة ودوس الزرار تاني)")
            BUSY[p] = "ببعته لـ BA Studio"
            api("/api/run", {"names": [name], "fresh": again})
            mark(p, sent=time.strftime("%Y-%m-%d %H:%M"))
        except Exception as e:  # noqa: BLE001
            mark(p, error=str(e)[:400])
        finally:
            BUSY.pop(p, None)

    threading.Thread(target=go, daemon=True).start()
    return status(p, c, r, st)


def _find_video(cfg, ba_root, name):
    """The B/A file wherever it is now: the output folder, READY_TO_POST or POST_QUEUE (BA moves it, one copy)."""
    a = os.path.join(cfg["output"], name, f"{name}_BeforeAfter.mp4")
    if os.path.exists(a):
        return a
    for top in ("POST_QUEUE", "READY_TO_POST"):
        base = os.path.join(ba_root, top)
        for d, _, fs in os.walk(base):
            for f in fs:
                if re.sub(r"^\d{2}_\d{2}-\d{2}_", "", f) == name + ".mp4":
                    return os.path.join(d, f)
    w = os.path.join(cfg["output"], "_WEBSITE", name + ".mp4")
    return w if os.path.exists(w) else None


def status(p, c, r, st=None):
    d = rec(p)
    out = {"name": d.get("name") or job_name(c, r), "requested": d.get("requested"), "website": d.get("website"),
           "error": d.get("error") or "", "busy": BUSY.get(p, ""), "up": False, "job": None, "queue": None, "video": False}
    final = os.path.join(p, "06_render", os.path.basename(p) + ".mp4")
    out["stale"] = bool(d.get("final_mtime") and os.path.exists(final) and int(os.path.getmtime(final)) != d["final_mtime"])
    if not d.get("requested"):
        return out
    try:
        cfg = ba_config(st)
    except (OSError, ValueError) as e:
        out["error"] = str(e)
        return out
    name = out["name"]
    out["video"] = bool(_find_video(cfg, ba_dir(st), name))
    if ba_up():
        out["up"] = True
        try:
            s = api("/api/state", timeout=4)
            j = next((x for x in s.get("jobs", []) if x.get("name") == name), None)
            if j:
                rep = j.get("report") or {}
                out["job"] = {"state": j.get("state"), "step": j.get("step"), "progress": j.get("progress"), "error": j.get("error"),
                              "hasMp4": j.get("hasMp4"), "inQueue": j.get("mp4InQueue"), "queued": j.get("queued"),
                              "problems": j.get("problems") or [], "verdict": rep.get("verdict"), "match": rep.get("coverage")}
            ps = api("/api/posts", timeout=4)
            it = next((x for x in ps.get("items", []) if x.get("name") == name), None)
            if it:
                out["queue"] = {k: it.get(k) for k in ("day", "date", "time", "file", "status", "notes")}
                out["queue"]["cloud"] = (it.get("cloud") or {}).get("state")
            out["autoPost"] = bool(ps.get("autoPost"))
            out["loggedIn"] = bool(ps.get("loggedIn"))
        except Exception as e:  # noqa: BLE001
            out["error"] = out["error"] or f"BA Studio: {e}"
    if not out["queue"] and d.get("queued"):
        out["queue"] = {**d["queued"], "offline": True}
    # a re-made B/A that was queued / in the website folder: put the new one back there once it is rendered
    j = out["job"] or {}
    if d.get("after") and out["up"] and j.get("hasMp4") and not (j.get("queued") or j.get("state") in ("running", "queued")) and not BUSY.get(p):
        a = d["after"]
        mark(p, after=None)
        try:
            if a.get("website"):
                website(p, c, r, st)
            if a.get("queue") and not out["queue"]:
                return schedule(p, c, r, a["queue"]["date"], a["queue"]["time"], st)
            return status(p, c, r, st)
        except Exception as e:  # noqa: BLE001
            out["error"] = f"الجديد خلص بس ما رجعش مكانه: {e}"
            mark(p, error=out["error"])
    out["pending_after"] = d.get("after")
    return out


def video_path(p, c, r, st=None):
    d = rec(p)
    return _find_video(ba_config(st), ba_dir(st), d.get("name") or job_name(c, r))


def website(p, c, r, st=None):
    """For the website later: a hard link in OUTPUT\\_WEBSITE (+ the cover), nothing uploaded."""
    cfg = ba_config(st)
    name = rec(p).get("name") or job_name(c, r)
    v = _find_video(cfg, ba_dir(st), name)
    if not v:
        raise ValueError("الـ Before/After لسه ما خلصش")
    w = os.path.join(cfg["output"], "_WEBSITE")
    os.makedirs(w, exist_ok=True)
    dst = os.path.join(w, name + ".mp4")
    if os.path.abspath(v) != os.path.abspath(dst):
        _link(v, dst)
    cov = os.path.join(cfg["output"], name, "cover.jpg")
    if os.path.exists(cov):
        _link(cov, os.path.join(w, name + ".jpg"))
    mark(p, website={"at": time.strftime("%Y-%m-%d %H:%M"), "file": dst})
    return status(p, c, r, st)


def schedule(p, c, r, date, hm, st=None):
    """Into BA Studio's posting queue at that date and time (a reel already there just moves)."""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(date or "")) or not re.fullmatch(r"\d{1,2}:\d{2}", str(hm or "")):
        raise ValueError("اختار اليوم والساعة")
    if not ba_start(st):
        raise RuntimeError("BA Studio مقفول وما فتحش")
    name = rec(p).get("name") or job_name(c, r)
    find = lambda: next((x for x in api("/api/posts").get("items", []) if x.get("name") == name), None)   # noqa: E731
    it = find()
    if not it:
        a = api("/api/approve-post", {"name": name}, timeout=120)
        if not a.get("ok"):
            raise RuntimeError("BA Studio: " + str(a.get("error") or a.get("note") or "ما اتحطش في الطابور"))
        it = find()
        if not it:
            raise RuntimeError("BA Studio حطه في READY_TO_POST بس المخطط ما ادّاهوش معاد: " + str(a.get("note") or ""))
    if re.match(r"^(yes|y|1|✓|done)$", str(it.get("status") or ""), re.I):
        raise ValueError("ده اتنشر خلاص")
    hm = hm.zfill(5)
    if not (it.get("date") == date and it.get("time") == hm):
        m = api("/api/posts/move", {"day": it["day"], "file": it["file"], "date": date, "time": hm}, timeout=30)
        if not m.get("ok"):
            raise RuntimeError("BA Studio: " + str(m.get("error") or "ما اتنقلش"))
    mark(p, queued={"date": date, "time": hm, "at": time.strftime("%Y-%m-%d %H:%M")})
    return status(p, c, r, st)


def unschedule(p, c, r, st=None):
    """Out of the queue: BA Studio puts it back in its output folder (nothing deleted)."""
    s = status(p, c, r, st)
    q = s.get("queue")
    if not q or q.get("offline"):
        raise ValueError("مش في الطابور (أو BA Studio مقفول)")
    res = api("/api/posts/remove", {"day": q["day"], "file": q["file"]}, timeout=30)
    if not res.get("ok", True):
        raise RuntimeError("BA Studio: " + str(res.get("error")))
    d = rec(p)
    d.pop("queued", None)
    save(d, rec_file(p))
    return status(p, c, r, st)
