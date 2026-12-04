#!/usr/bin/env python3
"""Auto-update the program from the GitHub releases, without touching the user's data.

    python updater.py check            -> JSON: {"current", "latest", "notes", "newer", "required"}
    python updater.py fetch            -> downloads + unpacks the new version into _update/staged (progress in _update/progress.json)
    python updater.py apply [--wait-port 8765] [--restart]

patch 177 (2026-11-21): the app runs `fetch` WHILE IT IS OPEN and shows the progress (a friend's 0.9.63 closed, downloaded 168 MB
with nothing on screen, and looked like it never updated); it closes only for the copy step, which then uses the staged files.
The result of the last apply is in _update/last.json, shown by the app once after it reopens.

Releases: tag vX.Y.Z with the asset "LOCANDA REELS SKILL.zip" (built by _setup/make_package.py --zip). A release whose notes contain
"[required]" is a forced update. Private repo: uses the `gh` CLI (logged in); a public repo also works without it.
apply: waits until the app has closed (its port is free), downloads, keeps a backup of every file it replaces, copies the new files
over the program folder EXCEPT the user's data (KEEP below), writes version.json, and restores the backup on any error. --restart
opens the app again at the end. Log: <program>/_update/update.log
"""
import filecmp
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PROG = os.path.dirname(HERE)
PUBLIC = "zezoehab2000005-droid/locanda-reels-download"   # releases only, no code: anyone can download, no GitHub account
REPO = "zezoehab2000005-droid/locanda-reels"               # private (old installs / fallback through gh)
ASSET = "LOCANDA.REELS.SKILL.zip"   # GitHub turns the spaces of the uploaded name into dots
# the user's own things: never overwritten by an update
KEEP = ("memory/", "library/sfx/", "library/overlays/", "app/.webview/", "app/.window/", "app/app.log", "app/.auth.json", "app/.owner", "_update/")
UPD = os.path.join(PROG, "_update")
APPLYING = os.path.join(UPD, "applying")   # while it exists a 2nd app window (server.py adopt()) must not take the port over
STAGED = os.path.join(UPD, "staged")       # patch 177: the downloaded + unpacked new version, waiting for the copy step
PROGRESS = os.path.join(UPD, "progress.json")
LAST = os.path.join(UPD, "last.json")
SKIP = os.path.join(UPD, "skip.json")     # the version the user went back from: not offered again by the bar
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _wjson(path, d):
    os.makedirs(UPD, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, path)


def progress(stage, **kw):
    """stage: check | download | extract | ready | error. The app polls this file and draws the bar."""
    try:
        _wjson(PROGRESS, {"stage": stage, "t": time.time(), **kw})
    except OSError:
        pass


def _last(ok, frm, to, error=""):
    try:
        _wjson(LAST, {"ok": ok, "from": frm, "to": to, "error": error, "t": time.time(), "seen": False})
    except OSError:
        pass


BAK_MANIFEST = "_update_manifest.json"


