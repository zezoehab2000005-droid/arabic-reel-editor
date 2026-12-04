"""Team sync (patch 164): every editor runs their own copy of the app; Ziad's PC (the hub) gets every reel's SMALL files and a
tiny copy of every preview / final, the heavy files (raw, assets, builds, full renders) only for a reel Ziad asks for.

Engine: Syncthing (app/_bin/syncthing.exe, MPL-2.0, official build), run by the app on 127.0.0.1 only with our own API key,
home ~/.locanda/syncthing. Devices talk to each other directly (encrypted), through Syncthing's relays when they can't.

    one Syncthing folder per CLIENT folder: id "loc-<slug>", label = the client folder's name
    hub-and-spoke: editors know only the hub (no introducer), so two editors never see each other's files
    ONLY THE HUB ignores files (HUB_KEEP below, then "*"). Editors ignore nothing: an ignored file is never announced, so an
        editor that ignored its raw could never be pulled from. One exception (patch 178): editors hold /_team/material (videos
        Locanda sent, written only by the hub) until «تحميل الماتريال»; see MATERIAL below.
    "pull a reel" on the hub = "!/reels/<reel>" on top of the hub's ignores: that reel then syncs fully, both ways.
    editors accept the hub's folders by themselves (autoAcceptFolders): they land at <workspace>/<client name>.
    tiny copies: 06_render/lite/<same file name>.mp4, made on the editor's PC (LiteMaker), mtime = the full file's mtime
        (the app's version stamp of a render is its mtime). The app shows the lite one when the full one is not on the PC.

Settings (memory/app_settings.json "team"): {"on", "role": "hub" | "editor", "name", "hub": <device id>}.
"""
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

APP = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.join(APP, "_bin", "syncthing.exe")
HOME = os.environ.get("LOCANDA_SYNC_HOME") or os.path.join(os.path.expanduser("~"), ".locanda", "syncthing")
PORT = int(os.environ.get("LOCANDA_SYNC_PORT") or 8389)
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DETACHED = 0x00000008 | 0x00000200          # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP: keeps syncing after the app window closes
LOW = 0x00004000                            # BELOW_NORMAL_PRIORITY_CLASS (lite encodes never slow a render down)
VIDEO = (".mp4", ".mov", ".mxf", ".m4v", ".mkv", ".avi")
TRASH = {"type": "trashcan", "params": {"cleanoutDays": "30"}}     # a file the other side deleted / replaced stays 30 days in .stversions

# The hub takes these from every reel (Syncthing patterns, first match wins; "!" = take it). Measured 2026-11-17: a reel is
# 0.8-3.7 GB, these are 2-9 MB of it.
HUB_KEEP = [
    "!*.json", "!*.jsonl", "!*.md", "!*.txt", "!*.srt", "!*.vtt", "!*.csv",
    "!/reels/*/06_render/lite",                 # the tiny preview / final
    "!/reels/*/06_render/*.jpg",                # contact sheets
    "!/reels/*/06_render/cover/*.png", "!/reels/*/06_render/cover/*.jpg",
    "!/reels/*/03_plan/**/*.jpg", "!/reels/*/03_plan/**/*.png",         # note frames, client-change frames
    "!/reels/*/02_analysis/**/*.jpg",           # b-roll contact sheets
    "!/assets", "!/cover_styles", "!/_learn",   # the client's logo / fonts, cover styles, lessons
    "!/_team/material",                         # patch 178: videos Locanda sent an editor (held on the editor's PC until «تحميل الماتريال»)
    "*",
]
HEAD = "// Locanda team sync: written by the app (Settings > التيم). This PC takes the small files of every reel; the reels below come in full."


def slug(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:24]
    return f"loc-{s or 'client'}-{hashlib.sha1(name.encode('utf-8')).hexdigest()[:6]}"


def device_name(name, email=None):
    """An editor's Syncthing device name carries the account it is signed in with: "Ahmed <ahmed@x.com>" (patch 166), so the
    hub links the join request to the account by itself."""
    name = (name or "").strip()[:40]
    return f"{name} <{email}>" if email else name


def parse_device_name(s):
    """"Ahmed <ahmed@x.com>" -> ("Ahmed", "ahmed@x.com"); "Ahmed" -> ("Ahmed", None)."""
    m = re.fullmatch(r"\s*(.*?)\s*<([^<>\s]+)>\s*", s or "")
    return (m.group(1) or m.group(2), m.group(2).lower()) if m else ((s or "").strip(), None)


def glob_safe(name):
    """A reel name inside a Syncthing pattern: glob characters become '?' (escaping does not work on Windows)."""
    return re.sub(r"[\[\]*?{}!\\]", "?", name)


