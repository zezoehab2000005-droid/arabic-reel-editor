#!/usr/bin/env python3
"""Locanda app: a local page over the same scripts and files Claude uses.

    python app/server.py [--port 8765] [--app | --no-browser]

--app (what the desktop shortcut runs, with pythonw): opens the app in its own native window (pywebview on the
WebView2 runtime: not a browser, no Edge profile; `--edge` or a missing pywebview falls back to an Edge app window)
and quits by itself once the window is closed, never while a job is running. A second launch just opens another window on the running server.

Nothing leaves the machine: the server listens on 127.0.0.1 only. Every button runs one of the skill's scripts
(analyze.py, build_all.py, finish.py, studio.py, gate.py) and writes into the same reel folders, so Ziad can
switch between the app and Claude at any step.
"""
import argparse
import base64
import datetime
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

APP = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(APP)
SCRIPTS = os.path.join(SKILL, "scripts")
sys.path.insert(0, SCRIPTS)
sys.path.insert(0, APP)
# pip --user packages (cffi, pythonnet, pywebview...) live under the REAL %USERPROFILE%\AppData\Roaming\Python: some launches (a process whose AppData is
# redirected) do not see them and the native window silently fell back to Edge ("No module named 'cffi'"), so add that folder explicitly
# app/_libs = the native-window packages (pywebview, pythonnet, cffi...) shipped next to the app: a launch that cannot see the user's pip folder
# (verified: a process started by another service has no AppData\Roaming\Python) still opens the native window instead of falling back to Edge
sys.path.insert(0, os.path.join(APP, "_libs"))
_ver = f"Python{sys.version_info.major}{sys.version_info.minor}"
for _sp in (os.path.join(os.environ.get("USERPROFILE") or os.path.expanduser("~"), "AppData", "Roaming", "Python", _ver, "site-packages"),):
    if os.path.isdir(_sp) and _sp not in sys.path:
        sys.path.append(_sp)

import locanda as L  # noqa: E402
import client_setup as CS  # noqa: E402
import features as FT  # noqa: E402
import chat as CH  # noqa: E402
import auth as AU  # noqa: E402
import grade as GR  # noqa: E402
import wa_chat as WA  # noqa: E402
import ba_link as BA  # noqa: E402  (patch 149: Before/After through BA Studio)
import team as TM  # noqa: E402  (patch 164: team sync)
import delivery as DL  # noqa: E402  (patches 168-172: send any version to the client, WhatsApp message, client status)
import fio_watch as FW  # noqa: E402  (patch 171: the Frame.io watcher, off by default)
import client_direction as CD  # noqa: E402  (patch 173: the client's direction card)
import cuts as CU  # noqa: E402  (patch 187: «الكاتات», the cuts step after the analysis)
import editor_access as EA  # noqa: E402  (patch 193: «دخول المونتيرز», editors on their reels from a browser; off by default)
from _common import load, proj_paths, save, port_owner, APP_PORT, APP_PORT_F  # noqa: E402

CH.REEL_POLICY = EA.reel_policy       # patch 193: a reel held by a remote editor: every chat run on it has full access off

RULES = os.path.join(SKILL, "memory", "ziad-rules.md")
LESSONS = os.path.join(SKILL, "memory", "lessons.md")
FONTS = [os.path.join(APP, "fonts"), os.path.join(SKILL, "templates", "fonts")]
BRAND = os.path.join(APP, "brand")
PY = os.path.join(os.path.dirname(sys.executable), "python.exe") if sys.executable.lower().endswith("pythonw.exe") else sys.executable
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)   # no console windows popping up from the app
LAST_PING = [0.0]
# the Premiere panel (premiere-panel/, UXP): it polls /api/premiere/next, runs the Premiere side of a request, posts the result back
PANEL = {"last": 0.0, "queue": [], "results": {}, "n": 0, "v": ""}
PANEL_LOCK = threading.Lock()
# patch 156, the live bridge: scripts/premiere_live.py sends NAMED commands (place a clip, set a zoom, read the timeline ...), the panel
# runs them inside the open Premiere. Whoever can call /api/premiere/op changes the open project, so it needs the token in this file
# (only a program on this PC can read it) and never works remotely.
BRIDGE_TOKEN_F = os.path.join(os.path.expanduser("~"), ".locanda", "bridge_token")


def bridge_token():
    try:
        t = open(BRIDGE_TOKEN_F, encoding="utf-8").read().strip()
        if len(t) >= 32:
            return t
    except OSError:
        pass
    import secrets
    t = secrets.token_hex(24)
    os.makedirs(os.path.dirname(BRIDGE_TOKEN_F), exist_ok=True)
    with open(BRIDGE_TOKEN_F, "w", encoding="utf-8") as f:
        f.write(t)
    return t
OWNER = os.path.exists(os.path.join(APP, ".owner"))
SETTINGS_F = os.environ.get("LOCANDA_SETTINGS_FILE") or os.path.join(SKILL, "memory", "app_settings.json")   # memory/ is never touched by an update (env: test servers only)
SET_DEFAULT = {"auto_claude": True, "gpu": True, "full_access": False,    # full_access: the in-app Claude never asks (chat.FULL_ACCESS)
               "engine": "claude",       # patch 147: the chat engine, "claude" | "antigravity" (chat.ENGINE)
               "auto_handover": False,   # patch 129: True = after a final that passed QA the Handover message is queued by itself
               "fio_watch": False,
               "premiere_mode": False,   # patch 183: «وضع بريمير»: every version also gets its Premiere project, ready for «افتح في بريمير»
               "whisper_model": ""}      # patch 180: "" = auto (GPU large-v3, CPU turbo) | large-v3 | large-v3-turbo | small       # patch 171: True = this PC reads the clients' new Frame.io comments every 10 min (GET only)


def code_mtime():
    """The newest of the app's own code files. A launch while the app runs only opens another window on the OLD server (patch 102:
    the new chat box picked files with the video filter because /api/pick did not know 'wachat'): the page says so (ping 'stale')."""
    fs = [os.path.join(APP, f) for f in os.listdir(APP) if f.endswith(".py")] + [os.path.join(SCRIPTS, f) for f in ("locanda.py", "wa_chat.py")]
    return max((os.path.getmtime(f) for f in fs if os.path.exists(f)), default=0.0)


START_MT = code_mtime()


def settings():
    try:
        return {**SET_DEFAULT, **load(SETTINGS_F)}
    except Exception:  # noqa: BLE001
        return dict(SET_DEFAULT)


def apply_settings(st):
    """GPU off = every render / encode the app starts uses libx264 (the scripts read REEL_NO_GPU)."""
    if st.get("gpu", True):
        os.environ.pop("REEL_NO_GPU", None)
    else:
        os.environ["REEL_NO_GPU"] = "1"     # the owner's PC: no sign-in (the file is never packaged)
    CH.FULL_ACCESS = bool(st.get("full_access"))     # the next chat message runs with it
    if st.get("whisper_model"):                      # patch 180: the analysis / voice-note jobs inherit it (transcribe.whisper_model)
        os.environ["REEL_WHISPER_MODEL"] = st["whisper_model"]
    else:
        os.environ.pop("REEL_WHISPER_MODEL", None)
    CH.ENGINE = st.get("engine") if st.get("engine") in CH.ENGINES else "claude"
AUTH = {"ok": OWNER, "checked": False}


def signed_in():
    if OWNER:
        return True
    if not AUTH["checked"]:                 # once per start: is the account still active / not expired?
        AUTH.update(AU.status(recheck=True), checked=True)
    return bool(AUTH.get("ok"))
SRV = [None]          # the running server (the updater closes it)
PICKED = set()        # files Ziad picked with the app's file dialog: /local-image may show them (outside the workspace)
_UPD = {"t": 0.0, "v": None}
Q = FT.Queue()     # every job; one heavy job at a time
ACTIONS = {        # action -> script args after the reel path
    "analyze": ["analyze.py"],
    "build": ["build_all.py"],
    "build_first": ["build_all.py", "--verbose"],
    "storyboard": ["build_all.py", "--board"],
    "board_clips": ["storyboard.py", "--clips-only"],   # patch 126: ~1.2 s clip per full-scene boundary on the board (on demand)
    "critic": ["build_all.py", "--critic"],         # after the treatment: build + check + internal draft + review evidence; Claude runs the ONE critic round, then the preview     # before the board gate: build + storyboard (check/preview are gated)
    "final": ["finish.py"],
    "qa_fix": ["qa_fix.py"],
    "premiere": ["finish.py", "--premiere"],
    "premiere_only": ["finish.py", "--premiere-only"],
    "premiere_auto": ["finish.py", "--premiere-only", "--no-place"],   # patch 186: Premiere mode after a build (no Premiere driving)
    "premiere_place": ["premiere_mogrt.py"],                           # patch 186: the scene MOGRTs onto the project, in Premiere
    "ae_text": ["ae_text.py", "--layers"],   # patch 186: «افتح في After Effects» = the GRAPHICS comp Premiere shows by Dynamic Link (live texts); opens the fresh .aep
    "studio": ["studio.py", "open"],
    "grade": ["grade.py", "--apply"],
    "cover": ["cover.py"],            # the cover photo again (finish.py makes it with every final render)
    "voices": ["wa_chat.py", "transcribe"],   # the client's WhatsApp voice notes -> text, then client_brief.md (queued before the analysis)
}


def _name(x):
    """A client / reel / template name from a request: one plain folder name, never a path (an absolute or ../ name used to reach
    any folder on the disk through /client-media, /api/client/save, /api/open, template delete...)."""
    x = str(x or "").strip()
    if not x or x in (".", "..") or os.path.isabs(x) or any(ch in x for ch in '/\\:*?"<>|'):
        raise ValueError(f"bad name: {x!r}")
    return x


def cdir(c):
    return os.path.join(L.root(), _name(c))


def inside(base, f):
    """True when path f is inside folder base (commonpath, not startswith: reel 'X' must not match its sibling 'X v2')."""
    try:
        b = os.path.normcase(os.path.abspath(base))
        return os.path.commonpath([b, os.path.normcase(os.path.abspath(f))]) == b
    except ValueError:   # different drives
        return False


PR_OPEN = {}   # patch 183: reel folder -> job id of the Premiere project being made; when it is done the project opens in Premiere


def reel_prproj(p):
    """The reel's Premiere project (06_render/premiere/<reel>.prproj), whether it exists, and whether it is older than the last build."""
    name = os.path.basename(p.rstrip("/\\"))
    pp = os.path.join(p, "06_render", "premiere", f"{name}.prproj")
    builds = [os.path.getmtime(f) for f in (os.path.join(p, "05_build", "hf", "index.html"),) if os.path.exists(f)]
    have = os.path.exists(pp)
    return {"path": pp, "have": have, "stale": bool(have and builds and os.path.getmtime(pp) < max(builds) - 60),
            "old": bool(have and not os.path.exists(pp + ".locanda.json")),   # made before patch 183 (texts less exact)
            "busy": p in PR_OPEN and PR_OPEN[p] in Q.jobs and Q.jobs[PR_OPEN[p]]["state"] in ("queued", "running")}


def premiere_exe():
    import glob as _g
    for pat in (r"E:\Program Files\adobr\Adobe Premiere Pro*\Adobe Premiere Pro.exe", r"C:\Program Files\Adobe\Adobe Premiere Pro*\Adobe Premiere Pro.exe",
                r"D:\Program Files\Adobe\Adobe Premiere Pro*\Adobe Premiere Pro.exe", r"E:\Program Files\Adobe\Adobe Premiere Pro*\Adobe Premiere Pro.exe"):
        hits = sorted(_g.glob(pat))
        if hits:
            return hits[-1]
    return os.environ.get("LOCANDA_PREMIERE") or None


def premiere_running():
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Adobe Premiere Pro.exe", "/NH"], capture_output=True, text=True, timeout=10,
                             creationflags=NOWIN).stdout
        return "Adobe Premiere Pro.exe" in out
    except Exception:  # noqa: BLE001
        return False


def panel_queue(job):
    """A request the panel runs when it polls. "t": an «open» waiting for Premiere to start is dropped after 5 min (/api/premiere/next),
    so a panel opened much later does not open a project nobody asked for any more."""
    with PANEL_LOCK:
        PANEL["n"] += 1
        job["id"] = f"p{PANEL['n']}"
        job["t"] = time.time()
        PANEL["queue"].append(job)
    return job["id"]


def _sig_fresh(p, path):
    """patch 186: the file was made (and its MOGRTs placed) from the reel's current overlay page (premiere.mark)."""
    import hashlib
    try:
        ov = os.path.join(p, "05_build", "hf_overlay", "index.html")
        sig = hashlib.sha1(open(ov, "rb").read()).hexdigest()
        return open(path + ".sig", encoding="utf-8").read().strip() == sig
    except OSError:
        return False


def premiere_open(p, rebuild=False):
    """patch 183, «افتح في بريمير»: the reel's .prproj opens in Premiere (Premiere is started when closed; the panel opens it as soon as
    it is up). No project yet, older than the last build, or rebuild: it is made first (job premiere_only) and opens when that is done.
    A project Ziad changed in Premiere is never overwritten (prproj.keep_edited keeps it as «(تعديلاتك ...)»)."""
    st = reel_prproj(p)
    if st["busy"]:
        return {"state": "building", "msg": "بروجكت بريمير بيتعمل دلوقتي، وهيتفتح لوحده لما يخلص"}
    if not st["have"] or rebuild:
        try:
            PR_OPEN[p] = start_job(p, "premiere_only", label=os.path.basename(p) + " · بريمير")
        except RuntimeError:              # already queued (the button pressed twice): open it when that one is done
            PR_OPEN[p] = next((i for i, j in Q.jobs.items() if j["folder"] == p and j["action"] == "premiere_only"
                               and j["state"] in ("queued", "running")), None)
        return {"state": "building", "msg": "بعمل بروجكت بريمير للنسخة دي (دقايق)، وهيتفتح في بريمير لوحده لما يخلص"}
    # patch 186: the project was made with empty scene tracks (Premiere mode after a build) and its MOGRTs are not on it yet:
    # premiere_mogrt.py starts Premiere if needed, opens the project, puts every scene template on it and saves
    place = os.path.join(p, "06_render", "premiere", "mogrt_place.json")
    if os.path.exists(place) and not _sig_fresh(p, st["path"]):
        try:
            start_job(p, "premiere_place", label=os.path.basename(p) + " · المشاهد في بريمير")
        except RuntimeError:
            pass
        return {"state": "building", "msg": "بحط المشاهد (MOGRT) في البروجكت، وهيتفتح في بريمير لوحده (أقل من دقيقة)"}
    started = False
    if time.time() - PANEL["last"] > 15 and not premiere_running():
        exe = premiere_exe()
        if not exe:
            raise ValueError("مش لاقي بريمير على الجهاز ده")
        subprocess.Popen([exe], close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
        started = True
    seq = ""
    try:
        sys.path.insert(0, SCRIPTS)
        import prproj_edit
        seq = prproj_edit.Project(st["path"]).sequence().findtext("Name") or ""
    except Exception as e:  # noqa: BLE001
        print("premiere open: sequence name:", repr(e), flush=True)
    panel_queue({"action": "op", "op": "open_project", "args": {"path": st["path"]}, "say": f"اتفتح: {os.path.basename(st['path'])}"})
    if seq:
        panel_queue({"action": "op", "op": "open_sequence", "args": {"sequence": seq}, "say": ""})
    msg = ("بريمير بيفتح دلوقتي، والبروجكت هيتفتح فيه أول ما بلاجن Locanda يشتغل" if started
           else "اتبعت لبريمير: البروجكت بيتفتح" if time.time() - PANEL["last"] < 15
           else "بريمير مفتوح بس بلاجن Locanda مش مفتوح: Window > UXP Plugins > Locanda Reels (مرة واحدة، بريمير بيفتكره)")
    if st["stale"]:
        msg += " · ملاحظة: البروجكت ده أقدم من آخر نسخة، دوس «اعمله من النسخة الجديدة» لو عايز الأحدث"
    return {"state": "opening", "msg": msg, "stale": st["stale"], "path": st["path"]}


def premiere_pkg(c, r):
    """The reel's Premiere export (06_render/premiere): the XML the panel imports, the editable captions, the map for syncing back."""
    try:
        d = os.path.join(reel_path(c, r), "06_render", "premiere")
    except FileNotFoundError:
        return None
    if not os.path.isdir(d):
        return None
    xml = next((os.path.join(d, f) for f in os.listdir(d) if f.endswith("_premiere.xml")), None)
    if not xml:
        return None
    name = os.path.basename(xml)[:-len("_premiere.xml")]
    srt = os.path.join(d, f"{name}_captions.srt")
    mg = os.path.join(d, "mogrt")
    return {"xml": xml, "sequence": name, "srt": srt if os.path.exists(srt) else "", "mtime": os.path.getmtime(xml),
            "mogrts": sorted(os.path.join(mg, f) for f in os.listdir(mg) if f.endswith(".mogrt")) if os.path.isdir(mg) else []}


def find_reel_by_sequence(seq):
    """Which reel a Premiere sequence came from: the _map.json written next to its XML names the sequence."""
    if not seq:
        return None
    for c in L.clients():
        for r in L.reels(c):
            try:
                mp = os.path.join(reel_path(c, r), "06_render", "premiere", f"{seq}_map.json")
            except FileNotFoundError:
                continue
            if os.path.exists(mp):
                return reel_path(c, r)
    return None


def reel_path(c, r):
    p = os.path.join(cdir(c), "reels", _name(r))
    if not os.path.isdir(os.path.join(p, "03_plan")):
        raise FileNotFoundError(f"no reel {c} / {r}")
    return p


def read(p, default=""):
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return default


def write(p, text):
    """Atomic: a crash or a poll mid-write must never leave a half file (edits.md, rules, CLAUDE.md)."""
    from _common import atomic_write
    atomic_write(p, text)


def gates(p):
    a = os.path.join(p, "03_plan", "approvals.json")
    try:
        return load(a) if os.path.exists(a) else {}
    except ValueError:
        return {}


_AUTH = {"t": 0.0, "v": None}


def chat_auth():
    """Is the CLI that the in-app chat uses signed in? (`claude auth status`, cached 10 min: it started a process on every page render)"""
    acct = CH.follow_account() if CH.ENGINE != "antigravity" else None     # patch 160: the desktop app's account (cheap: re-read on change only)
    if _AUTH["v"] is not None and _AUTH["v"].get("loggedIn") and time.time() - _AUTH["t"] < 600 and _AUTH["v"].get("acct") == acct:
        return _AUTH["v"]
    _AUTH["v"], _AUTH["t"] = _chat_auth(), time.time()
    return _AUTH["v"]


def _chat_auth():
    if CH.ENGINE == "antigravity":     # patch 147: agy has no `auth status`; see chat.agy_logged_in
        agy = CH.find_agy()
        return {"cli": bool(agy), "loggedIn": bool(agy) and CH.agy_logged_in(), "email": "", "engine": "antigravity"}
    cli = CH.find_cli()
    if not cli:
        return {"cli": False, "loggedIn": False}
    acct = CH.follow_account()
    if acct:        # patch 160: the chat runs on the desktop app's account and switches with the Claude Accounts app
        w = CH.DL.who(acct)
        return {"cli": True, "loggedIn": True, "email": w.get("email") or "", "name": w.get("name") or "", "follow": True, "acct": acct}
    try:
        r = subprocess.run([cli, "auth", "status"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=25, creationflags=NOWIN)
        d = json.loads(r.stdout or "{}")
        return {"cli": True, "loggedIn": bool(d.get("loggedIn")), "email": d.get("email") or ""}
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"cli": True, "loggedIn": False}


_SB_CACHE = {}


def storyboard_info(p):
    """The storyboard as data, one row per scene: parsed from the storyboard.html that storyboard.py wrote (our own format), with the
    frames served from 05_build/storyboard/sN-M.png. Plus Ziad's per-scene decisions (03_plan/storyboard_feedback.json).
    The parse is cached per file version: the page asks every 6 s and the html is 0.7-1.4 MB (embedded frames)."""
    import html as H
    bd = os.path.join(p, "05_build", "storyboard")
    hp = os.path.join(bd, "storyboard.html")
    rows = []
    hm = os.path.getmtime(hp) if os.path.exists(hp) else 0
    ck = _SB_CACHE.get(p)
    if ck and ck[0] == hm:
        rows = ck[1]
    elif os.path.exists(hp):
        doc = read(hp)
        sec = re.compile(r'<section><h2>\u0645\u0634\u0647\u062f (\d+) <small>([\d.]+)\u2013([\d.]+)s \u00b7 ([^<]*)</small></h2><p class="idea">(.*?)</p>'
                         r'<p class="said">[^<]*?\u00ab(.*?)\u00bb</p><div class="row">(.*?)</div></section>', re.S)
        fig = re.compile(r'<figcaption><b>(.*?)</b> <span class="t">([\d.]+)s</span><br>(.*?)</figcaption>', re.S)
        for m in sec.finditer(doc):
            n = int(m.group(1))
            frames = []
            for j, f in enumerate(fig.finditer(m.group(7)), 1):
                fn = f"s{n}-{j}.png"
                fp = os.path.join(bd, fn)
                fresh = os.path.exists(fp) and os.path.getmtime(fp) >= os.path.getmtime(hp) - 600
                lj = os.path.join(bd, "lite", f"s{n}-{j}.jpg")       # patch 166b: a teammate's board arrives compressed
                if not fresh and os.path.exists(lj) and os.path.getmtime(lj) >= os.path.getmtime(hp) - 600:
                    fn, fresh = f"lite/s{n}-{j}.jpg", True
                frames.append({"label": H.unescape(f.group(1)), "t": f.group(2), "note": H.unescape(f.group(3)).strip(),
                               "file": fn if fresh else ""})
            rows.append({"n": n, "t0": m.group(2), "t1": m.group(3), "type": H.unescape(m.group(4)).strip(),
                         "idea": H.unescape(m.group(5)).strip(), "said": H.unescape(m.group(6)).strip(), "frames": frames})
        _SB_CACHE[p] = (hm, rows)
    fj = os.path.join(p, "03_plan", "storyboard_feedback.json")
    pngs = [os.path.join(bd, f) for f in os.listdir(bd) if f.endswith(".png")] if os.path.isdir(bd) else []
    if os.path.isdir(os.path.join(bd, "lite")):
        pngs += [os.path.join(bd, "lite", f) for f in os.listdir(os.path.join(bd, "lite")) if f.endswith(".jpg")]
    sig = str(int(max([os.path.getmtime(x) for x in pngs] + [os.path.getmtime(hp) if os.path.exists(hp) else 0])))
    # patch 120: the check verdict of the board build (open rows + every waiver with its reason): Ziad sees them above the scenes
    cj = os.path.join(p, "05_build", "check_summary.json")
    checks = None
    try:
        if os.path.exists(cj):
            S = load(cj)
            checks = {k: S.get(k) for k in ("state", "open_total", "open", "waivers", "waived_total", "not_run", "ran_at")}
            checks["rows"] = (S.get("rows") or [])[:15]
    except Exception:  # noqa: BLE001
        checks = None
    return {"rows": rows, "feedback": load(fj) if os.path.exists(fj) else {}, "sig": sig, "checks": checks, "tx": board_tx(p)}


def board_tx(p):
    """Patch 126: the transition clips of the board (05_build/storyboard/tx/clips.json, storyboard.py --clips / --clips-only) and how
    many full-scene boundaries the build has (05_build/boundaries.json), so the page offers the button. stale = the page was rebuilt
    after the clips were made."""
    b = os.path.join(p, "05_build")
    cj, bj, idx = os.path.join(b, "storyboard", "tx", "clips.json"), os.path.join(b, "boundaries.json"), os.path.join(b, "hf", "index.html")
    out = {"clips": [], "stale": False, "made_at": "", "error": "", "has_bounds": False}
    try:
        if os.path.exists(bj):
            bd = load(bj)
            out["has_bounds"] = bool(bd.get("starts") or bd.get("ends") or bd.get("grows"))
        if os.path.exists(cj):
            c = load(cj)
            out.update(made_at=c.get("made_at", ""), error=c.get("error", ""))
            out["clips"] = [x for x in c.get("clips", []) if os.path.exists(os.path.join(b, "storyboard", x.get("file", "")))]
            out["stale"] = bool(os.path.exists(idx) and os.path.getmtime(idx) > float(c.get("page_mtime") or 0) + 2)
    except Exception:  # noqa: BLE001  (a nicety: the board works without it)
        pass
    return out


def scenes_info(p):
    """Claude's scene plan (03_plan/scenes.json), Ziad's comments (scene_feedback.json) and the storyboard frames."""
    plan = os.path.join(p, "03_plan")
    sj, fj = os.path.join(plan, "scenes.json"), os.path.join(plan, "scene_feedback.json")
    bd = os.path.join(p, "05_build", "storyboard")
    board = sorted((f for f in os.listdir(bd) if re.fullmatch(r"s\d+-\d+\.png", f)),
                   key=lambda f: [int(x) for x in re.findall(r"\d+", f)]) if os.path.isdir(bd) else []
    mt = lambda x: os.path.getmtime(x) if os.path.exists(x) else 0
    return {"scenes": load(sj) if os.path.exists(sj) else None, "feedback": load(fj) if os.path.exists(fj) else {},
            "board": board, "has_html": os.path.exists(os.path.join(bd, "storyboard.html")),
            "sig": [mt(sj), mt(fj), max([mt(os.path.join(bd, f)) for f in board] or [0])]}


def last_edits_block(p):
    """The newest block Claude wrote in 03_plan/edits.md about what it APPLIED (not the notes the app wrote): [{"title", "lines", "mtime"}]."""
    f = os.path.join(p, "03_plan", "edits.md")
    if not os.path.exists(f):
        return None
    txt = read(f)
    txt = re.sub(r"<!-- app -->.*?<!-- /app -->", "", txt, flags=re.S)
    blocks = [b.strip() for b in re.split(r"(?m)^## ", txt)[1:] if b.strip()]
    if not blocks:
        return None
    head, _, body = blocks[-1].partition("\n")
    return {"title": head.strip(), "lines": [l.strip("- ").strip() for l in body.splitlines() if l.strip().startswith("-")][:20], "mtime": os.path.getmtime(f)}


def video_stamps(p, vids):
    """file -> 'YYYYMMDD-HHMM': a version's identity. The newest preview keeps the same file name build after build, but when a new one replaces it the
    old one is archived as versions/<its time>_preview.mp4, so the stamp stays the same across that move (notes belong to a stamp, not to a name)."""
    out = {}
    for f in vids:
        if f.startswith("versions/"):
            out[f] = os.path.basename(f)[:13]
        else:
            try:
                out[f] = time.strftime("%Y%m%d-%H%M", time.localtime(os.path.getmtime(FT.render_file(p, f))))
            except OSError:
                out[f] = ""
    return out


_TRY_SEEN = {}


def _try(fn, default=None):
    """A delivery read (patches 168-173) must never break the reel page / the home list.
    patch 174: the page polls this every few seconds, so one missing file printed the same line 1651 times in one run (app.log 2026-11-18):
    each distinct error is printed once per 10 min, with the file / line it came from so it can be fixed."""
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        tb = e.__traceback__
        while tb and tb.tb_next:
            tb = tb.tb_next
        where = f"{os.path.basename(tb.tb_frame.f_code.co_filename)}:{tb.tb_lineno}" if tb else "?"
        key, now = (where, repr(e)), time.time()
        if now - _TRY_SEEN.get(key, 0) > 600:
            _TRY_SEEN[key] = now
            print("delivery info:", where, repr(e), flush=True)
        return default


def reel_touched(p, vids, wh):
    """patch 192: when the reel was last worked on (epoch s): the newest of the activity log, a render, the plan and the reel folders.
    Cheap on purpose (a few stats, no walk), since /api/state builds this for every reel."""
    try:
        ts = [float(wh.get("at") or 0)]
    except (TypeError, ValueError):      # the old team.json may hold a date string
        ts = [0.0]
    for sub in ("", "03_plan", "06_render", "02_analysis", "01_raw"):
        try:
            ts.append(os.path.getmtime(os.path.join(p, sub)))
        except OSError:
            pass
    for f in ("03_plan/reel.json", "03_plan/meta.json"):
        try:
            ts.append(os.path.getmtime(os.path.join(p, f)))
        except OSError:
            pass
    if vids:
        try:
            ts.append(os.path.getmtime(FT.render_file(p, vids[0])))
        except OSError:
            pass
    return int(max(ts))


def reel_info(c, r, full=False):
    p = reel_path(c, r)
    s = L.stage(p)
    meta = load(os.path.join(p, "03_plan", "meta.json")) if os.path.exists(os.path.join(p, "03_plan", "meta.json")) else {}
    out = os.path.join(p, "06_render")
    vids = FT.videos(p)
    wh = TM.who(p)
    d = {"client": c, "reel": r, "stage": s, "label": L.STAGES[s][0], "chat": L.STAGES[s][1],
         "title": meta.get("title", r), "videos": vids, "job": Q.active(p), "last_job": last_job_view(p), "vstamp": video_stamps(p, vids),
         "by": wh.get("by", ""), "touched": _try(lambda: reel_touched(p, vids, wh), 0),     # patch 192: «آخر الفيديوهات» on the home page
         "cstat": _try(lambda: DL.status(p)), "fio_new": _try(lambda: FW.badge(p)[0], 0),     # patches 171-172
         "has_raw": os.path.isdir(os.path.join(p, "01_raw")) and any(f.lower().endswith((".mp4", ".mov", ".mxf", ".m4v", ".mkv", ".avi")) for f in os.listdir(os.path.join(p, "01_raw")))}
    if full:
        g = gates(p)
        d.update({
            "path": p, "client_path": os.path.join(L.root(), c), "gates": {k: g.get(k, {}).get("said") for k in ("scenes", "board", "treatment", "preview")},
            "paste": L.paste_line(p), "reads": L.STAGES[s][2],
            "has_summary": os.path.exists(os.path.join(p, "02_analysis", "SUMMARY.md")),
            "raw": sorted(os.listdir(os.path.join(p, "01_raw"))) if os.path.isdir(os.path.join(p, "01_raw")) else [],
            "edits_done": last_edits_block(p),
            "treatment": (read(os.path.join(p, "03_plan", "treatment.md")) or None) if os.path.exists(os.path.join(p, "03_plan", "treatment.md")) else None,
            "next_chat": os.path.exists(os.path.join(p, "03_plan", "NEXT_CHAT.md")),
            "vkey": max([int(os.path.getmtime(FT.render_file(p, f))) for f in vids if os.path.exists(FT.render_file(p, f))] or [0]),
            "team": team_reel(c, r, p),
            "notes": load(os.path.join(p, "03_plan", "app_notes.json")) if os.path.exists(os.path.join(p, "03_plan", "app_notes.json")) else [],
            "client_changes": load(os.path.join(p, "03_plan", "client_changes.json")) if os.path.exists(os.path.join(p, "03_plan", "client_changes.json")) else [],
            "final_video": final_video(p),
            "cc_fio": _try(lambda: DL.fio_link(p), ""),      # patch 168: also the reel's own upload (share / view link)
            "has_fio_rec": bool(_try(lambda: (load(os.path.join(p, "03_plan", "frameio_upload.json")) or {}).get("project_id"), "")),
            "inbox": _try(lambda: FW.view(p), {"items": [], "new": 0, "approvals": 0}),     # patch 171
            "deliv": _try(lambda: DL.send_state(p)),                                         # patches 169-172
            "qa": read(os.path.join(out, "qa.md"))[:6000],
            "cover": cover_info(p),
            "jobs": [job_view(i, tail=False) for i, j in list(Q.jobs.items()) if j["folder"] == p][-5:],
            "has_plan": os.path.exists(os.path.join(p, "03_plan", "reel.json")),
            "template": os.path.exists(os.path.join(p, "03_plan", "template_reel.json")),
            "ai_scenes": ai_scenes(p),
            "auto": {k: meta.get(k) for k in ("auto_claude", "auto_sent", "auto_pending", "auto_hold")}, "pace": meta.get("pace", ""),
            "cuts": _try(lambda: cuts_view(p)),        # patch 187 «الكاتات»
            "handover": handover_requeue(p) or None,
            "ai_edit": meta.get("ai_edit", ""), "ai_edit_default": client_ai_edit(p),
            "variant": load(os.path.join(p, "03_plan", "variant.json")) if os.path.exists(os.path.join(p, "03_plan", "variant.json")) else None,
            "variants": variant_family(c, r),
        })
    return d


def client_ai_edit(p):
    """The client's default AI edit (style.json "ai_edit": off | transitions | heavy, patch 104); a reel's meta.json "ai_edit" wins."""
    try:
        c = os.path.dirname(os.path.dirname(p.rstrip("/\\")))
        f = os.path.join(c, "style.json")
        return (load(f).get("ai_edit") or "off") if os.path.exists(f) else "off"
    except Exception:  # noqa: BLE001
        return "off"


def cover_info(p):
    """06_render/cover/<reel>_cover.png (made by finish.py with every final render, or the 'cover' action): path + stamp."""
    d = os.path.join(p, "06_render", "cover")
    f = os.path.join(d, os.path.basename(os.path.normpath(p)) + "_cover.png")
    board = os.path.join(d, "styles", "_board.jpg")
    if not os.path.exists(f):                    # the kit is ready but the client has no cover style of its own yet (patch 113)
        return {"f": None, "t": 0, "needs_style": True} if os.path.exists(os.path.join(d, "src", "cover_data.json")) else None
    return {"f": "06_render/cover/" + os.path.basename(f), "t": int(os.path.getmtime(f)),
            "frames": "06_render/cover/_frames.jpg" if os.path.exists(os.path.join(d, "_frames.jpg")) else None,
            "board": "06_render/cover/styles/_board.jpg" if os.path.exists(board) else None}


AI_IMG = (".png", ".jpg", ".jpeg", ".webp")
AI_CLIP = (".mp4", ".mov", ".m4v", ".webm")
AI_VID = AI_CLIP + AI_IMG


def ai_scenes(p):
    """03_plan/ai_scenes.json (Claude writes it when a scene needs Omni Flash / Flow): each scene + its files in 04_assets/ai_broll.
    A scene has two slots (patch aiup 2026-10-29): the still (<ID>.png/jpg, often the first frame of another scene's clip) and the clip
    (<ID>.mp4). Before, one upload replaced the other, so the clip deleted the still that the next scene starts from."""
    f = os.path.join(p, "03_plan", "ai_scenes.json")
    try:
        sc = load(f)
    except Exception:  # noqa: BLE001
        return []
    sc = sc.get("scenes", []) if isinstance(sc, dict) else sc
    d = os.path.join(p, "04_assets", "ai_broll")
    imgs, clips = {}, {}
    for x in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        stem, ext = os.path.splitext(x)
        if ext.lower() in AI_IMG:
            imgs[stem.lower()] = x
        elif ext.lower() in AI_CLIP:
            clips[stem.lower()] = x
    out = []
    for x in sc if isinstance(sc, list) else []:
        if not isinstance(x, dict) or not x.get("id"):
            continue
        i = str(x["id"])
        fr = x.get("frame") or ""
        if fr and os.path.isabs(fr):
            fr = os.path.relpath(fr, p) if inside(p, fr) else ""
        img, clip = imgs.get(i.lower(), ""), clips.get(i.lower(), "")
        needs_clip = x.get("animate") is not False and bool(x.get("prompt") or x.get("tx"))
        # the scene is done when its clip is in (or its still, when it is animated in code)
        f_ = clip if needs_clip else (img or clip)
        # Claude looked at the clip and wants another try: the card asks for a new upload (the old file stays until it is replaced)
        ef = x.get("end_frame") or ""
        if ef and os.path.isabs(ef):
            ef = os.path.relpath(ef, p) if inside(p, ef) else ""
        # which scene's still each frame is, even before it exists (Ziad: "انهي الفيرست فريم وانهي التاني و الصورة"); an image_prompt
        # that edits "the attached image" starts from `image_from` (Claude writes it), else the "edit of A03" in settings (A08: its only
        # frame is its own still), else the frame that is not this scene's own still
        fid, eid = (os.path.splitext(os.path.basename(v))[0] if v else "" for v in (fr, ef))
        src = ""
        if "attached image" in (x.get("image_prompt") or "").lower():
            m = re.search(r"\bedit of ([A-Z]\d{2,})\b", x.get("settings") or "")
            src = str(x.get("image_from") or "") if "image_from" in x else ((m.group(1) if m else "") or next((v for v in (fid, eid) if v and v.lower() != i.lower()), ""))
        out.append({**x, "id": i, "frame_id": fid, "end_frame_id": eid, "src_id": src, "frame": fr.replace("\\", "/") if fr and os.path.exists(os.path.join(p, fr)) else "",
                    "end_frame": ef.replace("\\", "/") if ef and os.path.exists(os.path.join(p, ef)) else "",
                    "image_file": img, "clip_file": clip, "needs_clip": needs_clip, "needs_image": bool(x.get("image_prompt")),
                    "file": "" if x.get("redo") else f_, "old_file": f_ if x.get("redo") else ""})
    return out


def ai_scene_add(p, i, files):
    """Put what Ziad generated into its scene, whatever the file is called: [(source path or None, original name, bytes or None)].
    A picture goes to the still slot (<ID>.png ...), a video to the clip slot (<ID>.mp4 ...); each replaces only its own kind.
    Returns the check sheet paths Claude looks at."""
    d = os.path.join(p, "04_assets", "ai_broll")
    os.makedirs(d, exist_ok=True)
    checks = []
    for src, name, data in files:
        ext = os.path.splitext(name)[1].lower()
        if ext not in AI_VID:
            raise ValueError(f"{os.path.basename(name)}: اختار صورة (png / jpg / webp) أو فيديو (mp4 / mov / webm)")
        kind = AI_CLIP if ext in AI_CLIP else AI_IMG
        for x in os.listdir(d):          # a new version replaces the old one of the same kind only
            if os.path.splitext(x)[0].lower() == i.lower() and os.path.splitext(x)[1].lower() in kind:
                os.remove(os.path.join(d, x))
        dst = os.path.join(d, i + ext)
        if data is not None:
            with open(dst, "wb") as fh:
                fh.write(data)
        else:
            shutil.copy2(src, dst)
        # frames for Claude to judge it (a 4 s clip = 8 frames on one sheet; a still is its own picture)
        chk = dst
        if ext in AI_CLIP:
            chk = os.path.join(d, i + "_check.jpg")
            subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-v", "error", "-y", "-i", dst, "-vf",
                            "fps=2,scale=270:480:force_original_aspect_ratio=increase,crop=270:480,tile=4x2", "-frames:v", "1", chk],
                           capture_output=True, creationflags=NOWIN)
        checks.append(os.path.relpath(chk, p).replace("\\", "/"))
    af = os.path.join(p, "03_plan", "ai_scenes.json")
    try:                                    # a new upload clears Claude's "redo"
        raw = load(af)
        lst = raw.get("scenes", []) if isinstance(raw, dict) else raw
        for x in lst:
            if str(x.get("id")) == i:
                x.pop("redo", None)
                x["uploaded"] = time.strftime("%Y-%m-%d %H:%M")
        save(raw, af)
    except Exception:  # noqa: BLE001
        pass
    return checks


