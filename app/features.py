"""App features on top of the reel folders: job queue, preview versions, note frames, client templates, references.

Everything is plain files in the workspace, so Claude sees the same things:
  <reel>/06_render/versions/<time>_preview.mp4      older previews (build_all.py archives before each new preview)
  <reel>/03_plan/notes_frames/*.jpg                  the exact frame of each note (Chat 3 looks at them)
  <client>/templates/<name>/reel.json + sheet.jpg    a finished reel saved as a starting point for the next ones
  <client>/refs/*.mp4 + refs/_study/                 reference reels + ref_study.py sheets and numbers
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import threading
import time

from _common import load, save

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
VIDEO = (".mp4", ".mov", ".m4v", ".mkv", ".webm")


def safe(name):
    return re.sub(r'[<>:"/\\|?*]+', "-", name).strip(" .") or "x"


# ---------------- queue: one heavy job at a time (the GPU), Studio runs at once ----------------
class Queue:
    def __init__(self):
        self.jobs = {}
        self.lock = threading.Lock()
        threading.Thread(target=self._worker, daemon=True).start()

    def add(self, folder, action, cmd, log, label=""):
        with self.lock:
            for j in self.jobs.values():
                # same action, or the same script on the same reel (bg.py's build_all vs the app's build / critic buttons)
                if j["folder"] == folder and (j["action"] == action or j["cmd"][1:3] == cmd[1:3]) and j["state"] in ("queued", "running"):
                    raise RuntimeError("الشغل ده موجود في الطابور بالفعل")
            i = f"j{int(time.time() * 1000)}{len(self.jobs)}"
            self.jobs[i] = {"folder": folder, "action": action, "cmd": cmd, "log": log, "label": label,
                            "state": "queued", "queued": time.time(), "start": None, "end": None, "code": None, "proc": None}
        if action == "studio":
            threading.Thread(target=self._run, args=(i,), daemon=True).start()
        else:
            self._remember(i)
        return i

    # patch 140: the last heavy job of a folder -> <folder>/00_logs/_last_job.json, so «شغّله تاني» works after the app restarts
    # (a render that stalled halfway: Ziad closes the app, opens it, presses one button)
    def _remember(self, i):
        j = self.jobs[i]
        if any(k["folder"] == j["folder"] and k["action"] != "studio" and k["queued"] > j["queued"] for k in list(self.jobs.values())):
            return          # a newer job of this folder (the retry of this one) owns the record
        try:
            d = os.path.join(j["folder"], "00_logs")
            os.makedirs(d, exist_ok=True)
            save({"action": j["action"], "cmd": j["cmd"], "label": j["label"], "queued": j["queued"], "state": j["state"],
                  "code": j["code"], "end": j["end"]}, os.path.join(d, "_last_job.json"))
        except Exception:  # noqa: BLE001  (a nicety: never breaks the queue)
            pass

    def last(self, folder):
        """The newest heavy job of this folder: this run's queue first, else the one saved before the app restarted."""
        mine = [(j["queued"], i) for i, j in list(self.jobs.items()) if j["folder"] == folder and j["action"] != "studio"]
        if mine:
            j = self.jobs[max(mine)[1]]
            return {"action": j["action"], "cmd": j["cmd"], "label": j["label"], "state": j["state"], "code": j["code"],
                    "end": j["end"], "id": max(mine)[1]}
        f = os.path.join(folder, "00_logs", "_last_job.json")
        try:
            x = load(f)
            if x.get("state") in ("queued", "running"):   # the app closed while it ran: it never finished
                x["state"] = "interrupted"
            return x
        except Exception:  # noqa: BLE001
            return None

    def retry(self, folder):
        """Run the folder's last heavy job again from the start, same command. Still running (stalled) -> stop it first."""
        x = self.last(folder)
        if not x or not x.get("cmd"):
            raise RuntimeError("مفيش شغل قديم للريل ده أعيده")
        act = self.active(folder)
        if act:
            self.cancel(act)
            for _ in range(40):            # the kill ends the old process: wait for it (max ~10 s) so the new run starts clean
                if self.jobs[act]["end"]:
                    break
                time.sleep(0.25)
        d = os.path.join(folder, "00_logs")
        log = os.path.join(d, f"app-{x['action']}-retry-{time.strftime('%Y%m%d-%H%M%S')}.log")
        return self.add(folder, x["action"], list(x["cmd"]), log, x.get("label") or os.path.basename(folder))

    def _run(self, i):
        j = self.jobs[i]
        j["state"], j["start"] = "running", time.time()
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        try:    # ANY failure must end the job: an uncaught error (e.g. a NUL byte in run-script args) killed the only worker thread and
                # the job stayed "running" forever, so nothing else ever ran and the app could never quit
            os.makedirs(os.path.dirname(j["log"]), exist_ok=True)
            with open(j["log"], "w", encoding="utf-8", errors="replace") as f:
                try:
                    j["proc"] = subprocess.Popen(j["cmd"], stdout=f, stderr=subprocess.STDOUT, env=env, cwd=j["folder"],
                                                 creationflags=NOWIN)
                    j["code"] = j["proc"].wait()
                except Exception as e:  # noqa: BLE001
                    f.write(f"\nERROR: {e}\n")
                    j["code"] = -1
        except Exception:  # noqa: BLE001  (the log itself could not be written)
            j["code"] = -1
        j["end"] = time.time()
        if j["state"] == "running":
            j["state"] = "done"
        if j["action"] != "studio":
            self._remember(i)

    def _worker(self):
        while True:
            nxt = None
            with self.lock:
                busy = any(j["state"] == "running" and j["action"] != "studio" for j in self.jobs.values())
                if not busy:
                    q = [(j["queued"], i) for i, j in self.jobs.items() if j["state"] == "queued" and j["action"] != "studio"]
                    if q:
                        nxt = min(q)[1]
                        self.jobs[nxt]["state"] = "running"
            if nxt:
                try:
                    self._run(nxt)
                except Exception:  # noqa: BLE001
                    self.jobs[nxt].update(state="done", code=-1, end=time.time())
            else:
                time.sleep(0.7)

    def position(self, i):
        q = sorted((j["queued"], k) for k, j in list(self.jobs.items()) if j["state"] == "queued" and j["action"] != "studio")
        return next((n + 1 for n, (_, k) in enumerate(q) if k == i), 0)

    def cancel(self, i):
        j = self.jobs[i]
        if j["state"] == "queued":
            j["state"], j["code"], j["end"] = "cancelled", -2, time.time()
        elif j["state"] == "running" and j["proc"]:
            j["state"] = "cancelled"
            subprocess.run(["taskkill", "/PID", str(j["proc"].pid), "/T", "/F"], capture_output=True, creationflags=NOWIN)

    def active(self, folder):
        for i, j in list(self.jobs.items()):
            if j["folder"] == folder and j["state"] in ("queued", "running") and j["action"] != "studio":
                return i
        return None

    def busy(self):
        return any(j["state"] in ("queued", "running") and j["action"] != "studio" for j in list(self.jobs.values()))