def previous():
    """The newest backup that can be rolled back (made by a patch-177+ update), or None."""
    try:
        ds = sorted((d for d in os.listdir(UPD) if d.startswith("backup_")), key=lambda d: os.path.getmtime(os.path.join(UPD, d)), reverse=True)
    except OSError:
        return None
    for d in ds:
        try:
            m = json.load(open(os.path.join(UPD, d, BAK_MANIFEST), encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if m.get("to") == current():           # only the update that made THIS version can be undone
            return {"dir": os.path.join(UPD, d), **m}
        return None
    return None


def rollback(wait_port=None, restart=False):
    """patch 177: undo the last update: put back every file it replaced, remove every file it added, write the old version."""
    os.makedirs(UPD, exist_ok=True)
    with open(APPLYING, "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))
    try:
        if wait_port and not _wait_free(wait_port):
            log(f"rollback: the app is still running (port {wait_port}): nothing done")
            _last(False, current(), "", "البرنامج القديم فضل شغّال في الخلفية: اقفل pythonw.exe من Task Manager وجرّب تاني")
            relaunch(restart)
            return 1
        p = previous()
        if not p:
            log("rollback: no backup of the update that made this version")
            _last(False, current(), "", "مفيش نسخة قبلها محفوظة أرجعلها")
            relaunch(restart)
            return 1
        cur = current()
        bad = 0
        for rel in p["replaced"]:
            try:
                shutil.copy2(os.path.join(p["dir"], rel), os.path.join(PROG, rel))
            except OSError as e:
                bad += 1
                log(f"rollback: could not restore {rel}: {e}")
        for rel in p["added"]:
            try:
                os.remove(os.path.join(PROG, rel))
            except FileNotFoundError:
                pass
            except OSError as e:
                bad += 1
                log(f"rollback: could not remove {rel}: {e}")
        json.dump({"version": p["from"]}, open(os.path.join(PROG, "version.json"), "w", encoding="utf-8"))
        shutil.rmtree(p["dir"], ignore_errors=True)          # used: going "back" twice must not re-apply it
        _wjson(SKIP, {"version": cur})                        # the bar stops offering the version just undone ("دوّر على تحديث" still can)
        log(f"rollback {cur} -> {p['from']}: {len(p['replaced'])} restored, {len(p['added'])} removed, {bad} errors")
        _last(not bad, cur, p["from"], "" if not bad else f"رجعت لـ {p['from']} بس {bad} ملف معلّق (شوف _update/update.log)")
        relaunch(restart)
        panel_update(p["replaced"] + p["added"])
        return 0
    finally:
        try:
            os.remove(APPLYING)
        except OSError:
            pass


def _wait_free(port):
    free_since = None             # the app closes itself first; never replace files under a running app
    for _ in range(180):          # the port must stay free ~5 s in a row (a 2nd window could grab it right after the 1st quits)
        if port_free(port):
            free_since = free_since or time.time()
            if time.time() - free_since >= 5:
                return True
        else:
            free_since = None
        time.sleep(0.5)
    return False


def skipped():
    try:
        return json.load(open(SKIP, encoding="utf-8")).get("version")
    except (OSError, ValueError):
        return None


def last_result():
    """The last apply's result, once (marked seen when read), and only for a day."""
    try:
        d = json.load(open(LAST, encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if d.get("seen") or time.time() - d.get("t", 0) > 86400:
        return None
    d["seen"] = True
    try:
        _wjson(LAST, d)
    except OSError:
        pass
    return d


def read_progress():
    try:
        d = json.load(open(PROGRESS, encoding="utf-8"))
    except (OSError, ValueError):
        return {"stage": "idle"}
    if d.get("stage") in ("check", "download", "extract") and time.time() - d.get("t", 0) > 120:
        d = {"stage": "error", "error": "التنزيل وقف (النت اتقطع أو البرنامج اتقفل): دوس حدّث تاني"}
    return d


STOP = threading.Event()    # patch 180: «وقّف» sets it; the .part file stays and «كمّل» resumes it with an HTTP Range


class Paused(Exception):
    pass


def _download_progress(url, path):
    """HTTPS download in 1 MB chunks, the bar updated every chunk; resumes <path>.part (patch 180: pause / resume, even after a
    restart of the app)."""
    part = path + ".part"
    have = os.path.getsize(part) if os.path.exists(part) else 0
    hdr = {"User-Agent": "locanda-reels"}
    if have:
        hdr["Range"] = f"bytes={have}-"
    with urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=60) as r:
        if have and r.status != 206:      # no resume from this server: start again
            have = 0
        total = have + int(r.headers.get("Content-Length") or 0)
        done = have
        progress("download", done=done, total=total)
        with open(part, "ab" if have else "wb") as f:
            while True:
                if STOP.is_set():
                    progress("paused", done=done, total=total)
                    raise Paused()
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
                done += len(b)
                progress("download", done=done, total=total)
    if total and done < total:
        raise RuntimeError(f"النت قطع عند {done >> 20} من {total >> 20} ميجا: دوس «كمّل»")
    os.replace(part, path)


def fetch():
    """patch 177: download + unpack the newer version into _update/staged while the app stays open. Progress in progress.json."""
    progress("check")
    try:
        info = check()
        if info.get("error"):
            raise RuntimeError("مقدرتش أوصل لـ GitHub (النت؟)")
        if not info.get("newer"):
            progress("none", current=info["current"])
            return 0
        tag = "v" + info["latest"]
        try:      # already downloaded + unpacked (the copy step did not run yet): nothing to fetch
            st = json.load(open(os.path.join(STAGED, "ready.json"), encoding="utf-8"))
            if st.get("tag") == tag and os.path.exists(os.path.join(st["root"], "SKILL.md")):
                progress("ready", latest=info["latest"])
                return 0
        except (OSError, ValueError, KeyError):
            pass
        keep = f"{tag}.zip.part"          # patch 180: a paused download of THIS version is kept and resumed
        if os.path.isdir(STAGED):
            for n in os.listdir(STAGED):
                if n != keep:
                    q = os.path.join(STAGED, n)
                    shutil.rmtree(q, ignore_errors=True) if os.path.isdir(q) else os.remove(q)
        os.makedirs(STAGED, exist_ok=True)
        STOP.clear()
        if info.get("repo", PUBLIC) == PUBLIC:
            z = os.path.join(STAGED, f"{tag}.zip")
            _download_progress(f"https://github.com/{PUBLIC}/releases/download/{tag}/{ASSET}", z)
        else:
            progress("download", done=0, total=0)
            z = download(tag, STAGED, info["repo"])
        progress("extract")
        ex = os.path.join(STAGED, "x")
        with zipfile.ZipFile(z) as zf:
            zf.extractall(ex)
        os.remove(z)
        root = _root(ex)
        _wjson(os.path.join(STAGED, "ready.json"), {"tag": tag, "root": root})
        progress("ready", latest=info["latest"])
        log(f"fetched {tag} into {STAGED}")
        return 0
    except Paused:
        log("fetch paused by the user (the .part file is kept)")
        return 2
    except Exception as e:  # noqa: BLE001  (the .part stays: «جرّب تاني» resumes it)
        log(f"fetch FAILED ({e})")
        progress("error", error=str(e)[:300])
        return 1


def _root(ex):
    subs = [d for d in os.listdir(ex) if os.path.isdir(os.path.join(ex, d))]
    root = ex
    if not os.path.exists(os.path.join(ex, "SKILL.md")) and len(subs) == 1:
        root = os.path.join(ex, subs[0])
    if not os.path.exists(os.path.join(root, "SKILL.md")):
        raise RuntimeError("the zip is not the program (no SKILL.md)")
    return root


def log(msg):
    os.makedirs(UPD, exist_ok=True)
    with open(os.path.join(UPD, "update.log"), "a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    print(msg, flush=True)


def current():
    try:
        return json.load(open(os.path.join(PROG, "version.json"), encoding="utf-8")).get("version", "0.0.0")
    except (OSError, ValueError):
        return "0.0.0"


def vt(v):
    return tuple(int(x) if x.isdigit() else 0 for x in str(v).lstrip("v").split("."))


def gh():
    g = shutil.which("gh")
    if g:
        return g
    for p in (r"C:\Program Files\GitHub CLI\gh.exe", os.path.expandvars(r"%LOCALAPPDATA%\Programs\GitHub CLI\gh.exe")):
        if os.path.exists(p):
            return p
    return None


def latest():
    """(tag, notes, repo) of the newest published release: the public download repo first, then the private one through gh."""
    try:
        req = urllib.request.Request(f"https://api.github.com/repos/{PUBLIC}/releases/latest", headers={"User-Agent": "locanda-reels"})
        j = json.load(urllib.request.urlopen(req, timeout=20))
        return j["tag_name"], j.get("body") or "", PUBLIC
    except Exception:  # noqa: BLE001
        pass
    g = gh()
    if g:
        r = subprocess.run([g, "release", "view", "-R", REPO, "--json", "tagName,body,isDraft"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30, creationflags=NOWIN)
        if r.returncode == 0:
            j = json.loads(r.stdout)
            return j["tagName"], j.get("body") or "", REPO
    raise RuntimeError("no release found")


def check():
    cur = current()
    try:
        tag, notes, repo = latest()
    except Exception as e:  # noqa: BLE001  (offline / no access: no update, never an error for the user)
        return {"current": cur, "latest": None, "newer": False, "error": str(e)[:200]}
    return {"current": cur, "latest": tag.lstrip("v"), "notes": notes.replace("[required]", "").strip(),
            "newer": vt(tag) > vt(cur), "required": "[required]" in notes, "repo": repo}


def download(tag, dest, repo=PUBLIC):
    g = gh()
    if repo == PUBLIC:      # public: plain HTTPS
        url = f"https://github.com/{PUBLIC}/releases/download/{tag}/{ASSET}"
        urllib.request.urlretrieve(url, os.path.join(dest, ASSET))
    elif g:
        r = subprocess.run([g, "release", "download", tag, "-R", repo, "--pattern", "*.zip", "--dir", dest, "--clobber"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800, creationflags=NOWIN)
        if r.returncode:
            raise RuntimeError("download failed: " + (r.stderr or r.stdout)[-300:])
    else:
        raise RuntimeError("the private repo needs the gh CLI")
    z = [os.path.join(dest, f) for f in os.listdir(dest) if f.endswith(".zip")]
    if not z:
        raise RuntimeError("the release has no zip")
    return z[0]


def port_free(port):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def kept(rel):
    rel = rel.replace("\\", "/")
    return any(rel.startswith(k) for k in KEEP) or any(part.startswith("_bak") for part in rel.split("/"))


def apply(wait_port=None, restart=False):
    os.makedirs(UPD, exist_ok=True)
    with open(APPLYING, "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))
    try:
        return _apply(wait_port, restart)
    finally:
        try:
            os.remove(APPLYING)
        except OSError:
            pass


def _apply(wait_port=None, restart=False):
    if wait_port:
        free_since = None             # the app closes itself first; never replace files under a running app
        for _ in range(180):          # the port must stay free ~5 s in a row (a 2nd window could grab it right after the 1st quits)
            if port_free(wait_port):
                free_since = free_since or time.time()
                if time.time() - free_since >= 5:
                    break
            else:
                free_since = None
            time.sleep(0.5)
        else:
            log(f"the app is still running (port {wait_port} never stayed free): update not applied")
            _last(False, current(), "", "البرنامج القديم فضل شغّال في الخلفية: اقفل البرنامج، اقفل pythonw.exe من Task Manager، وحدّث تاني")
            relaunch(restart)      # patch 177: never leave the user with no app and no word
            return 1
    info = check()
    if info.get("error"):
        log(f"update check FAILED ({info['error']}): nothing applied, try again later")
        _last(False, current(), "", "مقدرتش أوصل لـ GitHub (النت؟)")
        relaunch(restart)
        return 1
    if not info.get("newer"):
        log(f"no newer version (current {info['current']}, latest {info.get('latest')}): nothing to do")
        return relaunch(restart)
    tag = "v" + info["latest"]
    log(f"updating {info['current']} -> {info['latest']}")
    tmp = tempfile.mkdtemp(prefix="locanda_upd_")
    bak = os.path.join(UPD, f"backup_{info['current']}_{time.strftime('%Y%m%d-%H%M%S')}")
    replaced, added, panel_later = [], [], []
    try:
        root = None
        try:      # patch 177: the app already downloaded + unpacked this version (fetch) while it was open
            st = json.load(open(os.path.join(STAGED, "ready.json"), encoding="utf-8"))
            if st.get("tag") == tag and os.path.exists(os.path.join(st["root"], "SKILL.md")):
                root = st["root"]
                log(f"using the staged download {root}")
        except (OSError, ValueError, KeyError):
            pass
        if not root:
            z = download(tag, tmp, info.get("repo", PUBLIC))
            ex = os.path.join(tmp, "x")
            with zipfile.ZipFile(z) as zf:
                zf.extractall(ex)
            root = _root(ex)
        for dp, _, fs in os.walk(root):
            for f in fs:
                src = os.path.join(dp, f)
                rel = os.path.relpath(src, root)
                dst = os.path.join(PROG, rel)
                if kept(rel):
                    # shared libraries (sfx, overlays): new sounds from an update are ADDED, the user's own are never touched;
                    # the sfx manifest is merged (new ids added, existing ones kept)
                    r_ = rel.replace("\\", "/")
                    if r_.startswith(("library/sfx/", "library/overlays/")):
                        if r_ == "library/sfx/manifest.json" and os.path.exists(dst):
                            try:
                                mine, new = json.load(open(dst, encoding="utf-8")), json.load(open(src, encoding="utf-8"))
                                if set(new) - set(mine):
                                    mine.update({k: v for k, v in new.items() if k not in mine})
                                    json.dump(mine, open(dst, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
                            except Exception as e:  # noqa: BLE001
                                log(f"sfx manifest merge skipped: {e}")
                        elif not os.path.exists(dst):
                            os.makedirs(os.path.dirname(dst), exist_ok=True)
                            shutil.copy2(src, dst)
                            added.append(rel)
                    continue
                if os.path.exists(dst) and filecmp.cmp(src, dst, shallow=False):
                    continue                      # unchanged: no copy, no backup
                if os.path.exists(dst):
                    os.makedirs(os.path.dirname(os.path.join(bak, rel)), exist_ok=True)
                    shutil.copy2(dst, os.path.join(bak, rel))
                    replaced.append(rel)
                else:
                    added.append(rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
        # data folders the old version may not have yet
        for d in ("memory", "memory/clients", "library/overlays"):
            os.makedirs(os.path.join(PROG, d), exist_ok=True)
        json.dump({"version": info["latest"]}, open(os.path.join(PROG, "version.json"), "w", encoding="utf-8"))
        log(f"done: {len(replaced)} files replaced, {len(added)} added; backup {bak}")
        os.makedirs(bak, exist_ok=True)           # patch 177: what «ارجع للنسخة اللي قبلها» needs to undo this update exactly
        _wjson(os.path.join(bak, BAK_MANIFEST), {"from": info["current"], "to": info["latest"], "t": time.time(),
                                                 "replaced": replaced, "added": added})
        _last(True, info["current"], info["latest"])
        panel_later = replaced + added
        olds = sorted((d for d in os.listdir(UPD) if d.startswith("backup_")), key=lambda d: os.path.getmtime(os.path.join(UPD, d)))
        for d in olds[:-2]:                       # keep the last 2 backups only
            shutil.rmtree(os.path.join(UPD, d), ignore_errors=True)
    except Exception as e:  # noqa: BLE001  -> roll back
        log(f"FAILED ({e}): restoring the previous version")
        _last(False, info["current"], info["latest"], f"التحديث وقع ورجّعت النسخة القديمة: {str(e)[:200]}")
        for rel in replaced:
            try:
                shutil.copy2(os.path.join(bak, rel), os.path.join(PROG, rel))
            except OSError:
                pass
        for rel in added:
            try:
                os.remove(os.path.join(PROG, rel))
            except OSError:
                pass
        relaunch(restart)
        return 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.rmtree(STAGED, ignore_errors=True)
        try:
            os.remove(PROGRESS)
        except OSError:
            pass
    relaunch(restart)
    panel_update(panel_later)     # patch 177: after the app is back (it took 3-5 min here and the app stayed closed meanwhile)
    return 0


def panel_update(changed):
    """The Premiere panel is installed (locanda:// registered) and its files changed: repack + reinstall the .ccx."""
    if not any(r.replace("\\", "/").startswith("premiere-panel/") for r in changed):
        return
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\locanda\shell\open\command") as k:
            cmd = winreg.QueryValue(k, None) or ""
    except OSError:
        return                                    # panel not installed on this PC
    # patch 177: only the copy the panel belongs to may reinstall it (a test copy updated on 2026-11-21 re-pointed locanda://)
    if os.path.normcase(os.path.join(PROG, "app", "server.py")) not in os.path.normcase(cmd):
        log("premiere panel: belongs to another program folder, not touched")
        return
    ps = os.path.join(PROG, "_setup", "premiere_panel.ps1")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=180, creationflags=NOWIN)
        log("premiere panel reinstalled: " + (r.stdout or "").strip().replace("\n", " | ")[-300:])
    except Exception as e:  # noqa: BLE001
        log(f"premiere panel reinstall failed: {e}")


def relaunch(restart):
    if restart:
        py = sys.executable
        pw = os.path.join(os.path.dirname(py), "pythonw.exe")
        subprocess.Popen([pw if os.path.exists(pw) else py, os.path.join(PROG, "app", "server.py"), "--app"],
                         cwd=os.path.join(PROG, "app"), creationflags=NOWIN | getattr(subprocess, "DETACHED_PROCESS", 0))
    return 0


def main():
    if hasattr(sys.stdout, "reconfigure"):   # Arabic release notes crashed a cp1252 console (UnicodeEncodeError)
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    a = sys.argv[1:]
    if not a or a[0] == "check":
        print(json.dumps(check(), ensure_ascii=False))
        return 0
    if a[0] == "fetch":
        return fetch()
    if a[0] == "rollback":
        port = int(a[a.index("--wait-port") + 1]) if "--wait-port" in a else None
        return rollback(port, "--restart" in a)
    if a[0] == "apply":
        port = int(a[a.index("--wait-port") + 1]) if "--wait-port" in a else None
        return apply(port, "--restart" in a)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
