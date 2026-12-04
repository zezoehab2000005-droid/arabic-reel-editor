#!/usr/bin/env python3
"""Upload a reel's final to Frame.io (patch 165, Ziad 2026-11-17: «زرار رفع ف فريم يظهر ف اخر صفحة»), stack it on the reel's
earlier upload as a new version, and make a public share link (the f.io link the client gets).

The WRITE side of the Frame.io API (frameio_api.py stays read-only). Same login (~/.locanda/frameio), same account.
Recipes proven by hand 2026-11-09 .. 11-16 (memory frameio-upload-and-app-chat-block):
    POST /accounts/{acc}/folders/{folder}/files/local_upload {"data": {"name", "file_size"}} -> id + upload_urls; PUT each part
        (Content-Type = media_type, x-amz-acl: private)
    first re-upload: POST /accounts/{acc}/folders/{folder}/version_stacks {"data": {"file_ids": [old, new]}}
    later ones:      PATCH /accounts/{acc}/files/{new}/move {"data": {"parent_id": <stack id>}}
    share:           POST /accounts/{acc}/projects/{proj}/shares {"data": {"type": "asset", "access": "public", ...}} -> short_url
    share settings:  PATCH /accounts/{acc}/shares/{share_id} {"data": {"downloading_enabled": bool}} (V4 reference, patch 169;
                     not yet run against the live API: a refusal falls back to a new share)
    POST without a User-Agent gets an HTML 403 from Frame.io's firewall.

Per reel: 03_plan/frameio_upload.json {project_id, project, folder_id, file_id, stack_id, view, share, share_id, share_target,
share_download, versions: [{file_id, name, video, size, at, kind, stamp, file}]}.
Patch 169: any version (preview or final) can go; the client sees "<client> - <title> - v<N>.mp4" (not the internal folder name);
ONE share per reel FOR LIFE (patch 195): made on the first upload, reused on every later one; when v2 turns the file into a
version stack the same share follows the stack (it always opens the newest version). A new link only when the old share was
deleted / turned off in Frame.io (logged with !!);
downloads ON for every version, previews too (patch 194, Ziad 2026-12-02 «خلي اللينكات كلها فيها اوبشن التحميل دايما للعميل»).
Per client: <client>/frameio.json {project_id, project}: the project Ziad picked once.
"""
import difflib
import json
import os
import re
import time
import urllib.error
import urllib.request

import frameio_api as F

API = F.API
UA = "locanda-reels/1.0 (upload)"


class UploadError(Exception):
    pass