# ---------------- versions ----------------
def videos(reel):
    """Newest first: current renders, then archived previews (paths relative to 06_render)."""
    out = os.path.join(reel, "06_render")
    items = []
    if os.path.isdir(out):
        items += [(os.path.getmtime(os.path.join(out, f)), f) for f in os.listdir(out) if f.endswith(".mp4") and not f.endswith("_raw.mp4")]
        lite = os.path.join(out, "lite")              # patch 164: on the hub only the tiny copy of a render is here, under the same name
        if os.path.isdir(lite):
            have = {f for _, f in items}
            items += [(os.path.getmtime(os.path.join(lite, f)), f) for f in os.listdir(lite)
                      if f.endswith(".mp4") and not f.endswith(".part.mp4") and f not in have]
    vd = os.path.join(out, "versions")
    if os.path.isdir(vd):
        items += [(os.path.getmtime(os.path.join(vd, f)), "versions/" + f) for f in os.listdir(vd) if f.endswith(".mp4")]
    return [f for _, f in sorted(items, reverse=True)]


def render_file(reel, rel):
    """06_render/<rel> on this PC, else its tiny copy 06_render/lite/<rel> (patch 164, the hub). Same mtime, so the same version stamp."""
    p = os.path.join(reel, "06_render", rel)
    if os.path.exists(p) or "/" in rel.replace("\\", "/"):
        return p
    lp = os.path.join(reel, "06_render", "lite", rel)
    return lp if os.path.exists(lp) else p


# ---------------- note frames ----------------
def grab_frames(reel, notes, ffmpeg="ffmpeg", sub="notes_frames"):
    """The exact frame under each timed note -> 03_plan/<sub>/ (kept until the note's time or video changes)."""
    fd = os.path.join(reel, "03_plan", sub)
    os.makedirs(fd, exist_ok=True)
    keep = set()
    for n, note in enumerate(notes):
        sec, vid = note.get("sec"), note.get("video")
        if sec is None or not vid:
            note.pop("frame", None)
            continue
        name = f"{n + 1:02d}_{float(sec):07.2f}s.jpg"
        rel = f"03_plan/{sub}/{name}"
        src = render_file(reel, vid)
        dst = os.path.join(fd, name)
        if note.get("frame") != rel or note.get("frame_of") != f"{vid}@{sec}" or not os.path.exists(dst):
            if os.path.exists(src):
                subprocess.run([ffmpeg, "-v", "error", "-y", "-ss", f"{float(sec):.3f}", "-i", src, "-frames:v", "1",
                                "-vf", "scale=540:-2", "-q:v", "3", dst], capture_output=True, creationflags=NOWIN)
            note["frame"], note["frame_of"] = rel, f"{vid}@{sec}"
        keep.add(name)
    for f in os.listdir(fd):
        if f not in keep:
            try:
                os.remove(os.path.join(fd, f))
            except OSError:
                pass
    return notes