class ST:
    """One Syncthing instance (the tests run two of them on one PC with other homes / ports)."""

    def __init__(self, home=HOME, port=PORT, exe=EXE):
        self.home, self.port, self.exe = home, port, exe
        self.url = f"http://127.0.0.1:{port}"
        self._id = None

    # ---- process ----
    def key(self):
        f = os.path.join(self.home, "locanda_apikey")
        try:
            k = open(f, encoding="utf-8").read().strip()
            if len(k) >= 32:
                return k
        except OSError:
            pass
        os.makedirs(self.home, exist_ok=True)
        k = secrets.token_urlsafe(32)
        with open(f, "w", encoding="utf-8") as fh:
            fh.write(k)
        return k

    def api(self, method, path, body=None, timeout=15):
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(self.url + path, data=data, method=method,
                                     headers={"X-API-Key": self.key(), "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
        try:
            return json.loads(raw) if raw else {}
        except ValueError:
            return {}

    def running(self):
        try:
            return self.api("GET", "/rest/system/ping", timeout=3).get("ping") == "pong"
        except Exception:  # noqa: BLE001
            return False

    def cmd(self):
        return [self.exe, "serve", f"--home={self.home}", "--no-browser", f"--gui-address=127.0.0.1:{self.port}",
                f"--gui-apikey={self.key()}", "--no-upgrade"]

    def start(self, wait=40):
        if self.running():
            return True
        if not os.path.exists(self.exe):
            raise RuntimeError("برنامج المزامنة مش موجود في فولدر البرنامج (app/_bin/syncthing.exe): حدّث البرنامج")
        os.makedirs(self.home, exist_ok=True)
        env = {**os.environ, "STNODEFAULTFOLDER": "1", "STNOUPGRADE": "1"}
        log = open(os.path.join(self.home, "locanda_sync.log"), "ab")
        subprocess.Popen(self.cmd(), stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env,
                         creationflags=DETACHED | NOWIN, close_fds=True)
        t = time.time()
        while time.time() - t < wait:
            if self.running():
                return True
            time.sleep(0.7)
        raise RuntimeError("المزامنة ما اشتغلتش: شوف " + os.path.join(self.home, "locanda_sync.log"))

    def stop(self):
        try:
            self.api("POST", "/rest/system/shutdown", timeout=5)
        except Exception:  # noqa: BLE001
            pass

    # ---- config ----
    def my_id(self):
        if not self._id:
            self._id = self.api("GET", "/rest/system/status")["myID"]
        return self._id

    def setup(self, name, root, listen=None):
        """Once per start: our options, this device's name, where accepted folders land."""
        opts = {"urAccepted": -1, "crashReportingEnabled": False, "startBrowser": False, "autoUpgradeIntervalH": 0}
        if listen:                                       # tests: a second instance on the same PC
            opts.update(listenAddresses=listen, localAnnounceEnabled=False, globalAnnounceEnabled=False, relaysEnabled=False,
                        natEnabled=False)
        self.api("PATCH", "/rest/config/options", opts)
        if name:
            self.api("PATCH", f"/rest/config/devices/{self.my_id()}", {"name": name})
        if root:
            self.api("PATCH", "/rest/config/defaults/folder", {"path": root, "versioning": TRASH, "rescanIntervalS": 3600,
                                                               "fsWatcherEnabled": True})

    def devices(self):
        return [d for d in self.api("GET", "/rest/config/devices") if d["deviceID"] != self.my_id()]

    def add_device(self, dev, name, auto_accept=False, addresses=None):
        dev = dev.strip().upper()
        self.api("PUT", f"/rest/config/devices/{dev}", {"deviceID": dev, "name": name, "addresses": addresses or ["dynamic"],
                                                         "autoAcceptFolders": auto_accept, "introducer": False})

    def remove_device(self, dev):
        self.api("DELETE", f"/rest/config/devices/{dev}")

    def pending_devices(self):
        return self.api("GET", "/rest/cluster/pending/devices") or {}

    def dismiss_pending(self, dev):
        self.api("DELETE", "/rest/cluster/pending/devices?device=" + urllib.parse.quote(dev))

    def connections(self):
        return (self.api("GET", "/rest/system/connections") or {}).get("connections", {})

    def device_stats(self):
        """{device id: {"lastSeen": ISO time, ...}} (patch 166: the dashboard's "last seen")."""
        return self.api("GET", "/rest/stats/device") or {}

    def folders(self):
        return self.api("GET", "/rest/config/folders") or []

    def folder(self, fid):
        try:
            return self.api("GET", f"/rest/config/folders/{fid}")
        except urllib.error.HTTPError:
            return None

    def folder_status(self, fid):
        try:
            return self.api("GET", "/rest/db/status?folder=" + urllib.parse.quote(fid))
        except Exception:  # noqa: BLE001
            return {}

    def ignores(self, fid, lines):
        self.api("POST", "/rest/db/ignores?folder=" + urllib.parse.quote(fid), {"ignore": lines})

    def get_ignores(self, fid):
        return (self.api("GET", "/rest/db/ignores?folder=" + urllib.parse.quote(fid)) or {}).get("ignore") or []

    def default_ignores(self, lines):
        """Ignores a newly accepted folder starts with (patch 178: an editor holds Locanda's material from the first second)."""
        try:
            self.api("PUT", "/rest/config/defaults/ignores", {"lines": lines})
        except Exception:  # noqa: BLE001
            pass

    def scan(self, fid):
        try:
            self.api("POST", "/rest/db/scan?folder=" + urllib.parse.quote(fid))
        except Exception:  # noqa: BLE001
            pass

    def need(self, fid):
        """Files this PC still has to download for the folder (name, size)."""
        out, page = [], 1
        while True:
            r = self.api("GET", f"/rest/db/need?folder={urllib.parse.quote(fid)}&page={page}&perpage=500")
            got = (r.get("progress") or []) + (r.get("queued") or []) + (r.get("rest") or [])
            out += [(x.get("name", ""), int(x.get("size") or 0)) for x in got]
            if len(got) < 500:
                return out
            page += 1


# ---------------- the hub (Ziad's PC) ----------------
LIGHT_PARTS = ("06_render/lite", "05_build/storyboard/storyboard.html", "05_build/storyboard/lite")   # patch 166b: a reel's light copy


def hub_ignore_lines(pulled, light=(), editable=()):
    """pulled = reels that sync in full; light = reels whose light copy (tiny renders + compressed board) Locanda approved;
    editable = editors' reels the hub keeps an EDITABLE copy of (patch 167: everything but caches / old renders).
    All as glob_safe(reel name)."""
    return ([HEAD] + [f"!/reels/{p}" for p in sorted(pulled)]
            + [f"!/reels/{p}/{part}" for p in sorted(light) for part in LIGHT_PARTS]    # kept while pulled too
            + edit_lines(set(editable) - set(pulled)) + HUB_KEEP)


def pulled_of(lines):
    return {ln[len("!/reels/"):] for ln in lines if ln.startswith("!/reels/") and "/" not in ln[len("!/reels/"):]}


# ---------------- the hub's EDITABLE copy of editors' reels (patch 167) ----------------
# Locanda must be able to edit an editor's reel while that editor's PC is off (the client's changes come at night). A pulled reel
# needs the editor online at that moment, so the hub keeps, ahead of time, what editing + re-rendering needs: the raw, the analysis,
# the plan, the assets, the build inputs (talk_cut, Blender / AE scene clips) and the current renders. Left out (EDIT_SKIP): what the
# scripts write again by themselves or old archives. Measured 2026-11-17 on 40 real reels (PROGRESS-team.md): a reel is 0.2-6.4 GB
# (median 1.5 GB), its editable part 0.07-2.7 GB (median 0.7 GB; 29 of 74 GB for all 40). These files are NOT ignored on the hub, so they sync BOTH ways: Locanda's edits and
# renders reach the editor when his PC is back on (a file both changed = a .sync-conflict copy + the banner, team.conflicts).
EDIT_SKIP = (
    "_*",                                  # reel-level backups (_v2_backup, _v4_before_fix3 ...)
    "02_analysis/_*",                      # old analysis variants
    "04_assets/_*",                        # search / work leftovers (_music_search, client_changes/_peek is kept: small)
    "05_build/hf", "05_build/hf_*",        # the HyperFrames page, its copies of the assets, check snapshots: build.py writes them again
    "05_build/storyboard/*.png", "05_build/storyboard/*/*.png",     # board frames (~2.8 MB each): the small jpgs stay
    "05_build/blender/*/frames", "05_build/ae/*/frames", "05_build/ae/*/raw*",   # scene frame sequences: the scene clip stays
    "05_build/review_draft.mp4",           # the critic's draft
    "06_render/versions", "06_render/premiere", "06_render/web", "06_render/_*", "06_render/.*",   # old renders, exports, temp
)
EDIT_MODES = ("off", "fixes", "all")
EDIT_STAGES = ("fixes", "final", "delivered")          # mode "fixes" = reels that already have a preview (locanda.stage)


def edit_lines(reels):
    out = []
    for r in sorted(reels):
        out += [f"/reels/{r}/{s}" for s in EDIT_SKIP] + [f"!/reels/{r}/*"]
    return out


def editable_of(lines):
    """Reels with an editable copy in the hub's ignore lines ("!/reels/<r>/*": not a pull line, not a light line)."""
    return {ln[len("!/reels/"):-2] for ln in lines if ln.startswith("!/reels/") and ln.endswith("/*") and ln.count("/") == 3}


def _seg_match(pat, rel):
    """Syncthing-like: the pattern (relative to the reel) matches the path or one of its parent folders, segment by segment."""
    import fnmatch
    pp, rp = pat.split("/"), rel.replace("\\", "/").split("/")
    return len(rp) >= len(pp) and all(fnmatch.fnmatchcase(r, p) for p, r in zip(pp, rp))


def edit_skipped(rel):
    return any(_seg_match(p, rel) for p in EDIT_SKIP)


def edit_size_local(reel):
    """(editable bytes, all bytes) of a reel folder on THIS PC (the measurement; the hub uses edit_sizes from Syncthing's index)."""
    ed = tot = 0
    for dp, dns, fns in os.walk(reel):
        dns[:] = [d for d in dns if d != ".stversions"]
        for f in fns:
            p = os.path.join(dp, f)
            try:
                s = os.path.getsize(p)
            except OSError:
                continue
            tot += s
            if not edit_skipped(os.path.relpath(p, reel)):
                ed += s
    return ed, tot


def _walk_tree(nodes, prefix=""):
    """Syncthing's /rest/db/browse tree (list of {name, type, size, children} or the older dict form) -> [(path, size)]."""
    out = []
    if isinstance(nodes, dict):                                    # old API: {name: {..} | [modTime, size]}
        for k, v in nodes.items():
            if isinstance(v, dict):
                out += _walk_tree(v, prefix + k + "/")
            elif isinstance(v, list) and len(v) > 1:
                out.append((prefix + k, int(v[1] or 0)))
        return out
    for n in nodes or []:
        name = prefix + (n.get("name") or "")
        if n.get("children") is not None or "DIRECTORY" in str(n.get("type") or ""):
            out += _walk_tree(n.get("children") or [], name + "/")
        else:
            out.append((name, int(n.get("size") or 0)))
    return out


def edit_sizes(st, client):
    """{reel: [editable bytes, all bytes]} of every reel of a client, from Syncthing's global index (what the editors have, also
    the files this PC ignores): what an editable copy would bring."""
    tree = st.api("GET", f"/rest/db/browse?folder={urllib.parse.quote(slug(client))}&prefix=reels&levels=-1", timeout=60)
    out = {}
    for path, size in _walk_tree(tree):
        reel, _, rel = path.partition("/")
        if not rel:
            continue
        e = out.setdefault(reel, [0, 0])
        e[1] += size
        if not edit_skipped(rel):
            e[0] += size
    return out


def hub_editable(st, client, reels):
    """Set the editable reels of one client folder (its pull / light lines stay). Returns True when the ignores changed."""
    fid = slug(client)
    cur = st.get_ignores(fid)
    want = {glob_safe(r) for r in reels}
    if editable_of(cur) == want - pulled_of(cur):
        return False
    st.ignores(fid, hub_ignore_lines(pulled_of(cur), light_of(cur), want))
    st.scan(fid)
    return True


def hub_editable_reels(st, root):
    """Reel folders on this PC that have an editable copy (the hub's LiteMaker keeps their tiny copies fresh after Locanda renders)."""
    out = []
    for f in st.folders():
        try:
            pats = editable_of(st.get_ignores(f["id"]))
        except Exception:  # noqa: BLE001
            continue
        rd = os.path.join(f["path"], "reels")
        try:
            names = os.listdir(rd)
        except OSError:
            continue
        out += [os.path.join(rd, n) for n in names if glob_safe(n) in pats]
    return out


# ---------------- Locanda's rules and lessons reach the editors (patch 167) ----------------
# The skill reads $S/memory/ziad-rules.md, lessons.md (and edits-log.md, references/idea-bank.md) on every chat. An update never
# replaces memory/ (updater KEEP), so an editor's PC stayed on the copy it was installed with. Now: one more Syncthing folder,
# "loc-team-global" = <workspace>/_locanda_team/, SEND-ONLY on the hub (an editor can never change Locanda's copy) and
# receive-only on the editors. The hub app copies its files in; the editor app installs them over its own:
#     Locanda's text replaces the old one, and lines Claude (or the editor) wrote ON THAT PC since the last install are kept at
#     the end under "## Learned on this PC" (never lost, never sent back). First install: the old file is kept as .before_team.
GLOBAL_ID = "loc-team-global"
GLOBAL_LABEL = "_locanda_team"
GLOBAL_FILES = ("memory/ziad-rules.md", "memory/lessons.md", "memory/edits-log.md", "references/idea-bank.md")
LOCAL_HEAD = "## Learned on this PC"
LOCAL_NOTE = ("<!-- locanda team (patch 167): everything ABOVE this heading is Locanda's copy and is replaced when Locanda updates it; "
              "lines written on this PC stay below -->")


def _read(p):
    try:
        return open(p, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError):
        return None


def _write_atomic(p, text):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, p)


def hub_global_copy(src_root, dst_dir):
    """The hub: copy Locanda's files into the shared folder when they changed. Returns the files copied."""
    done = []
    for rel in GLOBAL_FILES:
        t = _read(os.path.join(src_root, rel))
        if t is None:
            continue
        dst = os.path.join(dst_dir, rel)
        if _read(dst) != t:
            _write_atomic(dst, t)
            done.append(rel)
    return done


def hub_global_share(st, root, devs):
    """The hub: the send-only folder <root>/_locanda_team shared with these editor devices (made the first time)."""
    path = os.path.join(root, GLOBAL_LABEL)
    os.makedirs(path, exist_ok=True)
    f = st.folder(GLOBAL_ID)
    want = sorted(set(devs))
    if f is None:
        st.api("PUT", f"/rest/config/folders/{GLOBAL_ID}", {
            "id": GLOBAL_ID, "label": GLOBAL_LABEL, "path": path, "type": "sendonly", "versioning": TRASH, "rescanIntervalS": 3600,
            "fsWatcherEnabled": True, "devices": [{"deviceID": st.my_id()}] + [{"deviceID": d} for d in want]})
        return True
    have = sorted(d["deviceID"] for d in f.get("devices", []) if d["deviceID"] != st.my_id())
    if have == want and f.get("type") == "sendonly":
        return False
    f["type"] = "sendonly"
    f["devices"] = [{"deviceID": st.my_id()}] + [{"deviceID": d} for d in want]
    st.api("PUT", f"/rest/config/folders/{GLOBAL_ID}", f)
    return True


def merge_global(new, local, base):
    """An editor's file after Locanda's copy changed: Locanda's text + the lines written on this PC since the last install.
    new = Locanda's new text, local = this PC's file now (None = missing), base = Locanda's text installed last time (None = never)."""
    local = local or ""
    main, _, extra = local.partition(LOCAL_HEAD)
    extra_lines = [ln for ln in extra.splitlines()[1:] if ln.strip() and ln.strip() != LOCAL_NOTE]
    if base is not None:
        seen = {ln.strip() for ln in base.splitlines()}
        extra_lines += [ln for ln in main.replace(LOCAL_NOTE, "").splitlines() if ln.strip() and ln.strip() not in seen]
    have = {ln.strip() for ln in new.splitlines()}
    keep, dup = [], set()
    for ln in extra_lines:
        k = ln.strip()
        if k not in have and k not in dup:
            keep.append(ln)
            dup.add(k)
    out = new.rstrip("\n") + "\n"
    if keep:
        out += f"\n{LOCAL_NOTE}\n{LOCAL_HEAD} (Claude or you wrote these here; Locanda has not reviewed them)\n" + "\n".join(keep) + "\n"
    return out


def editor_global_install(st, dst_root, state_dir):
    """An editor: Locanda's files from the receive-only folder -> this PC's memory / references. Returns the files installed."""
    f = st.folder(GLOBAL_ID)
    if f is None:
        return []
    if f.get("type") != "receiveonly":                          # auto-accepted as send-receive: Locanda's copy is read only here
        f["type"] = "receiveonly"
        st.api("PUT", f"/rest/config/folders/{GLOBAL_ID}", f)
    done = []
    for rel in GLOBAL_FILES:
        new = _read(os.path.join(f["path"], rel))
        if not new or ".sync-conflict-" in rel:
            continue
        bp = os.path.join(state_dir, rel.replace("/", "__") + ".base")
        base = _read(bp)
        if base == new:
            continue
        dst = os.path.join(dst_root, rel)
        local = _read(dst)
        if base is None and local is not None and local != new and not os.path.exists(dst + ".before_team"):
            shutil.copy2(dst, dst + ".before_team")             # first install: what this PC had stays next to it
        _write_atomic(dst, merge_global(new, local, base))
        _write_atomic(bp, new)
        done.append(rel)
    return done


# ---------------- a client made on an editor's PC reaches the hub (patch 167) ----------------
def editor_offer_clients(st, root, hub, clients):
    """An editor: every client folder of this PC that is not synced yet becomes a folder shared with Locanda (no ignores, like
    every editor folder). Locanda's app accepts it by itself (or asks Locanda when the name clashes). Returns the clients offered."""
    have = {os.path.normcase(os.path.normpath(f["path"])) for f in st.folders()}
    ids = {f["id"] for f in st.folders()}
    done = []
    for c in clients:
        p = os.path.join(root, c)
        fid = slug(c)
        if c.startswith(("_", ".")) or os.path.normcase(os.path.normpath(p)) in have or fid in ids:
            continue
        st.api("PUT", f"/rest/config/folders/{fid}", {
            "id": fid, "label": c, "path": p, "type": "sendreceive", "versioning": TRASH, "rescanIntervalS": 3600,
            "fsWatcherEnabled": True, "devices": [{"deviceID": st.my_id()}, {"deviceID": hub}]})
        done.append(c)
    return done


def pending_folders(st):
    """[{id, dev, label, t}] folders other devices offer this PC."""
    out = []
    for fid, v in (st.api("GET", "/rest/cluster/pending/folders") or {}).items():
        for dev, o in ((v or {}).get("offeredBy") or {}).items():
            out.append({"id": fid, "dev": dev, "label": (o or {}).get("label") or fid, "time": (o or {}).get("time") or ""})
    return out


def dismiss_folder(st, fid, dev):
    st.api("DELETE", f"/rest/cluster/pending/folders?folder={urllib.parse.quote(fid)}&device={urllib.parse.quote(dev)}")


def safe_client_name(label):
    n = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", label or "").strip().strip(".")[:80]
    return "" if not n or n.startswith(("_", ".")) else n


def offer_clash(st, root, fid, label):
    """None = the hub can take this offered client as is; else why not (the name is taken here)."""
    name = safe_client_name(label)
    if not name:
        return "bad_name"
    if st.folder(fid) is not None:
        return "shared"                   # Locanda has this client and shares it with others (not with this editor)
    p = os.path.normcase(os.path.normpath(os.path.join(root, name)))
    if any(os.path.normcase(os.path.normpath(f["path"])) == p for f in st.folders()):
        return "other_id"                 # same folder synced under another id (e.g. different upper / lower case)
    if os.path.exists(os.path.join(root, name)):
        return "local"                    # Locanda has a client with this name, not shared with anyone
    return None


def hub_accept_offer(st, root, fid, label, dev):
    """Take an editor's new client: the hub's whitelist ignores are written BEFORE the folder exists (nothing heavy ever starts)."""
    name = safe_client_name(label)
    path = os.path.join(root, name)
    os.makedirs(os.path.join(path, "reels"), exist_ok=True)      # the client shows in Locanda's list before its first reel arrives
    with open(os.path.join(path, ".stignore"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(hub_ignore_lines(set())) + "\n")
    st.api("PUT", f"/rest/config/folders/{fid}", {
        "id": fid, "label": name, "path": path, "type": "sendreceive", "versioning": TRASH, "rescanIntervalS": 3600,
        "fsWatcherEnabled": True, "devices": [{"deviceID": st.my_id()}, {"deviceID": dev}]})
    return name


def hub_merge_offer(st, root, fid, label, dev):
    """Name clash, Locanda chose «the same client»: his client folder is shared with this editor (the two folders merge; a file
    both have in different versions becomes a .sync-conflict copy)."""
    f = st.folder(fid)
    if f is not None:
        if not any(d["deviceID"] == dev for d in f.get("devices", [])):
            f["devices"] = f.get("devices", []) + [{"deviceID": dev}]
            st.api("PUT", f"/rest/config/folders/{fid}", f)
        return f.get("label") or label
    name = safe_client_name(label)
    if slug(name) != fid:
        raise ValueError("اسم العميل عند الإيديتور مختلف في الحروف الكبيرة / الصغيرة: خليه يغيّر الاسم عنده")
    hub_share(st, root, name, dev, on=True)
    return name


def light_of(lines):
    suf = "/" + LIGHT_PARTS[2]
    return {ln[len("!/reels/"):-len(suf)] for ln in lines if ln.startswith("!/reels/") and ln.endswith(suf)}


def hub_light(st, client, reel, on=True):
    """Offer (or stop offering) one reel's light copy to the editors of its client (patch 166b: only after Locanda approves)."""
    fid = slug(client)
    if st.folder(fid) is None:
        raise ValueError("العميل ده مش متشارك مع حد لسه")
    cur = st.get_ignores(fid)
    light = light_of(cur)
    (light.add if on else light.discard)(glob_safe(reel))
    st.ignores(fid, hub_ignore_lines(pulled_of(cur), light, editable_of(cur)))      # 167: keep the editable copies
    st.scan(fid)
    return sorted(light)


def hub_light_reels(st, root):
    """Reel folders on this PC whose light copy is offered (the hub's LiteMaker makes tiny renders + boards only for these)."""
    out = []
    for f in st.folders():
        try:
            pats = light_of(st.get_ignores(f["id"]))
        except Exception:  # noqa: BLE001
            continue
        rd = os.path.join(f["path"], "reels")
        try:
            names = os.listdir(rd)
        except OSError:
            continue
        out += [os.path.join(rd, n) for n in names if glob_safe(n) in pats]
    return out


# ---------------- requests: an editor asks for a reel's light copy / the whole reel; Locanda approves (patch 166b) ----------------
REQ_DIR = os.path.join("_team", "requests")          # <client>/_team/requests/<dev7>.json, written only by that editor's PC
APPROVED = os.path.join("_team", "approved.json")     # <client>/_team/approved.json, written only by the hub


def _jload(p, default):
    try:
        return json.load(open(p, encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _jsave(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def request(client_dir, dev7, who, reel, kind, on=True):
    p = os.path.join(client_dir, REQ_DIR, f"{_fkey(dev7)}.json")
    d = _jload(p, {})
    d["who"] = who
    reels = d.setdefault("reels", {})
    if on:
        reels[reel] = {"kind": kind, "t": int(time.time())}
    else:
        reels.pop(reel, None)
    _jsave(p, d)


def requests_of(client_dir):
    """[{dev, who, reel, kind, t}] from every editor's request file of the client."""
    d = os.path.join(client_dir, REQ_DIR)
    out = []
    try:
        names = [n for n in os.listdir(d) if n.endswith(".json") and ".sync-conflict-" not in n]
    except OSError:
        return out
    for n in names:
        j = _jload(os.path.join(d, n), {})
        for r, v in (j.get("reels") or {}).items():
            out.append({"dev": n[:-5], "who": j.get("who") or n[:-5], "reel": r, "kind": v.get("kind") or "light", "t": v.get("t") or 0})
    return out


def approved(client_dir):
    return _jload(os.path.join(client_dir, APPROVED), {})


def set_approved(client_dir, reel, kind, by_dev=None):
    a = approved(client_dir)
    a.setdefault(reel, {})[kind] = {"t": int(time.time()), "for": by_dev}
    _jsave(os.path.join(client_dir, APPROVED), a)


def is_pulled(st, client, reel):
    try:
        return glob_safe(reel) in pulled_of(st.get_ignores(slug(client)))
    except Exception:  # noqa: BLE001
        return False


def hub_share(st, root, client, dev, on=True):
    """Share (or stop sharing) one client folder with one editor. The folder is made the first time, ignores first."""
    fid = slug(client)
    path = os.path.join(root, client)
    if not os.path.isdir(path):
        raise ValueError(f"مفيش عميل اسمه {client}")
    f = st.folder(fid)
    if f is None:
        if not on:
            return
        with open(os.path.join(path, ".stignore"), "w", encoding="utf-8") as fh:      # before the folder exists: nothing heavy ever starts
            fh.write("\n".join(hub_ignore_lines(set())) + "\n")
        st.api("PUT", f"/rest/config/folders/{fid}", {
            "id": fid, "label": client, "path": path, "type": "sendreceive", "versioning": TRASH, "rescanIntervalS": 3600,
            "fsWatcherEnabled": True, "devices": [{"deviceID": st.my_id()}, {"deviceID": dev}]})
        return
    devs = [d for d in f.get("devices", []) if d["deviceID"] != dev]
    if on:
        devs.append({"deviceID": dev})
    f["devices"] = devs
    st.api("PUT", f"/rest/config/folders/{fid}", f)


def hub_pull(st, client, reel, on=True):
    fid = slug(client)
    if st.folder(fid) is None:
        raise ValueError("العميل ده مش متشارك مع حد لسه")
    cur = st.get_ignores(fid)
    pulled = pulled_of(cur)
    (pulled.add if on else pulled.discard)(glob_safe(reel))
    st.ignores(fid, hub_ignore_lines(pulled, light_of(cur), editable_of(cur)))      # 167: keep the editable copies
    st.scan(fid)
    return sorted(pulled)


def reel_need(st, client, reel):
    """Bytes / files this PC still waits for in one reel (the hub after a pull)."""
    pre = f"reels/{reel}/"
    try:
        items = [(n, s) for n, s in st.need(slug(client)) if n.replace("\\", "/").startswith(pre)]
    except Exception:  # noqa: BLE001
        return {"files": 0, "bytes": 0}
    return {"files": len(items), "bytes": sum(s for _, s in items)}


def hub_refresh(st, client):
    """Write the hub's ignores again from what they say now (picks up new HUB_KEEP lines, e.g. patch 178's material)."""
    fid = slug(client)
    cur = st.get_ignores(fid)
    new = hub_ignore_lines(pulled_of(cur), light_of(cur), editable_of(cur))
    if [x.strip() for x in cur if x.strip()] != [x.strip() for x in new if x.strip()]:
        st.ignores(fid, new)
        st.scan(fid)


# ---------------- a video Locanda sends an editor (patch 178) ----------------
# Locanda's PC puts the video(s) in <client>/_team/material/<reel>/ (written ONLY by the hub) and hard-links them into its own reel's
# 01_raw (no 2nd copy). The hub always offers _team/material (HUB_KEEP); the reel itself is not pulled, so nothing else heavy moves.
# An editor's PC HOLDS _team/material (the only thing an editor ignores: editors never write there, so the "editors ignore nothing"
# rule for their own files still holds) until the editor presses «تحميل الماتريال»: "!/_team/material/<reel>" goes above the hold.
# When the material is complete it is hard-linked into the editor's reels/<reel>/01_raw. holder.json "job" (hub-written) says
# which files and how big; the editor's own state (seen / downloading / done) is local: <root>/_team_log/jobs.json.
MATERIAL = "_team/material"
ED_HEAD = "// Locanda team sync (editor): videos Locanda sent are held until «تحميل الماتريال» in the app; the lines above the hold are the released ones."
ED_HOLD = "/" + MATERIAL


def material_dir(client_dir, reel):
    return os.path.join(client_dir, *MATERIAL.split("/"), reel)


def released_of(lines):
    pre = f"!/{MATERIAL}/"
    return {ln[len(pre):] for ln in lines if ln.startswith(pre)}


def editor_ignore_lines(released, cur=()):
    """The editor's ignores: our head, the released reels, the hold, then any other line already there (kept as is)."""
    pre = f"!/{MATERIAL}/"
    other = [ln for ln in cur if ln.strip() and ln != ED_HEAD and ln != ED_HOLD and not ln.startswith(pre)]
    return [ED_HEAD] + [pre + r for r in sorted(released)] + [ED_HOLD] + other


def editor_hold(st, fid):
    """Make sure an editor's client folder holds Locanda's material (idempotent; keeps the released reels)."""
    cur = st.get_ignores(fid)
    new = editor_ignore_lines(released_of(cur), cur)
    if [x for x in cur if x.strip()] != new:
        st.ignores(fid, new)
        return True
    return False


def editor_release(st, client, reel, on=True):
    fid = slug(client)
    cur = st.get_ignores(fid)
    rel = released_of(cur)
    (rel.add if on else rel.discard)(glob_safe(reel))
    st.ignores(fid, editor_ignore_lines(rel, cur))
    if not on:
        # patch 178b «وقّف»: a new ignore line does not stop a file that is already downloading (measured: ~8 MB/s went on).
        # Pausing the folder for a moment cuts it; it comes back at once with the reel held, so the client's small files keep
        # syncing. The half-done file (~syncthing~*.tmp) stays and is reused on «كمّل» (keepTemporariesH 720 on editors).
        try:
            st.api("PATCH", f"/rest/config/folders/{fid}", {"paused": True})
            time.sleep(2)
        finally:
            st.api("PATCH", f"/rest/config/folders/{fid}", {"paused": False})
    st.scan(fid)


def is_released(st, client, reel):
    try:
        return glob_safe(reel) in released_of(st.get_ignores(slug(client)))
    except Exception:  # noqa: BLE001
        return False


def partial_bytes(st, fid, prefix):
    """Bytes already pulled of files that are still downloading (Syncthing's DownloadProgress event, every ~5 s): {name: done}."""
    try:
        evs = st.api("GET", "/rest/events?events=DownloadProgress&since=0&limit=1&timeout=1", timeout=8) or []
    except Exception:  # noqa: BLE001
        return {}
    out = {}
    for e in evs[-1:]:
        for name, p in ((e.get("data") or {}).get(fid) or {}).items():
            n = name.replace("\\", "/")
            if n.startswith(prefix):
                out[n[len(prefix):]] = int((p or {}).get("bytesDone") or 0)
    return out


def material_state(st, client_dir, client, reel, job):
    """{total, have, files, done_files, state: held | waiting | downloading | done, hub_online} for an editor's job."""
    files = [f for f in (job or {}).get("files") or [] if f.get("name")]
    total = int((job or {}).get("bytes") or sum(int(f.get("size") or 0) for f in files))
    md = material_dir(client_dir, reel)
    done_names = set()
    for f in files:
        try:
            if os.path.getsize(os.path.join(md, f["name"])) == int(f.get("size") or -1):
                done_names.add(f["name"])
        except OSError:
            pass
    have = sum(int(f.get("size") or 0) for f in files if f["name"] in done_names)
    out = {"total": total, "files": len(files), "done_files": len(done_names), "have": have}
    if files and len(done_names) == len(files):
        return {**out, "have": total, "state": "done"}
    if not (st and st.running()):
        return {**out, "state": "held", "sync_off": True}
    if not is_released(st, client, reel):
        return {**out, "state": "held"}
    prefix = f"{MATERIAL}/{reel}/"
    part = partial_bytes(st, slug(client), prefix)
    out["have"] = have + sum(v for k, v in part.items() if k not in done_names)
    out["state"] = "downloading" if part else "waiting"
    return out


def link_material(client_dir, reel, files):
    """The finished material -> the reel's 01_raw as hard links (same drive: no 2nd copy; else a copy). Returns the names added."""
    md = material_dir(client_dir, reel)
    raw = os.path.join(client_dir, "reels", reel, "01_raw")
    os.makedirs(raw, exist_ok=True)
    added = []
    for f in files:
        src, dst = os.path.join(md, f["name"]), os.path.join(raw, f["name"])
        if os.path.exists(dst) or not os.path.exists(src):
            continue
        try:
            os.link(src, dst)
        except OSError:
            shutil.copy2(src, dst)
        added.append(f["name"])
    return added


# ---------------- tiny copies (editors) ----------------
def lite_dir(reel):
    return os.path.join(reel, "06_render", "lite")


def lite_args(src, dst, final):
    # preview: 540 wide, ~450 kb/s (about 4 MB a minute). final: 720 wide, ~1.2 Mb/s (about 9 MB a minute)
    w, vb, mx = (720, "1200k", "1600k") if final else (540, "450k", "650k")
    return ["-v", "error", "-y", "-i", src, "-map", "0:v:0", "-map", "0:a:0?", "-vf", f"scale={w}:-2", "-c:v", "libx264",
            "-preset", "medium", "-b:v", vb, "-maxrate", mx, "-bufsize", "1300k", "-pix_fmt", "yuv420p", "-c:a", "aac",
            "-b:a", "64k", "-ac", "2", "-movflags", "+faststart", dst]


def make_lite(reel, name, ffmpeg="ffmpeg"):
    src = os.path.join(reel, "06_render", name)
    dst = os.path.join(lite_dir(reel), name)
    os.makedirs(lite_dir(reel), exist_ok=True)
    tmp = dst + ".part.mp4"
    final = name == os.path.basename(os.path.normpath(reel)) + ".mp4"
    r = subprocess.run([ffmpeg] + lite_args(src, tmp, final), capture_output=True, creationflags=NOWIN | LOW)
    if r.returncode or not os.path.exists(tmp):
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise RuntimeError((r.stderr or b"").decode("utf-8", "replace")[-400:])
    mt = os.path.getmtime(src)
    os.utime(tmp, (mt, mt))
    os.replace(tmp, dst)
    os.utime(dst, (mt, mt))
    return dst


def lite_todo(reel, max_age_days=30):
    """Top-level renders of the reel whose tiny copy is missing or older (same mtime = same version)."""
    out = os.path.join(reel, "06_render")
    if not os.path.isdir(out):
        return []
    todo = []
    for f in os.listdir(out):
        if not f.lower().endswith(".mp4") or f.endswith(("_raw.mp4", ".part.mp4")):
            continue
        p = os.path.join(out, f)
        try:
            mt, size = os.path.getmtime(p), os.path.getsize(p)
        except OSError:
            continue
        if time.time() - mt > max_age_days * 86400 or time.time() - mt < 20 or size < 10000:   # old, or still being written
            continue
        lp = os.path.join(lite_dir(reel), f)
        if not os.path.exists(lp) or abs(os.path.getmtime(lp) - mt) > 1:
            todo.append(f)
    return todo


BOARD_FRAME = re.compile(r"^s\d+-\d+\.png$")


def board_lite_todo(reel):
    """Storyboard frames (05_build/storyboard/sN-M.png, ~2 MB each) whose small jpg (storyboard/lite/sN-M.jpg) is missing or older."""
    bd = os.path.join(reel, "05_build", "storyboard")
    try:
        names = [n for n in os.listdir(bd) if BOARD_FRAME.match(n)]
    except OSError:
        return []
    out = []
    for n in names:
        lp = os.path.join(bd, "lite", n[:-4] + ".jpg")
        try:
            mt = os.path.getmtime(os.path.join(bd, n))
            if time.time() - mt >= 20 and (not os.path.exists(lp) or abs(os.path.getmtime(lp) - mt) > 1):
                out.append(n)
        except OSError:
            continue
    return out


def make_board_lite(reel, n, width=540):
    """One storyboard frame -> a ~60 KB jpg with the png's mtime (same version stamp)."""
    from PIL import Image
    bd = os.path.join(reel, "05_build", "storyboard")
    src, dst = os.path.join(bd, n), os.path.join(bd, "lite", n[:-4] + ".jpg")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with Image.open(src) as im:
        im = im.convert("RGB")
        if im.width > width:
            im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
        tmp = dst + ".tmp"
        im.save(tmp, "JPEG", quality=72, optimize=True)
    os.replace(tmp, dst)
    mt = os.path.getmtime(src)
    os.utime(dst, (mt, mt))
    return dst


class LiteMaker(threading.Thread):
    """Every minute, a tiny copy of each new preview / final in the synced clients' reels. Editors: so Locanda sees their work.
    The hub too (patch 166b): Locanda's own renders are held back by its whitelist, so without the tiny copy an editor on that
    client saw Locanda's plans and chat but never a video. Only renders made on THIS PC (made_elsewhere)."""

    def __init__(self, reels_fn, ffmpeg="ffmpeg", every=60, st=None, root=None, max_age_days=30):
        super().__init__(daemon=True)
        self.reels_fn, self.ffmpeg, self.every, self.max_age_days = reels_fn, ffmpeg, every, max_age_days
        self.st, self.root = st, root          # patch 166: with them, a render that came from ANOTHER PC is left to that PC
        self.stop_ev = threading.Event()
        self.last = {}
        self.made, self.err = 0, ""

    def made_elsewhere(self, reel, f, sub="06_render"):
        """True when Syncthing says another device made this render (it reached this PC through the sync): only the PC that
        rendered makes the tiny copy, so two PCs never encode the same lite file (that made .sync-conflict copies)."""
        if not (self.st and self.root):
            return False
        try:
            rel = os.path.relpath(os.path.join(reel, sub, f), self.root).replace("\\", "/")
            client, rest = rel.split("/", 1)
            r = self.st.api("GET", f"/rest/db/file?folder={urllib.parse.quote(slug(client))}&file={urllib.parse.quote(rest)}")
            by = ((r or {}).get("global") or {}).get("modifiedBy") or ""
            return bool(by) and by != self.st.my_id()[:7]
        except Exception:  # noqa: BLE001  (not in a synced folder / Syncthing busy: make it, as before)
            return False

    def run(self):
        print("lite maker: started", flush=True)
        while not self.stop_ev.is_set():
            try:
                for reel in self.reels_fn():
                    for f in lite_todo(reel, self.max_age_days):
                        k = os.path.join(reel, "06_render", f)
                        try:
                            sz = os.path.getsize(k)
                            if self.last.get(k) != sz:      # size must stay the same across two looks (render finished)
                                self.last[k] = sz
                                continue
                            if self.made_elsewhere(reel, f):
                                continue
                            make_lite(reel, f, self.ffmpeg)
                            self.made += 1
                            print("lite maker: made", k, flush=True)
                        except Exception as e:  # noqa: BLE001
                            self.err = f"{f}: {e}"[:300]
                            print("lite maker:", self.err, flush=True)
                    for n in board_lite_todo(reel):          # patch 166b: the storyboard, compressed (~60 KB a frame)
                        try:
                            if not self.made_elsewhere(reel, n, os.path.join("05_build", "storyboard")):
                                make_board_lite(reel, n)
                        except Exception as e:  # noqa: BLE001
                            self.err = f"{n}: {e}"[:300]
            except Exception as e:  # noqa: BLE001
                import traceback
                self.err = repr(e)[:300]
                print("lite maker:", traceback.format_exc(), flush=True)
            self.stop_ev.wait(self.every)


# ---------------- who works on a reel ----------------
def mark(reel, name, what):
    """03_plan/team.json: the last person who worked on the reel (a small file, so the hub and the editor both see it)."""
    if not name:
        return
    f = os.path.join(reel, "03_plan", "team.json")
    try:
        d = json.load(open(f, encoding="utf-8")) if os.path.exists(f) else {}
    except (OSError, ValueError):
        d = {}
    d.setdefault("created_by", name)
    d.update(by=name, at=int(time.time()), what=what)
    try:
        with open(f, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False, indent=1)
    except OSError:
        pass


def who(reel):
    """Who worked on the reel last (and who made it): from the activity logs (one file per PC, patch 166); the old shared
    03_plan/team.json only when no log mentions the reel yet."""
    client_dir, name = os.path.dirname(os.path.dirname(reel)), os.path.basename(reel)
    root = os.path.dirname(client_dir)
    evs = [e for e in read_jsonl([p for _, p in activity_files(root, [os.path.basename(client_dir)], months=3)]) if e.get("reel") == name]
    if evs:
        evs.sort(key=lambda e: e.get("t", 0))
        made = next((e for e in evs if e.get("what") == "new"), evs[0])
        last = evs[-1]
        return {"by": last.get("who") or "", "at": last.get("t"), "what": last.get("what"), "created_by": made.get("who") or ""}
    f = os.path.join(reel, "03_plan", "team.json")
    try:
        return json.load(open(f, encoding="utf-8")) if os.path.exists(f) else {}
    except (OSError, ValueError):
        return {}


def conflicts(reel):
    """Syncthing's ".sync-conflict-" copies in the reel and its client's own files (two PCs changed one file at the same time:
    one version won, the other is that copy). The reel page shows them so nothing is lost silently."""
    client_dir = os.path.dirname(os.path.dirname(reel))
    out = []
    for base, deep in ((reel, True), (client_dir, False)):
        for dp, dns, fns in os.walk(base):
            if not deep:
                dns[:] = [d for d in dns if d in ("_learn", "assets", "cover_styles")]
            else:
                dns[:] = [d for d in dns if d not in ("05_build", ".stversions", "lite")]
            out += [os.path.relpath(os.path.join(dp, f), client_dir) for f in fns if ".sync-conflict-" in f]
            if len(out) >= 20:
                return out[:20]
    return out


# ---------------- activity log (patch 166) ----------------
# Every app writes what its person does in a client (one json line per action) to <client>/_team/activity/<key>-<YYYY-MM>.jsonl:
# one file per device and month, so two PCs never write the same file (no sync conflicts) and files stay small. The hub's
# whitelist takes *.jsonl, so every editor's log reaches Locanda's PC. The hub ALSO writes what Syncthing saw change, by which
# device, to <root>/_team_log/ (never synced: an editor can't edit or erase it).
ACT = os.path.join("_team", "activity")


def _fkey(s):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", s or "local").strip("_")[:40] or "local"


def log_event(client_dir, key, ev):
    """Append one action. key = this device (its short Syncthing id, or "local"); ev = {who, email, reel, what, detail}."""
    if not client_dir or not os.path.isdir(client_dir):
        return
    d = os.path.join(client_dir, ACT)
    try:
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, f"{_fkey(key)}-{time.strftime('%Y-%m')}.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": int(time.time()), "dev": key, **ev}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _tail_lines(path, max_bytes=400_000):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            n = f.tell()
            f.seek(max(0, n - max_bytes))
            data = f.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    lines = data.splitlines()
    return lines[1:] if n > max_bytes else lines         # the first line may be cut


def read_jsonl(paths, since=0):
    out = []
    for p in paths:
        for ln in _tail_lines(p):
            try:
                e = json.loads(ln)
            except ValueError:
                continue
            if isinstance(e, dict) and int(e.get("t") or 0) >= since:
                out.append(e)
    return out


def activity_files(root, clients, months=2):
    """The newest `months` monthly files of every client's activity folder, as (client, path)."""
    keep = {time.strftime("%Y-%m", time.localtime(time.time() - 31 * 86400 * i)) for i in range(months)}
    out = []
    for c in clients:
        d = os.path.join(root, c, ACT)
        try:
            names = os.listdir(d)
        except OSError:
            continue
        out += [(c, os.path.join(d, n)) for n in names if n.endswith(".jsonl") and n[-13:-6] in keep]
    return out


def changes_dir(root):
    return os.path.join(root, "_team_log")


class ChangeWatcher(threading.Thread):
    """The hub: Syncthing's file-change events -> <root>/_team_log/changes-<YYYY-MM>.jsonl, grouped per minute as
    {t, dev (short id of the device that changed it, "me" = this PC), client, reel, area (first folder in the reel), n, del, sample}."""
    SKIP = (".stversions", ".stfolder", "_team/", "06_render/lite/", ".stignore")

    def __init__(self, st, root, every=60):
        super().__init__(daemon=True)
        self.st, self.root, self.every = st, root, every
        self.stop_ev = threading.Event()
        self.err = ""
        self.buf = {}

    def _state_file(self):
        return os.path.join(changes_dir(self.root), ".events.json")

    def run(self):
        os.makedirs(changes_dir(self.root), exist_ok=True)
        try:
            start = self.st.api("GET", "/rest/system/status").get("startTime")
            s = json.load(open(self._state_file(), encoding="utf-8"))
            since = s["since"] if s.get("start") == start else 0      # Syncthing restarted: its event ids start again
        except Exception:  # noqa: BLE001
            start, since = None, 0
        last_flush = time.time()
        while not self.stop_ev.is_set():
            try:
                evs = self.st.api("GET", f"/rest/events?events=LocalChangeDetected,RemoteChangeDetected&since={since}&timeout=30",
                                  timeout=45) or []
                for e in evs:
                    since = max(since, int(e.get("id") or 0))
                    self.add(e.get("data") or {}, e.get("type"))
                self.err = ""
            except Exception as e:  # noqa: BLE001  (Syncthing restarting / stopped: try again)
                self.err = str(e)[:200]
                self.stop_ev.wait(10)
            if time.time() - last_flush >= self.every:
                self.flush()
                last_flush = time.time()
                try:
                    with open(self._state_file(), "w", encoding="utf-8") as f:
                        json.dump({"since": since, "start": start}, f)
                except OSError:
                    pass
        self.flush()

    def add(self, d, typ):
        path = (d.get("path") or "").replace("\\", "/")
        if not path or any(s in path + "/" for s in self.SKIP) or d.get("folder") == GLOBAL_ID:   # 167: Locanda's own rules copy
            return
        parts = path.split("/")
        reel = parts[1] if parts[0] == "reels" and len(parts) > 2 else ""
        area = parts[2] if reel and len(parts) > 3 else ("" if reel else parts[0] if len(parts) > 1 else "")
        dev = "me" if typ == "LocalChangeDetected" else (d.get("modifiedBy") or "?")
        k = (dev, d.get("label") or d.get("folder") or "", reel, area)
        g = self.buf.setdefault(k, {"n": 0, "del": 0, "sample": []})
        g["n"] += 1
        if d.get("action") == "deleted":
            g["del"] += 1
        if len(g["sample"]) < 3 and parts[-1] not in g["sample"]:
            g["sample"].append(parts[-1])

    def flush(self):
        if not self.buf:
            return
        buf, self.buf = self.buf, {}
        t = int(time.time())
        try:
            with open(os.path.join(changes_dir(self.root), f"changes-{time.strftime('%Y-%m')}.jsonl"), "a", encoding="utf-8") as f:
                for (dev, client, reel, area), g in buf.items():
                    f.write(json.dumps({"t": t, "dev": dev, "client": client, "reel": reel, "area": area, **g}, ensure_ascii=False) + "\n")
        except OSError as e:
            self.err = str(e)[:200]


class Keeper(threading.Thread):
    """patch 167: the team's slow jobs (the hub's editable copies, editors' new clients, Locanda's rules to the editors) every
    `every` seconds, or right away after kick()."""

    def __init__(self, fn, every=120):
        super().__init__(daemon=True)
        self.fn, self.every = fn, every
        self.stop_ev, self.kick_ev = threading.Event(), threading.Event()
        self.err, self.last, self.runs = "", 0, 0

    def kick(self, delay=0):
        if delay:
            threading.Timer(delay, self.kick_ev.set).start()
        else:
            self.kick_ev.set()

    def run(self):
        self.stop_ev.wait(5)
        while not self.stop_ev.is_set():
            self.kick_ev.clear()
            try:
                self.fn()
                self.err = ""
            except Exception as e:  # noqa: BLE001
                import traceback
                self.err = repr(e)[:300]
                print("team keeper:", traceback.format_exc(), flush=True)
            self.last, self.runs = int(time.time()), self.runs + 1
            self.kick_ev.wait(self.every)


# ---------------- Windows start-up (editors keep syncing after a reboot, app closed) ----------------
def startup_file():
    return os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs", "Startup", "Locanda Sync.vbs")


def set_startup(st, on):
    if os.environ.get("LOCANDA_SYNC_HOME"):      # a test server: never touch the real Startup folder
        return
    f = startup_file()
    if not on:
        try:
            os.remove(f)
        except OSError:
            pass
        return
    line = " ".join(f'""{a}""' if " " in a else a for a in st.cmd())
    with open(f, "w", encoding="utf-8") as fh:
        fh.write('Set e = CreateObject("WScript.Shell").Environment("PROCESS")\r\ne("STNODEFAULTFOLDER") = "1"\r\ne("STNOUPGRADE") = "1"\r\n'
                 f'CreateObject("WScript.Shell").Run "{line}", 0, False\r\n')


def human(n):
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f} {u}" if u in ("B", "KB") else f"{n:.1f} {u}"
        n /= 1024
    return str(n)


def ffmpeg_path():
    return shutil.which("ffmpeg") or "ffmpeg"