def reel_summary(p):
    """One line: what this reel looks like right now (logged with an approval, so the client's taste knows what Ziad said yes to)."""
    try:
        pl = load(os.path.join(p, "03_plan", "reel.json"))
    except Exception:  # noqa: BLE001
        return ""
    beats = pl.get("beats", [])
    sc = [b for b in beats if b.get("type") in ("scene", "custom", "kinetic", "broll")]
    bits = [f"style {pl.get('style', '?')}", f"mode {pl.get('mode', 'talk')}",
            f"captions {(pl.get('captions') or {}).get('look', 'style default') if (pl.get('captions') or {}).get('enabled', True) else 'off'}",
            f"{len(sc)} motion beats ({', '.join(sorted({str(b.get('bg') or b.get('type')) for b in sc}))})" if sc else "no motion beats",
            "transitions " + (", ".join(sorted({str(t.get('type', 'flash')) for t in pl.get('transitions', [])})) or "none"),
            "scene in/out " + (", ".join(sorted({str(b.get(k)) for b in sc for k in ('in', 'out') if b.get(k)})) or "default"),
            "speaker " + (", ".join(sorted({str(e.get('mode')) for e in pl.get('speaker', [])})) or "full"),
            f"sound {(pl.get('sound') or {}).get('density', 'style') if isinstance(pl.get('sound'), dict) else pl.get('sound', 'style')}",
            f"music {(pl.get('music') or {}).get('mood', 'none')}"]
    return " | ".join(bits)


def learn_log(p, kind, text="", summary=""):
    """Every piece of feedback on a reel, tagged with who said it -> <client>/_learn/feedback.jsonl (client_taste.py hands it to
    Claude to digest). patch 193: a remote editor's words carry who / email / role "editor" (his choices, never the client's taste)."""
    try:
        cd = os.path.dirname(os.path.dirname(p))
        os.makedirs(os.path.join(cd, "_learn"), exist_ok=True)
        e = {"t": time.strftime("%Y-%m-%d %H:%M"), "reel": os.path.basename(p), "stage": L.stage(p), "kind": kind,
             "text": str(text)[:4000]}
        if summary:
            e["summary"] = summary
        if EA.is_editor():
            e.update(who=EA.actor()["name"], email=EA.actor()["email"], role="editor")
        from _common import learn_files      # patch 166: one feedback file per PC (team sync)
        with open(learn_files(cd)[0], "a", encoding="utf-8") as f:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    except Exception as ex:  # noqa: BLE001  (learning must never break the app)
        print("learn_log:", repr(ex), flush=True)


NAMES = {"analyze": "التحليل", "build": "بيلد + بريفيو", "build_first": "بيلد", "storyboard": "الستوري بورد", "board_clips": "كليبات الانتقالات", "critic": "بيلد + مراجعة قبل البريفيو", "final": "الريندر النهائي", "qa_fix": "إصلاح الـ QA وإعادة الريندر",
         "premiere": "النهائي + بريمير", "premiere_only": "بروجكت بريمير بس", "premiere_auto": "بروجكت بريمير (أوتوماتيك)", "premiere_place": "حط المشاهد في بريمير", "ae_text": "After Effects (النصوص)", "studio": "Studio", "grade": "التلوين", "refs": "دراسة الريفرنسات", "cover": "الكافر", "voices": "تفريغ فويسات العميل"}


# typical seconds per step of build_all.py (measured from 00_logs): the bar moves by weight, and the ETA is the weight still to go
STEP_W = {"cut": 15, "grade": 20, "color check": 3, "build": 20, "storyboard": 40, "reading time": 10, "face": 10, "size": 10, "safe": 5, "overlap": 6, "luma dips": 60, "board clips": 140, "cut-out": 45, "build (with the cut-out)": 5, "check": 70, "draft": 80, "review": 15, "preview": 90}
STEP_AR = {"cut": "قص الفيديو", "grade": "التلوين", "color check": "فحص الألوان", "build": "بناء الكومبوزيشن", "storyboard": "الستوري بورد", "reading time": "فحص وقت القراية", "face": "فحص الوش", "size": "فحص الأحجام", "safe": "فحص المساحة الآمنة", "overlap": "فحص التداخل", "luma dips": "فحص الومضات السودا", "board clips": "كليبات الانتقالات", "cut-out": "قص المتكلم للكلام اللي وراه", "build (with the cut-out)": "بناء تاني بالقص", "check": "فحص الفريمات", "draft": "نسخة داخلية للمراجع", "review": "أدلة المراجعة",
           "preview": "ريندر البريفيو", "final render + QA": "الريندر النهائي + QA", "overlay build": "بناء الأوفرلاي",
           "overlay render": "ريندر الأوفرلاي", "premiere layers": "طبقات بريمير (موشن، أوفرلاي، كابشن، أصوات)", "premiere xml": "ملف بريمير", "cover": "الكافر", "final render + QA": "الريندر النهائي + الفحص"}


def job_progress(action, text, cmd=None):
    """Progress of a running job from its log (the '######## step' markers): which step, how many, a % and (for build) an ETA."""
    import re as _re
    marks = _re.findall(r"^######## (.+?)(?:: exit (\d+) in \d+s)?$", text, _re.M)
    if not marks:
        return None
    done = {n for n, code in marks if code == "0"}
    seen = list(dict.fromkeys(n for n, code in marks if not code))
    cur = next((n for n in reversed(seen) if n not in done), "")
    if action in ("build", "build_first", "build_all", "storyboard", "critic"):
        tail = {"storyboard": ("storyboard", "reading time", "face", "size", "safe", "overlap", "luma dips", "board clips"), "critic": ("check", "draft", "review")}.get(action, ("check", "preview"))
        order = [n for n in STEP_W if n in tail or n not in ("storyboard", "reading time", "face", "size", "safe", "overlap", "luma dips", "board clips", "check", "draft", "review", "preview")]
        first = order.index(seen[0]) if seen[0] in order else 0
        nop = "--no-preview" in (cmd or [])
        plan = [n for n in order if order.index(n) >= first and (n in seen or n in ("build", "storyboard", "reading time", "face", "size", "safe", "overlap", "luma dips", "check", "draft", "review") or (n == "preview" and not nop))]
        tot = sum(STEP_W[n] for n in plan) or 1
        got = sum(STEP_W[n] for n in plan if n in done) + (STEP_W.get(cur, 0) * 0.5 if cur else 0)
        pct, eta = min(99, round(100 * got / tot)), max(0, round(tot - got))
    else:
        plan = seen
        pct, eta = (round(100 * len(done) / len(plan)) if len(plan) > 1 else None), None
    m = _re.findall(r"(\d{1,3})\s*%", text.split("######## " + cur)[-1]) if cur else []
    return {"step": STEP_AR.get(cur, cur), "i": (plan.index(cur) + 1) if cur in plan else len(done), "n": len(plan),
            "pct": pct, "eta": eta, "inner": int(m[-1]) if m else None}


def last_job_view(p):
    """patch 140: the reel's last heavy job (name + how it ended) for the «شغّله تاني» button; None when there is none."""
    try:
        x = Q.last(p)
    except Exception:  # noqa: BLE001
        return None
    if not x or not x.get("cmd"):
        return None
    return {"action": x["action"], "name": NAMES.get(x["action"], x["action"]), "state": x.get("state"), "code": x.get("code"),
            "end": x.get("end")}


def job_view(i, tail=True):
    j = Q.jobs[i]
    t0 = j["start"] or j["queued"]
    v = {"id": i, "action": j["action"], "name": NAMES.get(j["action"], j["action"]), "label": j["label"], "state": j["state"],
         "code": j["code"], "pos": Q.position(i), "secs": round((j["end"] or time.time()) - t0) if j["start"] else 0}
    try:    # patch 140: seconds since the log last grew (a stalled render shows a warning + «شغّله تاني من الأول»)
        if j["state"] == "running":
            sz = os.path.getsize(j["log"]) if os.path.exists(j["log"]) else 0
            if sz != j.get("_sz"):
                j["_sz"], j["_moved"] = sz, time.time()
            v["idle"] = round(time.time() - max(j.get("_moved") or 0, j["start"] or 0))
        else:
            v["idle"] = 0
    except OSError:
        v["idle"] = 0
    if tail:
        lines = [l for l in read(j["log"]).replace("\r", "\n").split("\n") if l.strip()]
        v["log"] = "\n".join(lines[-400:])
        try:
            v["prog"] = job_progress(j["action"], read(j["log"]), j.get("cmd")) if j["state"] == "running" else None
        except Exception:  # noqa: BLE001  (progress is a nicety)
            v["prog"] = None
    return v


# scripts the in-app chat may start THROUGH the app (bg.py delegates here when it runs inside the chat): the app runs them detached from Claude's
# process, so they survive the end of Claude's message, and shows the progress bar
SCRIPT_OK = {"build_all.py", "build.py", "storyboard.py", "cutout.py", "render.py", "finish.py", "grade.py", "qa_fix.py", "review.py", "qa.py", "cover.py",
             "prep.py", "transcribe.py", "face_track.py", "analyze.py"}


def start_script_job(p, script, args):
    script = os.path.basename(script)
    if script not in SCRIPT_OK:
        raise ValueError(f"script not allowed: {script}")
    stem = os.path.splitext(script)[0]
    args = [str(a) for a in (args or []) if str(a) != p]
    log = os.path.join(p, "00_logs", f"app-{stem}-{time.strftime('%Y%m%d-%H%M%S')}.log")
    action = "critic" if script == "build_all.py" and "--critic" in args else stem   # so critic_followup hands it to the chat too
    return Q.add(p, action, [PY, os.path.join(SCRIPTS, script), p, *args], log, os.path.basename(p))


def start_job(p, action, label="", auto=True):
    if action not in ACTIONS:
        raise ValueError(action)
    health_gate()        # patch 181: no job until every required piece is on this PC
    if action == "analyze" and auto and settings().get("auto_claude", True):
        mp = os.path.join(p, "03_plan", "meta.json")
        try:
            meta = load(mp) if os.path.exists(mp) else {}
            if not meta.get("auto_sent"):           # Chat 1 already started once for this reel: a re-analysis does not start it again
                meta["auto_claude"] = True
                save(meta, mp)
        except Exception as e:  # noqa: BLE001
            print("auto flag:", repr(e), flush=True)
    log = os.path.join(p, "00_logs", f"app-{action}-{time.strftime('%Y%m%d-%H%M%S')}.log")
    args = ACTIONS[action]
    cmd = [PY, os.path.join(SCRIPTS, args[0])]
    cmd += [args[1], p] + args[2:] if action in ("studio", "voices") else [p] + args[1:]
    return Q.add(p, action, cmd, log, label or os.path.basename(p))


def start_refs(cdir):
    d = os.path.join(cdir, "refs")
    cmd = [PY, os.path.join(SCRIPTS, "ref_study.py"), d, "--out", os.path.join(d, "_study")]
    return Q.add(cdir, "refs", cmd, os.path.join(d, "_study", f"study-{time.strftime('%Y%m%d-%H%M%S')}.log"), os.path.basename(cdir))


FRAMEIO_RUNS = {}   # client folder -> the Frame.io pull running for it (network only: never waits behind a render in the GPU queue)
FRAMEIO_URL = re.compile(r"https?://([\w-]+\.)*(frame\.io|f\.io)/", re.I)


def frameio_cli(*args, timeout=60):
    """frameio_notes.py as a subprocess (it prints Arabic / Hebrew: utf-8 both ways). Returns (code, text)."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    r = subprocess.run([PY, os.path.join(SCRIPTS, "frameio_notes.py"), *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def frameio_pull(cd, url, note, refs_max=0):
    """refs_max = 0: the comments only. > 0: also download the versions the client liked into refs/ (frameio_notes.py refs), then
    queue the reference study (ref_study) so Chat 1 has the sheets."""
    run = FRAMEIO_RUNS.get(cd)
    if run and run["state"] == "running":
        raise RuntimeError("فيه سحب شغال للعميل ده بالفعل")
    kind = "refs" if refs_max else "pull"
    log = os.path.join(cd, "_learn", "frameio", f"{kind}-{time.strftime('%Y%m%d-%H%M%S')}.log")
    run = FRAMEIO_RUNS[cd] = {"state": "running", "log": log, "url": url, "start": time.time(), "code": None, "tail": "", "kind": kind}

    def go():
        args = ["refs", cd, url, "--note", note or "", "--max", str(int(refs_max))] if refs_max else ["pull", cd, url, "--note", note or ""]
        try:
            code, out = frameio_cli(*args, timeout=3600)
        except Exception as e:  # noqa: BLE001
            code, out = -1, f"ERROR: {e}"
        try:
            os.makedirs(os.path.dirname(log), exist_ok=True)
            write(log, out)
        except Exception:  # noqa: BLE001
            pass
        if refs_max and code == 0:
            try:
                run["study_job"] = start_refs(cd)
            except Exception as e:  # noqa: BLE001  (already queued: fine)
                out += f"\n(study: {e})"
        run.update(state="done", code=code, tail=out[-2500:], end=time.time())
    threading.Thread(target=go, daemon=True).start()
    return run


def picked_info(cd):
    pj = os.path.join(cd, "refs", "_frameio", "picked.json")
    if not os.path.exists(pj):
        return None
    try:
        d = load(pj)
    except Exception:  # noqa: BLE001
        return None
    why_ar = lambda s: ("العميل وافق عليها" if s >= 3 else "النسخة النهائية بعد تعديلاته" if s >= 2 else  # noqa: E731
                        "آخر نسخة بعد ملاحظاته" if s >= 1.5 else "آخر نسخة (لسه كان عليها ملاحظات)" if s >= 1 else "آخر نسخة")
    return {"made": d.get("made", ""), "items": [{k: g.get(k, "") for k in ("group", "pick", "file", "error")}
                                                 | {"edits": len(g.get("client_edits") or []), "why": why_ar(float(g.get("score") or 0))}
                                                 for g in d.get("picked", [])]}


def identity_info(cd):
    d = os.path.join(cd, "refs", "_identity")
    j = os.path.join(d, "identity_from_refs.json")
    if not os.path.exists(j):
        return None
    try:
        x = load(j)
    except Exception:  # noqa: BLE001
        return None
    return {"made": x.get("made", ""), "palette": x.get("palette", [])[:10], "shared": x.get("shared_static"),
            "videos": [v.get("video") for v in x.get("videos", [])], "path": d}


def frameio_info(cd):
    d = os.path.join(cd, "_learn", "frameio")
    cj, lj = os.path.join(d, "comments.json"), os.path.join(d, "links.json")
    recs = load(cj) if os.path.exists(cj) else []
    links = load(lj) if os.path.exists(lj) else []
    new = [x for x in recs if not x.get("learned")]
    try:
        _, report = frameio_cli("report", cd)
    except Exception as e:  # noqa: BLE001
        report = f"(report failed: {e})"
    try:
        _, status = frameio_cli("status", timeout=30)
    except Exception as e:  # noqa: BLE001
        status = f"(status failed: {e})"
    run = FRAMEIO_RUNS.get(cd) or {}
    return {"scripts": SCRIPTS, "links": links, "total": len(recs), "new": len(new), "videos": len({x.get("asset") for x in recs}),
            "new_videos": len({x.get("asset") for x in new}), "report": report, "status": status,
            "api_ready": "client_id: set" in status and "client_secret: set" in status and "logged in" in status,
            "api_needs": "setup" if not ("client_id: set" in status and "client_secret: set" in status) else ("login" if "logged in" not in status else ""),
            "run": {k: run.get(k) for k in ("state", "code", "tail", "url", "start", "kind")} if run else None,
            "picked": picked_info(cd), "identity": identity_info(cd), "study_job": Q.active(cd)}


VISION_HEAD = "# Vision (من زياد، اتكتبت من البرنامج: كل سطر ملزم)"


VISION_IDEAS_HEAD = "## أفكاري على الفيديو الخام بالثانية"     # patch 175: written from 03_plan/vision_ideas.json, never typed by hand


def vision_write(p, text=None):
    """03_plan/vision.md from the app: Ziad's lines kept as he wrote them, one request per line (references/frameio.md), then
    (patch 175) his timed ideas on the raw video (vision_ideas.json). text=None keeps the general lines and rewrites the ideas only."""
    if text is None:
        text = vision_read(p)
    lines = [ln.strip() for ln in str(text or "").replace("\r", "").split("\n") if ln.strip()]
    body = [ln if ln.startswith(("-", "*", "#")) else "- " + ln for ln in lines]
    ideas = vision_ideas_md(p)
    out = [VISION_HEAD] + body + (["", VISION_IDEAS_HEAD, ""] + ideas if ideas else [])
    write(os.path.join(p, "03_plan", "vision.md"), "\n".join(out) + "\n" if body or ideas else "")


def vision_read(p):
    t = read(os.path.join(p, "03_plan", "vision.md")).split("\n" + VISION_IDEAS_HEAD)[0]
    return "\n".join(ln[2:] if ln.startswith("- ") else ln for ln in t.splitlines() if ln.strip() and not ln.startswith("# Vision"))


# ---------- patch 175: Ziad's ideas at a second of the raw video (the intake card on tab 1) ----------
def _mmss(s):
    s = round(max(0.0, float(s or 0)), 1)
    m, r = int(s // 60), round(s % 60, 1)
    return f"{m}:{r:04.1f}" if r % 1 else f"{m}:{int(r):02d}"


def vision_sources(p):
    """What the intake player can play: the analysis copy (H.264, always plays, same clock as the first raw clip) + every raw clip."""
    raw = os.path.join(p, "01_raw")
    raws = sorted(f for f in os.listdir(raw) if f.lower().endswith((".mp4", ".mov", ".mxf", ".m4v", ".mkv", ".avi"))) if os.path.isdir(raw) else []
    out = []
    talk = os.path.join(p, "02_analysis", "talk.mp4")
    busy = any(j["folder"] == p and j["action"] == "analyze" and j["state"] in ("queued", "running") for j in list(Q.jobs.values()))
    # talk.mp4 is written while the analysis runs: offered once the transcript exists (or no analysis runs), else the player caches
    # a half-written file and never plays it
    if os.path.exists(talk) and (os.path.exists(os.path.join(p, "02_analysis", "words.json")) or not busy):
        out.append({"f": "02_analysis/talk.mp4", "label": "الفيديو (نسخة التحليل)" + (f" · {raws[0]}" if len(raws) > 1 else ""), "words": True})
    for i, f in enumerate(raws):
        out.append({"f": f"01_raw/{f}", "label": f"الخام: {f}", "words": i == 0})
    for x in out:      # the version stamp: a new file = a new URL (the player never reuses a cached older copy)
        st = os.stat(os.path.join(p, x["f"]))
        x["k"] = f"{int(st.st_mtime)}-{st.st_size}"
    return out


def vision_words(p, src, t, t2):
    """The words said between t and t2 (the analysis transcript follows the first raw clip / talk.mp4)."""
    ok = {s["f"] for s in vision_sources(p) if s.get("words")}
    wf = os.path.join(p, "02_analysis", "words.json")
    if src not in ok or not os.path.exists(wf):
        return ""
    try:
        ws = load(wf)
    except Exception:  # noqa: BLE001
        return ""
    a, b = float(t) - 0.25, float(t2) if t2 is not None else float(t) + 3.0
    return " ".join(str(w.get("w", "")).strip() for w in ws if isinstance(w, dict) and w.get("e", 0) >= a and w.get("s", 0) <= b).strip()


def vision_ideas_read(p):
    f = os.path.join(p, "03_plan", "vision_ideas.json")
    try:
        return load(f) if os.path.exists(f) else []
    except Exception:  # noqa: BLE001
        return []


def vision_ideas_save(p, ideas):
    """The intake card's timed ideas -> 03_plan/vision_ideas.json + a frame each (03_plan/vision_frames) + the section in vision.md."""
    fd = os.path.join(p, "03_plan", "vision_frames")
    os.makedirs(fd, exist_ok=True)
    srcs = {s["f"] for s in vision_sources(p)}
    out, keep = [], set()
    for x in ideas or []:
        if not isinstance(x, dict):
            continue
        it = {k: str(x.get(k) or "").strip() for k in ("id", "src", "text", "ref", "ref_like", "ref_t")}
        if not (it["text"] or it["ref"]):
            continue
        it["id"] = re.sub(r"[^\w-]", "", it["id"])[:24] or f"i{int(time.time() * 1000) % 10 ** 9}"
        try:
            it["t"] = round(max(0.0, float(x.get("t") or 0)), 2)
            it["t2"] = round(float(x["t2"]), 2) if x.get("t2") not in (None, "") and float(x["t2"]) > it["t"] else None
        except (TypeError, ValueError):
            it["t"], it["t2"] = 0.0, None
        if it["src"] not in srcs:
            it["src"] = next(iter(srcs), "")
        if it["src"]:
            name = f"{it['id']}_{it['t']:07.2f}s.jpg"
            dst = os.path.join(fd, name)
            if x.get("frame_of") != f"{it['src']}@{it['t']}" or not os.path.exists(dst):
                subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-v", "error", "-y", "-ss", f"{it['t']:.3f}", "-i", os.path.join(p, it["src"]),
                                "-frames:v", "1", "-vf", "scale=540:-2", "-q:v", "3", dst], capture_output=True,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=60)
            if os.path.exists(dst):
                it["frame"], it["frame_of"] = f"03_plan/vision_frames/{name}", f"{it['src']}@{it['t']}"
                keep.add(name)
        it["said"] = vision_words(p, it["src"], it["t"], it["t2"])
        out.append(it)
    out.sort(key=lambda i: (i["src"], i["t"]))
    for f in os.listdir(fd):
        if f not in keep:
            try:
                os.remove(os.path.join(fd, f))
            except OSError:
                pass
    save(out, os.path.join(p, "03_plan", "vision_ideas.json"))
    vision_write(p)
    return out