# ---------------- client templates ----------------
SPEECH_KEYS = ("takes",)                 # bound to one recording
SPEECH_CAPTION_KEYS = ("fixes", "hide")  # bound to one transcript


def template_save(client_dir, reel, name):
    plan = load(os.path.join(reel, "03_plan", "reel.json"))
    for k in SPEECH_KEYS:
        plan.pop(k, None)
    for k in SPEECH_CAPTION_KEYS:
        (plan.get("captions") or {}).pop(k, None)
    d = os.path.join(client_dir, "templates", safe(name))
    os.makedirs(d, exist_ok=True)
    save(plan, os.path.join(d, "reel.json"))
    sheets = [os.path.join(reel, "06_render", f) for f in os.listdir(os.path.join(reel, "06_render"))
              if f.endswith("_contact.jpg")] if os.path.isdir(os.path.join(reel, "06_render")) else []
    if sheets:
        shutil.copy2(max(sheets, key=os.path.getmtime), os.path.join(d, "sheet.jpg"))
    save({"name": name, "from_reel": os.path.basename(reel), "saved": datetime.datetime.now().isoformat(timespec="seconds"),
          "beats": len(plan.get("beats", [])), "mode": plan.get("mode", ""), "style": plan.get("style", "")},
         os.path.join(d, "meta.json"))
    return os.path.basename(d)


def templates(client_dir):
    d = os.path.join(client_dir, "templates")
    st = load(os.path.join(client_dir, "style.json")) if os.path.exists(os.path.join(client_dir, "style.json")) else {}
    out = []
    if os.path.isdir(d):
        for t in sorted(os.listdir(d)):
            m = os.path.join(d, t, "meta.json")
            if os.path.exists(m):
                out.append({**load(m), "dir": t, "default": st.get("template") == t,
                            "sheet": os.path.exists(os.path.join(d, t, "sheet.jpg"))})
    return out


def template_default(client_dir, name):
    p = os.path.join(client_dir, "style.json")
    st = load(p) if os.path.exists(p) else {}
    if name:
        st["template"] = name
    else:
        st.pop("template", None)
    save(st, p)


def template_delete(client_dir, name):
    shutil.rmtree(os.path.join(client_dir, "templates", safe(name)), ignore_errors=True)
    p = os.path.join(client_dir, "style.json")
    if os.path.exists(p) and load(p).get("template") == name:
        template_default(client_dir, "")


# ---------------- references ----------------
def refs(client_dir):
    d = os.path.join(client_dir, "refs")
    st = os.path.join(d, "_study")
    files = sorted(f for f in os.listdir(d) if f.lower().endswith(VIDEO)) if os.path.isdir(d) else []
    sheets = sorted(f for f in os.listdir(st) if f.lower().endswith(".jpg")) if os.path.isdir(st) else []
    studied = os.path.isdir(st) and any(f.endswith((".json", ".md")) for f in os.listdir(st))
    return {"files": files, "sheets": sheets, "studied": studied}


def refs_add(client_dir, paths):
    d = os.path.join(client_dir, "refs")
    os.makedirs(d, exist_ok=True)
    for p in paths:
        shutil.copy2(p, os.path.join(d, os.path.basename(p)))
    return refs(client_dir)


def copy_text(text):
    """Windows clipboard (backup for the pasted line), through PowerShell so Arabic survives."""
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "[Console]::InputEncoding=[Text.Encoding]::UTF8; Set-Clipboard -Value ([Console]::In.ReadToEnd())"],
                   input=text, text=True, encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=20)


def open_claude(text="", folder=""):
    """Open a NEW Claude Code session on the reel folder with the message already typed in
    (claude://code/new?q=<text>&folder=<folder>). The text is also put on the clipboard as a backup.
    A link that is too long for Windows is sent without the text (folder only): then it is Ctrl+V.
    Returns {"mode": "prefilled" | "clipboard"}."""
    import urllib.parse
    if text:
        try:
            copy_text(text)
        except Exception:  # noqa: BLE001
            pass
    q = {k: v for k, v in (("q", text), ("folder", folder)) if v}
    url = "claude://code/new" + ("?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote) if q else "")
    mode = "prefilled"
    if len(url) > 1800 and text:
        q.pop("q")
        url = "claude://code/new" + ("?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote) if q else "")
        mode = "clipboard"
    elif not text:
        mode = "clipboard"
    os.startfile(url)  # noqa: S606
    return {"mode": mode}