def call(method, path, body=None, timeout=120):
    h = dict(F.access_headers(), **{"User-Agent": UA, "Accept": "application/json"})
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(API + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        det = (e.read() or b"")[:400].decode("utf-8", "replace")
        raise UploadError(f"Frame.io {method} {path.split('?')[0]} -> HTTP {e.code} {det}") from None


def where():
    """(client, account id, workspace id): Locanda has one account and one workspace (cached after the first look)."""
    c = F.Client()
    cache = F._read("upload_cache.json", {}) or {}
    if cache.get("acc") and cache.get("ws"):
        return c, cache["acc"], cache["ws"]
    accs = list(c.pages("/accounts"))
    if not accs:
        raise UploadError("الحساب مش شايف أي Frame.io account")
    acc = accs[0]["id"]
    ws = list(c.pages(f"/accounts/{acc}/workspaces"))
    if not ws:
        raise UploadError("مفيش workspace في Frame.io")
    F._write("upload_cache.json", {"acc": acc, "ws": ws[0]["id"]})
    return c, acc, ws[0]["id"]


def projects():
    c, acc, ws = where()
    return [{"id": p["id"], "name": (p.get("name") or "").strip(), "root": p.get("root_folder_id")}
            for p in c.pages(f"/accounts/{acc}/workspaces/{ws}/projects")]


def _norm(s):
    return re.sub(r"[^a-z0-9؀-ۿ]+", "", (s or "").lower())


def guess(client, plist):
    """The project that looks like the client's: same name, one inside the other, or close (Client I ~ khlood)."""
    n = _norm(client)
    if not n:
        return None
    for p in plist:
        if _norm(p["name"]) == n:
            return p
    for p in plist:
        pn = _norm(p["name"])
        if pn and (pn in n or n in pn) and min(len(pn), len(n)) >= 4:
            return p
    best = max(plist, key=lambda p: difflib.SequenceMatcher(None, n, _norm(p["name"])).ratio(), default=None)
    if best and difflib.SequenceMatcher(None, n, _norm(best["name"])).ratio() >= 0.7:
        return best
    return None


def create_project(name):
    _, acc, ws = where()
    d = call("POST", f"/accounts/{acc}/workspaces/{ws}/projects", {"data": {"name": name}})["data"]
    return {"id": d["id"], "name": d.get("name", name), "root": d.get("root_folder_id")}


def project(pid):
    c, acc, _ = where()
    d = c.get(f"/accounts/{acc}/projects/{pid}")["data"]
    return {"id": d["id"], "name": d.get("name", ""), "root": d.get("root_folder_id")}


def put_file(path, folder, name, progress=None):
    """local_upload + the parts. progress(done_bytes, total)."""
    _, acc, _ = where()
    size = os.path.getsize(path)
    d = call("POST", f"/accounts/{acc}/folders/{folder}/files/local_upload", {"data": {"name": name, "file_size": size}})["data"]
    done = 0
    with open(path, "rb") as f:
        for i, p in enumerate(d["upload_urls"], 1):
            chunk = f.read(p["size"])
            for attempt in range(4):
                try:
                    req = urllib.request.Request(p["url"], data=chunk, method="PUT",
                                                 headers={"Content-Type": d.get("media_type") or "video/mp4", "x-amz-acl": "private"})
                    with urllib.request.urlopen(req, timeout=900) as r:
                        if r.status not in (200, 201):
                            raise UploadError(f"part {i}: HTTP {r.status}")
                    break
                except (urllib.error.URLError, OSError, UploadError):
                    if attempt == 3:
                        raise UploadError(f"الجزء {i} من {len(d['upload_urls'])} فشل 4 مرات (النت؟). الملف في Frame.io هيفضل ناقص: ارفع تاني") from None
                    time.sleep(5 * (attempt + 1))
            done += len(chunk)
            if progress:
                progress(done, size)
    return d["id"]


def stack_on(folder, old_file, old_stack, new_file):
    """The new upload becomes the newest version of the reel's earlier upload. Returns the stack id."""
    _, acc, _ = where()
    if old_stack:
        call("PATCH", f"/accounts/{acc}/files/{new_file}/move", {"data": {"parent_id": old_stack}})
        return old_stack
    d = call("POST", f"/accounts/{acc}/folders/{folder}/version_stacks", {"data": {"file_ids": [old_file, new_file]}})["data"]
    return d["id"]


def share(pid, asset_id, name, download=True):
    """A new public share of asset_id -> (share id, short url, downloading_enabled as set). ("", "", None) when refused."""
    _, acc, _ = where()
    for body in ({"type": "asset", "name": name, "access": "public", "asset_ids": [asset_id], "downloading_enabled": bool(download)},
                 {"type": "asset", "name": name, "access": "public", "asset_ids": [asset_id]}):
        try:
            d = call("POST", f"/accounts/{acc}/projects/{pid}/shares", {"data": body})["data"]
            return d.get("id", ""), d.get("short_url") or d.get("url") or "", d.get("downloading_enabled", body.get("downloading_enabled"))
        except UploadError:
            continue
    return "", "", None


def share_alive(share_id):
    """The share still exists and is on (patch 195). None when Frame.io could not be asked (keep the link: never make a new one
    because of a network blip)."""
    _, acc, _ = where()
    try:
        d = call("GET", f"/accounts/{acc}/shares/{share_id}")["data"]
        return bool(d.get("enabled", True))
    except UploadError as e:
        return False if re.search(r"\b(404|410)\b", str(e)) else None
    except (KeyError, TypeError):
        return None


def share_follow(share_id, asset_id):
    """Put asset_id (the reel's new version stack) on the reel's EXISTING share, so the f.io link the client already has never
    changes (patch 195, Ziad 2026-12-02 «ما ينفعش اللينكات تتغير تاني»). Frame.io already moves a file's share onto the stack
    the file goes into (seen live on f.io/Nau_IJ1b); the POST makes sure, and is harmless when it is there already."""
    _, acc, _ = where()
    try:
        call("POST", f"/accounts/{acc}/shares/{share_id}/assets", {"data": {"asset_id": asset_id}})
    except UploadError:
        pass                                            # already on it / refused: the link itself stays the same either way
    return True


def share_download(share_id, download):
    """Turn downloads on / off on an existing share (patch 169). True when Frame.io took it."""
    _, acc, _ = where()
    try:
        d = call("PATCH", f"/accounts/{acc}/shares/{share_id}", {"data": {"downloading_enabled": bool(download)}})["data"]
        return d.get("downloading_enabled", bool(download)) == bool(download)
    except (UploadError, KeyError, TypeError):
        return False


def record_path(reel):
    return os.path.join(reel, "03_plan", "frameio_upload.json")


def record(reel):
    try:
        return json.load(open(record_path(reel), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def client_pick(client_dir):
    try:
        return json.load(open(os.path.join(client_dir, "frameio.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def upload_reel(reel, video, pid, progress=None, log=print, kind="final", display_name=None, extra=None):
    """Upload `video` (a full file) for the reel into project pid; stack on the reel's earlier upload in the same project; share.
    kind = "final" | "preview" (patch 194: downloads on for both); display_name = the name the client sees (default: the
    file name + " v<N>"); extra = more keys for this version's entry (stamp, kind, file: the local version it came from)."""
    rec = record(reel)
    pr = project(pid)
    folder = pr["root"]
    same = rec.get("project_id") == pid and rec.get("file_id")
    n = len(rec.get("versions") or []) + 1 if same else 1
    if display_name:
        name = display_name
    else:
        name = os.path.basename(video)
        if n > 1:
            base, ext = os.path.splitext(name)
            name = f"{base} v{n}{ext}"
    log(f"Frame.io: {name} -> {pr['name']}")
    fid = put_file(video, folder, name, progress)
    stack = rec.get("stack_id") if same else None
    if same:
        stack = stack_on(folder, rec["file_id"], stack, fid)
    target = stack or fid
    want = True                                  # patch 194: the client can always download (previews too)
    sid, link, dl = "", "", None
    # patch 195: ONE link per reel for life. Before, v2 made a NEW share (the target moved from the file to the new stack), so
    # every reel's f.io link changed after the first client round (Gateaux ريل 1 Nau_IJ1b -> PLk7uncX, 628 oWIAUWAc -> vXMYJTYg).
    alive = share_alive(rec["share_id"]) if same and rec.get("share_id") and rec.get("share") else False
    if alive is not False:
        sid, link, dl = rec["share_id"], rec["share"], rec.get("share_download")      # one share per reel: reuse it
        if rec.get("share_target") != target:
            share_follow(sid, target)
        if dl != want:
            dl = want if share_download(sid, want) else None
            if dl is None:                                  # patch 195: keep the client's link; never a new share for this
                log(f"Frame.io: !! downloading could not be turned on for {link}: turn it on by hand in Frame.io (same link)")
    else:
        if same and rec.get("share"):
            log(f"Frame.io: !! the reel's old link {rec['share']} was deleted or turned off in Frame.io: a NEW link is made, "
                "send it to the client")
        sid, link, dl = share(pid, target, os.path.splitext(name)[0], want)
    ver ={"file_id": fid, "name": name, "video": os.path.basename(video), "size": os.path.getsize(video),
           "at": time.strftime("%Y-%m-%d %H:%M"), "kind": kind}
    ver.update(extra or {})
    out = {"project_id": pid, "project": pr["name"], "folder_id": folder, "file_id": fid, "stack_id": stack,
           "view": f"https://next.frame.io/project/{pid}/view/{target}",
           "share": link or (rec.get("share") if same else ""), "share_id": sid or (rec.get("share_id") if same and not link else ""),
           "share_target": target if link else (rec.get("share_target") if same else ""), "share_download": dl,
           "versions": ((rec.get("versions") or []) if same else []) + [ver]}
    os.makedirs(os.path.dirname(record_path(reel)), exist_ok=True)
    with open(record_path(reel), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    cdir = os.path.dirname(os.path.dirname(os.path.normpath(reel)))      # <root>/<client>/reels/<reel> -> <root>/<client>
    with open(os.path.join(cdir, "frameio.json"), "w", encoding="utf-8") as f:
        json.dump({"project_id": pid, "project": pr["name"]}, f, ensure_ascii=False)
    return out