def vision_ideas_md(p):
    rows = []
    for i in vision_ideas_read(p):
        when = _mmss(i["t"]) + (f"–{_mmss(i['t2'])}" if i.get("t2") else "")
        clip = "" if i.get("src") == "02_analysis/talk.mp4" else f" في `{i.get('src', '')}`"
        rows.append(f"- **عند {when}**{clip}: {i.get('text') or '(الفكرة في الريفرنس)'}")
        if i.get("said"):
            rows.append(f"  - اللي بيتقال هنا: «{i['said']}»")
        if i.get("frame"):
            rows.append(f"  - الفريم: `{i['frame']}`")
        if i.get("ref"):
            rows.append(f"  - ريفرنس: {i['ref']}" + (f" (عند {i['ref_t']} في الريفرنس)" if i.get("ref_t") else ""))
            if i.get("ref_like"):
                rows.append(f"  - اللي عاجبني فيه وعايزه هنا: {i['ref_like']}")
    if rows:
        rows = ["> الوقت على الفيديو الخام قبل التقطيع (talk.mp4 = أول كليب خام). لاقي اللحظة بالكلام اللي بيتقال، مش بالرقم بس، بعد التقطيع.",
                "> كل فكرة ملزمة زي أي سطر فوق: لازم تبان في reel_map.md (عمود Vision) أو سطر واحد ليه لأ. افتح الريفرنس وشوف اللحظة اللي زياد قصدها.", ""] + rows
    return rows


def wa_where(b):
    """The client's WhatsApp chat: (reel or None, chat folder, token). The new-reel form has no reel yet: the chat waits in
    <workspace>/_inbox/wachat/<token> and /api/reel/new moves it into the reel (03_plan/client_chat)."""
    if b.get("r"):
        p = reel_path(b["c"], b["r"])
        return p, WA.chat_dir(p), ""
    stage = os.path.join(L.root(), "_inbox", "wachat")
    tok = str(b.get("token") or "")
    if not tok:
        tok = time.strftime("%Y%m%d-%H%M%S-") + f"{int(time.time() * 1000) % 1000:03d}"
        for old in os.listdir(stage) if os.path.isdir(stage) else []:      # forms never submitted
            if time.time() - os.path.getmtime(os.path.join(stage, old)) > 3 * 86400:
                shutil.rmtree(os.path.join(stage, old), ignore_errors=True)
    if not re.fullmatch(r"[\w\-]{6,40}", tok):
        raise ValueError("bad token")
    return None, os.path.join(stage, tok), tok


def wa_voices(p):
    """Queue the voice-note transcription when a voice note still has no text (one job per reel; already queued = fine)."""
    f = os.path.join(WA.chat_dir(p), "chat.json")
    items = load(f) if os.path.exists(f) else []
    if any(x.get("kind") == "voice" and x.get("tag") != "ignore" and not (x.get("tr") or "").strip() for x in items):
        try:
            return start_job(p, "voices")
        except RuntimeError:
            pass
    return None


def wa_view(p, d, tok):
    f = os.path.join(d, "chat.json")
    items = load(f) if os.path.exists(f) else []
    job = next((i for i, j in list(Q.jobs.items()) if p and j["folder"] == p and j["action"] == "voices" and j["state"] in ("queued", "running")), None)
    return {"token": tok, "items": items, "warn": WA.warnings(items), "job": job,
            "brief": bool(p) and os.path.exists(os.path.join(p, "03_plan", "client_brief.md"))}


PICK = {
    "video":("اختار الفيديو الخام", [("Video", "*.mp4 *.mov *.mxf *.m4v *.mkv *.avi"), ("All", "*.*")], False),
    "image": ("اختار اللوجو", [("Logo", "*.png *.svg *.jpg *.jpeg *.webp"), ("All", "*.*")], False),
    "fonts": ("اختار ملفات الفونت", [("Fonts", "*.woff2 *.woff *.ttf *.otf"), ("All", "*.*")], True),
    "brandfiles": ("اختار ملف الهوية (PDF / صور / عرض)", [("Brand files", "*.pdf *.png *.jpg *.jpeg *.webp *.svg *.pptx *.docx *.ai *.zip"), ("All", "*.*")], True),
    "videos": ("اختار الريفرنسات", [("Video", "*.mp4 *.mov *.m4v *.mkv *.webm"), ("All", "*.*")], True),
    "voice": ("اختار الصوت (فويس أوفر) أو فيديو فيه الصوت", [("Audio / Video", "*.mp3 *.wav *.m4a *.aac *.ogg *.flac *.mp4 *.mov *.m4v"), ("All", "*.*")], False),
    "music": ("اختار المزيكا", [("Audio", "*.mp3 *.wav *.m4a *.aac *.ogg *.flac"), ("All", "*.*")], False),
    "aiclip": ("اختار الصورة أو الفيديو اللي ولّدته (أو الاتنين مع بعض)، أي اسم", [("Image / Video", "*.png *.jpg *.jpeg *.webp *.mp4 *.mov *.m4v *.webm"), ("All", "*.*")], True),
    "wachat": ("اختار الفويسات والصور والملفات، أو شات الواتساب (zip / txt)", [("Voice notes, photos, chat", "*.opus *.ogg *.oga *.m4a *.mp3 *.aac *.amr *.wav *.wma *.flac *.weba *.caf *.mpeg *.mpga *.3gpp *.zip *.txt *.jpg *.jpeg *.png *.webp *.heic *.mp4 *.mov *.3gp *.webm *.pdf *.svg"),
                                                                              ("Voice notes", "*.opus *.ogg *.oga *.m4a *.mp3 *.aac *.amr *.wav *.wma *.flac *.weba *.caf *.mpeg *.mpga *.3gpp"), ("All", "*.*")], True),
    "asset": ("اختار الملف الجديد اللي العميل بعته",[("All", "*.*"), ("Image / Video / Audio", "*.png *.jpg *.jpeg *.webp *.svg *.mp4 *.mov *.mp3 *.wav *.m4a")], False),
}
AUDIO = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac")


