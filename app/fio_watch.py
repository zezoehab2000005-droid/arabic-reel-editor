"""Frame.io watcher (patch 171, DELIVERY-REVIEW.md #4): the client's new Frame.io comments come to the reel by themselves.

OFF by default (app setting "fio_watch"). The app runs poll_all() every 10 minutes ONLY on the PC with the Frame.io login.
Read-only: GET calls only (a version stack's children, a file's comments, a small "efficient" copy of a version that is not on
this PC). Never comments, resolves, changes a status or sends anything.

Per reel (sent to the client in the last 21 days, not marked approved / posted): the newest version + the versions sent in that
window -> 03_plan/client_inbox.json (ONE writer: the polling PC; another PC's app only reads it):
  {"by": <machine id>, "polled_at": iso, "items": [{fio_id, hkey, file_id, version_n, asset, tc, sec, text, replies, author, at,
   edited, done, approval, drawing, video, video_how, frame, got}]}
New = a Frame.io comment id not seen before. A comment edited in Frame.io updates its text (edited = when), one resolved there
is marked done. A short approval ("ممتاز", 👍) is approval: true: the UI suggests «العميل وافق», it is not a change.
Nothing goes to Claude by itself: Ziad adds the items to the client-changes draft (take()) and sends the round himself.
"""
import datetime
import os
import re
import subprocess
import sys
import time

APP = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(APP), "scripts")
for _d in (SCRIPTS, APP):
    if _d not in sys.path:
        sys.path.insert(0, _d)

from _common import load, save, machine_id  # noqa: E402
import delivery as DL  # noqa: E402

WINDOW_DAYS = 21
EVERY_S = 600
OTHER_PC_H = 2            # another PC polled this reel less than 2 h ago: leave it to that PC (one writer)
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _p(p, name):
    return os.path.join(p, "03_plan", name)


def inbox(p):
    d = DL._load(_p(p, "client_inbox.json"), {}) or {}
    return d if isinstance(d, dict) else {}


def due(p, now=None):
    """Watch this reel? A Frame.io upload record + a send in the last 21 days + not approved / posted."""
    now = now or time.time()
    rec = DL._load(_p(p, "frameio_upload.json"), {}) or {}
    if not rec.get("project_id") or not (rec.get("stack_id") or rec.get("file_id")):
        return False
    ss = DL.sends(p)
    if not ss or now - DL._ts(ss[-1].get("at")) > WINDOW_DAYS * 86400:
        return False
    m = DL.marks(p)
    if m.get("posted") or (m.get("approved") and DL._ts(m["approved"].get("at")) >= DL._ts(ss[-1].get("at"))):
        return False
    return True


def reels(root):
    """Every reel folder under the workspace (<root>/<client>/reels/<reel>), clients starting with _ or . skipped."""
    out = []
    try:
        clients = sorted(os.listdir(root))
    except OSError:
        return out
    for c in clients:
        rd = os.path.join(root, c, "reels")
        if c.startswith(("_", ".")) or not os.path.isdir(rd):
            continue
        for r in sorted(os.listdir(rd)):
            p = os.path.join(rd, r)
            if os.path.isdir(os.path.join(p, "03_plan")):
                out.append(p)
    return out


def grab(p, rel, sec, name):
    """One frame of 06_render/<rel> at sec -> 03_plan/client_inbox_frames/<name>.jpg (rel path) or ""."""
    import features as FT
    src = FT.render_file(p, rel)
    if not os.path.exists(src):
        return ""
    d = _p(p, "client_inbox_frames")
    os.makedirs(d, exist_ok=True)
    dst = os.path.join(d, name + ".jpg")
    if not os.path.exists(dst):
        subprocess.run([DL.FFMPEG, "-v", "error", "-y", "-ss", f"{float(sec):.3f}", "-i", src, "-frames:v", "1", "-vf", "scale=540:-2",
                        "-q:v", "3", dst], capture_output=True, creationflags=NOWIN)
    return "03_plan/client_inbox_frames/" + name + ".jpg" if os.path.exists(dst) else ""