def black_clip(out, audio=None, seconds=None):
    """A voice-over / music reel has no picture: a black 1080x1920 clip carries the sound through the normal pipeline
    (prep, transcribe, cut, build: the speaker layer is hidden in motion mode). audio=None -> silence of `seconds`."""
    ff = shutil.which("ffmpeg") or "ffmpeg"
    cmd = [ff, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=1080x1920:r=30"]
    if audio:
        cmd += ["-i", audio, "-map", "0:v", "-map", "1:a", "-shortest"]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", f"{float(seconds):.2f}"]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-tune", "stillimage", "-crf", "30", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", out]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode or not os.path.exists(out):
        raise ValueError("مقدرتش أحوّل الملف: " + (r.stderr or "")[-300:])
    return out


def media_seconds(f):
    ffp = shutil.which("ffprobe") or "ffprobe"
    r = subprocess.run([ffp, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", f], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


BRAND_NOTE = ("\n- If `assets/brand_files/` has files (the client's identity guide: PDF, images, slides), read them at the start of the FIRST reel chat, treat them as the "
              "source of the identity (colours, fonts, tone, logo rules, do / don't), and when `client.json` is still the empty template fill it from them and ask Ziad to "
              "approve it in the app's \"الهوية\" tab BEFORE any editing starts.\n")


def brand_dir(c):
    return os.path.join(cdir(c), "assets", "brand_files")


def brand_files(c):
    d = brand_dir(c)
    return [{"name": f, "kb": round(os.path.getsize(os.path.join(d, f)) / 1024)} for f in sorted(os.listdir(d))] if os.path.isdir(d) else []


def add_brand_files(c, paths):
    """Copy the identity file(s) into <client>/assets/brand_files/ (never moves or deletes the originals) and tell the client's CLAUDE.md to read them."""
    d = brand_dir(c)
    os.makedirs(d, exist_ok=True)
    n = 0
    for src in paths or []:
        if not os.path.isfile(src):
            raise ValueError(f"الملف مش موجود: {src}")
        dst = os.path.join(d, os.path.basename(src))
        if os.path.exists(dst):
            base, ext = os.path.splitext(dst)
            dst = f"{base}_{time.strftime('%H%M%S')}{ext}"
        shutil.copy2(src, dst)
        n += 1
    cm = os.path.join(L.root(), c, "CLAUDE.md")
    if n and os.path.exists(cm) and "brand_files" not in read(cm):
        write(cm, read(cm).rstrip() + "\n" + BRAND_NOTE)
    return n


WIN = None   # the pywebview window (app mode): its own file dialogs open in front of it, owned by it


def pick_native(kind):
    import webview
    if kind == "folder":
        r = WIN.create_file_dialog(webview.FileDialog.FOLDER)
        return os.path.normpath(r[0]) if r else ""
    title, types, many = PICK.get(kind, PICK["video"])
    ft = tuple(f"{' '.join(re.sub(r'[^0-9A-Za-z_ ]+', ' ', n).split())} ({';'.join(p.split())})" for n, p in types)   # pywebview only accepts [\w ] in the name ("Audio / Video" raised)
    r = WIN.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=many, file_types=ft)
    r = [os.path.normpath(x) for x in (r or [])]
    return r if many else (r[0] if r else "")


def pick_file(kind="video"):
    if WIN is not None and not WINDOW.get("closed"):
        try:
            return pick_native(kind)
        except Exception as e:  # noqa: BLE001  (falls back to the tkinter dialog)
            print("pick_native:", repr(e), flush=True)
    import tkinter
    from tkinter import filedialog
    if kind == "folder":
        t = tkinter.Tk()
        t.withdraw()
        t.attributes("-topmost", True)
        f = filedialog.askdirectory(title="اختار فولدر الشغل (العملاء والريلز)")
        t.destroy()
        return os.path.normpath(f) if f else ""
    title, types, many = PICK.get(kind, PICK["video"])
    t = tkinter.Tk()
    t.withdraw()
    t.attributes("-topmost", True)
    f = (filedialog.askopenfilenames if many else filedialog.askopenfilename)(title=title, filetypes=types)
    t.destroy()
    return [os.path.normpath(x) for x in f] if many else (os.path.normpath(f) if f else "")


# ---- phone access (patch 133, 2026-11-05) ------------------------------------------------------------------------------------------
# The server still listens on 127.0.0.1 only. `tailscale serve` (Ziad's own devices, signed in to his tailnet) forwards
# https://<pc>.<tailnet>.ts.net to it. Only the exact names saved in app_settings.json "remote_hosts" pass the Host / Origin check,
# so any other site still cannot reach the API. Phone pages never open a file dialog on the PC: they upload into <root>/_from_phone/.
def remote_hosts():
    return {str(h).strip().lower() for h in settings().get("remote_hosts") or [] if str(h).strip()}


def tailscale_exe():
    for p in (shutil.which("tailscale"), r"C:\Program Files\Tailscale\tailscale.exe", r"C:\Program Files (x86)\Tailscale\tailscale.exe"):
        if p and os.path.isfile(p):
            return p
    return ""


def tailscale_state():
    exe = tailscale_exe()
    if not exe:
        return {"installed": False}
    try:
        r = subprocess.run([exe, "status", "--json"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15, creationflags=NOWIN)
        st = json.loads(r.stdout or "{}")
    except Exception as e:  # noqa: BLE001
        return {"installed": True, "running": False, "error": str(e)[:300]}
    dns = ((st.get("Self") or {}).get("DNSName") or "").rstrip(".").lower()
    uid = (st.get("Self") or {}).get("UserID")       # 193b: the PC's own login (an owner device for «دخول المونتيرز»)
    login = (((st.get("User") or {}).get(str(uid)) or {}).get("LoginName") or "") if uid is not None else ""
    return {"installed": True, "running": st.get("BackendState") == "Running", "state": st.get("BackendState") or "",
            "dns": dns, "url": f"https://{dns}/" if dns else "", "allowed": bool(dns) and dns in remote_hosts(), "login": login.lower()}


def phone_on(port):
    exe = tailscale_exe()
    if not exe:
        raise ValueError("Tailscale مش متسطب على الكمبيوتر: نزّله من tailscale.com وسجّل دخول، وعلى الموبايل كمان بنفس الحساب")
    s = tailscale_state()
    if not s.get("running") or not s.get("dns"):
        raise ValueError("Tailscale متسطب بس مش متوصل: افتحه من جنب الساعة وسجّل دخول، وبعدين دوس تاني")
    try:
        r = subprocess.run([exe, "serve", "--bg", str(port)], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=40, creationflags=NOWIN)
        out, code = (r.stdout or "") + (r.stderr or ""), r.returncode
    except subprocess.TimeoutExpired as e:      # first time: Tailscale waits until HTTPS is enabled for the tailnet (it prints a link)
        out = "".join(x.decode("utf-8", "replace") if isinstance(x, bytes) else (x or "") for x in (e.stdout, e.stderr))
        link = re.search(r"https://login\.tailscale\.com/\S+", out)
        raise ValueError("Tailscale محتاج توافق على HTTPS مرة واحدة: افتح اللينك ده، دوس Enable، وبعدين دوس تاني هنا: "
                         + (link.group(0) if link else out.strip()[-300:])) from None
    if code != 0:
        raise ValueError("tailscale serve: " + out.strip()[-400:])
    st = settings()
    st["remote_hosts"] = sorted(remote_hosts() | {s["dns"]})
    save(st, SETTINGS_F)
    return {**tailscale_state(), "serve": out.strip()[-400:]}


def phone_off():
    exe = tailscale_exe()
    if exe:
        subprocess.run([exe, "serve", "--https=443", "off"], capture_output=True, timeout=30, creationflags=NOWIN)
    st = settings()
    st["remote_hosts"] = []
    save(st, SETTINGS_F)
    return tailscale_state()


# ---- team sync (patch 164, 2026-11-17, app/team.py) --------------------------------------------------------------------------------
# Editors run their own copy; Ziad's PC (the hub, the .owner PC) takes the small files + tiny renders of every shared client,
# a reel's heavy files only when he pulls it. Everything here works from this PC only (never from the phone page).
TEAM = {"st": None, "lite": None, "err": "", "boot": False, "keep": None, "info": {}}
TEAM_LOCK = threading.Lock()
# patch 167: where Locanda's rules / lessons are read (the hub) and installed (an editor): the program folder; test servers point it
# at a scratch copy (env) so a test never writes the real memory/
TEAM_MEM = os.environ.get("LOCANDA_TEAM_MEMORY_ROOT") or SKILL


def team_cfg():
    t = settings().get("team") or {}
    e = t.get("edit") or {}
    return {"on": bool(t.get("on")), "role": t.get("role") or ("hub" if OWNER else "editor"), "name": t.get("name") or "",
            "hub": t.get("hub") or "",
            # patch 167: the hub's editable copy of editors' reels: mode off | fixes (reels with a preview) | all, reels active in
            # the last `days` days, `multi` = also clients shared with several editors (they then get each other's reels too)
            "edit": {"mode": e.get("mode") if e.get("mode") in TM.EDIT_MODES else "off", "days": int(e.get("days") or 60),
                     "multi": bool(e.get("multi"))}}


def team_save(**kw):
    st = settings()
    st["team"] = {**team_cfg(), **kw}
    save(st, SETTINGS_F)
    return st["team"]


def team_reels():
    """Reel folders inside the clients this PC syncs (the editor's LiteMaker looks only there)."""
    st, out = TEAM["st"], []
    root = L.root(required=False)
    if not (st and root):
        return out
    try:
        paths = {os.path.normcase(os.path.normpath(f["path"])) for f in st.folders()}
    except Exception:  # noqa: BLE001
        return out
    for c in L.clients():
        if os.path.normcase(os.path.normpath(os.path.join(root, c))) in paths:
            out += [os.path.join(root, c, "reels", r) for r in L.reels(c)]
    return out


def team_dev_name(name):
    """patch 166: an editor's device name carries the account it signed in with ("Ahmed <ahmed@x.com>"): the hub links it by itself."""
    return TM.device_name(name or os.environ.get("COMPUTERNAME", "PC"), None if OWNER else (AUTH.get("email") or AU.state().get("email")))


def team_start():
    """Start Syncthing (if not already running) and set it up for this PC's role. Raises with an Arabic reason."""
    cfg = team_cfg()
    root = L.root(required=False)
    if not root:
        raise ValueError("اختار مكان الشغل الأول")
    with TEAM_LOCK:
        st = TEAM["st"] or TM.ST()
        st.start()
        st.setup(team_dev_name(cfg["name"]), root)
        TEAM["st"] = st
        if cfg["role"] == "editor":
            if cfg["hub"]:
                if not any(d["deviceID"] == cfg["hub"] for d in st.devices()):
                    st.add_device(cfg["hub"], "Locanda", auto_accept=True)
            st.default_ignores([TM.ED_HEAD, TM.ED_HOLD])      # patch 178: a newly accepted client holds Locanda's material
            try:                                              # patch 178b: a paused download keeps its half-done files 30 days, not 24 h
                st.api("PATCH", "/rest/config/options", {"keepTemporariesH": 720})
            except Exception:  # noqa: BLE001
                pass
            team_hold_all(st)
            if not (TEAM["lite"] and TEAM["lite"].is_alive()):
                TEAM["lite"] = TM.LiteMaker(team_reels, TM.ffmpeg_path(), st=st, root=root)
                TEAM["lite"].start()
        elif not (TEAM.get("watch") and TEAM["watch"].is_alive()):     # patch 166: the hub logs who changed which files
            TEAM["watch"] = TM.ChangeWatcher(st, root)
            TEAM["watch"].start()
        if cfg["role"] == "hub" and not (TEAM["lite"] and TEAM["lite"].is_alive()):
            # patch 166b: the hub keeps the light copy fresh ONLY for reels Locanda approved for an editor (new renders / boards);
            # patch 167: and for the editors' reels it holds an editable copy of (Locanda's own re-render reaches them small too)
            TEAM["lite"] = TM.LiteMaker(lambda: TM.hub_light_reels(st, root) + TM.hub_editable_reels(st, root), TM.ffmpeg_path(),
                                        st=st, root=root)
            TEAM["lite"].start()
        if not (TEAM["keep"] and TEAM["keep"].is_alive()):              # patch 167: editable copies, new clients, Locanda's rules
            TEAM["keep"] = TM.Keeper(team_keep, every=120)
            TEAM["keep"].start()
        TEAM["err"] = ""
    return st


def team_keep():
    """patch 167, every 2 minutes on the PC (TM.Keeper). The hub: takes the editors' new clients (a clashing name waits in the
    dashboard), copies Locanda's rules / lessons into the send-only folder shared with every editor, sets the editable copies.
    An editor: offers its own new clients to Locanda, installs Locanda's rules / lessons over its own (its own lines are kept)."""
    cfg, st = team_cfg(), TEAM["st"]
    root = L.root(required=False)
    if not (cfg["on"] and st and root and st.running()):
        return
    info = TEAM["info"]
    if cfg["role"] == "hub":
        import admin
        for name, dev in admin.offers_auto(st, root):
            dn = next((TM.parse_device_name(d.get("name") or "")[0] for d in st.devices() if d["deviceID"] == dev), dev[:7])
            team_log(os.path.join(root, name), "", "client_from_editor", dn)
            info.setdefault("took", []).append({"client": name, "who": dn, "t": int(time.time())})
        copied = TM.hub_global_copy(TEAM_MEM, os.path.join(root, TM.GLOBAL_LABEL))
        if copied:
            st.scan(TM.GLOBAL_ID)               # the folder watcher can miss an atomic replace: tell Syncthing now
            info["global_copied"] = {"files": copied, "t": int(time.time())}
        TM.hub_global_share(st, root, [d["deviceID"] for d in st.devices() if not admin._dev_blocked(d["deviceID"])])
        ch = admin.editable_apply(st, root, cfg["edit"])
        if ch:
            info["editable_changed"] = {"clients": ch, "t": int(time.time())}
    else:
        team_hold_all(st)                       # patch 178
        try:
            team_jobs()                         # patch 178: finished material -> the reel's 01_raw, even with no page open
        except Exception as e:  # noqa: BLE001
            print("team jobs:", repr(e), flush=True)
        if cfg["hub"]:
            off = TM.editor_offer_clients(st, root, cfg["hub"], L.clients())
            if off:
                info.setdefault("offered", []).extend(off)
        if os.environ.get("LOCANDA_SYNC_HOME") and not os.environ.get("LOCANDA_TEAM_MEMORY_ROOT"):
            return                              # a test server without its own memory copy: never write the real memory/
        done = TM.editor_global_install(st, TEAM_MEM, os.path.join(TEAM_MEM, "memory", ".team_global"))
        if done:
            info["global_installed"] = {"files": done, "t": int(time.time())}


def team_hold_all(st):
    """patch 178, editors: every client folder holds Locanda's material until «تحميل الماتريال» (keeps the released reels)."""
    for f in st.folders():
        if f["id"] != TM.GLOBAL_ID:
            try:
                TM.editor_hold(st, f["id"])
            except Exception as e:  # noqa: BLE001
                print("team hold:", f["id"], repr(e), flush=True)


def _jobs_file():
    return os.path.join(TM.changes_dir(L.root()), "jobs.json")     # this PC only (the workspace root is never synced)


def team_job_item(st, c, r, h, local):
    """One reel handed to this PC (Locanda's hand-off or a video Locanda sent, patch 178) + how far its material got."""
    key = f"{c}|{r}|{h.get('since')}"
    loc = local.get(key) or {}
    cd = os.path.join(L.root(), c)
    job = h.get("job")
    it = {"client": c, "reel": r, "key": key, "by": h.get("by") or "Locanda", "since": h.get("since"), "note": (job or {}).get("note") or "",
          "job": bool(job), "seen": loc.get("seen"), "started": loc.get("dl")}
    try:
        it["hub_online"] = bool((st.connections().get(team_cfg()["hub"]) or {}).get("connected"))
    except Exception:  # noqa: BLE001
        it["hub_online"] = None
    if job:
        if loc.get("done"):                                  # finished once = finished (the reel's 01_raw holds it even if the
            files = job.get("files") or []                   # material copy is deleted later to free space)
            total = int(job.get("bytes") or 0)
            it.update(state="done", total=total, have=total, files=len(files), done_files=len(files))
        else:
            it.update(TM.material_state(st, cd, c, r, job))
        if it["state"] == "held" and loc.get("dl"):          # patch 178b: «وقّف» (kept on disk: the ignore line + jobs.json)
            it.update(state="paused", have=max(it["have"], int(loc.get("paused_have") or 0)))
        elif it["state"] in ("waiting", "downloading") and loc.get("paused_have"):   # «كمّل»: never shows less than where it stopped
            it["have"] = max(it["have"], int(loc["paused_have"]))
        if it["state"] == "done" and not loc.get("done"):
            TM.link_material(cd, r, job.get("files") or [])
            loc["done"] = int(time.time())
            local[key] = loc
            it["linked"] = True
            team_log(cd, r, "material_done", TM.human(it["total"]))
    else:                                     # a plain hand-off: the whole reel comes by itself
        n = TM.reel_need(st, c, r)
        it.update(state="downloading" if n["files"] else "done", need=n["files"], need_h=TM.human(n["bytes"]))
    it["total_h"], it["have_h"] = TM.human(it.get("total") or 0), TM.human(it.get("have") or 0)
    return it


def team_jobs(only=None):
    """patch 178, editors: the reels Locanda gave this PC (holder.json), newest first, with the material state."""
    cfg, st = team_cfg(), TEAM["st"]
    root = L.root(required=False)
    if not (cfg["on"] and cfg["role"] == "editor" and st and root and st.running()):
        return []
    me = st.my_id()[:7]
    import admin
    local = TM._jload(_jobs_file(), {})
    before = json.dumps(local, sort_keys=True)
    out = []
    for p in team_reels():
        c, r = os.path.basename(os.path.dirname(os.path.dirname(p))), os.path.basename(p)
        if only and (c, r) != only:
            continue
        h = admin.holder(p)
        if not (h and h.get("device") == me):
            continue
        out.append(team_job_item(st, c, r, h, local))
    if json.dumps(local, sort_keys=True) != before:
        TM._jsave(_jobs_file(), local)
    out.sort(key=lambda x: -int(x.get("since") or 0))
    return out


def team_job_set(c, r, **kv):
    """patch 178b: this PC's own state of a hand-off (None removes a key)."""
    import admin
    h = admin.holder(reel_path(c, r)) or {}
    key = f"{c}|{r}|{h.get('since')}"
    local = TM._jload(_jobs_file(), {})
    loc = local.setdefault(key, {})
    for k, v in kv.items():
        if v is None:
            loc.pop(k, None)
        else:
            loc[k] = v
    TM._jsave(_jobs_file(), local)


def team_job_mark(c, r, what):
    """seen (the editor opened it / closed the notice) or dl (pressed «تحميل الماتريال»): this PC only, once per hand-off."""
    import admin
    h = admin.holder(reel_path(c, r)) or {}
    key = f"{c}|{r}|{h.get('since')}"
    local = TM._jload(_jobs_file(), {})
    loc = local.setdefault(key, {})
    if loc.get(what):
        return False
    loc[what] = int(time.time())
    TM._jsave(_jobs_file(), local)
    return True


def team_boot():
    if not team_cfg()["on"]:
        return
    try:
        team_start()
    except Exception as e:  # noqa: BLE001
        TEAM["err"] = str(e)[:300]
        print("team sync:", repr(e), flush=True)


def team_state():
    cfg = team_cfg()
    out = {**cfg, "exe": os.path.exists(TM.EXE), "running": False, "err": TEAM["err"], "startup": os.path.exists(TM.startup_file())}
    st = TEAM["st"]
    if not (cfg["on"] and st and st.running()):
        return out
    out["running"] = True
    lm = TEAM["lite"]
    if lm:
        out["lite"] = {"alive": lm.is_alive(), "made": lm.made, "err": lm.err}
    w = TEAM.get("watch")
    if w:
        out["watch"] = {"alive": w.is_alive(), "err": w.err}
    k = TEAM.get("keep")
    if k:                                       # patch 167
        out["keep"] = {"alive": k.is_alive(), "err": k.err, "last": k.last, "runs": k.runs, **TEAM["info"]}
    try:
        out["id"] = st.my_id()
        conns = st.connections()
        devs = st.devices()
        fol = [f for f in st.folders() if f["id"] != TM.GLOBAL_ID]     # patch 167: Locanda's rules folder is not a client
        out["devices"] = [{"id": d["deviceID"], "name": d.get("name") or d["deviceID"][:7], "online": bool((conns.get(d["deviceID"]) or {}).get("connected")),
                           "clients": [f.get("label") or f["id"] for f in fol if any(x["deviceID"] == d["deviceID"] for x in f.get("devices", []))]}
                          for d in devs]
        out["pending"] = [{"id": k, "name": v.get("name") or "", "address": v.get("address") or ""} for k, v in (st.pending_devices() or {}).items()]
        fs = []
        for f in fol:
            s = st.folder_status(f["id"])
            fs.append({"id": f["id"], "client": f.get("label") or f["id"], "state": s.get("state", ""), "need": TM.human(s.get("needBytes", 0)),
                       "need_bytes": s.get("needBytes", 0), "local": TM.human(s.get("localBytes", 0)), "errors": s.get("errors", 0) + s.get("pullErrors", 0)})
            if cfg["role"] == "editor" and cfg["hub"]:     # patch 167: a client this PC offered that Locanda has not taken (name clash)
                try:
                    fs[-1]["waiting"] = st.api("GET", f"/rest/db/completion?folder={urllib.parse.quote(f['id'])}&device={cfg['hub']}",
                                               timeout=5).get("remoteState") == "notSharing"
                except Exception:  # noqa: BLE001
                    pass
        out["folders"] = fs
        out["clients"] = L.clients() if cfg["role"] == "hub" else []
    except Exception as e:  # noqa: BLE001
        out["err"] = str(e)[:300]
    return out


def team_op(b):
    op = b.get("op")
    cfg = team_cfg()
    if op == "on":
        name = (b.get("name") or cfg["name"] or "").strip()[:40]
        if not name:
            raise ValueError("اكتب اسمك (أو اسم الجهاز) الأول")
        role = b.get("role") if b.get("role") in ("hub", "editor") else cfg["role"]
        team_save(on=True, name=name, role=role)
        st = team_start()
        if role == "editor":
            TM.set_startup(st, True)      # keeps syncing after a reboot even when the app is closed
        return team_state()
    if op == "off":
        team_save(on=False)
        if TEAM.get("keep"):
            TEAM["keep"].stop_ev.set()
            TEAM["keep"].kick()
        if TEAM["lite"]:
            TEAM["lite"].stop_ev.set()
        if TEAM.get("watch"):
            TEAM["watch"].stop_ev.set()
        if TEAM["st"]:
            TEAM["st"].stop()
            TM.set_startup(TEAM["st"], False)
        TEAM["st"] = None
        return team_state()
    if op == "jobs":                                     # patch 178: the reels / videos Locanda gave this PC
        return {"jobs": team_jobs()}
    st = TEAM["st"]
    if not (cfg["on"] and st):
        raise ValueError("شغّل التيم الأول")
    if op in ("material", "job_seen"):                   # patch 178: «تحميل الماتريال» / the notice was read
        c, r = _name(b["c"]), _name(b["r"])
        if op == "material":
            on = b.get("on", True) is not False
            if not on:                                   # patch 178b: «وقّف»: hold it again; what arrived stays on disk
                cur = team_jobs(only=(c, r))
                team_job_set(c, r, paused=int(time.time()), paused_have=int((cur[0] if cur else {}).get("have") or 0))
                TM.editor_release(st, c, r, on=False)
                team_log(os.path.join(L.root(), c), r, "material_pause", "")
                return {"jobs": team_jobs()}
            TM.editor_release(st, c, r, on=True)
            team_job_set(c, r, paused=None)
            if team_job_mark(c, r, "dl"):
                team_log(os.path.join(L.root(), c), r, "material_start", "")
        elif team_job_mark(c, r, "seen"):
            team_log(os.path.join(L.root(), c), r, "job_seen", "")
        return {"jobs": team_jobs()}
    if op == "name":
        n = (b.get("name") or "").strip()[:40]
        team_save(name=n)
        st.setup(team_dev_name(n), L.root())
    elif op == "join":                                   # editor: Locanda's code
        hub = re.sub(r"\s+", "", b.get("hub") or "").upper()
        if not re.fullmatch(r"[A-Z0-9]{7}(-[A-Z0-9]{7}){7}", hub):
            raise ValueError("الكود مش مظبوط: انسخه زي ما هو من جهاز Locanda (8 أجزاء بينهم -)")
        if cfg["hub"] and cfg["hub"] != hub:
            st.remove_device(cfg["hub"])
        team_save(hub=hub)
        st.add_device(hub, "Locanda", auto_accept=True)
    elif op == "accept":                                 # hub: an editor asked to join
        st.add_device(b["id"], (b.get("name") or "").strip()[:120] or b["id"][:7])      # keeps "<email>" (patch 166)
        _n, em = TM.parse_device_name(b.get("name") or "")
        if em and OWNER:
            import admin
            admin.op(st, L.root(), {"op": "link", "email": em, "device": b["id"]})
    elif op == "reject":
        st.dismiss_pending(b["id"])
    elif op == "remove":
        for f in st.folders():
            if any(x["deviceID"] == b["id"] for x in f.get("devices", [])):
                TM.hub_share(st, L.root(), f.get("label") or f["id"], b["id"], on=False)
        st.remove_device(b["id"])
    elif op == "share":                                  # hub: client <-> editor
        if cfg["role"] != "hub":
            raise ValueError("المشاركة بتتعمل من جهاز Locanda")
        TM.hub_share(st, L.root(), _name(b["client"]), b["id"], on=bool(b.get("on")))
    elif op == "pull":                                   # hub: a reel's heavy files on / off
        TM.hub_pull(st, _name(b["c"]), _name(b["r"]), on=bool(b.get("on")))
        return team_reel(_name(b["c"]), _name(b["r"]), reel_path(_name(b["c"]), _name(b["r"])))
    elif op == "request":                                # editor: ask Locanda for a reel's light copy / the whole reel (patch 166b)
        c, r = _name(b["c"]), _name(b["r"])
        kind = "full" if b.get("kind") == "full" else "light"
        TM.request(os.path.join(L.root(), c), st.my_id()[:7], cfg["name"] or AUTH.get("email") or "", r, kind, on=b.get("on", True) is not False)
        team_log(os.path.join(L.root(), c), r, "request_" + kind, "")
        return team_reel(c, r, reel_path(c, r))
    elif op == "startup":
        TM.set_startup(st, bool(b.get("on")))
    elif op == "keep":                                   # patch 167: run the team keeper now (new clients, rules, editable copies)
        if TEAM.get("keep"):
            TEAM["keep"].kick()
    else:
        raise ValueError("op?")
    return team_state()


def team_reel(c, r, p):
    """For the reel page: who worked on it last, and (hub) whether its heavy files are here / coming."""
    cfg = team_cfg()
    if not cfg["on"]:
        return None
    out = {"role": cfg["role"], "who": TM.who(p), "conflicts": TM.conflicts(p)}
    try:                                       # patch 166: who the reel is with now (Locanda's hand-off), and is that this PC
        import admin
        h = admin.holder(p)
        if h:
            st = TEAM["st"]
            me = "me" if cfg["role"] == "hub" else (st.my_id()[:7] if st and st.running() else "")
            out["holder"] = {**h, "mine": h.get("device") == me}
            if out["holder"]["mine"] and cfg["role"] == "editor":     # patch 178: the notice + «تحميل الماتريال» on the reel page
                js = team_jobs(only=(c, r))
                if js:
                    out["myjob"] = js[0]
                    if team_job_mark(c, r, "seen"):
                        team_log(os.path.dirname(os.path.dirname(p)), r, "job_seen", "")
    except Exception:  # noqa: BLE001
        pass
    st = TEAM["st"]
    try:
        team_hub_line(st, cfg, c, r, out)
    except Exception as e:  # noqa: BLE001  (Syncthing stopped: the reel page must still open)
        out["err"] = str(e)[:200]
    out["has_raw"] = os.path.isdir(os.path.join(p, "01_raw")) and any(x.lower().endswith(TM.VIDEO) for x in os.listdir(os.path.join(p, "01_raw")))
    try:                                       # patch 166b: requests (editor asks, Locanda approves) + is it arriving
        cd = os.path.dirname(os.path.dirname(p))
        out["has_lite"] = os.path.isdir(TM.lite_dir(p)) and any(x.endswith(".mp4") for x in os.listdir(TM.lite_dir(p)))
        out["has_board"] = os.path.isdir(os.path.join(p, "05_build", "storyboard", "lite"))
        ap = TM.approved(cd).get(r) or {}
        if cfg["role"] == "editor" and st and st.running():
            mine = st.my_id()[:7]
            req = next((q for q in TM.requests_of(cd) if q["reel"] == r and q["dev"] == mine), None)
            out["request"] = req
            out["approved"] = {k: v.get("t") for k, v in ap.items()}
            if req and int((ap.get(req["kind"]) or {}).get("t") or 0) >= req["t"]:
                n = TM.reel_need(st, c, r)
                out["need"], out["need_h"] = n["files"], TM.human(n["bytes"])
        elif cfg["role"] == "hub":
            out["requests"] = [q for q in TM.requests_of(cd) if q["reel"] == r and int((ap.get(q["kind"]) or {}).get("t") or 0) < q["t"]]
            if st and st.running() and out.get("shared"):
                out["light"] = TM.glob_safe(r) in TM.light_of(st.get_ignores(TM.slug(c)))
    except Exception as e:  # noqa: BLE001
        out["err"] = str(e)[:200]
    return out


def team_hub_line(st, cfg, c, r, out):
    if st and cfg["role"] == "hub":
        f = st.folder(TM.slug(c)) if st.running() else None
        out["shared"] = bool(f and len(f.get("devices", [])) > 1)
        if out["shared"]:
            out["pulled"] = TM.is_pulled(st, c, r)
            try:                                                   # patch 167: the hub holds an editable copy of this reel
                out["editable"] = TM.glob_safe(r) in TM.editable_of(st.get_ignores(TM.slug(c)))
            except Exception:  # noqa: BLE001
                out["editable"] = False
            if out["pulled"] or out["editable"]:
                n = TM.reel_need(st, c, r)
                out["need"] = n["files"]
                out["need_h"] = TM.human(n["bytes"])


def team_mark(p, what, detail=""):
    # patch 166: no more writes to the shared 03_plan/team.json (every PC rewrote it = sync conflicts); "who" comes from the
    # per-PC activity logs (TM.who)
    team_log(os.path.dirname(os.path.dirname(p)), os.path.basename(p), what, detail)


# patch 166: the activity log. Every action that changes a reel / client is one line in <client>/_team/activity/ (app/team.py),
# which reaches Locanda's PC with the team sync. Paths below are logged by the generic hook in do_POST; /api/run, /api/chat/send and
# /api/reel/new log through team_mark() (they know more: the action, the message, the new reel's name).
ACT_PATHS = {
    "/api/reel/notes": "notes", "/api/reel/client_changes": "client_changes", "/api/reel/client_round": "client_round",
    "/api/reel/client_changes/frameio": "frameio_pull", "/api/reel/variants": "variants", "/api/grade": "grade",
    "/api/storyboard/feedback": "board_feedback", "/api/scenes/feedback": "scenes_feedback", "/api/reel/video": "add_video",
    "/api/handover": "handover", "/api/reel/pace": "pace", "/api/reel/aiedit": "aiedit", "/api/gate": "gate",
    "/api/questions/answer": "answers", "/api/ai-scene/add": "ai_scene", "/api/reel/vision": "vision", "/api/reel/vision/ideas": "vision", "/api/reel/intake_go": "intake_go", "/api/frameio/pull": "frameio_pull",
    "/api/frameio/up": "frameio_up", "/api/client/save": "client_edit", "/api/client/new": "client_new", "/api/client/create": "client_new",
    "/api/run-script": "script", "/api/premiere/send": "premiere", "/api/chat/stop": "chat_stop",
    "/api/deliver": "deliver", "/api/client_status": "client_status", "/api/inbox/take": "client_inbox",     # patches 169-172
}


def _plain(v):
    """Notes / feedback / client changes as readable text: {"1": "x"} -> "1: x"; [{"text": "x", "t": 3.2}] -> "3.2s x"."""
    if isinstance(v, dict):
        txt = v.get("text") or v.get("note") or v.get("body") or v.get("comment")
        if txt:
            at = v.get("t") if v.get("t") is not None else v.get("time")
            return (f"{at}s " if isinstance(at, (int, float)) else "") + _plain(txt)
        return " · ".join(f"{k}: {_plain(x)}" for k, x in v.items() if x not in (None, "", [], {}) and k not in ("sent_at", "handled", "id"))
    if isinstance(v, list):
        return " · ".join(_plain(x) for x in v if x not in (None, "", [], {}))
    return str(v)


def _short(v, n=300):
    if isinstance(v, (dict, list)):
        v = _plain(v)
    v = re.sub(r"\s+", " ", str(v or "")).strip()
    return v[:n] + ("…" if len(v) > n else "")


def me_name():
    """Who is acting on this PC (the activity log's "who"): the team name, else Locanda on the owner PC, else the signed-in e-mail.
    patch 193: a remote editor's request = his name."""
    if EA.is_editor():
        return EA.editor_name()
    try:
        return team_cfg()["name"] or ("Locanda" if OWNER else (AUTH.get("email") or ""))
    except Exception:  # noqa: BLE001
        return "Locanda" if OWNER else ""


FIO_W = {"busy": False, "last": 0.0, "err": ""}


def fio_watch_tick():
    """Patch 171: the clients' new Frame.io comments (setting fio_watch, off by default; only on the PC with the Frame.io login).
    GET calls only; each reel with new comments -> one activity-log line. Never sends a round to Claude."""
    FIO_W.update(busy=True, last=time.time())
    try:
        root = L.root(required=False)
        if not root:
            return
        for p, new in FW.poll_all(root, log=lambda m: print(m, flush=True)):
            first = next((x.get("text", "") for x in new if not x.get("approval")), new[0].get("text", ""))
            team_log(os.path.dirname(os.path.dirname(p)), os.path.basename(p), "client_comments",
                     f"العميل كتب {len(new)} تعليق على Frame.io: {first}")
        FIO_W["err"] = ""
    except Exception as e:  # noqa: BLE001
        FIO_W["err"] = str(e)[:300]
        print("fio_watch:", repr(e), flush=True)
    finally:
        FIO_W["busy"] = False


def team_log(client_dir, reel, what, detail=""):
    try:
        st = TEAM["st"]
        key = st.my_id()[:7] if st and team_cfg()["on"] and st.running() else "local"
        cfg = team_cfg()
        a = EA.actor() if EA.is_editor() else None      # patch 193: a remote editor's request is logged under his name
        TM.log_event(client_dir, key, {"who": a["name"] if a else (cfg["name"] or ("Locanda" if OWNER else (AUTH.get("email") or ""))),
                                       "email": a["email"] if a else (None if OWNER else AUTH.get("email")), "reel": reel or "", "what": what,
                                       "detail": _short(detail)})
    except Exception as e:  # noqa: BLE001  (a log line must never break the action)
        print("activity log:", repr(e), flush=True)


def team_activity(path, b):
    """The generic hook: called with every POST before it runs."""
    what = ACT_PATHS.get(path)
    if not what or (path in ("/api/frameio/up", "/api/deliver") and not b.get("go")) or not isinstance(b, dict):
        return
    if what == "client_new" and TEAM.get("keep"):
        TEAM["keep"].kick(delay=5)          # patch 167: an editor's new client is offered to Locanda a few seconds after it exists
    try:
        c = _name(b.get("c") or b.get("name") or "")
    except Exception:  # noqa: BLE001
        return
    root = L.root(required=False)
    if not (root and c):
        return
    r = b.get("r") or ""
    detail = {"gate": b.get("gate"), "notes": b.get("notes"), "items": b.get("items"), "feedback": b.get("feedback"),
              "script": b.get("script"), "do": b.get("do"), "file": b.get("file"),
              "what": (b.get("what") or "") + (" (undo)" if b.get("undo") else "") if path == "/api/client_status" else None}
    detail = next((v for v in detail.values() if v), "")
    team_log(os.path.join(root, c), r, what, detail)


def assign_local(root, b):
    """patch 193, «ابعت فيديو لإيديتور» in the mode «على جهازي»: a new reel (the video COPIED in, never moved) or an existing one, given
    to a remote editor who works on it from his browser on this PC. No Syncthing, no material copy. holder.json (mode "local") + the
    registry <root>/_team_log/assign.json both name him (editor_access.can_reel). Nothing is started: he presses «حلّل الفيديو»."""
    import admin
    if not root:
        raise ValueError("اختار مكان الشغل الأول")
    c_ = _name(b["client"])
    email = admin.A.norm(b.get("email") or "")
    person = admin.people().get(email)
    if not (isinstance(person, dict) and (person.get("role") or "editor") in admin.ROLES):
        raise ValueError("الشخص ده مش في التيم: ضيفه من لوحة التحكم الأول")
    name = person.get("name") or email.split("@")[0]
    vids = [str(v) for v in (b.get("videos") or []) if v]
    ok_ext = TM.VIDEO + (".wav", ".mp3", ".m4a")
    for v in vids:
        if not os.path.isfile(v) or not v.lower().endswith(ok_ext):
            raise ValueError(f"ده مش ملف فيديو: {v}")
    r_ = _name(b["reel"]) if b.get("reel") else ""
    made = False
    if not r_:
        if not vids:
            raise ValueError("اختار الفيديو اللي هيتبعت")
        title = (b.get("title") or os.path.splitext(os.path.basename(vids[0]))[0]).strip()
        r_ = os.path.basename(L.cmd_new_reel(argparse.Namespace(client=c_, title=title, video=vids, move=False)))   # a COPY (locanda.py copy2)
        made = True
    rp = reel_path(c_, r_)
    try:
        raw = os.path.join(rp, "01_raw")
        if not made:
            os.makedirs(raw, exist_ok=True)
            for v in vids:
                if not os.path.exists(os.path.join(raw, os.path.basename(v))):
                    shutil.copy2(v, os.path.join(raw, os.path.basename(v)))
        names = [os.path.basename(v) for v in vids] or sorted(n for n in os.listdir(raw) if n.lower().endswith(ok_ext))
        if not names:
            raise ValueError("مفيش فيديو في الريل ده: اختار الفيديو اللي هيتبعت")
        rec = admin.job_send_local(root, c_, r_, email, b.get("note") or "", names)
        EA.assign(root, c_, r_, email, name, by=me_name())
    except Exception:
        if made:                        # a failed send must not leave an empty reel behind
            shutil.rmtree(rp, ignore_errors=True)
        raise
    if str(b.get("vision") or "").strip():
        vision_write(rp, b["vision"])
    if made:
        team_mark(rp, "new")
    team_log(os.path.join(root, c_), r_, "job", f"لـ {name} (على جهازي)" + (f": {rec['job']['note']}" if rec["job"]["note"] else ""))
    return {"ok": True, "reel": r_, "holder": rec}


# ---- Frame.io upload from tab 7 (patch 165, scripts/frameio_upload.py) -------------------------------------------------------------
FIO_UP = {}                       # reel path -> {"state": running|done|error, "done", "total", "err", "result"}
FIO_PROJ = {"t": 0.0, "list": []}


def fio_projects(force=False):
    import frameio_upload as FU
    if force or time.time() - FIO_PROJ["t"] > 600:
        FIO_PROJ.update(t=time.time(), list=FU.projects())
    return FIO_PROJ["list"]


def fio_logged_in():
    import frameio_api as FA
    tok = FA._read("token.json") or {}
    cfg = FA._read("config.json") or {}
    return bool(tok.get("refresh_token") or tok.get("access_token") or cfg.get("legacy_token"))


def fio_up_state(c, r):
    import frameio_upload as FU
    p = reel_path(c, r)
    fin = final_video(p)
    full = bool(fin) and os.path.exists(os.path.join(p, "06_render", fin))
    out = {"final": fin, "final_full": full, "record": FU.record(p), "job": FIO_UP.get(p), "logged_in": fio_logged_in()}
    if not out["logged_in"]:
        return out
    try:
        pl = fio_projects()
        out["projects"] = [{"id": x["id"], "name": x["name"]} for x in sorted(pl, key=lambda x: x["name"].lower())]
        pick = FU.client_pick(cdir(c))
        g = FU.guess(c, pl)
        out["pick"] = pick.get("project_id") or (out["record"] or {}).get("project_id") or (g or {}).get("id") or ""
        out["guessed"] = bool(not pick and not out["record"] and g)
    except Exception as e:  # noqa: BLE001
        out["err"] = str(e)[:300]
    return out


def fio_up_start(c, r, pid, new_name):
    import frameio_upload as FU
    p = reel_path(c, r)
    if (FIO_UP.get(p) or {}).get("state") == "running":
        raise ValueError("الرفع شغّال بالفعل")
    fin = final_video(p)
    if not fin:
        raise ValueError("لسه مفيش نهائي: اعمل الريندر النهائي الأول")
    video = os.path.join(p, "06_render", fin)
    if not os.path.exists(video):
        raise ValueError("النهائي الكامل مش على الجهاز ده (عندك النسخة الخفيفة بس): اسحب الريل كامل الأول، أو خلّي الإيديتور يرفعه")
    st = FIO_UP[p] = {"state": "running", "done": 0, "total": os.path.getsize(video), "err": "", "result": None, "started": time.time()}

    def go():
        try:
            proj = pid
            if not proj:
                name = (new_name or c).strip()[:80]
                proj = FU.create_project(name)["id"]
                FIO_PROJ["t"] = 0
            st["result"] = FU.upload_reel(p, video, proj, progress=lambda d, t: st.update(done=d, total=t), log=lambda m: print(m, flush=True))
            st["state"] = "done"
            team_mark(p, "frameio")
        except Exception as e:  # noqa: BLE001
            st.update(state="error", err=str(e)[:400])
            print("frameio upload:", repr(e), flush=True)
    threading.Thread(target=go, daemon=True).start()
    return st


def upload_dir():
    d = os.path.join(L.root(), "_from_phone", time.strftime("%Y-%m-%d"))
    os.makedirs(d, exist_ok=True)
    return d


def save_notes(p, notes):
    """app_notes.json keeps the draft; edits.md gets the same notes (the skill reads it in Chat 3)."""
    notes = FT.grab_frames(p, notes, shutil.which("ffmpeg") or "ffmpeg")
    save(notes, os.path.join(p, "03_plan", "app_notes.json"))
    em = os.path.join(p, "03_plan", "edits.md")
    old = read(em)
    old = re.sub(r"\n?<!-- app -->.*?<!-- /app -->\n?", "\n", old, flags=re.S).rstrip()
    block = ["<!-- app -->", f"## Notes from the app, not applied yet ({datetime.date.today()})"]
    for n in notes:
        if n.get("sent"):
            continue
        tag = "general" if n.get("rule") else "reel"
        extra = f"  (frame: {n['frame']}, from {n.get('video', '')})" if n.get("frame") else ""
        block.append(f"- [{tag}] {n.get('t', '')} {n.get('text', '').strip()}{extra}")
    block.append("<!-- /app -->")
    write(em, ((old + "\n\n") if old else "# Edits\n\n") + "\n".join(block) + "\n")


CC_SRC = {"whatsapp": "WhatsApp", "frameio": "Frame.io", "call": "call", "email": "email", "other": "other"}


def final_video(p):
    """06_render/<reel>.mp4, the delivered final (None before the first final render)."""
    f = os.path.basename(p) + ".mp4"
    return f if os.path.exists(FT.render_file(p, f)) else None


def save_client_changes(p, items):
    """The client's changes after delivery (tab 7): 03_plan/client_changes.json for the app, client_changes.md for Claude.
    round 0 = the draft Ziad is still writing; round N = sent to Claude as round N."""
    items = FT.grab_frames(p, items, shutil.which("ffmpeg") or "ffmpeg", sub="client_frames")
    save(items, os.path.join(p, "03_plan", "client_changes.json"))
    out = ["# Client changes after delivery", "",
           "Written by the app (tab 7). Apply only the newest round; older rounds are history, the draft is not sent yet.", ""]
    for rd in sorted({int(n.get("round") or 0) for n in items}, key=lambda x: (x == 0, x)):
        grp = [n for n in items if int(n.get("round") or 0) == rd]
        out.append(f"## Draft (not sent yet)" if rd == 0 else f"## Round {rd} (sent {grp[0].get('sent_at', '')})")
        for n in grp:
            if n.get("kind") == "frame" and n.get("sec") is not None:
                where = f"{n.get('t', '')} ({n['sec']}s on 06_render/{n.get('video', '')}, frame {n.get('frame', '')})"
            else:
                where = "general" if n.get("kind") != "asset" else "asset"
            extra = f" -> new file: {n['file']}" if n.get("file") else ""
            rule = " (client rule: also add to the client's notes.md)" if n.get("rule") else ""
            out.append(f"- [{n.get('kind', 'general')}] {where}, via {CC_SRC.get(n.get('source'), n.get('source') or '?')}: "
                       f"{str(n.get('text') or '').strip()}{extra}{rule}")
        out.append("")
    write(os.path.join(p, "03_plan", "client_changes.md"), "\n".join(out))
    return items


def client_frameio(p, url):
    """The reel's Frame.io comments -> its open ones added to the draft (frameio_notes.py changes). Patch 168: no url (or the reel's
    own share / view link) = only the reel's own stack (03_plan/frameio_upload.json), never a whole project; comments keep
    Frame.io's id (an edit updates its item, a resolve marks it); a timed comment is a frame note on THE VERSION THE CLIENT SAW
    (delivery.local_for_fio), not on the final. A comment already in the list (any round) is not added twice."""
    code, out = frameio_cli("changes", p, *([url] if url else []), timeout=600)
    fj = os.path.join(p, "03_plan", "client_frameio.json")
    if code or not os.path.exists(fj):
        raise ValueError("Frame.io ما اتقريش: " + out.strip()[-300:])
    got = load(fj)
    cc = os.path.join(p, "03_plan", "client_changes.json")
    items = load(cc) if os.path.exists(cc) else []
    items, added = DL.merge_fio(p, got, items)
    return added, len(got.get("comments", [])), save_client_changes(p, items)


def client_round(p):
    """Send the draft as round N: the delivered final is kept as versions/<its time>_delivered.mp4 (still playable, the notes'
    frames point at it), and the preview gate reopens, so the reel goes back to fixes: build + preview, Ziad approves in tab 6, final."""
    cc = os.path.join(p, "03_plan", "client_changes.json")
    items = load(cc) if os.path.exists(cc) else []
    items = [n for n in items if n.get("round") or str(n.get("text") or "").strip() or n.get("file")]   # empty drafts go
    todo = [n for n in items if not n.get("round")]
    if not todo:
        raise ValueError("مفيش تعديلات جديدة تتبعت")
    rd = max(int(n.get("round") or 0) for n in items) + 1
    now = datetime.datetime.now().isoformat(timespec="minutes")
    fin, arch = final_video(p), None
    if fin:
        src = os.path.join(p, "06_render", fin)
        arch = f"versions/{time.strftime('%Y%m%d-%H%M', time.localtime(os.path.getmtime(src)))}_delivered.mp4"
        dst = os.path.join(p, "06_render", arch)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if not os.path.exists(dst):
            shutil.copy2(src, dst)
    for n in todo:
        n["round"], n["sent_at"] = rd, now
        if arch and n.get("video") == fin:
            n["video"] = arch
    items = save_client_changes(p, items)
    a = os.path.join(p, "03_plan", "approvals.json")
    g = gates(p)
    if "preview" in g:
        g.setdefault("reopened", []).append({"gate": "preview", "at": now, "why": f"client changes round {rd}", "was": g.pop("preview")})
        save(g, a)
    learn_log(p, "client_changes", f"round {rd}:\n" + "\n".join(f"- {n.get('t') or n.get('kind')}: {str(n.get('text') or '').strip()}"
                                                                for n in todo))
    return rd, items


# reel variants (patch 108): after the final, Ziad asks for 1-3 other cuts of the same talk, each with its own scenes / editing / hook
VARIANT_SUF = re.compile(r" - نسخة (\d+)$")
VARIANT_WHAT = {"scenes": "different scenes", "edit": "a different editing approach", "hook": "a different hook / opening"}
VARIANT_WHAT_AR = {"scenes": "مشاهد مختلفة", "edit": "طريقة مونتاج مختلفة", "hook": "هوك / بداية مختلفة"}
VARIANT_PLAN = ("brand.json", "style.json", "grade.json", "brief.md", "client_brief.md", "vision.md", "proposal_handoff.md", "script.md")
VARIANT_PLAN_DIRS = ("fonts", "proposal", "client_chat")
LINK_MIN = 8 << 20       # files this big are hard-linked; smaller ones copied (a script that rewrites a small file in place must not touch the parent)


def link_tree(src, dst):
    """src -> dst: big files hard-linked (same drive: no extra space, instant), small ones copied, copy when a link is refused."""
    n = 0
    for d, _, fs in os.walk(src):
        o = os.path.join(dst, os.path.relpath(d, src))
        os.makedirs(o, exist_ok=True)
        for f in fs:
            a, b = os.path.join(d, f), os.path.join(o, f)
            if os.path.exists(b):
                continue
            try:
                if os.path.getsize(a) < LINK_MIN:
                    raise OSError("small")
                os.link(a, b)
                n += 1
            except OSError:
                shutil.copy2(a, b)
    return n


def variant_family(c, r):
    """The original reel and every variant made from it (meta.json "variant_root"), each with its stage and newest video."""
    p = reel_path(c, r)
    meta = load(os.path.join(p, "03_plan", "meta.json")) if os.path.exists(os.path.join(p, "03_plan", "meta.json")) else {}
    root_ = meta.get("variant_root") or r
    out = []
    for x in L.reels(c):
        try:
            q = reel_path(c, x)
        except (FileNotFoundError, ValueError):
            continue
        mp = os.path.join(q, "03_plan", "meta.json")
        m = load(mp) if os.path.exists(mp) else {}
        if x != root_ and m.get("variant_root") != root_:
            continue
        s = L.stage(q)
        vids = [v for v in FT.videos(q) if not v.startswith("versions/")]
        vj = os.path.join(q, "03_plan", "variant.json")
        v = load(vj) if os.path.exists(vj) else {}
        out.append({"reel": x, "n": int(m.get("variant") or 1), "stage": s, "label": L.STAGES[s][0], "final": final_video(q),
                    "video": final_video(q) or (vids[0] if vids else ""), "change": v.get("change") or [], "note": v.get("note", ""),
                    "busy": CH.running(q)})
    return sorted(out, key=lambda e: e["n"]) if len(out) > 1 else []


def make_variants(c, r, items):
    """One sibling reel per item ({"change": [scenes, edit, hook], "note": ""}): `<root reel> - نسخة N`, raw + analysis + assets
    hard-linked, the plan's inputs copied (identity, brief, vision, grade), 03_plan/variant.json says what must differ. No gate is
    copied: the variant starts at "ideas" with the analysis done, and the in-app Claude makes it (SKILL.md "Variants")."""
    p = reel_path(c, r)
    if not final_video(p):
        raise ValueError("النسخ بتتعمل بعد ما الريل يخلص: اعمل الريندر النهائي الأول")
    items = [it for it in (items or []) if isinstance(it, dict)][:3]
    if not items:
        raise ValueError("اختار عدد النسخ")
    pmeta = load(os.path.join(p, "03_plan", "meta.json")) if os.path.exists(os.path.join(p, "03_plan", "meta.json")) else {}
    root_ = pmeta.get("variant_root") or r
    rp = reel_path(c, root_) if os.path.isdir(os.path.join(cdir(c), "reels", root_, "03_plan")) else p
    used = {1} | {int(m.group(1)) for x in L.reels(c) for m in [VARIANT_SUF.search(x)] if m and x.startswith(root_ + " - ")}
    older = [x for x in L.reels(c) if x.startswith(root_ + " - ") and VARIANT_SUF.search(x)]   # variants made earlier: not repeated either
    made, now = [], datetime.datetime.now().isoformat(timespec="seconds")
    for it in items:
        change = [k for k in VARIANT_WHAT if k in (it.get("change") or [])] or list(VARIANT_WHAT)
        n = next(i for i in range(2, 100) if i not in used)
        used.add(n)
        name = f"{root_} - نسخة {n}"
        q = os.path.join(cdir(c), "reels", name)
        os.makedirs(q)
        try:
            for s in L.SUBDIRS + ["00_logs"]:
                os.makedirs(os.path.join(q, s), exist_ok=True)
            for s in ("01_raw", "02_analysis", "04_assets"):
                if os.path.isdir(os.path.join(p, s)):
                    link_tree(os.path.join(p, s), os.path.join(q, s))
            for f in VARIANT_PLAN:
                if os.path.isfile(os.path.join(p, "03_plan", f)):
                    shutil.copy2(os.path.join(p, "03_plan", f), os.path.join(q, "03_plan", f))
            for d_ in VARIANT_PLAN_DIRS:
                if os.path.isdir(os.path.join(p, "03_plan", d_)):
                    link_tree(os.path.join(p, "03_plan", d_), os.path.join(q, "03_plan", d_))
            meta = {k: v for k, v in pmeta.items() if k in ("client", "kind", "pace", "ai_edit", "source", "trial", "template")}
            meta.update({"client": pmeta.get("client") or c, "title": f"{pmeta.get('title') or root_} - نسخة {n}", "created": now,
                         "variant_of": r, "variant_root": root_, "variant": n})
            save(meta, os.path.join(q, "03_plan", "meta.json"))
            save({"parent": r, "parent_path": p, "root": root_, "root_path": rp, "n": n, "change": change,
                  "change_text": [VARIANT_WHAT[k] for k in change], "note": str(it.get("note") or "").strip(),
                  "siblings": [m_["reel"] for m_ in made], "created": now}, os.path.join(q, "03_plan", "variant.json"))
        except Exception as e:
            shutil.rmtree(q, ignore_errors=True)     # links only: the parent's files stay
            if not made:
                raise
            print("variant:", name, repr(e), flush=True)   # the ones already made still go to Claude
            break
        made.append({"reel": name, "n": n, "change": change, "note": str(it.get("note") or "").strip()})
    for i, m_ in enumerate(made):          # every variant knows its brothers, older ones and the same batch (no two alike)
        vj = os.path.join(cdir(c), "reels", m_["reel"], "03_plan", "variant.json")
        v = load(vj)
        v["siblings"] = older + [x["reel"] for j, x in enumerate(made) if j != i]
        save(v, vj)
    learn_log(p, "variants", "\n".join(f"- {m_['reel']}: {', '.join(VARIANT_WHAT[k] for k in m_['change'])}"
                                       + (f" | {m_['note']}" if m_["note"] else "") for m_ in made))
    sent = variants_to_claude(c, made)
    return made, sent


def variants_to_claude(c, made):
    """Each variant's own chat gets its first message (Chat 1 of that reel). Not signed in: the reel waits, its page has the line."""
    if not (CH.cli() and chat_auth().get("loggedIn")):
        return []
    sent = []
    for m_ in made:
        q = reel_path(c, m_["reel"])
        ri = reel_info(c, m_["reel"])
        rec = CH.recommended(ri["stage"])
        what = "، ".join(VARIANT_WHAT_AR[k] for k in m_["change"])
        text = (L.paste_line(q) + f"، دي نسخة {m_['n']} من ريل خلص (03_plan/variant.json): {what}"
                + (f"، وملاحظتي: {m_['note']}" if m_["note"] else "")
                + ". اتبع قسم Variants في SKILL.md: نفس الكلام والهوية، "
                + ("ومن غير ما تكرر أي مشهد أو هوك أو طريقة مونتاج من الأصل أو من النسخ التانية" if len(m_["change"]) == len(VARIANT_WHAT)
                   else f"اللي يتغيّر بس: {what} (من غير تكرار للأصل أو للنسخ التانية فيه)، والباقي زي الأصل")
                + "، وكمل لحد البريفيو.")
        try:
            CH.send(q, cdir(c), text, add_dirs=[SKILL], model=rec["model"], effort=rec["effort"], tag=ri["chat"],
                    auto_model=True, auto_effort=True)
        except RuntimeError as e:
            print("variant chat:", m_["reel"], repr(e), flush=True)
            continue
        mp = os.path.join(q, "03_plan", "meta.json")
        meta = load(mp)
        meta["auto_sent"] = time.strftime("%Y-%m-%d %H:%M")
        save(meta, mp)
        sent.append(m_["reel"])
    return sent


def _job_folder(i):
    j = Q.jobs.get(i)
    return j["folder"] if j else None


# patch 193: what editor_access needs from here (it never imports server)
EA.init(reel_path=reel_path, job_folder=_job_folder, root=lambda: L.root(required=False),
        people=lambda: __import__("admin").people(), tailscale=tailscale_exe,
        ts_login=lambda: tailscale_cached().get("login") or "")       # 193b: this PC's own Tailscale login = an owner device
_TS = {"t": 0.0, "v": None}


def tailscale_cached():
    """tailscale_state() at most once a minute (the settings page shows the editors' link)."""
    if _TS["v"] is None or time.time() - _TS["t"] > 60:
        _TS["v"], _TS["t"] = tailscale_state(), time.time()
    return _TS["v"]


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_response(self, code, message=None):
        self._code = code               # patch 193: the remote log records every answer's code
        super().send_response(code, message)

    def do_GET(self):                   # patch 193: editor_access decides first (switch off / local request = _get exactly as before)
        EA.serve(self, self._get, False)

    def do_POST(self):
        EA.serve(self, self._post, True)

    def do_HEAD(self):                  # 193b: other methods: 501 as before, but 405 + a remote-log line from far while guarded
        EA.serve_other(self)

    do_PUT = do_OPTIONS = do_DELETE = do_PATCH = do_HEAD

    def send(self, code, body, ctype="application/json; charset=utf-8"):
        if not isinstance(body, (bytes, bytearray)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        try:      # the page went away mid-reply (a reload during a grade): not an error worth 40 lines of log
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, TimeoutError):   # 193b: a remote socket timed out
            self.close_connection = True

    def file(self, path, sandbox=False):
        if not os.path.isfile(path):
            return self.send(404, {"error": "not found"})
        size = os.path.getsize(path)
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        rng = self.headers.get("Range")
        a, b = 0, size - 1
        if rng and rng.startswith("bytes="):
            s, _, e = rng[6:].partition("-")
            try:
                a = int(s) if s else max(0, size - int(e))
                b = int(e) if (e and s) else size - 1
            except ValueError:
                a, b = 0, size - 1
            b = min(b, size - 1)
            if a > b or a >= size:              # was: a negative Content-Length
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
        else:
            self.send_response(200)
        if sandbox:
            self.send_header("Content-Security-Policy", "sandbox")
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-cache")   # a rebuilt preview keeps its file name: never show the old one from the browser cache
        self.send_header("Content-Length", str(b - a + 1))
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(a)
            left = b - a + 1
            try:
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError, TimeoutError):   # 193b: a paused remote player
                self.close_connection = True

    def body(self):
        if getattr(self, "_b", None) is not None:      # patch 193: editor_access already read it (one request per handler)
            return self._b
        n = int(self.headers.get("Content-Length") or 0)
        self._b = json.loads(self.rfile.read(n).decode("utf-8") or "{}") if n else {}
        return self._b

    def refused(self, post=False):
        """Only this app's own page and the skill's scripts may use the API. Before, any web page open in a browser could POST to
        127.0.0.1:8765 (start a Claude run, rewrite the rules, move files), and a DNS-rebinding page could read the answers.
        Host must be this server; a POST must be JSON (a cross-site page cannot send that without a CORS preflight, which is never
        answered) and, when the browser says where it comes from, come from this origin."""
        if self.headers.get("Tailscale-Funnel-Request") is not None:   # patch 193: Tailscale Funnel = the public internet: never
            self.send(403, {"error": "forbidden"})
            return True
        port = self.server.server_address[1]
        ok_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        far = remote_hosts()      # patch 133: the PC's Tailscale name (phone access), only after Ziad turned it on
        vps = EA.via_vps(self)    # patch 194: the editors' link through the VPS (edit.locandaprod.com), only for a REAL VPS request
        if vps:
            far = far | {EA.vps_conf()[0]}
        # http:// too: a phone on a *shared* node opens http://<tailscale IP>/ (tailscale serve --http=80); the tunnel is WireGuard
        ok_origins = {f"http://{h}" for h in ok_hosts} | {f"https://{h}" for h in far} | {f"http://{h}" for h in far}
        host = (self.headers.get("Host") or "").lower()
        if host not in ok_hosts and host.split(":")[0] not in far:
            self.send(403, {"error": "forbidden host"})
            return True
        if post:
            origin = self.headers.get("Origin")
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            panel = self.headers.get("X-Locanda-Panel") == "1" and not vps   # the Premiere panel (UXP sends its own Origin); a custom header needs a CORS preflight in a browser; never through the VPS (194)
            upload = ctype == "application/octet-stream" and self.headers.get("X-Locanda-Upload") == "1" and self.path.startswith("/api/upload?")
            if (ctype != "application/json" and not upload) or (origin and not panel and origin.rstrip("/").lower() not in ok_origins):
                self.send(403, {"error": "forbidden origin"})
                return True
        return False

    def is_remote(self):
        """A page opened from the phone (through tailscale serve), not the window on this PC.
        patch 193: with «دخول المونتيرز» on, anything but the owner's window / the panel / a program on this PC (editor_access.classify)."""
        if EA.guarded():                # 193b: on, or off but armed (remote = owner sessions only)
            return EA.classify(self) != "local"
        far = remote_hosts()
        host = (self.headers.get("Host") or "").lower().split(":")[0]
        origin = (self.headers.get("Origin") or "").lower().rstrip("/")
        return (host in far or origin in {f"https://{h}" for h in far} or bool(self.headers.get("Tailscale-User-Login"))
                or bool(self.headers.get("X-Forwarded-For")))

    def upload(self, q):
        """POST /api/upload?kind=..&name=.. with the raw file as the body (the phone's file picker): streamed to
        <root>/_from_phone/<date>/<name>, and the answer is the same {"path"} /api/pick gives."""
        if q.get("id"):
            return self.upload_chunk(q)
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", os.path.basename((q.get("name") or ["file"])[0]).strip())[-120:] or "file"
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            return self.send(400, {"error": "الملف فاضي"})
        d = upload_dir()
        if shutil.disk_usage(d).free < n + 500 * 1024 ** 2:
            self.close_connection = True
            return self.send(507, {"error": f"مفيش مساحة كفاية على الكمبيوتر للملف ده ({n / 1e9:.1f} GB): فضّي مكان الأول"})
        dst = os.path.join(d, name)
        if os.path.exists(dst):
            base, ext = os.path.splitext(dst)
            dst = f"{base}_{time.strftime('%H%M%S')}{ext}"
        part = dst + ".part"
        left = n
        try:
            with open(part, "wb") as f:
                while left > 0:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        break
                    f.write(chunk)
                    left -= len(chunk)
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError, TimeoutError):
            left = left or 1
        if left > 0:
            try:
                os.remove(part)    # our own half-written upload (the connection dropped)
            except OSError:
                pass
            self.close_connection = True
            return self.send(400, {"error": "الرفع اتقطع: جرّب تاني"})
        os.replace(part, dst)
        PICKED.add(os.path.normcase(os.path.abspath(dst)))
        print(f"phone upload: {dst} ({n / 1e6:.1f} MB)", flush=True)
        return self.send(200, {"path": dst})

    def upload_chunk(self, q):
        """patch 165: the phone sends a big video in 8 MB pieces (POST /api/upload?id=..&name=..&offset=..&total=..). A dropped
        piece (screen off, weak signal) is sent again from where the PC has it: offset != what is on disk -> 409 {"have"}. The id is
        made from the file's name / size / date on the phone, so picking the same file again after a reload continues it too."""
        uid = re.sub(r"[^A-Za-z0-9_-]", "", (q.get("id") or [""])[0])[:48]
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", os.path.basename((q.get("name") or ["file"])[0]).strip())[-120:] or "file"
        try:
            offset, total = int((q.get("offset") or ["0"])[0]), int((q.get("total") or ["0"])[0])
        except ValueError:
            return self.send(400, {"error": "offset / total"})
        n = int(self.headers.get("Content-Length") or 0)
        if not uid or total <= 0 or n <= 0 or offset + n > total:
            self.close_connection = True
            return self.send(400, {"error": "طلب رفع مش مظبوط"})
        d = upload_dir()
        part = os.path.join(d, f".{uid}.part")
        have = os.path.getsize(part) if os.path.exists(part) else 0
        if offset != have:
            self.close_connection = True          # the body is not read: this connection cannot carry another request
            return self.send(409, {"have": have})
        if offset == 0:
            if shutil.disk_usage(d).free < total + 500 * 1024 ** 2:
                self.close_connection = True
                return self.send(507, {"error": f"مفيش مساحة كفاية على الكمبيوتر للملف ده ({total / 1e9:.1f} GB): فضّي مكان الأول"})
            for old in os.listdir(d):             # pieces of uploads nobody finished, 2+ days old
                fp = os.path.join(d, old)
                if old.endswith(".part") and old.startswith(".") and time.time() - os.path.getmtime(fp) > 2 * 86400:
                    try:
                        os.remove(fp)
                    except OSError:
                        pass
        left = n
        try:
            with open(part, "ab") as f:
                while left > 0:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        break
                    f.write(chunk)
                    left -= len(chunk)
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError, TimeoutError):
            left = left or 1
        have = os.path.getsize(part)
        if left > 0:                              # what arrived stays: the phone continues from "have"
            self.close_connection = True
            return self.send(400, {"error": "الحتة اتقطعت", "have": have})
        if have < total:
            return self.send(200, {"have": have})
        dst = os.path.join(d, name)
        if os.path.exists(dst):
            base, ext = os.path.splitext(dst)
            dst = f"{base}_{time.strftime('%H%M%S')}{ext}"
        os.replace(part, dst)
        PICKED.add(os.path.normcase(os.path.abspath(dst)))
        print(f"phone upload (pieces): {dst} ({total / 1e6:.1f} MB)", flush=True)
        return self.send(200, {"path": dst, "have": total})

    def locked(self, path):
        if path.startswith("/api/") and not path.startswith(("/api/auth/", "/api/ping", "/api/update/")) and not signed_in():
            self.send(401, {"error": "سجّل دخول الأول", "login": True})
            return True
        return False

    def _get(self):
        if self.refused():
            return
        u = urllib.parse.urlparse(self.path)
        if u.path == "/api/auth/status":
            return self.send(200, {"ok": signed_in(), "owner": OWNER, "email": AUTH.get("email"), "expires": AUTH.get("expires"), "why": AUTH.get("why", "")})
        if self.locked(u.path) or (u.path in ("/media", "/client-media", "/local-image") and not signed_in()):
            return
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        try:
            if u.path in ("/", "/index.html"):
                return self.file(os.path.join(APP, "index.html"))
            if u.path.startswith("/fonts/"):
                n = os.path.basename(u.path)
                return self.file(next((os.path.join(d, n) for d in FONTS if os.path.isfile(os.path.join(d, n))), ""))
            if u.path.startswith("/brand/"):
                return self.file(os.path.join(BRAND, os.path.basename(u.path)))
            if u.path == "/api/update/check":      # a newer release on GitHub? (cached 6 h; ?force=1 asks again)
                import updater
                if q.get("force") or not _UPD["v"] or time.time() - _UPD["t"] > 6 * 3600:
                    _UPD["v"], _UPD["t"] = updater.check(), time.time()
                # patch 177: only GitHub's answer is cached. "current" is read again every time: after an update the cached
                # "0.9.63 -> 0.9.67, newer" kept the bar up on a PC that already had 0.9.67 (settings said 0.9.67), and every click
                # closed the app for nothing
                v = dict(_UPD["v"])
                v["current"] = updater.current()
                v["newer"] = bool(v.get("latest")) and updater.vt(v["latest"]) > updater.vt(v["current"])
                if v["newer"] and not q.get("force") and v.get("latest") == updater.skipped():
                    v["newer"] = False                     # the user went back from this version: don't push it again
                pv = updater.previous()
                v["prev"] = pv["from"] if pv else None     # «ارجع للنسخة اللي قبلها» in the settings
                v["last"] = updater.last_result()          # the last update's result, shown once after the app reopens
                v["fetch"] = updater.read_progress()       # a download already running (the bar picks it up after a reload)
                return self.send(200, v)
            if u.path == "/api/model":              # patch 180
                return self.send(200, model_view())
            if u.path == "/api/health":             # patch 181: «قبل ما تبدأ»
                return self.send(200, health_view(bool(q.get("force"))))
            if u.path == "/api/update/progress":
                import updater
                return self.send(200, updater.read_progress())
            if u.path == "/api/settings":
                import updater
                st = settings()
                ea = EA.public_conf()            # patch 193: «دخول المونتيرز» (its own file, never app_settings.json)
                if not self.is_remote():   # patch 194: the VPS link (edit.locandaprod.com) when it is set, else the Tailscale one
                    ea["editor_url"] = ea.get("editor_vps_url") or tailscale_cached().get("url") or ""
                return self.send(200, {**st, "root": L.root(required=False) or "", "version": updater.current(), "prev": (updater.previous() or {}).get("from"), "owner": OWNER,
                                       "email": AUTH.get("email"), "expires": AUTH.get("expires"), "log": os.path.join(APP, "app.log"), **ea})
            if u.path == "/api/questions":         # Claude's open questions for this reel (03_plan/questions.json)
                qf = os.path.join(reel_path(q["c"], q["r"]), "03_plan", "questions.json")
                try:
                    qs = load(qf)
                    qs["mtime"] = os.path.getmtime(qf)
                except Exception:  # noqa: BLE001  (none yet, or Claude is writing it)
                    qs = None
                return self.send(200, {"questions": qs})
            if u.path == "/api/ping":
                if not EA.no_keepalive():       # patch 193: an editor's page never keeps the app alive after Ziad closed his window
                    LAST_PING[0] = time.time()
                # page: index.html's time, so an open window knows its own page is older than the file (F5 does nothing in the native window)
                # app: lets a 2nd launch / the scripts tell this app from another program on the same port (patch 159)
                # owner_boot (patch 193): this server knows /owner (a 2nd launch opens its window through it)
                return self.send(200, {"ok": True, "app": "locanda-reels", "stale": code_mtime() > START_MT + 1,
                                       "page": os.path.getmtime(os.path.join(APP, "index.html")), "owner_boot": True})
            if u.path == "/api/editor/reels":       # patch 193: «ريلزي», the reels assigned to the signed-in remote editor
                a = EA.actor() if EA.is_editor() else None
                out = []
                for c_, r_, rec in EA.editor_reels(a["email"]) if a else []:
                    try:
                        ri = reel_info(c_, r_)
                        hj = (EA.holder(reel_path(c_, r_)) or {}).get("job") or {}
                    except Exception:  # noqa: BLE001  (a renamed / broken reel skips only itself)
                        continue
                    out.append({"client": c_, "reel": r_, "title": ri["title"], "stage": ri["stage"], "label": ri["label"], "job": ri["job"],
                                "note": hj.get("note") or "", "since": rec.get("since"), "has_raw": ri["has_raw"], "video": (ri["videos"] or [""])[0]})
                return self.send(200, {"reels": out, "name": a["name"] if a else ""})
            if u.path == "/api/premiere/status":   # is the Premiere panel open? (the reel page shows the Premiere buttons then)
                st = {"panel": time.time() - PANEL["last"] < 15, "v": PANEL["v"], "queued": len(PANEL["queue"]),
                      "mode": bool(settings().get("premiere_mode"))}
                if q.get("c") and q.get("r"):     # patch 183: this reel's Premiere project (exists / older than the last build / being made)
                    try:
                        st["reel"] = reel_prproj(reel_path(q["c"], q["r"]))
                    except Exception:  # noqa: BLE001
                        st["reel"] = None
                return self.send(200, st)
            if u.path == "/api/premiere/next":     # the panel polls every 1.5 s: hand it the next request
                PANEL["last"] = LAST_PING[0] = time.time()
                PANEL["v"] = str(q.get("v", ""))[:20]   # the panel's version (1.1.0+ knows the "run" action of the live bridge)
                with PANEL_LOCK:
                    PANEL["queue"] = [j for j in PANEL["queue"] if time.time() - j.get("t", time.time()) < 300]   # patch 183
                    job = PANEL["queue"].pop(0) if PANEL["queue"] else None
                    PANEL["busy"] = time.time() + 600 if job else 0.0   # until its result comes back (10 min at most)
                return self.send(200, {"job": job})
            if u.path == "/api/premiere/result":
                return self.send(200, {"result": PANEL["results"].get(q.get("id", ""))})
            if u.path == "/api/premiere/reels":    # reels with a Premiere export ready (the panel's import list)
                out = []
                for c in L.clients():
                    for r in L.reels(c):
                        pkg = premiere_pkg(c, r)
                        if pkg:
                            out.append({"c": c, "r": r, **pkg})
                out.sort(key=lambda x: x.get("mtime", 0), reverse=True)
                return self.send(200, {"reels": out[:40], "clients": L.clients()})
            if u.path == "/api/state":
                if not L.root(required=False) or not os.path.isdir(L.root(required=False)):
                    # first start on a new PC: the app asks where the clients and reels live
                    return self.send(200, {"no_root": True, "root": "", "clients": [],
                                           "suggest": os.path.join(os.path.dirname(SKILL), "AI EDIT")})
                cl = []
                for c in L.clients():     # one broken client.json / meta.json must not blank the home page for every client
                    ent = {"name": c, "colors": [], "reels": []}
                    try:              # patch 192b: «الأحدث / الأقدم» sort of the clients on the home page (folder creation time)
                        ent["created"] = int(os.path.getctime(os.path.join(L.root(), c)))
                    except OSError:
                        ent["created"] = 0
                    try:
                        cj = os.path.join(L.root(), c, "client.json")
                        colors = (load(cj).get("colors") or {}) if os.path.exists(cj) else {}
                        ent["colors"] = [colors.get(k) for k in ("bg1", "accent", "ink") if colors.get(k)]
                    except Exception as e:  # noqa: BLE001
                        ent["error"] = f"client.json: {e}"[:300]
                    try:
                        for r in L.reels(c):
                            try:
                                ent["reels"].append(reel_info(c, r))
                            except Exception as e:  # noqa: BLE001
                                ent["reels"].append({"client": c, "reel": r, "stage": "new", "label": "ملف بايظ", "chat": "", "title": r,
                                                     "videos": [], "job": None, "vstamp": {}, "has_raw": False, "error": str(e)[:300]})
                    except Exception as e:  # noqa: BLE001
                        ent["error"] = str(e)[:300]
                    cl.append(ent)
                return self.send(200, {"root": L.root(), "clients": cl})
            if u.path == "/api/client":
                d = cdir(q["c"])
                return self.send(200, {"path": d, "client": load(os.path.join(d, "client.json")) if os.path.exists(os.path.join(d, "client.json")) else {},
                                       "style": load(os.path.join(d, "style.json")) if os.path.exists(os.path.join(d, "style.json")) else {},
                                       "notes": read(os.path.join(d, "notes.md"))})
            if u.path == "/api/reel":
                d = reel_info(q["c"], q["r"], full=True)
                return self.send(200, EA.redact_reel(d) if EA.is_editor() else d)     # patch 193
            if u.path == "/api/grade":
                p = reel_path(q["c"], q["r"])
                P = proj_paths(p)
                src = GR.source(P)
                return self.send(200, {"grade": GR.read_grade(P) or {"preset": "none"}, "dur": GR.duration_of(src),
                                       "presets": [[k, GR.PRESET_AR[k]] for k in GR.PRESETS],
                                       "graded": os.path.exists(os.path.join(P["build"], "talk_graded.mp4")),
                                       "from_cut": os.path.exists(os.path.join(P["build"], "talk_cut.mp4"))})
            if u.path == "/api/grade/auto":
                g, m = GR.auto_grade(proj_paths(reel_path(q["c"], q["r"])))
                return self.send(200, {"grade": g, "measured": m})
            if u.path == "/api/grade/still":
                P = proj_paths(reel_path(q["c"], q["r"]))
                g = None if q.get("mode") == "before" else (json.loads(q["g"]) if q.get("g") else GR.read_grade(P))
                d = os.path.join(P["build"], "grade")
                os.makedirs(d, exist_ok=True)
                import tempfile
                fd, out = tempfile.mkstemp(dir=d, prefix=f"_live_{q.get('mode', 'after')}_", suffix=".jpg")
                os.close(fd)
                try:      # one file per request: the old name hash(t) let parallel requests delete each other's still
                    GR.still(GR.source(P), float(q.get("t", 1)), out, g, 420)
                    with open(out, "rb") as f:
                        data = f.read()
                finally:
                    try:
                        os.remove(out)
                    except OSError:
                        pass
                return self.send(200, data, "image/jpeg")
            if u.path == "/api/chat":
                p = reel_path(q["c"], q["r"])
                out = CH.events(p, int(q.get("since", 0) or 0))
                out["session"] = CH.session_id(p)
                return self.send(200, out)
            if u.path == "/api/chat/models":
                ri = reel_info(q["c"], q["r"])
                return self.send(200, {"models": [[i, n, d] for i, n, d in CH.models()], "efforts": [[i, n] for i, n in CH.efforts()],
                                       "recommended": CH.recommended(ri["stage"]), "stage": ri["label"],
                                       "engine": CH.ENGINE, "engine_name": CH.engine_name()})
            if u.path == "/api/chat/auth":
                return self.send(200, EA.redact_chat_auth(chat_auth()) if EA.is_editor() else chat_auth())    # patch 193: never Ziad's AI account
            if u.path == "/api/storyboard":
                return self.send(200, storyboard_info(reel_path(q["c"], q["r"])))
            if u.path == "/api/scenes":
                return self.send(200, scenes_info(reel_path(q["c"], q["r"])))
            if u.path == "/api/job":
                return self.send(200, job_view(q["id"]))
            if u.path == "/api/now":                # patch 183: «الشغّال دلوقتي»: chats working now + jobs running / waiting
                chats = []
                for p_, t0 in CH.list_running():
                    last = ""
                    try:
                        with open(os.path.join(p_, "00_logs", "chat.jsonl"), "rb") as fh:
                            fh.seek(max(0, os.path.getsize(fh.name) - 6000))
                            for ln in reversed(fh.read().decode("utf-8", "replace").splitlines()):
                                try:
                                    ev = json.loads(ln)
                                except ValueError:
                                    continue
                                if ev.get("text"):
                                    last = f"{ev.get('t', '')} {ev['text']}"[:220]
                                    break
                    except OSError:
                        pass
                    chats.append({"client": os.path.basename(os.path.dirname(os.path.dirname(p_))), "reel": os.path.basename(p_),
                                  "secs": int(time.time() - t0), "last": last, "engine": CH.ENGINE})
                jobs = [job_view(i, tail=False) | {"folder": j["folder"]} for i, j in sorted(list(Q.jobs.items()), key=lambda kv: kv[1]["queued"])
                        if j["state"] in ("queued", "running")]
                return self.send(200, {"chats": chats, "jobs": jobs})
            if u.path == "/api/queue":
                return self.send(200, {"jobs": [job_view(i, tail=False) | {"folder": j["folder"]} for i, j in
                                                 sorted(list(Q.jobs.items()), key=lambda kv: -kv[1]["queued"])][:60]})
            if u.path == "/api/templates":
                return self.send(200, {"templates": FT.templates(cdir(q["c"]))})
            if u.path == "/api/refs":
                cd = cdir(q["c"])
                return self.send(200, FT.refs(cd) | {"job": Q.active(cd)})
            if u.path == "/api/client/direction":     # patch 173: the client's direction card (read-only)
                return self.send(200, CD.direction(cdir(q["c"])))
            if u.path == "/api/frameio":          # the client's Frame.io review notes (links, counts, the grouped report, API state)
                return self.send(200, frameio_info(cdir(q["c"])))
            if u.path == "/api/reel/cuts":          # patch 187: the cuts plan (takes / reels) of a reel
                p = reel_path(q["c"], q["r"])
                return self.send(200, {"plan": CU.read(p), "view": cuts_view(p)})
            if u.path == "/api/reel/vision":
                p_ = reel_path(q["c"], q["r"])
                return self.send(200, {"text": vision_read(p_), "ideas": vision_ideas_read(p_), "sources": vision_sources(p_)})
            if u.path == "/api/wachat":          # the client's WhatsApp chat of a reel (or of the new-reel form: ?token=)
                return self.send(200, wa_view(*wa_where(q)))
            if u.path == "/api/wachat/media":    # a voice note / photo / video of that chat (the form's chat has no reel yet)
                _, d, _ = wa_where(q)
                f = os.path.normpath(os.path.join(d, q["f"]))
                if not inside(d, f):
                    return self.send(403, {"error": "outside the chat"})
                return self.file(f)
            if u.path == "/client-media":
                cd = cdir(q["c"])
                f = os.path.normpath(os.path.join(cd, q["f"]))
                if not inside(cd, f):
                    return self.send(403, {"error": "outside the client"})
                return self.file(f)
            if u.path == "/api/rules":
                return self.send(200, {"text": read(RULES)})
            if u.path == "/api/lessons":
                return self.send(200, {"text": read(LESSONS)})
            if u.path == "/api/client/brandfiles":
                return self.send(200, {"files": brand_files(q["c"]), "folder": brand_dir(q["c"])})
            if u.path == "/api/presets":
                st = os.path.join(SKILL, "styles")
                out = {}
                for f in sorted(os.listdir(st)):
                    if f.endswith(".json"):
                        j = load(os.path.join(st, f))
                        out[f[:-5]] = {"title": j.get("_title", f[:-5]), "desc": j.get("_desc", j.get("_about", "")),
                                       "when": j.get("_when", ""), "about": j.get("_about", "")}
                return self.send(200, out)
            if u.path == "/local-image":
                f = q.get("path", "")
                if os.path.splitext(f)[1].lower() not in (".png", ".svg", ".jpg", ".jpeg", ".webp"):
                    return self.send(403, {"error": "images only"})
                # the workspace, the program folder, or a file Ziad himself picked in the app (the new-client logo preview); never any image on the disk
                ok = (L.root(required=False) and inside(L.root(required=False), f)) or inside(SKILL, f) or                     os.path.normcase(os.path.abspath(f)) in PICKED
                if not ok:
                    return self.send(403, {"error": "outside the workspace"})
                return self.file(f, sandbox=True)
            if u.path == "/api/ba":              # patch 149: the reel's Before/After (BA Studio) for the tab 7 card
                return self.send(200, BA.status(reel_path(q["c"], q["r"]), _name(q["c"]), _name(q["r"]), settings()))
            if u.path == "/api/ba/video":
                f = BA.video_path(reel_path(q["c"], q["r"]), _name(q["c"]), _name(q["r"]), settings())
                return self.file(f or "")
            if u.path == "/media":
                p = reel_path(q["c"], q["r"])
                f = os.path.normpath(os.path.join(p, q["f"]))
                if not inside(p, f):
                    return self.send(403, {"error": "outside the reel"})
                rel = q["f"].replace("\\", "/")
                if not os.path.exists(f) and rel.startswith("06_render/"):      # patch 164: the hub has only the tiny copy
                    f = FT.render_file(p, rel[len("06_render/"):])
                # patch 193: a page / svg a chat wrote into the reel never runs as this app's own origin (for everyone)
                return self.file(f, sandbox=f.lower().endswith((".html", ".htm", ".svg", ".xhtml")))
            return self.send(404, {"error": "not found"})
        except EA.Denied as e:      # patch 193: an editor's request refused inside a route
            self._why = e.why
            return self.send(e.code, {"error": e.msg, "editor": True})
        except (Exception, SystemExit) as e:  # noqa: BLE001  (locanda's die() raises SystemExit)
            return self.send(400, {"error": EA.safe_error(str(e).replace("ERROR: ", ""))})   # 193b: no local path to an editor

    def _post(self):
        if self.refused(post=True):
            return
        u = urllib.parse.urlparse(self.path)
        if u.path == "/api/auth/login":
            try:
                b = self.body()
                AUTH.update(AU.login(b.get("email", ""), b.get("password", "")), checked=True)
                return self.send(200, {"ok": True})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/auth/logout":
            AU.logout()
            AUTH.update(ok=OWNER, email=None, checked=True)
            return self.send(200, {"ok": True})
        if self.locked(u.path):
            return
        if u.path == "/api/upload":
            try:
                return self.upload(urllib.parse.parse_qs(u.query))
            except Exception as e:  # noqa: BLE001
                return self.send(500, {"error": str(e)})
        try:
            b = self.body()
            team_activity(u.path, b)            # patch 166: who did what (never raises)
            if u.path == "/api/phone":          # patch 133: phone access through Tailscale (on / off / state), from this PC only
                if b.get("on") is not None and self.is_remote():
                    raise ValueError("تشغيل / قفل الوصول من الموبايل بيتعمل من الكمبيوتر")
                if b.get("on") is True:
                    return self.send(200, phone_on(self.server.server_address[1]))
                if b.get("on") is False:
                    return self.send(200, phone_off())
                return self.send(200, {**tailscale_state(), "remote": self.is_remote()})
            if u.path == "/api/team":           # patch 164: team sync (state / on / off / join / accept / share / pull), from this PC only
                if b.get("op") and self.is_remote():
                    raise ValueError("إعدادات التيم بتتعمل من الكمبيوتر")
                return self.send(200, team_op(b) if b.get("op") else team_state())
            if u.path == "/api/admin":          # patch 166: the owner's control dashboard (people, accounts, client access), this PC only
                if not OWNER or self.is_remote():
                    raise ValueError("لوحة التحكم على جهاز Locanda بس")
                import admin
                root = L.root(required=False)
                if b.get("op") == "requests":           # patch 166b: editors ask, Locanda approves
                    return self.send(200, {"requests": admin.requests(root, L.clients()) if root else [],
                                           "offers": admin.offers(TEAM["st"], root) if root else []})    # 167: editors' new clients
                if b.get("op") == "offer":              # patch 167: an editor's new client whose name is taken here
                    if not (TEAM["st"] and TEAM["st"].running()):
                        raise ValueError("شغّل التيم الأول (الإعدادات > التيم)")
                    name = admin.offer_decide(TEAM["st"], root, b["id"], b["dev"], b.get("label") or "", b.get("do") or "keep")
                    if b.get("do") in ("merge", "take"):
                        team_log(os.path.join(root, name), "", "client_from_editor", b.get("who") or "")
                    return self.send(200, {"ok": True, "client": name})
                if b.get("op") in ("editable", "editable_set"):     # patch 167: the hub's editable copy of editors' reels
                    if not (TEAM["st"] and TEAM["st"].running() and team_cfg()["role"] == "hub"):
                        return self.send(200, {"off": True})
                    if b.get("op") == "editable_set":
                        e = team_cfg()["edit"]
                        e.update({k: b[k] for k in ("mode", "days", "multi") if k in b})
                        e = {"mode": e["mode"] if e["mode"] in TM.EDIT_MODES else "off",
                             "days": max(1, min(3650, int(e["days"] or 60))), "multi": bool(e["multi"])}
                        team_save(edit=e)
                        admin.editable_apply(TEAM["st"], root, e)
                    return self.send(200, admin.editable_state(TEAM["st"], root, team_cfg()["edit"]))
                if b.get("op") == "approve":
                    c_, r_ = _name(b["client"]), _name(b["reel"])
                    res = admin.approve(TEAM["st"], root, c_, r_, b.get("kind") or "light", b.get("dev"))
                    team_log(os.path.join(root, c_), r_, "approve_" + res["kind"], b.get("who") or "")
                    return self.send(200, res)
                if b.get("op") == "dismiss":
                    admin.dismiss(root, _name(b["client"]), _name(b["reel"]), b.get("dev") or "", int(b.get("t") or 0))
                    return self.send(200, {"ok": True})
                if b.get("op") == "light":              # Locanda wants an editor's reel's light copy (the board) here
                    return self.send(200, {"ok": True, "light": TM.hub_light(TEAM["st"], _name(b["client"]), _name(b["reel"]), on=bool(b.get("on", True)))})
                if b.get("op") == "reels":
                    rs = admin.reels_board(TEAM["st"], root, L.clients()) if root else []
                    for x in rs:                        # patch 172: the client status per reel
                        x["cstat"] = _try(lambda x=x: DL.status(os.path.join(root, x["client"], "reels", x["reel"])))
                    return self.send(200, {"reels": rs})
                if b.get("op") == "job_people" and b.get("mode") == "local":    # patch 193: «على جهازي» = the team's editors, no sync
                    return self.send(200, {"people": admin.job_people_local(), "sent": admin.jobs_sent(root, L.clients()) if root else [],
                                           "clients": L.clients() if root else [], "sync": bool(TEAM["st"] and TEAM["st"].running()),
                                           "editor_access": EA.enabled()})
                if b.get("op") == "job_people":         # patch 178: who a video can go to + the videos sent lately
                    return self.send(200, {"people": admin.job_people(TEAM["st"]) if TEAM["st"] and TEAM["st"].running() else [],
                                           "sent": admin.jobs_sent(root, L.clients()) if root else [], "clients": L.clients() if root else [],
                                           "sync": bool(TEAM["st"] and TEAM["st"].running())})
                if b.get("op") == "job" and b.get("mode") == "local":
                    return self.send(200, assign_local(root, b))
                if b.get("op") == "job_end":            # patch 193: take a «على جهازي» reel back from the remote editor
                    c_, r_ = _name(b["client"]), _name(b["reel"])
                    reel_path(c_, r_)
                    old = EA.unassign(root, c_, r_)
                    rec = admin.job_end_local(root, c_, r_)
                    team_log(os.path.join(root, c_), r_, "job_end", (old or {}).get("name") or "")
                    return self.send(200, {"ok": True, "holder": rec})
                if b.get("op") == "job":                # patch 178: a video (new reel) or an existing reel -> one editor
                    c_ = _name(b["client"])
                    vids = [str(v) for v in (b.get("videos") or []) if v]
                    for v in vids:
                        if not os.path.isfile(v):
                            raise ValueError(f"الملف مش موجود: {v}")
                    if not (TEAM["st"] and TEAM["st"].running()):
                        raise ValueError("شغّل التيم الأول (الإعدادات > التيم)")
                    if not admin._device_of(TEAM["st"], admin.A.norm(b.get("email") or "")):
                        raise ValueError("الشخص ده لسه ما اتصلش بالتيم من جهازه")
                    r_ = _name(b["reel"]) if b.get("reel") else ""
                    made = False
                    if not r_:
                        if not vids:
                            raise ValueError("اختار الفيديو اللي هيتبعت")
                        title = (b.get("title") or os.path.splitext(os.path.basename(vids[0]))[0]).strip()
                        r_ = os.path.basename(L.cmd_new_reel(argparse.Namespace(client=c_, title=title, video=[], move=False)))
                        made = True
                    rp = reel_path(c_, r_)
                    try:
                        rec = admin.job_send(TEAM["st"], root, c_, r_, b.get("email") or "", b.get("note") or "", vids, bool(b.get("move")))
                    except Exception:
                        if made:                        # a failed send must not leave an empty reel behind
                            shutil.rmtree(rp, ignore_errors=True)
                        raise
                    if str(b.get("vision") or "").strip():
                        vision_write(rp, b["vision"])
                    if made:
                        team_mark(rp, "new")
                    team_log(os.path.join(root, c_), r_, "job", f"لـ {rec['name']}" + (f": {rec['job']['note']}" if rec["job"]["note"] else ""))
                    return self.send(200, {"ok": True, "reel": r_, "holder": rec})
                if b.get("op") == "handoff":
                    rec = admin.handoff(TEAM["st"], root, _name(b["client"]), _name(b["reel"]), b.get("email") or "")
                    team_log(os.path.join(root, _name(b["client"])), _name(b["reel"]), "handoff", rec.get("name"))
                    return self.send(200, {"ok": True, "holder": rec})
                if b.get("op") == "activity":
                    if not root:
                        raise ValueError("اختار مكان الشغل الأول")
                    return self.send(200, admin.activity(TEAM["st"], root, L.clients(), b.get("who") or "", b.get("client") or "",
                                                         b.get("reel") or "", b.get("kind") or "", int(b.get("days") or 31)))
                if b.get("op"):
                    return self.send(200, admin.op(TEAM["st"], L.root(), b))
                return self.send(200, admin.overview(TEAM["st"], L.clients() if root else [], force=bool(b.get("force")), root=root))
            if u.path == "/api/upload/have":     # patch 165: how much of a piece-by-piece phone upload the PC already has
                uid = re.sub(r"[^A-Za-z0-9_-]", "", str(b.get("id") or ""))[:48]
                part = os.path.join(upload_dir(), f".{uid}.part")
                return self.send(200, {"have": os.path.getsize(part) if uid and os.path.exists(part) else 0})
            if u.path == "/api/deliver":        # patches 169-170: {c, r} = state; {c, r, go, file, project_id | new_name, upload} = send it
                p = reel_path(b["c"], b["r"])
                if b.get("go"):
                    DL.send_start(p, str(b.get("file") or ""), b.get("project_id") or "", b.get("new_name") or "", by=me_name(),
                                  upload=b.get("upload", True) is not False)
                out = DL.send_state(p)
                if b.get("fio", True):
                    out["fio"] = fio_up_state(b["c"], b["r"])
                    if b.get("file"):
                        out["why_not"] = DL.check_send(p, str(b["file"]))
                return self.send(200, out)
            if u.path == "/api/deliver/message":     # patch 170: the ready WhatsApp text of a send (n) or the newest one
                p = reel_path(b["c"], b["r"])
                snd = next((x for x in DL.sends(p) if b.get("n") and x.get("n") == b.get("n")), None)
                return self.send(200, DL.message(p, snd))
            if u.path == "/api/client_status":       # patch 172: «العميل وافق» / «اتنشر» (undo: true takes it back)
                return self.send(200, DL.mark(reel_path(b["c"], b["r"]), str(b.get("what") or ""), by=me_name(), undo=bool(b.get("undo"))))
            if u.path == "/api/inbox/take":          # patch 171: the watcher's finds -> the client-changes draft (ids: null = every new one)
                p = reel_path(b["c"], b["r"])
                cc = os.path.join(p, "03_plan", "client_changes.json")
                items = load(cc) if os.path.exists(cc) else []
                items, added = FW.take(p, b.get("ids"), items)
                items = save_client_changes(p, items)
                return self.send(200, {"ok": True, "added": added, "items": items, "inbox": FW.view(p)})
            if u.path == "/api/inbox/poll":          # patch 171: «شوف دلوقتي»: read this reel's Frame.io comments now (GET only)
                if not fio_logged_in():
                    raise ValueError("البرنامج مش متوصل بحساب Frame.io على الجهاز ده")
                p = reel_path(b["c"], b["r"])
                new = FW.poll_reel(p)
                return self.send(200, {"new": len(new), "inbox": FW.view(p), "cstat": DL.status(p)})
            if u.path == "/api/client/delivery":     # patch 170: the client's message settings (client.json "delivery")
                d = cdir(b["c"])
                cj = load(os.path.join(d, "client.json")) if os.path.exists(os.path.join(d, "client.json")) else {}
                dv = {k: str(v).strip()[:3000] for k, v in (b.get("delivery") or {}).items()
                      if k in ("display", "greeting", "tone", "template", "phone") and str(v or "").strip()}
                if dv:
                    cj["delivery"] = dv
                else:
                    cj.pop("delivery", None)
                save(cj, os.path.join(d, "client.json"))
                return self.send(200, {"ok": True, "delivery": dv})
            if u.path == "/api/frameio/up":     # patch 165, tab 7: {c, r} = state; {c, r, go: true, project_id | new_name} = upload the final
                if b.get("go"):
                    fio_up_start(b["c"], b["r"], b.get("project_id") or "", b.get("new_name") or "")
                return self.send(200, fio_up_state(b["c"], b["r"]))
            if u.path == "/api/client/new":
                if not L.safe(b.get("name") or ""):
                    raise ValueError("اسم العميل مش صالح")
                d = os.path.join(L.root(), L.safe(b["name"]))
                if os.path.exists(d):
                    raise ValueError("العميل ده موجود")
                L.cmd_new_client(argparse.Namespace(name=b["name"]))
                return self.send(200, {"ok": True, "name": os.path.basename(d)})
            if u.path == "/api/client/save":
                d = cdir(b["c"])
                save(b["client"], os.path.join(d, "client.json"))
                save(b["style"], os.path.join(d, "style.json"))
                write(os.path.join(d, "notes.md"), b["notes"])
                return self.send(200, {"ok": True})
            if u.path == "/api/reel/new":
                kind = b.get("kind") if b.get("kind") in ("vo", "ai", "music") else ""
                vids = [b["video"]] if b.get("video") else []
                if isinstance(b.get("videos"), list):      # patch 165: several clips at once (the phone's home button)
                    vids = [str(v) for v in b["videos"] if v]
                for v in vids:
                    if not os.path.isfile(v):
                        raise ValueError(f"الملف مش موجود: {v}")
                audio_in = [v for v in vids if v.lower().endswith(AUDIO)]
                if audio_in and not kind:
                    kind = "vo"
                music = str(b.get("music") or "")
                if music and not os.path.isfile(music):
                    raise ValueError(f"المزيكا مش موجودة: {music}")
                if kind == "music":
                    if not str(b.get("script") or "").strip():
                        raise ValueError("اكتب الكلام اللي هيظهر في الريل")
                    vids = []
                elif kind and not vids:
                    raise ValueError("اختار ملف الصوت أو الفيديو")
                title = (b.get("title") or (os.path.splitext(os.path.basename(vids[0]))[0] if vids else "")).strip()
                if not title and kind == "music":
                    title = "موشن على مزيكا"
                if not title:
                    raise ValueError("اكتب اسم الريل أو اختار فيديو")
                plain = [v for v in vids if v not in audio_in]
                p = L.cmd_new_reel(argparse.Namespace(client=_name(b["client"]), title=title, video=plain, move=bool(b.get("move") and plain)))
                try:      # a failed voice-over clip / music copy left a half-made reel behind
                    for a_ in audio_in:          # a voice-over file -> a black clip that carries it
                        black_clip(os.path.join(p, "01_raw", os.path.splitext(os.path.basename(a_))[0] + "_vo.mp4"), audio=a_)
                    if kind == "music":
                        secs = float(b.get("seconds") or 0) or (min(90.0, media_seconds(music)) if music else 30.0)
                        black_clip(os.path.join(p, "01_raw", "music_only.mp4"), seconds=max(5.0, min(180.0, secs)))
                        write(os.path.join(p, "03_plan", "script.md"), "# الكلام اللي يظهر في الريل (من البرنامج)\n\n" + str(b["script"]).strip() + "\n")
                        if music:
                            md_ = os.path.join(p, "04_assets", "music")
                            os.makedirs(md_, exist_ok=True)
                            shutil.copy2(music, os.path.join(md_, os.path.basename(music)))
                        vids = ["music_only.mp4"]
                    if kind:
                        mp_ = os.path.join(p, "03_plan", "meta.json")
                        meta_ = load(mp_) if os.path.exists(mp_) else {}
                        meta_["kind"] = kind
                        save(meta_, mp_)
                        vids = vids or audio_in
                except Exception:
                    moved = bool(b.get("move") and plain)
                    for v in plain if moved else []:      # the raw video was MOVED in: put it back before removing the folder
                        try:
                            shutil.move(os.path.join(p, "01_raw", os.path.basename(v)), v)
                        except OSError:
                            moved = None
                    if moved is not None:
                        shutil.rmtree(p, ignore_errors=True)
                    raise
                if str(b.get("vision") or "").strip():          # Ziad's requests / imagination before work -> 03_plan/vision.md
                    vision_write(p, b["vision"])
                fio = str(b.get("frameio") or "").strip()
                if fio and FRAMEIO_URL.match(fio):              # a Frame.io link with the client's old review notes
                    try:
                        frameio_cli("link", cdir(b["client"]), fio, "--note", f"from new reel {os.path.basename(p)}")
                        if b.get("frameio_pull"):
                            frameio_pull(cdir(b["client"]), fio, f"from new reel {os.path.basename(p)}")
                    except Exception as e:  # noqa: BLE001  (a bad link must not cost the new reel)
                        print("frameio link:", repr(e), flush=True)
                if b.get("wachat"):          # the client's WhatsApp chat picked in the form -> 03_plan/client_chat (voice notes queued BEFORE the analysis)
                    try:
                        _, src_, _ = wa_where({"token": b["wachat"]})
                        if os.path.isdir(src_):
                            shutil.move(src_, WA.chat_dir(p))
                            if b.get("wachat_items"):
                                WA.save_tags(WA.chat_dir(p), b["wachat_items"])
                            WA.brief(p)
                            wa_voices(p)
                    except Exception as e:  # noqa: BLE001  (the chat must not cost the new reel)
                        print("wachat:", repr(e), flush=True)
                job = start_job(p, "analyze") if vids and b.get("analyze") else None
                if job and b.get("auto") and settings().get("auto_claude", True):
                    mp = os.path.join(p, "03_plan", "meta.json")
                    meta = load(mp) if os.path.exists(mp) else {}
                    meta["auto_claude"] = True
                    if b.get("auto") == "hold":      # patch 175: the home button: Claude waits for the brief + vision (tab 1, «خلّي كلود يبدأ»)
                        meta["auto_hold"] = time.strftime("%Y-%m-%d %H:%M")
                    save(meta, mp)
                team_mark(p, "new")
                return self.send(200, {"ok": True, "reel": os.path.basename(p), "job": job})
            if u.path in ("/api/reel/cuts", "/api/reel/cuts/approve"):      # patch 187: save the edited cuts / «تمام، كمّل»
                p = reel_path(b["c"], b["r"])
                old = CU.read(p) or {}
                if not old or old.get("children"):
                    raise ValueError("مفيش كاتات تتعدّل في الريل ده" if not old else "الريل ده اتقسم خلاص لريلز")
                plan = b["plan"]
                plan["sources"] = old["sources"]          # the video files come from the server's own plan, never from the page
                for k in ("made", "version", "repeats", "auto_skipped"):
                    plan[k] = old.get(k)
                plan = CU.validate(plan)
                if u.path.endswith("/approve"):
                    if EA.is_editor():          # patch 193: a split makes reels outside his assignment: only one reel from one source
                        kept = [r_ for r_ in plan["reels"] if CU.kept(r_)]
                        used = {x["src"] for r_ in kept for _, x in CU.kept(r_)}
                        srcs = {s["id"]: s for s in plan["sources"]}
                        if len(kept) != 1 or len(used) != 1 or not (srcs.get(next(iter(used))) or {}).get("analysed"):
                            raise EA.Denied("التقسيم لريلز بيعمله زياد", "split")
                    if (CUTS_RUN.get(p) or {}).get("state") == "running":
                        raise ValueError("بيتجهّز بالفعل")
                    CUTS_RUN[p] = {"state": "running", "msg": "بيجهّز الريلز..."}
                    threading.Thread(target=cuts_approve_bg, args=(p, plan), kwargs={"by": EA.editor_name()}, daemon=True).start()
                    return self.send(200, {"ok": True, "msg": "تمام: بيجهّز..."})
                plan["decided"] = bool(old.get("decided"))
                save(plan, os.path.join(p, "03_plan", "cuts_plan.json"))
                return self.send(200, {"ok": True})
            if u.path == "/api/reel/notes":
                p = reel_path(b["c"], b["r"])
                if EA.is_editor():              # patch 193: a note's video must be one of this reel's renders (grab_frames follows any path)
                    vids_ = set(FT.videos(p))
                    if not isinstance(b.get("notes"), list):
                        raise ValueError("notes?")
                    # 193b: general rules are Ziad's: an editor's NEW / edited note is never one, but Ziad's own rule notes keep theirs
                    nf_ = os.path.join(p, "03_plan", "app_notes.json")
                    try:
                        old_ = load(nf_) if os.path.exists(nf_) else []
                    except Exception:  # noqa: BLE001
                        old_ = []
                    key_ = lambda n: (str(n.get("t", "")), str(n.get("sec", "")), str(n.get("video", "")), str(n.get("text", "")).strip())
                    rules_ = {key_(n) for n in (old_ if isinstance(old_, list) else []) if isinstance(n, dict) and n.get("rule")}
                    for n_ in b["notes"]:
                        if not isinstance(n_, dict) or (n_.get("video") and n_["video"] not in vids_):
                            raise EA.Denied("الفيديو ده مش من نسخ الريل", "media path")
                        n_["rule"] = key_(n_) in rules_
                save_notes(p, b["notes"])
                return self.send(200, {"ok": True, "notes": load(os.path.join(p, "03_plan", "app_notes.json"))})
            if u.path == "/api/reel/client_changes":     # the client's changes after delivery (tab 7): save the draft
                return self.send(200, {"ok": True, "items": save_client_changes(reel_path(b["c"], b["r"]), b["items"])})
            if u.path == "/api/reel/client_changes/file":     # the new asset the client sent (logo, photo, music...) -> 04_assets/client_changes
                p = reel_path(b["c"], b["r"])
                up = os.path.normcase(os.path.abspath(b["path"])) if b.get("path") else ""
                got = b["path"] if up and up in PICKED else ("" if self.is_remote() else pick_file("asset"))   # patch 133: the phone uploads first
                if not got:
                    return self.send(200, {"file": ""})
                d = os.path.join(p, "04_assets", "client_changes")
                os.makedirs(d, exist_ok=True)
                name = time.strftime("%Y%m%d-%H%M%S_") + os.path.basename(got)
                shutil.copy2(got, os.path.join(d, name))
                return self.send(200, {"file": "04_assets/client_changes/" + name})
            if u.path == "/api/reel/client_changes/frameio":     # the delivered reel's Frame.io link -> its open comments in the draft
                url = str(b.get("url") or "").strip()
                p = reel_path(b["c"], b["r"])
                if url and not FRAMEIO_URL.match(url):          # f.io short share links too
                    raise ValueError("ده مش لينك Frame.io")
                if not url and not os.path.exists(os.path.join(p, "03_plan", "frameio_upload.json")):
                    raise ValueError("حط لينك Frame.io الأول (الريل ده ما اترفعش من البرنامج)")
                added, total, items = client_frameio(p, url)
                return self.send(200, {"ok": True, "added": added, "total": total, "items": items})
            if u.path == "/api/reel/client_round":       # send the draft as round N (archives the final, reopens the preview gate)
                rd, items = client_round(reel_path(b["c"], b["r"]))
                return self.send(200, {"ok": True, "round": rd, "items": items})
            if u.path == "/api/reel/variants":           # other versions of a finished reel (tab 7): sibling reels, each sent to its own chat
                made, sent = make_variants(_name(b["c"]), _name(b["r"]), b.get("items"))
                return self.send(200, {"ok": True, "made": made, "sent": sent, "family": variant_family(b["c"], b["r"])})
            if u.path == "/api/grade":
                p = reel_path(b["c"], b["r"])
                g = {k: (b["grade"].get(k) if k == "preset" or k == "lut" else float(b["grade"].get(k) or 0)) for k in ("preset",) + GR.KEYS + ("lut",)}
                g["preset"] = g["preset"] or "none"
                g["lut"] = g["lut"] or ""
                save(g, os.path.join(p, "03_plan", "grade.json"))
                if b.get("client_default"):
                    cs = os.path.join(cdir(b["c"]), "style.json")
                    st = load(cs) if os.path.exists(cs) else {}
                    st["grade"] = g
                    save(st, cs)
                return self.send(200, {"ok": True})
            if u.path == "/api/chat/send":
                p = reel_path(b["c"], b["r"])
                ri = reel_info(b["c"], b["r"])
                ed = EA.actor() if EA.is_editor() else None
                who = ed
                if ed:                          # patch 193: a remote editor gets the recommended model / effort, never his own pick
                    b["model"] = b["effort"] = "auto"
                else:
                    pol = EA.reel_policy(p)     # Ziad writing on a reel that is with a remote editor: the chat knows it is him
                    who = dict(pol["editor"], by_owner=True) if pol else None
                rec = CH.recommended(ri["stage"])
                model = b.get("model") or "auto"
                effort = b.get("effort") or "auto"
                am, ae = model == "auto", effort == "auto"
                model = rec["model"] if am else model
                effort = rec["effort"] if ae else effort
                if model not in [m[0] for m in CH.models()] or effort not in [e[0] for e in CH.efforts()]:
                    raise ValueError("موديل أو مجهود مش معروف")
                CH.send(p, cdir(b["c"]), b["text"], add_dirs=[SKILL], model=model, effort=effort, tag=ri["chat"],
                        auto_model=am, auto_effort=ae, first_line=L.paste_line(p).split("،")[0], **({"who": who} if who else {}))
                # patch 193b: an editor's message was counted by EA.check (atomically); EA.serve gives it back unless this answers 200
                if not str(b["text"]).startswith("/locanda-reel-editor") and not str(b["text"]).startswith("إجاباتي على أسئلتك"):
                    learn_log(p, "message", b["text"])
                fix_reset(p)        # patch 120: a message from Ziad starts a new round: the automatic check-fix pass is available again
                team_mark(p, "chat", b["text"])
                return self.send(200, {"ok": True})
            if u.path == "/api/chat/stop":
                CH.stop(reel_path(b["c"], b["r"]))
                return self.send(200, {"ok": True})
            if u.path == "/api/chat/login" and CH.ENGINE == "antigravity":
                # patch 147: agy signs in on its first interactive start (browser, keyring): open it in its own window
                agy = CH.find_agy()
                if not agy:
                    raise ValueError("Antigravity CLI مش متسطب: سطّبه من الإعدادات الأول")
                subprocess.Popen([agy], cwd=os.path.expanduser("~"), creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
                _AUTH["v"] = None
                return self.send(200, {"ok": True})
            if u.path == "/api/chat/install-agy":
                # patch 147: Google's official installer (antigravity.google/docs/getting-started), in a window Ziad watches
                # the installer downloads ~225 MB with its progress bar off: the window looked frozen (Ziad 2026-11-07), so say it first
                ps = ("Write-Host 'Downloading Antigravity CLI (about 225 MB). This window stays quiet until it finishes, please wait...'; "
                      "irm https://antigravity.google/cli/install.ps1 | iex; Write-Host ''; Write-Host 'Done. Close this window and press check in the app.'")
                subprocess.Popen(["powershell", "-NoExit", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                                 creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
                return self.send(200, {"ok": True})
            if u.path == "/api/chat/login":
                cli = CH.find_cli()
                if not cli:
                    raise ValueError("مش لاقي كلود على الجهاز")
                if b.get("switch"):   # change account: sign the current one out first, or login keeps it
                    subprocess.run([cli, "auth", "logout"], capture_output=True, timeout=30, creationflags=NOWIN)
                subprocess.Popen([cli, "auth", "login"], creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
                _AUTH["v"] = None   # check again after the login (an expired token still said loggedIn)
                return self.send(200, {"ok": True})
            if u.path == "/api/storyboard/feedback":
                p = reel_path(b["c"], b["r"])
                save(b["feedback"], os.path.join(p, "03_plan", "storyboard_feedback.json"))
                return self.send(200, {"ok": True})
            if u.path == "/api/scenes/feedback":
                p = reel_path(b["c"], b["r"])
                fb = dict(b["feedback"], sent_at=datetime.datetime.now().isoformat(timespec="seconds"), handled=False)
                save(fb, os.path.join(p, "03_plan", "scene_feedback.json"))
                return self.send(200, {"ok": True})
            if u.path == "/api/reel/video":
                p = reel_path(b["c"], b["r"])
                v = b["video"]
                (shutil.move if b.get("move") else shutil.copy2)(v, os.path.join(p, "01_raw", os.path.basename(v)))
                return self.send(200, {"ok": True})
            if u.path == "/api/run-script":
                return self.send(200, {"job": start_script_job(reel_path(b["c"], b["r"]), b["script"], b.get("args"))})
            if u.path == "/api/run":
                team_mark(reel_path(b["c"], b["r"]), b["action"], b.get("args") or "")
                return self.send(200, {"job": start_job(reel_path(b["c"], b["r"]), b["action"])})
            if u.path == "/api/bulk":
                ids, skipped = [], 0
                if b["action"] not in ACTIONS:
                    raise ValueError(b["action"])
                for c, r in b["reels"]:
                    try:      # one renamed / bad reel skips only itself
                        ids.append(start_job(reel_path(c, r), b["action"], f"{c} / {r}", auto=False))
                    except Exception as e:  # noqa: BLE001
                        print("bulk:", c, r, repr(e), flush=True)
                        skipped += 1
                return self.send(200, {"jobs": ids, "skipped": skipped})
            if u.path == "/api/queue/cancel":
                Q.cancel(b["id"])
                return self.send(200, {"ok": True})
            if u.path == "/api/job/retry":     # patch 140: the reel's last job again from the start (stalled -> stopped first)
                folder = Q.jobs[b["id"]]["folder"] if b.get("id") in Q.jobs else reel_path(b["c"], b["r"])
                if EA.is_editor():              # patch 193: never Q.retry (it replays the cmd of _last_job.json, which a chat can write):
                    x = Q.last(folder) or {}    # the same ACTION again, built by start_job, and only an editor's action
                    if x.get("action") not in EA.EDITOR_ACTIONS:
                        raise EA.Denied("الخطوة دي بيعملها زياد", "action")
                    act = Q.active(folder)
                    if act:
                        Q.cancel(act)
                        for _ in range(40):
                            if Q.jobs[act]["end"]:
                                break
                            time.sleep(0.25)
                    return self.send(200, {"job": start_job(folder, x["action"])})
                return self.send(200, {"job": Q.retry(folder)})
            if u.path == "/api/open-claude":
                return self.send(200, FT.open_claude(b.get("text", ""), b.get("folder", "")))
            if u.path == "/api/template/save":
                n = FT.template_save(cdir(b["c"]), reel_path(b["c"], b["r"]), b["name"])
                if b.get("default"):
                    FT.template_default(cdir(b["c"]), n)
                return self.send(200, {"ok": True, "name": n})
            if u.path == "/api/template/default":
                FT.template_default(cdir(b["c"]), b.get("name", ""))
                return self.send(200, {"ok": True})
            if u.path == "/api/template/delete":
                FT.template_delete(cdir(b["c"]), b["name"])
                return self.send(200, {"ok": True})
            if u.path == "/api/frameio/link":
                url = str(b.get("url") or "").strip()
                if not FRAMEIO_URL.match(url):
                    raise ValueError("ده مش لينك Frame.io")
                code, out = frameio_cli("link", cdir(b["c"]), url, "--note", str(b.get("note") or ""))
                if code:
                    raise RuntimeError(out[-400:])
                return self.send(200, {"ok": True})
            if u.path == "/api/frameio/pull":
                url = str(b.get("url") or "").strip()
                if not FRAMEIO_URL.match(url):
                    raise ValueError("ده مش لينك Frame.io")
                frameio_pull(cdir(b["c"]), url, str(b.get("note") or ""), refs_max=max(0, min(20, int(b.get("refs") or 0))))
                return self.send(200, {"ok": True})
            if u.path == "/api/identity/from-refs":      # the client's identity measured from its refs (Claude then proposes it)
                cd = cdir(b["c"])
                log = os.path.join(cd, "refs", "_identity", f"identity-{time.strftime('%Y%m%d-%H%M%S')}.log")
                job = Q.add(cd, "identity", [PY, os.path.join(SCRIPTS, "identity_from_refs.py"), cd], log, os.path.basename(cd))
                return self.send(200, {"job": job})
            if u.path == "/api/identity/info":
                return self.send(200, {"identity": identity_info(cdir(b["c"]))})
            if u.path == "/api/frameio/done":
                code, out = frameio_cli("done", cdir(b["c"]))
                return self.send(200, {"ok": code == 0, "out": out[-300:]})
            if u.path == "/api/reel/vision":
                vision_write(reel_path(b["c"], b["r"]), b.get("text", ""))
                return self.send(200, {"ok": True})
            if u.path == "/api/reel/vision/ideas":      # patch 175: the timed ideas on the raw video (+ a frame each)
                return self.send(200, {"ideas": vision_ideas_save(reel_path(b["c"], b["r"]), b.get("ideas") or [])})
            if u.path == "/api/reel/intake_go":         # patch 175: «خلّي كلود يبدأ»: the brief + vision are ready
                return self.send(200, intake_go(reel_path(b["c"], b["r"])))
            if u.path in ("/api/wachat/import", "/api/wachat/save", "/api/wachat/clear"):   # the client's WhatsApp chat (wa_chat.py)
                p, d, tok = wa_where(b)
                added = 0
                if u.path.endswith("/import"):
                    paths, text = [x for x in (b.get("paths") or []) if x], b.get("text") or ""
                    if str(b.get("refs") or "").strip():      # the reference-links box
                        added += WA.add_refs(d, b["refs"])
                    if paths or text.strip() or not str(b.get("refs") or "").strip():
                        added += WA.import_chat(d, paths, text)[1]
                        tmp = os.path.normcase(os.path.join(L.root(), "_from_phone"))
                        for x in paths:      # patch 175: pasted screenshots / dropped files (uploaded to _from_phone) now live in the chat: no 2nd copy
                            if os.path.normcase(os.path.abspath(x)).startswith(tmp + os.sep):
                                try:
                                    os.remove(x)
                                except OSError:
                                    pass
                elif u.path.endswith("/save"):
                    WA.save_tags(d, b.get("items") or [])
                elif os.path.isdir(d):
                    shutil.rmtree(d, ignore_errors=True)
                if p:
                    WA.brief(p)
                    wa_voices(p)
                return self.send(200, wa_view(p, d, tok) | {"added": added})
            if u.path == "/api/refs/add":
                cd = cdir(b["c"])
                FT.refs_add(cd, b["paths"])
                return self.send(200, {"job": start_refs(cd)})
            if u.path == "/api/refs/study":
                return self.send(200, {"job": start_refs(cdir(b["c"]))})
            if u.path == "/api/update/apply":
                # the updater replaces files only after this app has closed (its port is free), keeps the user's data, rolls back on
                # any error and opens the app again
                if Q.busy() or CH.any_running():
                    raise ValueError("فيه شغل شغّال (ريندر أو كلود): استنى لما يخلص وبعدين حدّث")
                import updater
                port = self.server.server_address[1]
                # patch 177: download + unpack FIRST, with the app open and a progress bar (before, the app closed and downloaded
                # 168 MB with nothing on screen); close only for the copy step, which takes seconds
                if updater.read_progress().get("stage") in ("check", "download", "extract", "ready"):
                    return self.send(200, {"ok": True, "already": True})
                updater.STOP.clear()               # patch 180: «كمّل» after «وقّف» comes here too (the .part is resumed)
                updater.progress("check")

                def _fetch_then_apply():
                    if updater.fetch() != 0 or updater.read_progress().get("stage") != "ready":
                        return                      # error / nothing newer: the bar shows it, the app stays open
                    while Q.busy() or CH.any_running():
                        time.sleep(5)               # a job started meanwhile: never close under it
                    time.sleep(2.5)                 # the bar shows "ready, closing" first
                    quit_for_updater("apply", port)
                threading.Thread(target=_fetch_then_apply, daemon=True).start()
                return self.send(200, {"ok": True})
            if u.path == "/api/health/fix":         # patch 181: install / download one missing piece in the background
                if b.get("id") == "override":
                    if not OWNER:
                        raise ValueError("ده لصاحب البرنامج بس")
                    HEALTH["override"] = True
                    return self.send(200, health_view())
                health_fix(_name(b["id"]))
                return self.send(200, health_view())
            if u.path == "/api/update/pause":       # patch 180: «وقّف» (the downloaded part is kept, «كمّل» resumes)
                import updater
                updater.STOP.set()
                return self.send(200, {"ok": True})
            if u.path == "/api/model":              # patch 180: whisper model download with pause / resume
                import model_dl
                name = b.get("name") or ""
                if name not in model_dl.MODELS:
                    raise ValueError("موديل مش معروف")
                if b.get("op") == "pause":
                    if MDL.get("name") == name and MDL.get("stop"):
                        MDL["stop"].set()
                    return self.send(200, model_view())
                if MDL.get("busy"):
                    raise ValueError("فيه موديل بيتنزّل دلوقتي: وقّفه الأول")
                stop = threading.Event()
                MDL.update(name=name, stop=stop, busy=True, err="")

                def _get():
                    try:
                        model_dl.download(name, stop)
                    except model_dl.Paused:
                        pass
                    except Exception as e:  # noqa: BLE001
                        MDL["err"] = str(e)[:300]
                    finally:
                        MDL["busy"] = False
                        HEALTH["t"] = 0.0          # patch 181: «قبل ما تبدأ» sees the model now
                threading.Thread(target=_get, daemon=True).start()
                return self.send(200, model_view())
            if u.path == "/api/update/rollback":    # patch 177: «ارجع للنسخة اللي قبلها»
                if Q.busy() or CH.any_running():
                    raise ValueError("فيه شغل شغّال (ريندر أو كلود): استنى لما يخلص")
                import updater
                if not updater.previous():
                    raise ValueError("مفيش نسخة قبلها محفوظة أرجعلها")
                port = self.server.server_address[1]
                threading.Thread(target=lambda: (time.sleep(1.5), quit_for_updater("rollback", port)), daemon=True).start()
                return self.send(200, {"ok": True})
            if u.path == "/api/premiere/open":      # patch 183: «افتح في بريمير» (makes the project first when there is none / rebuild)
                if self.is_remote():
                    raise ValueError("بريمير بيتفتح من الجهاز نفسه بس")
                return self.send(200, premiere_open(reel_path(b["c"], b["r"]), bool(b.get("rebuild"))))
            if u.path == "/api/premiere/request":   # from the reel page: ask the panel to import / sync in Premiere
                if time.time() - PANEL["last"] > 15:
                    raise ValueError("افتح بلاجن Locanda جوه بريمير الأول (Window > UXP Plugins > Locanda Reels)")
                act = b.get("action")
                if act not in ("import", "sync"):
                    raise ValueError("unknown action")
                job = {"action": act, "c": b["c"], "r": b["r"]}
                if act == "import":
                    pkg = premiere_pkg(b["c"], b["r"])
                    if not pkg:
                        raise ValueError("لسه مفيش بروجكت بريمير للريل ده: اعمل «بروجكت بريمير بس» الأول")
                    job.update(pkg)
                with PANEL_LOCK:
                    PANEL["n"] += 1
                    job["id"] = f"p{PANEL['n']}"
                    PANEL["queue"].append(job)
                return self.send(200, {"ok": True, "id": job["id"]})
            if u.path == "/api/premiere/op":        # patch 156: one named panel command (premiere_live.py), run inside the open Premiere
                import hmac
                if self.is_remote() or self.headers.get("Origin"):
                    raise ValueError("the live bridge works from this PC only")
                if not hmac.compare_digest(str(b.get("token") or ""), bridge_token()):
                    raise ValueError("bad bridge token")
                # a long command (opening a project: 40 s) keeps the panel from polling, so a job it is still running counts as alive
                if time.time() - max(PANEL["last"], PANEL.get("busy", 0.0)) > 15:
                    raise ValueError("the Locanda panel is not open in Premiere (Window > UXP Plugins > Locanda Reels)")
                if not PANEL["v"]:
                    raise ValueError("the panel installed in Premiere is older than the live bridge: reinstall premiere-panel/LocandaReels.ccx")
                op = b.get("op")
                if not isinstance(op, str) or not re.fullmatch(r"[a-z_]{2,40}", op):
                    raise ValueError("no command")
                with PANEL_LOCK:
                    PANEL["n"] += 1
                    job = {"action": "op", "id": f"p{PANEL['n']}", "op": op, "args": b.get("args") or {}, "say": str(b.get("say") or "")[:200]}
                    PANEL["queue"].append(job)
                return self.send(200, {"ok": True, "id": job["id"]})
            if u.path == "/api/premiere/result":
                res = {"ok": bool(b.get("ok")), "msg": str(b.get("msg") or "")[:2000], "t": time.time()}
                if "data" in b:                    # an "op" job's return value (JSON), dropped 10 minutes later
                    res["data"] = b["data"]
                with PANEL_LOCK:
                    PANEL["busy"] = 0.0
                    PANEL["last"] = time.time()
                    PANEL["results"][str(b.get("id"))] = res
                    for k in [k for k, v in PANEL["results"].items() if time.time() - v["t"] > 600]:
                        del PANEL["results"][k]
                return self.send(200, {"ok": True})
            if u.path == "/api/premiere/send":      # the panel sends the clip selected on the timeline -> a new reel, analysed
                paths = [x for x in (b.get("paths") or []) if isinstance(x, str)]
                if not paths:
                    raise ValueError("اختار كليب على التايملاين الأول")
                for v in paths:
                    if not os.path.isfile(v):
                        raise ValueError(f"الملف مش موجود: {v}")
                if not b.get("client"):
                    raise ValueError("اختار العميل")
                title = (b.get("title") or os.path.splitext(os.path.basename(paths[0]))[0]).strip()
                p = L.cmd_new_reel(argparse.Namespace(client=_name(b["client"]), title=title, video=paths[:1], move=False))
                job = start_job(p, "analyze")
                mp = os.path.join(p, "03_plan", "meta.json")
                meta = load(mp) if os.path.exists(mp) else {}
                meta["from"] = "premiere"
                if job and settings().get("auto_claude", True):
                    meta["auto_claude"] = True
                save(meta, mp)
                return self.send(200, {"ok": True, "reel": os.path.basename(p), "job": job})
            if u.path == "/api/premiere/sync":      # the panel read the open sequence: compare with the export, record, apply on request
                if SCRIPTS not in sys.path:
                    sys.path.insert(0, SCRIPTS)
                import premiere_sync
                tl = b.get("timeline") or {}
                p = reel_path(b["c"], b["r"]) if b.get("c") and b.get("r") else find_reel_by_sequence(tl.get("sequence", ""))
                if not p:
                    raise ValueError(f"السيكوانس «{tl.get('sequence', '')}» مش من ريلز لوكاندا (افتح السيكوانس اللي اتعمله import من البرنامج)")
                res = premiere_sync.run(p, tl, bool(b.get("apply")))
                return self.send(200, {"ok": True, "reel": os.path.basename(p), **res})
            if u.path == "/api/handover":      # patch 129, tab 7: "send" queues the Handover message for the reel's chat, "skip" = not this reel
                p = reel_path(b["c"], b["r"])
                if b.get("do") == "skip":
                    HO_Q.pop(p, None)
                    return self.send(200, {"ok": True, "handover": handover_mark(p, "skipped")})
                return self.send(200, {"ok": True, "handover": handover_queue(p)})
            if u.path == "/api/reel/pace":     # how much motion this reel gets (Ziad picks it before the ideas; locanda.py tells Claude)
                p = reel_path(b["c"], b["r"])
                mp = os.path.join(p, "03_plan", "meta.json")
                meta = load(mp) if os.path.exists(mp) else {}
                if b.get("pace") in ("calm", "balanced", "motion"):
                    meta["pace"] = b["pace"]
                else:
                    meta.pop("pace", None)
                save(meta, mp)
                return self.send(200, {"ok": True})
            if u.path == "/api/reel/aiedit":   # AI edit (Seedance / Omni Flash transitions, patch 104): per reel, "" = the client's default
                p = reel_path(b["c"], b["r"])
                mp = os.path.join(p, "03_plan", "meta.json")
                meta = load(mp) if os.path.exists(mp) else {}
                if b.get("ai_edit") in ("off", "transitions", "heavy"):
                    meta["ai_edit"] = b["ai_edit"]
                else:
                    meta.pop("ai_edit", None)
                save(meta, mp)
                return self.send(200, {"ok": True})
            if u.path == "/api/gate":
                p = reel_path(b["c"], b["r"])
                fx = os.path.join(p, "03_plan", "FIX_CHAT.md")
                stub = b["gate"] == "preview" and not os.path.exists(fx)
                if stub:      # the hand-off note for the fixes chat is not needed to approve: Ziad is approving the result
                    write(fx, "# Fix chat hand-off\n\nCreated by the app when the preview was approved without a Chat 2 hand-off note. "
                              "Read `03_plan/edits.md`, `reel.json` and the newest preview; the preview is approved, so the next step is the final render + QA.\n")
                r = subprocess.run([PY, os.path.join(SCRIPTS, "gate.py"), p, "approve", b["gate"],     # patch 193: who really approved it
                                    "--said", f"اعتمد ({EA.editor_name() or 'Ziad'}, from the app)"], capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"),
                                   creationflags=NOWIN)
                if r.returncode:
                    if stub:            # refused: the stub must not stay behind saying "the preview is approved"
                        try:
                            os.remove(fx)
                        except OSError:
                            pass
                    raise ValueError((r.stdout + r.stderr).strip()[-400:])
                if b["gate"] == "treatment":     # a new treatment = a new critic round: the 3-message cap counts per approval
                    mp = os.path.join(p, "03_plan", "meta.json")
                    meta = load(mp) if os.path.exists(mp) else {}
                    if meta.get("critic_auto"):
                        meta.pop("critic_auto")
                        save(meta, mp)
                learn_log(p, "approved", {"scenes": "اعتمد المشاهد", "board": "اعتمد الستوري بورد", "treatment": "اعتمد الـ Treatment",
                                          "preview": "اعتمد البريفيو (الريل خلص)"}.get(b["gate"], b["gate"]), reel_summary(p))
                return self.send(200, {"ok": True})
            if u.path == "/api/questions/answer":   # Ziad's answers: saved in the file, and the message for Claude comes back to the page
                qf = os.path.join(reel_path(b["c"], b["r"]), "03_plan", "questions.json")
                qs = load(qf)
                if qs.get("id") != b.get("id"):
                    raise ValueError("كلود غيّر الأسئلة: الصفحة هتتحدّث")
                ans = b.get("answers") or {}
                lines = []
                for k, x in enumerate(qs.get("questions", []), 1):
                    a_ = ans.get(x.get("id")) or {}
                    ch = [str(c_) for c_ in a_.get("choices") or [] if str(c_).strip()]
                    tx = str(a_.get("text") or "").strip()
                    x["answer"] = {"choices": ch, "text": tx}
                    val = "، ".join(ch) + (" — " if ch and tx else "") + tx
                    lines.append(f"{k}. {x.get('title') or x.get('q', '')}: {val or 'مفيش إجابة (قرر انت)'}")
                qs["status"] = "answered"
                qs["answered"] = time.strftime("%Y-%m-%d %H:%M")
                save(qs, qf)
                msg = "إجاباتي على أسئلتك (03_plan/questions.json):\n" + "\n".join(lines)
                learn_log(reel_path(b["c"], b["r"]), "answers", "\n".join(f"{x.get('q', '')} -> {l_.split(': ', 1)[-1]}" for x, l_ in zip(qs.get("questions", []), lines)))
                return self.send(200, {"ok": True, "message": msg})
            if u.path == "/api/ai-scene/add":   # what Ziad generated in Omni Flash / Flow, any file name -> 04_assets/ai_broll/<ID>.<ext>
                p = reel_path(b["c"], b["r"])
                i = _name(str(b.get("id", "")))
                if not i or i not in {x["id"] for x in ai_scenes(p)}:
                    raise ValueError("المشهد ده مش في القايمة")
                files = []
                for src in ([b["path"]] if b.get("path") else []) + list(b.get("paths") or []):   # picked with the file dialog
                    if not os.path.isfile(str(src)):
                        raise ValueError(f"الملف مش موجود: {src}")
                    files.append((str(src), str(src), None))
                for x in b.get("blobs") or []:   # dragged onto the card: the page sends the bytes (a dropped file has no path)
                    files.append((None, str(x.get("name") or ""), base64.b64decode(x.get("data") or "")))
                if not files:
                    raise ValueError("اختار صورة أو فيديو")
                checks = ai_scene_add(p, i, files)
                return self.send(200, {"ok": True, "scenes": ai_scenes(p), "check": checks[-1], "checks": checks})
            if u.path == "/api/learn":
                p = reel_path(b["c"], b["r"])
                L.cmd_learn(argparse.Namespace(reel=p))
                return self.send(200, {"ok": True})
            if u.path == "/api/open":
                p = reel_path(b["c"], b["r"]) if b.get("r") else cdir(b.get("c", ""))
                os.startfile(p)  # noqa: S606 (Windows explorer)
                return self.send(200, {"ok": True})
            if u.path == "/api/settings":
                if any(k in b for k in EA.CONF_KEYS):     # patch 193: «دخول المونتيرز»: its own file, from the owner's window only
                    ea = EA.set_conf(self, b)
                    if not any(k in b for k in SET_DEFAULT):
                        return self.send(200, {**settings(), **ea})
                st = settings()
                st.update({k: bool(b[k]) for k in SET_DEFAULT if k in b and k not in ("engine", "whisper_model")})
                if "whisper_model" in b:
                    import model_dl
                    if b["whisper_model"] in ("", *model_dl.MODELS):
                        st["whisper_model"] = b["whisper_model"]
                if b.get("engine") in CH.ENGINES:
                    st["engine"] = b["engine"]
                    _AUTH["v"] = None       # the sign-in check belongs to the engine
                save(st, SETTINGS_F)
                apply_settings(st)
                HEALTH["t"] = 0.0                  # patch 181: another whisper model = check again
                return self.send(200, st)
            if u.path == "/api/support-zip":     # one file with everything needed to see a problem on another PC -> Desktop
                import zipfile
                desk = os.path.join(os.path.expanduser("~"), "Desktop")
                if not os.path.isdir(desk):
                    desk = os.path.expanduser("~")
                zp = os.path.join(desk, f"LocandaReels-logs-{time.strftime('%Y%m%d-%H%M')}.zip")
                logs = []
                rt = L.root(required=False) or ""
                if rt and os.path.isdir(rt):
                    for dp, dn, fn in os.walk(rt):
                        if os.path.basename(dp) == "00_logs":
                            logs += [os.path.join(dp, f) for f in fn]
                logs = sorted(logs, key=os.path.getmtime)[-40:]
                with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
                    for f in (os.path.join(APP, "app.log"), os.path.join(SKILL, "version.json"), SETTINGS_F):
                        if os.path.exists(f):
                            z.write(f, os.path.basename(f))
                    for f in logs:
                        z.write(f, os.path.join("reel_logs", os.path.relpath(f, rt)))
                    info = {"version": load(os.path.join(SKILL, "version.json")).get("version") if os.path.exists(os.path.join(SKILL, "version.json")) else "?",
                            "root": rt, "python": sys.version, "claude_cli": bool(CH.find_cli()), "engine": CH.ENGINE, "agy_cli": bool(CH.find_agy()), "time": time.strftime("%Y-%m-%d %H:%M")}
                    z.writestr("info.json", json.dumps(info, ensure_ascii=False, indent=1))
                subprocess.Popen(["explorer", "/select,", zp])
                return self.send(200, {"ok": True, "path": zp})
            if u.path == "/api/open-path":      # settings page: the workspace / the program folder
                w = {"root": L.root(required=False) or "", "app": SKILL}.get(b.get("what"), "")
                if not w or not os.path.isdir(w):
                    raise ValueError("الفولدر مش موجود")
                os.startfile(w)  # noqa: S606
                return self.send(200, {"ok": True})
            if u.path == "/api/workspace":      # where clients and reels live (chosen on the first start)
                w = os.path.abspath(str(b.get("path") or "").strip())
                if not b.get("path") or len(w) < 4:
                    raise ValueError("اختار فولدر")
                os.makedirs(w, exist_ok=True)
                L.cmd_root(argparse.Namespace(folder=w))
                return self.send(200, {"ok": True, "root": w})
            if u.path == "/api/pick":
                if self.is_remote():            # patch 133: never open a dialog on the PC for a page on the phone (it uploads instead)
                    return self.send(200, {"path": "", "remote": True})
                got = pick_file(b.get("kind", "video"))
                PICKED.update(os.path.normcase(os.path.abspath(x)) for x in (got if isinstance(got, list) else [got]) if x)
                return self.send(200, {"path": got})
            if u.path == "/api/logo-colors":
                return self.send(200, {"colors": CS.logo_colors(b["path"])})
            if u.path == "/api/client/create":
                f = b["form"]
                if not L.safe((f.get("name") or "").strip()):
                    raise ValueError("اسم العميل مش صالح")
                for k in ("logo",):
                    if f.get(k) and not os.path.isfile(f[k]):
                        raise ValueError(f"الملف مش موجود: {f[k]}")
                if (f.get("reel") or {}).get("video") and not os.path.isfile(f["reel"]["video"]):
                    raise ValueError(f"الفيديو مش موجود: {f['reel']['video']}")
                c, reel = CS.create(f, L.cmd_new_client, L.cmd_new_reel)
                add_brand_files(c, f.get("brand_files"))
                job = start_job(reel, "analyze") if reel and f["reel"].get("analyze") else None
                return self.send(200, {"client": c, "reel": os.path.basename(reel) if reel else None, "job": job})
            if u.path == "/api/client/brandfiles":
                if b.get("remove"):
                    f = os.path.join(brand_dir(b["c"]), os.path.basename(b["remove"]))
                    if os.path.isfile(f):
                        os.remove(f)
                else:
                    add_brand_files(b["c"], b.get("paths"))
                return self.send(200, {"files": brand_files(b["c"])})
            if u.path == "/api/rules":
                write(RULES, b["text"])
                return self.send(200, {"ok": True})
            if u.path.startswith("/api/ba/"):    # patch 149: request / website / schedule / unschedule
                c_, r_ = _name(b["c"]), _name(b["r"])
                p = reel_path(c_, r_)
                act = u.path[len("/api/ba/"):]
                if act == "request":
                    return self.send(200, BA.request(p, c_, r_, settings()))
                if act == "website":
                    return self.send(200, BA.website(p, c_, r_, settings()))
                if act == "schedule":
                    return self.send(200, BA.schedule(p, c_, r_, b.get("date"), b.get("time"), settings()))
                if act == "unschedule":
                    return self.send(200, BA.unschedule(p, c_, r_, settings()))
            if u.path == "/api/lessons":
                write(LESSONS, b["text"])
                return self.send(200, {"ok": True})
            return self.send(404, {"error": "not found"})
        except EA.Denied as e:      # patch 193: an editor's request refused inside a route (or the editors' switch from far away)
            self._why = e.why
            return self.send(e.code, {"error": e.msg, "editor": True})
        except (Exception, SystemExit) as e:  # noqa: BLE001  (locanda's die() raises SystemExit)
            return self.send(400, {"error": EA.safe_error(str(e).replace("ERROR: ", ""))})   # 193b: no local path to an editor


class Server(ThreadingHTTPServer):
    """Exclusive port: on Windows the default reuse flag lets a second copy bind the same port (two servers, mixed answers)."""
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        import socket
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def open_window(url):
    """Its own window: Edge in app mode with a separate profile (no tabs, no address bar, own taskbar entry)."""
    edge = next((e for e in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                             os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")) if os.path.isfile(e)), None)
    if not edge:
        return webbrowser.open(url)
    prof = os.path.join(APP, ".window")  # kept next to the app (not on C:), cache capped below
    subprocess.Popen([edge, f"--app={url}", f"--user-data-dir={prof}", "--window-size=1440,920",
                      "--no-first-run", "--no-default-browser-check", "--disable-features=Translate",
                      "--disk-cache-size=52428800", "--media-cache-size=52428800"], creationflags=NOWIN)


WINDOW = {"native": False, "closed": False}


def paint_titlebar():
    """Windows 11: the title bar takes the Locanda ground colour (#082E34) with cream text and a teal border."""
    try:
        import ctypes
        time.sleep(1.2)
        user32, dwm = ctypes.windll.user32, ctypes.windll.dwmapi
        hwnd = user32.FindWindowW(None, "Locanda Reels")
        if not hwnd:
            return
        bgr = lambda h: ctypes.c_int(int(h[4:6] + h[2:4] + h[0:2], 16))       # COLORREF is 0x00BBGGRR
        for attr, val in ((20, ctypes.c_int(1)), (35, bgr("082E34")), (36, bgr("F2EDE3")), (34, bgr("27AFB9"))):
            dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val))
    except Exception as e:  # noqa: BLE001  (Windows 10 has no caption colour: nothing else changes)
        print("titlebar:", repr(e), flush=True)


def native_window(url):
    """Its own native window (pywebview over the WebView2 runtime): not a browser, no Edge profile, no tabs.
    Blocks until the window is closed. Returns False when pywebview is missing (the caller falls back to Edge)."""
    for attempt in range(3):    # the .NET runtime sometimes fails to start right after a launch (seen once): retry before giving up
        try:
            import pythonnet
            pythonnet.load("netfx")   # .NET Framework (built into Windows 10/11); coreclr needs a separate runtime and failed in some launch contexts
            import clr  # noqa: F401  (forces the runtime to start here, so a failure is caught here)
            break
        except Exception as e:  # noqa: BLE001  (already loaded, or not available: webview decides)
            import traceback
            print(f"pythonnet netfx (try {attempt + 1}):", repr(e), traceback.format_exc(), flush=True)
            time.sleep(2)
    try:
        import webview
    except ImportError:
        return False
    prof = os.path.join(APP, ".webview")
    os.makedirs(prof, exist_ok=True)
    global WIN
    WIN = webview.create_window("Locanda Reels", url, width=1440, height=920, min_size=(1000, 650), background_color="#082E34")
    webview.start(paint_titlebar, storage_path=prof, private_mode=False)
    WIN = None   # closed: a 2nd launch's window keeps using this server, and a dialog on the dead window never opens (pick_file falls back to tkinter)
    return True


CRITIC_MSG = ("، البيلد الداخلي خلص والأدلة جاهزة في 06_render/review/r1 (من 05_build/review_draft.mp4، ده مش البريفيو ومش ظاهر لي). "
              "شغّل المراجع مرة واحدة بس (agent واحد Sonnet جديد، references/critique.md، الأدلة + brief.md)، طبّق كل اللي لقاه في reel.json "
              "مرة واحدة مع أي سطر READING TIME / NOT SMOOTH / SAFE MARGINS / FACE / OVERLAP / CLIPPED / CROWDED / NO HERO / SMALL TEXT / CAPTION GLUE / STOCK ICONS / AI TELL "
              "(السطور المفتوحة كلها في 05_build/check_summary.json)، وبعدين ابدأ البريفيو: app_job.py build. "
              "جولة مراجعة واحدة بس، من غير مراجعة تانية بعد التصليح.")
# patch 120: build_all exit 4 = everything was made but check rows are open. The app hands it back to the reel's chat ONCE per build,
# at most FIX_CAP times in a row (a message from Ziad starts a new count); after that the rows wait for Ziad on the board, listed.
FIX_CAP = 1   # patch 124 (Ziad: «يشتغل مرة يكتشف كل الغلطات ويعملها»): one pass that finds and fixes every mistake together
FIX_MSG = ("، البيلد خلص بس الفحوصات لقت {n} سطر مفتوح ({kinds}) في 05_build/check_summary.json. صلّحهم كلهم، ومعاهم أي غلطة تانية تشوفها في البورد، في reel.json مرة واحدة "
           "(وقت القراية / الوش / المساحة الآمنة / فوق بعض / مقصوص / زحمة)، من غير ما تغيّر حاجة تانية زياد وافق عليها. لو سطر مقصود فعلًا "
           "حطه في accept_warnings في reel.json مع السبب (زياد بيشوف كل استثناء وسببه على البورد، ومش بيتحسب نجاح). وبعدين شغّل "
           "app_job.py {rerun} تاني وخلّص رسالتك. ده التصليح التلقائي الوحيد ({k} من {cap})، فدوّر على كل الغلطات دلوقتي.")


def fix_reset(p):
    try:
        mp = os.path.join(p, "03_plan", "meta.json")
        meta = load(mp) if os.path.exists(mp) else {}
        if meta.get("fix_auto"):
            meta["fix_auto"] = {}
            save(meta, mp)
    except Exception as e:  # noqa: BLE001
        print("fix_reset:", repr(e), flush=True)


def checks_followup(j):
    """A build / storyboard job ended with exit 4 (open check rows): send the reel's chat ONE 'fix them all in one pass' message, capped
    at FIX_CAP in a row per mode. A clean build (exit 0) resets that mode's count. True = handled, False = the chat is busy (try again),
    "login" = Claude is not signed in."""
    p = j["folder"]
    mp = os.path.join(p, "03_plan", "meta.json")
    if not os.path.isdir(os.path.dirname(mp)):
        return True
    meta = load(mp) if os.path.exists(mp) else {}
    cmd = [str(x) for x in (j.get("cmd") or [])]
    mode = "storyboard" if (j["action"] == "storyboard" or "--board" in cmd) else "build"
    fa = dict(meta.get("fix_auto") or {})
    if j["code"] == 0:
        if fa.get(mode):
            fa.pop(mode, None)
            meta["fix_auto"] = fa
            save(meta, mp)
        return True
    if j["code"] != 4 or not settings().get("auto_claude", True) or not settings().get("auto_fix", True):
        return True
    if mode == "build" and "--no-preview" not in cmd:
        return True              # patch 135 (Ziad): a preview is made once; its open rows wait in edits.md for his notes, no auto rebuild
    n = int(fa.get(mode, 0) or 0)
    if n >= FIX_CAP:
        return True              # the rows stay open and are listed to Ziad on the board / in qa.md
    if any(x["folder"] == p and x is not j and x["state"] in ("queued", "running") for x in list(Q.jobs.values())):
        return True              # Claude already started the next build (it read the exit 4 itself): no second message
    if CH.running(p):
        return False
    if not (CH.cli() and chat_auth().get("loggedIn")):
        return "login"
    sj = os.path.join(p, "05_build", "check_summary.json")
    S = load(sj) if os.path.exists(sj) else {}
    kinds = "، ".join(f"{k} {v}" for k, v in (S.get("open") or {}).items()) or "شوف آخر لوج"
    c, r = os.path.basename(os.path.dirname(os.path.dirname(p))), os.path.basename(p)
    ri = reel_info(c, r)
    rec = CH.recommended(ri["stage"])
    base = L.paste_line(p).replace("، تعديلاتي النهائية: ...", "")
    CH.send(p, cdir(c), base + FIX_MSG.format(n=S.get("open_total", "?"), kinds=kinds, rerun=mode, k=n + 1, cap=FIX_CAP),
            add_dirs=[SKILL], model=rec["model"], effort=rec["effort"], tag=ri["chat"], auto_model=True, auto_effort=True)
    fa[mode] = n + 1
    meta["fix_auto"] = fa
    save(meta, mp)
    return True
CRITIC_FAIL = ("، البيلد الداخلي (قبل المراجعة) وقف عند خطوة. اقرا آخر لوج app-critic في 00_logs، صلّح السبب في reel.json، "
               "وشغّل app_job.py critic تاني (مش build).")


def critic_followup(j):
    """The critic build Ziad started with the treatment approval finished: hand it to the reel's chat (one critic round, fix, then the
    preview), so the first preview he sees already went through the critic. A failed build goes back to Claude too (twice at most)."""
    p = j["folder"]
    mp = os.path.join(p, "03_plan", "meta.json")
    meta = load(mp) if os.path.exists(mp) else {}
    n = int(meta.get("critic_auto", 0) or 0)
    if n >= 3:
        return True
    if CH.running(p):
        return False
    if not (CH.cli() and chat_auth().get("loggedIn")):
        return "login"
    c, r = os.path.basename(os.path.dirname(os.path.dirname(p))), os.path.basename(p)
    ri = reel_info(c, r)
    rec = CH.recommended(ri["stage"])
    base = L.paste_line(p).replace("، تعديلاتي النهائية: ...", "")
    CH.send(p, cdir(c), base + (CRITIC_MSG if j["code"] in (0, 4) else CRITIC_FAIL), add_dirs=[SKILL], model=rec["model"], effort=rec["effort"],
            tag=ri["chat"], auto_model=True, auto_effort=True)
    meta["critic_auto"] = n + 1
    save(meta, mp)
    return True


# patch 129 (the learning loop, finding 13): only 1 of ~25 reels ever had a Handover, because a final started from the app ends with no
# Claude turn. finish.py now leaves 03_plan/handover.json "pending"; tab 7 shows it with a button that QUEUES this message for the
# reel's chat (sent when the chat is free and Claude is signed in). Never automatic unless Ziad turns on "auto_handover" (one Claude
# turn per reel), never a block on the final or the delivery.
HANDOVER_MSG = ("، الريندر النهائي خلص و QA عدّى. اعمل الـ Handover دلوقتي (SKILL.md خطوة 8، references/handover-memory.md): اقرا 03_plan/edits.md، "
                "شغّل python $S/scripts/mistakes.py وورّيني الغلطات اللي اتكررت في ريلين أو أكتر وأنا أقولك أعتمد أنهي في سطر واحد، "
                "واكتب lessons.md و edits-log.md والـ idea bank والـ Signature، وبعدين السكيل دكتور. متعدّلش أي سكريبت: اقتراحات السكيل دكتور "
                "تتعرض عليا أختار منها. ولما تخلص شغّل python $S/scripts/finish.py <الريل> --handover-done.")
HO_Q = {}   # reel folder -> time it was queued (in memory; the file says "queued" too, so tab 7 shows it after a restart)


def handover_read(p):
    f = os.path.join(p, "03_plan", "handover.json")
    try:
        return load(f) if os.path.exists(f) else {}
    except Exception:  # noqa: BLE001
        return {}


def handover_mark(p, state, **extra):
    h = {**handover_read(p), **extra, "state": state, f"{state}_at": time.strftime("%Y-%m-%d %H:%M")}
    save(h, os.path.join(p, "03_plan", "handover.json"))
    return h


def handover_queue(p):
    """Tab 7 'ابعت الـ Handover لكلود' (or auto_handover after a final): queue the message, the auto loop sends it once."""
    HO_Q[p] = time.time()
    return handover_mark(p, "queued")


def handover_requeue(p):
    """reel_info: a reel whose handover.json says "queued" but is not in HO_Q (the app was restarted before it was sent) goes back
    into the queue, so the message is not lost."""
    h = handover_read(p)
    if h.get("state") == "queued" and p not in HO_Q:
        HO_Q[p] = time.time()
    return h


def handover_followup(p):
    """Send the queued Handover message. True = sent (or nothing to send), False = the chat is busy, "login" = not signed in."""
    h = handover_read(p)
    if h.get("state") != "queued":
        return True
    if CH.running(p):
        return False
    if not (CH.cli() and chat_auth().get("loggedIn")):
        return "login"
    c, r = os.path.basename(os.path.dirname(os.path.dirname(p))), os.path.basename(p)
    ri = reel_info(c, r)
    rec = CH.recommended(ri["stage"])
    base = L.paste_line(p).replace("، تعديلاتي النهائية: ...", "")
    CH.send(p, cdir(c), base + HANDOVER_MSG.replace("$S", SKILL.replace("\\", "/")).replace("<الريل>", f'"{p}"'), add_dirs=[SKILL],
            model=rec["model"], effort=rec["effort"], tag=ri["chat"], auto_model=True, auto_effort=True)
    handover_mark(p, "sent")
    return True


# ---------- patch 187: «الكاتات»: after the analysis a human splits the shoot into reels and picks the takes (scripts/cuts.py) ----------
CUTS_RUN = {}     # reel folder -> {"state": running | done | error, "msg"} of the last «تمام، كمّل»


def cuts_view(p):
    """The small state for the reel page: None (no cuts step for this reel), wait / decided / auto / split."""
    plan = CU.read(p)
    if not plan:
        return None
    run = CUTS_RUN.get(p) or {}
    st = "split" if plan.get("children") else "auto" if plan.get("auto_skipped") else "decided" if plan.get("decided") else "wait"
    return {"state": st, "reels": len(plan.get("reels") or []), "repeats": plan.get("repeats", 0), "sources": len(plan.get("sources") or []),
            "children": plan.get("children") or [], "parent": plan.get("from_parent") or "", "run": run.get("state"), "run_msg": run.get("msg", "")}


def cuts_approve_bg(p, plan, by=""):
    """«تمام، كمّل»: one reel from the analysed video -> this folder goes on (Claude starts like «خلّي كلود يبدأ»); otherwise every
    approved reel becomes its own reel folder and gets its analysis job (instant when the analysis was copied), then Chat 1 by itself.
    by (patch 193): the remote editor who approved them ("" = Ziad)."""
    CUTS_RUN[p] = {"state": "running", "msg": "بيجهّز الريلز..."}
    try:
        res = CU.approve(p, plan, by=by)
        if res["mode"] == "here":
            msg = "الكاتات اتعتمدت."
            if settings().get("auto_claude", True):
                try:
                    msg += " " + intake_go(p)["msg"]
                except Exception as e:  # noqa: BLE001  (signed out: the cuts stay approved, «خلّي كلود يبدأ» later)
                    msg += " " + str(e)
            CUTS_RUN[p] = {"state": "done", "msg": msg}
            return
        for ch in res["children"]:
            q = os.path.join(os.path.dirname(p), ch)
            try:
                team_mark(q, "new")
            except Exception as e:  # noqa: BLE001
                print("cuts team_mark:", repr(e), flush=True)
            start_job(q, "analyze")
        CUTS_RUN[p] = {"state": "done", "msg": f"اتعمل {len(res['children'])} ريل، وكل واحد بيكمّل لوحده (التحليل وبعده كلود)"}
    except (Exception, SystemExit) as e:  # noqa: BLE001
        print("cuts approve:", p, repr(e), flush=True)
        CUTS_RUN[p] = {"state": "error", "msg": str(e).replace("ERROR: ", "")}


def first_message(p):
    """Chat 1's first message of a reel (once): the paste line + Ziad's vision + the client's brief. Saves auto_sent in meta.json."""
    mp = os.path.join(p, "03_plan", "meta.json")
    meta = load(mp) if os.path.exists(mp) else {}
    c, r = os.path.basename(os.path.dirname(os.path.dirname(p))), os.path.basename(p)
    ri = reel_info(c, r)
    rec = CH.recommended(ri["stage"])
    first = L.paste_line(p).replace("، تعديلاتي النهائية: ...", "")
    if vision_read(p).strip() or vision_ideas_read(p):
        first += "، طلباتي ورؤيتي للفيديو في 03_plan/vision.md: اقراها الأول وكل سطر فيها ملزم"
        if vision_ideas_read(p):
            first += (f" (فيها {len(vision_ideas_read(p))} فكرة عند ثواني معيّنة من الفيديو الخام بفريماتها في 03_plan/vision_frames"
                      " وريفرنسات: افتح الفريمات والريفرنسات وحط كل فكرة في لحظتها)")
    if os.path.exists(os.path.join(p, "03_plan", "CUTS.md")):      # patch 187: the takes a human picked in «الكاتات»
        first += "، والكاتات اتعتمدت في 03_plan/CUTS.md: الريل ده التيكات دي بس وبالترتيب ده (شيل سكتات بس، ولا كلمة تتشال أو تتبدل)"
    if os.path.exists(os.path.join(p, "03_plan", "client_brief.md")):
        first += "، وبريف العميل من الواتساب (رسايله وفويساته متفرّغة، سكرينشوتات الشات، اللينكات والريفرنسات والأصول) في 03_plan/client_brief.md: اقراه قبل أي فكرة"
    CH.send(p, cdir(c), first, add_dirs=[SKILL], model=rec["model"], effort=rec["effort"],
            tag=ri["chat"], auto_model=True, auto_effort=True)
    meta["auto_sent"] = time.strftime("%Y-%m-%d %H:%M")
    meta.pop("auto_pending", None)
    meta.pop("auto_hold", None)
    save(meta, mp)


def intake_go(p):
    """patch 175, «خلّي كلود يبدأ»: Claude was held after the analysis (home button). Release it: the analysis still running ->
    the auto loop sends when it ends; already done -> Chat 1 starts now; never analysed -> the analysis starts, then Chat 1."""
    mp = os.path.join(p, "03_plan", "meta.json")
    meta = load(mp) if os.path.exists(mp) else {}
    if meta.get("auto_sent"):
        return {"state": "sent", "msg": "كلود بدأ بالفعل: اللي هتضيفه دلوقتي قوله في الشات"}
    cb = _try(lambda: CU.chat_block(p))       # patch 187
    if cb == "split":
        return {"state": "split", "msg": "الريل ده اتقسم لريلز: كل ريل منهم بيبدأ لوحده"}
    meta.pop("auto_hold", None)
    meta["auto_claude"] = True
    save(meta, mp)
    if cb == "wait":
        return {"state": "cuts", "msg": "تمام: كلود هيبدأ أول ما تعتمد الكاتات (كارت «الكاتات» فوق)"}
    jobs = [j for j in list(Q.jobs.values()) if j["folder"] == p and j["action"] == "analyze"]
    if any(j["state"] in ("queued", "running") for j in jobs):
        return {"state": "waiting", "msg": "تمام: كلود هيبدأ أول ما التحليل يخلص"}
    if any(j["state"] == "done" and j.get("code") == 0 and not j.get("auto_done") for j in jobs):
        return {"state": "soon", "msg": "كلود بيبدأ دلوقتي"}
    if not os.path.exists(os.path.join(p, "02_analysis", "words.json")):
        return {"state": "waiting", "msg": "التحليل بدأ: كلود هيبدأ أول ما يخلص", "job": start_job(p, "analyze")}
    if not (CH.cli() and chat_auth().get("loggedIn")):
        raise ValueError("كلود مش مسجّل دخول في البرنامج: سجّل الأول وبعدين دوس تاني")
    first_message(p)
    return {"state": "sent", "msg": "كلود بدأ: تابعه في الشات"}


def auto_claude():
    """Every reel analysed from the app: when its analysis finished OK, send the first message to the in-app chat (Chat 1) once.
    Claude not signed in yet: the reel waits (auto_pending) and is sent as soon as the login works (checked every 30 s)."""
    last_login_try = last_critic_try = last_fix_try = last_ho_try = 0.0
    while True:
        time.sleep(3)
        # patch 171: the Frame.io watcher, in its own thread so a slow network never holds the messages below
        if not FIO_W["busy"] and time.time() - FIO_W["last"] >= FW.EVERY_S and settings().get("fio_watch", False):
            FIO_W["last"] = time.time()
            if fio_logged_in():
                threading.Thread(target=fio_watch_tick, daemon=True).start()
        # patch 129: queued Handover messages (tab 7 button, or auto_handover): one each, when the reel's chat is free
        if HO_Q and time.time() - last_ho_try >= 30:
            for p in list(HO_Q):
                try:
                    res = handover_followup(p)
                    if res is True:
                        HO_Q.pop(p, None)
                    elif res == "login":
                        last_ho_try = time.time()
                except Exception as e:  # noqa: BLE001
                    HO_Q.pop(p, None)
                    print("handover:", p, repr(e), flush=True)
        for i, j in list(Q.jobs.items()):
            try:      # one job each: a renamed / deleted reel used to block every auto message
                # patch 183, Premiere mode: (1) the project asked for by «افتح في بريمير» is done -> open it; (2) every new version
                # (a build that passed its checks) also gets its Premiere project, so «افتح في بريمير» is instant
                if j["state"] == "done" and not j.get("pr_done"):
                    if j["action"] in ("premiere_only", "premiere") and PR_OPEN.get(j["folder"]) == i:
                        j["pr_done"] = True
                        PR_OPEN.pop(j["folder"], None)
                        if j["code"] == 0:
                            print("premiere open:", premiere_open(j["folder"]).get("msg"), flush=True)
                    elif (j["action"] in ("build", "build_first", "build_all") and j["code"] == 0 and settings().get("premiere_mode")
                          and "--critic" not in [str(x) for x in j.get("cmd") or []] and "--board" not in [str(x) for x in j.get("cmd") or []]):
                        j["pr_done"] = True
                        st = reel_prproj(j["folder"])
                        if not st["busy"] and (not st["have"] or st["stale"]):
                            try:
                                start_job(j["folder"], "premiere_auto", label=os.path.basename(j["folder"]) + " · بريمير")
                            except Exception as e:  # noqa: BLE001  (already queued / the PC not ready: the button still works)
                                print("premiere mode:", repr(e), flush=True)
                    else:
                        j["pr_done"] = True
                if j["action"] in ("final", "premiere", "qa_fix") and j["state"] == "done" and not j.get("auto_done"):
                    j["auto_done"] = True     # patch 129: a final that passed QA (exit 0) left handover.json "pending" (finish.py)
                    if j["code"] == 0 and settings().get("auto_handover", False) and handover_read(j["folder"]).get("state") == "pending":
                        handover_queue(j["folder"])
                    continue
                if (j["state"] == "done" and not j.get("auto_done")
                        and (j["action"] in ("build", "build_first", "storyboard")
                             or (j["action"] == "build_all" and "--critic" not in [str(x) for x in j.get("cmd") or []]))):
                    if j["code"] == 4 and time.time() - last_fix_try < 30:     # signed out: retry every 30 s, not every 3 s
                        continue
                    res = checks_followup(j)       # patch 120: exit 4 -> one capped "fix in one pass" message; exit 0 resets the count
                    j["auto_done"] = res is True
                    if res == "login":
                        last_fix_try = time.time()
                    continue
                if j["action"] == "critic" and j["state"] == "done" and not j.get("auto_done"):
                    if time.time() - last_critic_try < 30:     # signed out: `claude auth status` was started every 3 s
                        continue
                    res = critic_followup(j)
                    j["auto_done"] = res is True        # False = the chat is busy, "login" = not signed in: try again later
                    if res == "login":
                        last_critic_try = time.time()
                    continue
                if j["action"] != "analyze" or j["state"] != "done" or j.get("auto_done"):
                    continue
                p = j["folder"]
                mp = os.path.join(p, "03_plan", "meta.json")
                meta = load(mp) if os.path.exists(mp) else {}
                if not meta.get("auto_claude") or meta.get("auto_sent") or j["code"] != 0:
                    j["auto_done"] = True
                    continue
                cb = _try(lambda: CU.chat_block(p))      # patch 187: the cuts are not approved yet / this folder was split into reels
                if cb == "split":
                    j["auto_done"] = True
                    continue
                if cb == "wait":
                    continue
                if meta.get("auto_hold"):      # patch 175: Ziad is still writing the brief / vision (tab 1)
                    continue
                if meta.get("auto_pending") and time.time() - last_login_try < 30:
                    continue
                if any(x["folder"] == p and x["action"] == "voices" and x["state"] in ("queued", "running") for x in list(Q.jobs.values())):
                    continue          # the client's voice notes are still being transcribed: Chat 1 starts with the whole brief
                last_login_try = time.time()
                if not (CH.cli() and chat_auth().get("loggedIn")):
                    if not meta.get("auto_pending"):
                        meta["auto_pending"] = "claude-login"
                        save(meta, mp)
                    continue
                j["auto_done"] = True
                first_message(p)
            except (FileNotFoundError, ValueError) as e:
                j["auto_done"] = True
                print("auto_claude:", j.get("folder"), repr(e), flush=True)
            except Exception as e:  # noqa: BLE001
                print("auto_claude:", j.get("folder"), repr(e), flush=True)


def watchdog(srv):
    """Native window: quit once it is closed and nothing is rendering. Edge fallback: quit when no window has pinged for 25 s."""
    while True:
        time.sleep(3)
        busy = Q.busy() or CH.any_running()     # never quit in the middle of a chat run that is editing the reel
        if WINDOW["native"]:
            # a 2nd window (2nd launch) still pings every 5 s. But when the code changed since this server started, quit anyway: the 2nd
            # launch's process (new code) takes the port over (adopt), and the window keeps working on the new server (patch 102c: an old
            # server stayed alive behind a newer window, so every new button / file filter was missing)
            if WINDOW["closed"] and not busy and (time.time() - LAST_PING[0] > 15 or code_mtime() > START_MT + 1):
                srv.shutdown()
                return
        elif LAST_PING[0] and not busy and time.time() - LAST_PING[0] > 25:
            srv.shutdown()
            return


class HealthBlock(RuntimeError):
    """patch 181: a job asked for while a REQUIRED piece is missing (callers that skip quietly catch RuntimeError)."""


HEALTH = {"t": 0.0, "v": None, "override": False}     # patch 181: the last health.py answer (cached), owner's «كمّل برضه»
FIXES = {}      # id -> {"busy", "rc", "log": [last lines]}


def health(force=False):
    """health.py in its own process (fresh imports after a pip install). Cached 10 min; a fix or ?force=1 runs it again."""
    if force or HEALTH["v"] is None or time.time() - HEALTH["t"] > 600:
        try:
            r = subprocess.run([PY, os.path.join(SCRIPTS, "health.py")], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=90, creationflags=NOWIN, env={**os.environ, "LOCANDA_SETTINGS_FILE": SETTINGS_F})
            HEALTH["v"], HEALTH["t"] = json.loads(r.stdout.strip().splitlines()[-1]), time.time()
        except Exception as e:  # noqa: BLE001  (the check itself failed: never lock the app because of it)
            print("health check failed:", repr(e), flush=True)
            HEALTH["v"], HEALTH["t"] = [], time.time()
    return HEALTH["v"]


def health_missing():
    return [c for c in (health() or []) if c["required"] and not c["ok"]]


def health_gate():
    if OWNER and HEALTH["override"]:
        return
    miss = health_missing()
    if miss:
        raise HealthBlock("قبل ما تبدأ شغلك لازم يكمل تجهيز البرنامج: ناقص " + "، ".join(c["label"] for c in miss)
                          + ". افتح «قبل ما تبدأ» من فوق وصلّحه.")


def health_view(force=False):
    v = health(force)
    for c in v:
        f = FIXES.get(c["id"])
        if f:
            c["run"] = {"busy": f["busy"], "rc": f.get("rc"), "log": f["log"][-6:]}
        if c["id"] == "model" and c.get("model") and MDL.get("name") == c["model"] and MDL.get("busy"):
            c["run"] = {"busy": True, "model": True}
    return {"checks": v, "ready": not [c for c in v if c["required"] and not c["ok"]], "owner": OWNER, "override": HEALTH["override"]}


def health_fix(id_):
    if FIXES.get(id_, {}).get("busy"):
        return
    st = FIXES[id_] = {"busy": True, "rc": None, "log": []}

    def _run():
        try:
            p = subprocess.Popen([PY, os.path.join(SCRIPTS, "health.py"), "fix", id_], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, encoding="utf-8", errors="replace", creationflags=NOWIN)
            for ln in p.stdout:
                if ln.strip():
                    st["log"] = (st["log"] + [ln.rstrip()[:200]])[-40:]
            st["rc"] = p.wait()
        except Exception as e:  # noqa: BLE001
            st["log"].append(str(e)[:200])
            st["rc"] = 1
        finally:
            health(force=True)      # BEFORE busy=False: the page stops polling when busy ends, it must see the new state
            st["busy"] = False
    threading.Thread(target=_run, daemon=True).start()


MDL = {}     # patch 180: the whisper model download running in this app: name, stop (Event), busy, err


def model_view():
    """Every model's state from the disk (+ "downloading" for the one running here) and the chosen one."""
    import model_dl
    from transcribe import detect_device
    out = {}
    for n in model_dl.MODELS:
        v = model_dl.status(n)
        if MDL.get("name") == n:
            if MDL.get("busy"):
                v["state"] = "downloading"
            elif MDL.get("err") and v["state"] != "ready":
                v["state"], v["error"] = "error", MDL["err"]
        out[n] = v
    if "gpu" not in _MDLDEV:
        try:
            _MDLDEV["gpu"] = detect_device(quiet=True)[0] == "cuda"
        except Exception:  # noqa: BLE001
            _MDLDEV["gpu"] = False
    return {"models": out, "choice": settings().get("whisper_model") or "", "gpu": _MDLDEV["gpu"],
            "auto": "large-v3" if _MDLDEV["gpu"] else "large-v3-turbo"}


_MDLDEV = {}


def quit_for_updater(op, port):
    """patch 177: start updater.py <op> (apply / rollback), then close the window and END this process: the updater waits for the
    port to be free, and before this a server that never fully quit made it give up with the app closed and nothing updated."""
    subprocess.Popen([PY, os.path.join(SCRIPTS, "updater.py"), op, "--wait-port", str(port), "--restart"],
                     cwd=SKILL, creationflags=NOWIN | getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    time.sleep(1.0)
    try:
        import webview
        for w in list(webview.windows):
            w.destroy()
    except Exception:  # noqa: BLE001
        pass
    threading.Timer(8, lambda: os._exit(0)).start()      # shutdown() hanging must not keep the port
    try:
        if SRV[0]:
            SRV[0].shutdown()
            SRV[0].server_close()
    finally:
        os._exit(0)


def adopt(port):
    """2nd launch (the port was taken): the window shows the FIRST process's server. Ziad closed the app and reopened it while the old
    server was still finishing, so it quit a moment later and every button said "Failed to fetch" (2026-10-06). Watch it, and when it is
    gone start the server in this process instead, so the open window keeps working."""
    import urllib.request
    while True:
        time.sleep(3)
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=4).read()
            continue
        except Exception:  # noqa: BLE001  (down, or busy for 4 s: try to take the port; if it is still bound we just keep watching)
            pass
        mk = os.path.join(SKILL, "_update", "applying")
        try:      # the updater is replacing the program files: leave the port alone (a stale marker counts for 30 min at most)
            if time.time() - os.path.getmtime(mk) < 1800:
                continue
        except OSError:
            pass
        try:
            srv = Server(("127.0.0.1", port), H)
        except OSError:
            continue
        SRV[0] = srv
        print("the first window's server is gone: serving from this window now", flush=True)
        threading.Thread(target=auto_claude, daemon=True).start()
        srv.serve_forever()
        return


def pick_port(want, normal):
    """(port, server) for this launch; server is None when THIS app already runs on that port (open a window on it).
    Before patch 159 any program on 8765 counted as "the app is already running": the Claude Accounts switcher took 8765
    (2026-11-14, again 2026-11-15) and the shortcut opened the switcher. Now a port held by another program is skipped.
    normal = the usual launch (no --port): it may reuse / record the port in ~/.locanda/app_port; a test server (--port 8791) never does."""
    if normal:     # the app may still run on the port it moved to last time (8765 busy -> 8766): open the window there, never start a 2nd app
        try:
            with open(APP_PORT_F, encoding="utf-8") as f:
                last = int(f.read().strip())
        except (OSError, ValueError):
            last = 0
        if last and last != want and port_owner(last, 4) == "locanda":
            return last, None
    skip = {8777, 8791}    # the switcher's own port, the test server's
    for p in [want] + [x for x in range(want + 1, want + 25) if x not in skip]:
        try:
            srv = Server(("127.0.0.1", p), H)
        except OSError:
            who = port_owner(p, 4)
            if who == "none":          # held but silent: this app busy for a moment? ask once more before calling it a stranger
                time.sleep(1)
                who = port_owner(p, 6)
            if who == "other":
                print(f"port {p} is held by another program (not this app): trying the next port", flush=True)
                continue
            return p, None             # this app (or silent: the old behaviour, open a window on it)
        if normal:
            try:
                os.makedirs(os.path.dirname(APP_PORT_F), exist_ok=True)
                with open(APP_PORT_F, "w", encoding="utf-8") as f:
                    f.write(str(p))
            except OSError as e:
                print("could not write", APP_PORT_F, repr(e), flush=True)
        return p, srv
    raise SystemExit(f"no free port between {want} and {want + 24}")


def owner_url(url):
    """The window's first address (/owner?k=..., patch 193). 193b: a key file that cannot be made / read (locked or read-only profile,
    full disk) must never stop the app from opening: the plain page then (the window is still the owner while the switch is off)."""
    try:
        return EA.bootstrap_url(url)
    except Exception as e:  # noqa: BLE001
        print("owner key:", repr(e), flush=True)
        return url


def main():
    if sys.stderr is None or sys.stdout is None:  # pythonw has no console: write to app/app.log (also what to read when a window misbehaves)
        lf = open(os.path.join(APP, "app.log"), "a", encoding="utf-8", buffering=1)
        lf.write("\n--- " + time.strftime("%Y-%m-%d %H:%M:%S") + " start: " + " ".join(sys.argv[1:]) + "\n")
        sys.stderr = sys.stderr or lf
        sys.stdout = sys.stdout or lf
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=None, help=f"default {APP_PORT} (the next free port when another program holds it)")
    ap.add_argument("--app", action="store_true")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--edge", action="store_true", help="with --app: use the old Edge app window instead of the native one")
    ap.add_argument("--engine", action="store_true", help="no window: the engine for the Premiere panel (quits after 30 min unused)")
    a = ap.parse_args()
    apply_settings(settings())
    normal = a.port is None or a.port == APP_PORT
    a.port, srv = pick_port(a.port or APP_PORT, normal)
    print(f"port {a.port}" + ("" if srv else " (this app already runs there)"), flush=True)
    os.environ["LOCANDA_APP_PORT"] = str(a.port)       # the in-app chat's processes inherit it (bg.py delegates heavy jobs to this app)
    url = f"http://127.0.0.1:{a.port}/"
    # patch 193: the window opens through /owner?k=<key> (~/.locanda/owner_key, readable only on this PC): it gets the owner cookie, so
    # with «دخول المونتيرز» on it stays the owner while every remote page needs a sign-in. Never printed (the line below prints url).
    win_url = owner_url(url)
    if srv:
        SRV[0] = srv
    else:  # already running: just open another window on it
        try:         # an older server on the port (before patch 193) answers /owner with "not found": open the plain page there
            import urllib.request
            if not json.loads(urllib.request.urlopen(url + "api/ping", timeout=4).read() or b"{}").get("owner_boot"):
                win_url = url
        except Exception:  # noqa: BLE001
            win_url = url
        if a.app:
            print("already running: opening another window on it", flush=True)
            threading.Thread(target=adopt, args=(a.port,), daemon=True).start()
            try:
                shown = False if a.edge else native_window(win_url)
            except Exception as e:  # noqa: BLE001
                print("native window failed (2nd launch):", repr(e), flush=True)
                shown = False
            if not shown:
                print("opening the Edge window instead", flush=True)
                open_window(win_url)
            # adopt() may have taken the port over: closing this window must not kill the jobs / chats it is running now
            while SRV[0] and (Q.busy() or CH.any_running()):
                time.sleep(3)
        elif not a.no_browser:
            webbrowser.open(win_url)
        return
    print(f"Locanda app: {url}  (Ctrl+C to stop)")
    threading.Thread(target=team_boot, daemon=True).start()     # patch 164: the team sync, when it is on
    if a.engine:   # started by the Premiere panel (locanda://start): no window, quits when nobody used it for 30 min
        threading.Thread(target=auto_claude, daemon=True).start()
        LAST_PING[0] = time.time()

        def idle():
            while True:
                time.sleep(30)
                if not (Q.busy() or CH.any_running()) and time.time() - max(LAST_PING[0], PANEL["last"]) > 1800:
                    srv.shutdown()
                    return
        threading.Thread(target=idle, daemon=True).start()
        srv.serve_forever()
        return
    if not a.app:
        threading.Thread(target=auto_claude, daemon=True).start()
        if not a.no_browser:
            threading.Timer(0.6, lambda: webbrowser.open(win_url)).start()
        srv.serve_forever()
        return
    threading.Thread(target=watchdog, args=(srv,), daemon=True).start()
    threading.Thread(target=auto_claude, daemon=True).start()
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    shown = False
    if not a.edge:
        WINDOW["native"] = True
        try:
            shown = native_window(win_url)
        except Exception as e:  # noqa: BLE001  (WebView2 missing or broken: fall back to Edge)
            print("native window failed:", repr(e), flush=True)
        WINDOW["closed"] = True
    if not shown:
        print("opening the Edge window instead (native window unavailable)", flush=True)
        WINDOW["native"] = False
        open_window(win_url)
    t.join()   # keep serving until the watchdog says the window is gone and no job is running


if __name__ == "__main__":
    main()