def poll_reel(p, client=None, log=print, now=None, downloader=None):
    """Read the reel's Frame.io comments (GET only) and update its inbox. Returns the NEW items (list)."""
    import frameio_api as F
    import frameio_notes as N
    now = now or time.time()
    box = inbox(p)
    me = machine_id()
    if box.get("by") and box["by"] != me and now - DL._ts(box.get("polled_at")) < OTHER_PC_H * 3600:
        return []
    rec = DL._load(_p(p, "frameio_upload.json"), {}) or {}
    c = client or F.Client()
    recent = {s.get("fio_file") for s in DL.sends(p) if s.get("fio_file") and now - DL._ts(s.get("at")) <= WINDOW_DAYS * 86400}
    assets = F.pull_record(rec, c, log=lambda m: None, only_files=recent)
    fps = N.reel_fps(p)
    items = box.get("items") or []
    by_id = {it.get("fio_id"): it for it in items if it.get("fio_id")}
    new, files = [], {}
    stamp = datetime.datetime.now().isoformat(timespec="minutes")
    for a in assets:
        if a.get("skipped"):
            continue
        vn = int(str(a.get("version") or "1").split(" of ")[0] or 1)
        for cm in a.get("comments", []):
            hk = N.rec_id({"asset": a.get("asset", ""), "tc": cm.get("tc", ""), "author": cm.get("author", ""), "text": cm.get("text", "")})
            fid = cm.get("id") or hk
            reps = [r.get("text", "") for r in cm.get("replies", []) if r.get("text")]
            old = by_id.get(fid)
            if old is not None:
                if old.get("text") != cm.get("text"):
                    old.update(text=cm.get("text", ""), edited=cm.get("updated_at") or stamp, approval=N.is_approval(cm.get("text", "")))
                old["done"] = bool(cm.get("done"))
                old["replies"] = reps
                continue
            fr = cm.get("frame")
            sec = round(fr / float(fps), 3) if isinstance(fr, int) and not isinstance(fr, bool) else N.tc_seconds(cm.get("tc", ""), fps)
            it = {"fio_id": fid, "hkey": hk, "file_id": a.get("file_id", ""), "version_n": vn, "asset": a.get("asset", ""),
                  "tc": cm.get("tc", ""), "sec": sec, "text": cm.get("text", ""), "replies": reps, "author": cm.get("author", ""),
                  "at": cm.get("created_at", ""), "edited": "", "done": bool(cm.get("done")), "approval": N.is_approval(cm.get("text", "")),
                  "drawing": bool(cm.get("drawing")), "video": "", "video_how": "", "frame": "", "got": stamp}
            items.append(it)
            by_id[fid] = it
            new.append(it)
            files.setdefault(a.get("file_id", ""), a)
    for fid_, a in files.items():                  # the frames: from the exact version the client saw
        timed = [it for it in new if it["file_id"] == fid_ and it.get("sec") is not None and not it["done"]]
        if not timed:
            continue
        rel, how = DL.local_for_fio(p, fid_, a.get("file_size") or 0, a.get("created_at", ""))
        if not rel or how == "time":               # not on this PC (or only a guess): Frame.io's small copy, once
            dest_rel = f"client/fio/fio_{fid_[:8]}.mp4"
            dest = os.path.join(p, "06_render", dest_rel)
            try:
                if not os.path.exists(dest):
                    acc, _ = F.find_account(c, rec["project_id"])
                    (downloader or F.download)(c, acc, fid_, dest, "efficient", lambda m: None)
                rel, how = dest_rel, "frameio"
            except Exception as e:  # noqa: BLE001   no frame is better than a wrong one... unless the guess is all we have
                log(f"fio_watch: no copy of {a.get('asset', '')}: {str(e)[:120]}")
        for it in timed:
            if rel:
                it["video"], it["video_how"] = rel, how
                it["frame"] = grab(p, rel, it["sec"], f"{str(it['fio_id'])[:8]}_{it['sec']:07.2f}s")
    box.update(by=me, polled_at=stamp, items=items)
    save(box, _p(p, "client_inbox.json"))
    return new


def poll_all(root, client=None, log=print, now=None, downloader=None):
    """Every due reel once. Returns [(reel path, new items)] (only reels with something new). One reel failing never stops the rest."""
    import frameio_api as F
    c = client
    out = []
    for p in reels(root):
        if not due(p, now):
            continue
        try:
            c = c or F.Client()
            new = poll_reel(p, c, log, now, downloader)
            if new:
                out.append((p, new))
        except Exception as e:  # noqa: BLE001
            log(f"fio_watch {os.path.basename(p)}: {e.__class__.__name__}: {str(e)[:200]}")
    return out


def in_list_keys(p):
    items = DL._load(_p(p, "client_changes.json"), []) or []
    return {k for n in items for k in (n.get("fio"), n.get("fio_h")) if k}


def view(p):
    """For the UI: the inbox items (newest version first, then by time in the video) with in_list, + counts."""
    box = inbox(p)
    have = in_list_keys(p)
    items = []
    for it in box.get("items") or []:
        x = dict(it, in_list=bool({it.get("fio_id"), it.get("hkey")} & have))
        x["new"] = not (x["in_list"] or x.get("done") or x.get("approval"))
        items.append(x)
    items.sort(key=lambda x: (-int(x.get("version_n") or 0), x.get("sec") if x.get("sec") is not None else 1e9))
    return {"items": items, "new": sum(1 for x in items if x["new"]), "approvals": sum(1 for x in items if x.get("approval") and not x.get("done")),
            "polled_at": box.get("polled_at", ""), "by": box.get("by", "")}


def badge(p):
    """Reel cards / reels board: (new comments, approval suggestions)."""
    v = view(p)
    return v["new"], v["approvals"]


def take(p, ids, items):
    """Ziad pressed «ضيفهم للتعديلات»: inbox items (by fio_id; ids=None = every new one) -> draft items appended to `items` (the
    client_changes.json list; the server saves it). The inbox file is not written here (one writer: the polling PC).
    Returns (items, added)."""
    have = {k for n in items for k in (n.get("fio"), n.get("fio_h")) if k}
    added = 0
    for it in inbox(p).get("items") or []:
        if ids is not None and it.get("fio_id") not in ids:
            continue
        if it.get("fio_id") in have or it.get("hkey") in have or (ids is None and (it.get("done") or it.get("approval"))):
            continue
        text = it.get("text", "").strip() + "".join(f" | رد: {x}" for x in it.get("replies") or [])
        n = {"kind": "general", "text": text, "source": "frameio", "rule": False, "round": 0, "fio": it.get("fio_id"),
             "fio_h": it.get("hkey", ""), "fio_text": text, "author": it.get("author", ""), "fio_file": it.get("file_id", ""),
             "added": datetime.datetime.now().isoformat(timespec="minutes")}
        if it.get("drawing"):
            n["fio_drawing"] = True
        if it.get("sec") is not None:
            n.update(kind="frame", t=f"{int(it['sec'] // 60)}:{int(it['sec'] % 60):02d}", sec=round(float(it["sec"]), 2))
            if it.get("video"):
                n["video"] = it["video"]
        items.append(n)
        have.add(n["fio"])
        added += 1
    return items, added


if __name__ == "__main__":
    if len(sys.argv) > 1:
        for p_, new_ in poll_all(sys.argv[1]):
            print(os.path.basename(p_), len(new_), "new")
    else:
        print("use: python fio_watch.py <workspace root>   (GET calls only)")
