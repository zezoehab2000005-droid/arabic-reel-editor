#!/usr/bin/env python3
"""Frame.io V4 official API, read-only: pull a client's review comments without the in-app browser (Ziad 2026-10-18: "اوصل
الأداة بفريم io عن طريق API"). Used by `frameio_notes.py setup / login / status / pull`; setup steps in references/frameio.md.

Auth = Adobe IMS OAuth "Web App" credential (Adobe Developer Console project + Frame.io API), one browser login by Ziad himself,
then a cached refresh token. Or a legacy Frame.io developer token (developer.frame.io/app/tokens) for accounts not on the Adobe
Admin Console. Secrets live OUTSIDE the skill: %USERPROFILE%\\.locanda\\frameio\\ (not AppData: see conf_dir; config.json = client id / secret Ziad pastes,
token.json = tokens written here). Nothing in this file prints a secret, a token or the login code.

Only GET calls on api.frame.io (+ the IMS token endpoint): never comments, resolves, moves or deletes anything. `download()` (Ziad
2026-10-18: "ياخد الريفرنسات من فريم") saves a copy of a video the client liked into the client's refs/ (a GET of its signed link).
"""
import base64
import datetime
import itertools
import json
import os
import re
import secrets
import sys
import time
import urllib.parse

IMS = "https://ims-na1.adobelogin.com/ims"
API = "https://api.frame.io/v4"
DEFAULT_REDIRECT = "https://localhost:8765/frameio/callback"
DEFAULT_SCOPE = "offline_access,openid,email,profile,additional_info.roles"
UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
UA = {"User-Agent": "LocandaReelSkill/1.0 (frameio-notes; read-only)", "Accept": "application/json"}   # api.frame.io answers 403 HTML to urllib's default agent
MIN_GAP = 0.7            # list endpoints allow 100 calls / minute / user: stay under it


class FrameioError(Exception):
    """A reason the API path cannot go on; the caller prints it with the browser fallback."""


OLD_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Locanda", "frameio")


def conf_dir():
    """%USERPROFILE%\\.locanda\\frameio, NOT %APPDATA% (Ziad 2026-10-18): Claude Desktop is an MSIX package, and Windows redirects
    AppData writes of every process started from it (Claude's shell, its Terminal panel, an app launched from there) into
    Packages\\Claude_*\\LocalCache. An empty config.json written there hid the real one Ziad filled in his own terminal, so the
    API looked "missing" inside Claude and a token refresh would have forked token.json. The user profile root is not virtualized.
    First use moves the files over from the old AppData folder (as this process sees it)."""
    d = os.environ.get("LOCANDA_FRAMEIO_DIR") or os.path.join(os.path.expanduser("~"), ".locanda", "frameio")
    os.makedirs(d, exist_ok=True)
    if not os.environ.get("LOCANDA_FRAMEIO_DIR") and not os.path.exists(os.path.join(d, "config.json")) and os.path.isdir(OLD_DIR):
        import shutil
        for n in ("config.json", "token.json", "accounts_cache.json"):
            src = os.path.join(OLD_DIR, n)
            if os.path.exists(src):
                shutil.copy2(src, os.path.join(d, n))
    return d


def _read(name, default=None):
    p = os.path.join(conf_dir(), name)
    try:
        with open(p, encoding="utf-8-sig") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except Exception as e:  # noqa: BLE001
        raise FrameioError(f"{p} is not valid JSON ({e.__class__.__name__}); fix it in Notepad (keep the quotes and commas)")


def _write(name, obj):
    p = os.path.join(conf_dir(), name)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


TEMPLATE = {
    "_help": "Paste the values from Adobe Developer Console > your project > OAuth Web App credential. Keep this file private; "
             "never copy it into the skill folder. Steps: references/frameio.md section 2C.",
    "client_id": "",
    "client_secret": "",
    "redirect_uri": DEFAULT_REDIRECT,
    "scope": DEFAULT_SCOPE,
    "legacy_token": "",
    "account_id": "",
}


def setup():
    """Write the config template (never overwrites filled values) and say where it is."""
    cfg = _read("config.json") or {}
    for k, v in TEMPLATE.items():
        cfg.setdefault(k, v)
    _write("config.json", cfg)
    p = os.path.join(conf_dir(), "config.json")
    print(f"[frameio] config: {p}")
    print("  open it in Notepad (notepad \"%s\"), paste client_id and client_secret from Adobe Developer Console, save, then: "
          "frameio_notes.py login" % p)
    print(f"  the Redirect URI to register in the console: {cfg.get('redirect_uri') or DEFAULT_REDIRECT}")
    return p


def ask_credentials():
    """Ziad pastes the client id / secret in his own terminal (the secret is not echoed); nothing is printed or sent anywhere."""
    import getpass
    setup()
    cfg = _read("config.json") or {}
    cid = input("Client ID (paste, Enter): ").strip()
    sec = getpass.getpass("Client Secret (paste: nothing shows while pasting, then Enter): ").strip()
    if not cid or not sec:
        raise FrameioError("both are needed; nothing was saved")
    cfg["client_id"], cfg["client_secret"] = cid, sec
    _write("config.json", cfg)
    print("[frameio] saved in the private config (client_id: set, client_secret: set). Next: frameio_notes.py login")


def _cfg():
    cfg = _read("config.json")
    if not cfg:
        raise FrameioError("no Frame.io API config yet: run `frameio_notes.py setup`, then follow references/frameio.md 2C")
    return cfg


def status():
    cfg = _read("config.json") or {}
    tok = _read("token.json") or {}
    print(f"[frameio] config folder: {conf_dir()}")
    print(f"  client_id: {'set' if cfg.get('client_id') else 'missing'} | client_secret: {'set' if cfg.get('client_secret') else 'missing'}"
          f" | legacy_token: {'set' if cfg.get('legacy_token') else 'not used'}")
    print(f"  redirect_uri: {cfg.get('redirect_uri') or '-'}")
    if tok.get("refresh_token"):
        print(f"  logged in (refresh token cached, saved {tok.get('saved', '?')}); access token "
              f"{'valid' if tok.get('expires_at', 0) > time.time() + 60 else 'expired (refreshed on the next call)'}")
    elif cfg.get("legacy_token"):
        print("  using the legacy developer token")
    else:
        print("  not logged in: frameio_notes.py login")


# ---------- OAuth (Adobe IMS, Web App credential) ----------

def login_url():
    cfg = _cfg()
    if not cfg.get("client_id"):
        raise FrameioError("client_id is empty in config.json (frameio_notes.py setup prints where it is)")
    state = secrets.token_urlsafe(24)
    _write("login_state.json", {"state": state, "made": time.time()})
    q = {"client_id": cfg["client_id"], "redirect_uri": cfg.get("redirect_uri") or DEFAULT_REDIRECT,
         "scope": cfg.get("scope") or DEFAULT_SCOPE, "response_type": "code", "state": state}
    return IMS + "/authorize/v2?" + urllib.parse.urlencode(q)


def parse_redirect(url):
    """The address Ziad copies after Adobe's login (the page itself may say 'can't be reached': that is fine) -> code."""
    u = urllib.parse.urlparse(url.strip().strip('"'))
    q = urllib.parse.parse_qs(u.query)
    if "error" in q:
        raise FrameioError(f"Adobe refused the login: {q['error'][0]} {q.get('error_description', [''])[0]}")
    if "code" not in q:
        raise FrameioError("that address has no ?code=... in it: copy the WHOLE address bar after you click Allow")
    st = (_read("login_state.json") or {}).get("state")
    if st and q.get("state", [""])[0] != st:
        raise FrameioError("the login address belongs to an older login attempt: run `frameio_notes.py login` again")
    return q["code"][0]


def _basic(cfg):
    if not (cfg.get("client_id") and cfg.get("client_secret")):
        raise FrameioError("client_id / client_secret missing in config.json")
    return "Basic " + base64.b64encode(f"{cfg['client_id']}:{cfg['client_secret']}".encode()).decode()


class _Resp:
    def __init__(self, code, raw, headers):
        self.status_code, self._raw, self.headers = code, raw, headers

    def json(self):
        return json.loads(self._raw.decode("utf-8"))


class Http:
    """Plain urllib (no `requests` needed): same get / post shape the code and the tests use."""

    def _go(self, req, timeout):
        import urllib.error
        import urllib.request
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return _Resp(r.status, r.read(), dict(r.headers))
        except urllib.error.HTTPError as e:
            return _Resp(e.code, e.read(), dict(e.headers or {}))

    def get(self, url, params=None, headers=None, timeout=60):
        import urllib.request
        if params:
            url += "?" + urllib.parse.urlencode(params)
        return self._go(urllib.request.Request(url, headers=dict(UA, **(headers or {}))), timeout)

    def post(self, url, data=None, headers=None, timeout=30):
        import urllib.request
        return self._go(urllib.request.Request(url, data=urllib.parse.urlencode(data or {}).encode(), headers=dict(UA, **(headers or {})),
                                               method="POST"), timeout)


def _token_call(data, http=None):
    cfg = _cfg()
    r = (http or Http()).post(IMS + "/token/v3", data=dict(data, client_id=cfg["client_id"]), timeout=30,
                                headers={"Authorization": _basic(cfg), "Content-Type": "application/x-www-form-urlencoded"})
    try:
        body = r.json()
    except Exception:  # noqa: BLE001
        body = {}
    if r.status_code != 200 or "access_token" not in body:
        raise FrameioError(f"Adobe token call failed (HTTP {r.status_code}: {body.get('error', '')} {body.get('error_description', '')})".strip())
    old = _read("token.json") or {}
    tok = {"access_token": body["access_token"], "refresh_token": body.get("refresh_token") or old.get("refresh_token", ""),
           "expires_at": time.time() + int(body.get("expires_in", 3600)) - 60, "saved": datetime.date.today().isoformat()}
    _write("token.json", tok)
    return tok


def finish_login(redirect_url):
    tok = _token_call({"grant_type": "authorization_code", "code": parse_redirect(redirect_url)})
    try:
        os.remove(os.path.join(conf_dir(), "login_state.json"))
    except OSError:
        pass
    if not tok.get("refresh_token"):
        print("[frameio] logged in, but Adobe sent no refresh token (scope needs offline_access): you will log in again daily")
    return tok


def access_headers():
    cfg = _cfg()
    tok = _read("token.json") or {}
    if tok.get("access_token") and tok.get("expires_at", 0) > time.time():
        return {"Authorization": "Bearer " + tok["access_token"]}
    if tok.get("refresh_token"):
        tok = _token_call({"grant_type": "refresh_token", "refresh_token": tok["refresh_token"]})
        return {"Authorization": "Bearer " + tok["access_token"]}
    if cfg.get("legacy_token"):
        return {"Authorization": "Bearer " + cfg["legacy_token"], "x-frameio-legacy-token-auth": "true"}
    raise FrameioError("not logged in to the Frame.io API: frameio_notes.py login (Ziad signs in to Adobe himself)")


# ---------- URL ----------

def parse_url(url):
    """next.frame.io link -> {'project': id, 'kind': 'view'|'folder'|'project', 'id': id}. Share links are not readable here."""
    u = urllib.parse.urlparse(url.strip().strip('"'))
    host = (u.netloc or "").lower()
    if host in ("f.io", "www.f.io") or "/share/" in u.path or "/reviews/" in u.path or "/presentations/" in u.path:
        raise FrameioError("this is a share / review link (f.io or /share/): the API only reads project links; open it in the in-app browser")
    if "frame.io" not in host:
        raise FrameioError(f"not a Frame.io link: {url}")
    if host.startswith("app.") or host == "frame.io":
        raise FrameioError("an app.frame.io (V3 / legacy) link: open the same video in next.frame.io and paste that link")
    parts = [p for p in u.path.split("/") if p]
    m = re.search(r"/project/(%s)" % UUID, u.path)
    if not m:
        raise FrameioError("the link has no /project/<id>: open a project, folder or video in next.frame.io and copy its address")
    proj = m.group(1).lower()
    after = parts[parts.index(m.group(1)) + 1:] if m.group(1) in parts else []
    for i, p in enumerate(after):
        if p.lower() in ("view", "player", "file", "files") and i + 1 < len(after) and re.fullmatch(UUID, after[i + 1]):
            return {"project": proj, "kind": "view", "id": after[i + 1].lower()}
    ids = [p for p in after if re.fullmatch(UUID, p)]
    if ids:
        return {"project": proj, "kind": "folder", "id": ids[-1].lower()}
    return {"project": proj, "kind": "project", "id": proj}


def is_share(url):
    u = urllib.parse.urlparse(url.strip().strip('"'))
    return (u.netloc or "").lower() in ("f.io", "www.f.io") or "/share/" in u.path


def share_links(url, c):
    """A share link (f.io/xxxx or next.frame.io/share/<id>[/view/<file>]: what clients usually get) -> the project links of
    its files, so the rest reads them like any project link (Ziad 2026-10-29). Only works when one of Ziad's accounts owns
    the share's project: the API reads files by account, a share from another team stays closed."""
    import urllib.request
    final = url.strip().strip('"')
    if (urllib.parse.urlparse(final).netloc or "").lower() in ("f.io", "www.f.io"):    # the short link only redirects
        try:
            with urllib.request.urlopen(urllib.request.Request(final, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as r:
                final = r.geturl()
        except OSError as e:
            raise FrameioError(f"could not open the f.io link: {e}") from e
    m = re.search(r"/share/(%s)(?:/view/(%s))?" % (UUID, UUID), final)
    if not m:
        raise FrameioError(f"the share link did not lead to a next.frame.io/share/ page: {final}")
    sid, fid = m.group(1).lower(), (m.group(2) or "").lower()
    cfg = _read("config.json") or {}
    known = [cfg["account_id"]] if cfg.get("account_id") else []
    tried = []
    for a in itertools.chain(known, (x["id"] for x in c.pages("/accounts"))):
        if a in tried:
            continue
        tried.append(a)
        try:
            files = [c.get(f"/accounts/{a}/files/{fid}")["data"]] if fid else list(c.pages(f"/accounts/{a}/shares/{sid}/assets"))
        except ApiError as e:
            if e.code == 422 and fid:                   # the view id is a version stack (our uploads with v2, v3 ...)
                try:
                    files = [c.get(f"/accounts/{a}/version_stacks/{fid}")["data"]]
                except ApiError as e2:
                    if e2.code in (403, 404):
                        continue
                    raise
            elif e.code in (403, 404):
                continue
            else:
                raise
        links = [f"https://next.frame.io/project/{f['project_id']}/view/{f['id']}" for f in files if f.get("project_id")]
        if links:
            return links
    raise FrameioError("none of your Frame.io accounts owns this share (is it from another team?): paste the project link instead")


# ---------- REST client ----------

class Client:
    def __init__(self, http=None, headers=None, sleep=time.sleep):
        self.http = http or Http()
        self._headers = headers
        self.sleep = sleep
        self.last = 0.0
        self.calls = 0

    def headers(self):
        return self._headers or access_headers()

    def get(self, path, params=None, tries=4):
        gap = MIN_GAP - (time.time() - self.last)
        if gap > 0:
            self.sleep(gap)
        self.last = time.time()
        self.calls += 1
        try:
            r = self.http.get(API + path, params=params or {}, headers=self.headers(), timeout=60)
        except OSError as e:                             # URLError / SSL handshake / timeout: a 3-minute walk died on one (2026-10-18)
            if tries <= 1:
                raise
            self.sleep(5 * (5 - tries))
            return self.get(path, params, tries - 1)
        if r.status_code == 429 and tries > 1:
            self.sleep(min(float(r.headers.get("Retry-After") or 20), 90))
            return self.get(path, params, tries - 1)
        if r.status_code == 401 and self._headers is None and tries > 1:
            tok = _read("token.json") or {}
            if tok.get("refresh_token"):                 # access token died early: refresh once and retry
                tok["expires_at"] = 0
                _write("token.json", tok)
                return self.get(path, params, 1)
        if r.status_code >= 400:
            try:
                det = "; ".join(e.get("detail", "") for e in r.json().get("errors", []))
            except Exception:  # noqa: BLE001
                det = ""
            raise ApiError(r.status_code, f"GET {path} -> HTTP {r.status_code} {det}".strip())
        return r.json()

    def pages(self, path, params=None):
        params = dict(params or {}, page_size=100)
        while True:
            d = self.get(path, params)
            for x in d.get("data", []):
                yield x
            nxt = (d.get("links") or {}).get("next")
            if not nxt:
                return
            after = urllib.parse.parse_qs(urllib.parse.urlparse(nxt).query).get("after", [""])[0]
            if not after:
                return
            params["after"] = after                     # next links keep only the cursor: re-send the other params


class ApiError(FrameioError):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


# ---------- read a link ----------

def find_account(c, project_id):
    cfg = _read("config.json") or {}
    cache = _read("accounts_cache.json", {}) or {}
    tried = []
    known = ([cfg["account_id"]] if cfg.get("account_id") else []) + ([cache[project_id]] if project_id in cache else [])
    for a in itertools.chain(known, (x["id"] for x in c.pages("/accounts"))):    # list accounts only when the cache misses
        if a in tried:
            continue
        tried.append(a)
        try:
            proj = c.get(f"/accounts/{a}/projects/{project_id}")["data"]
        except ApiError as e:
            if e.code in (403, 404):
                continue
            raise
        cache[project_id] = a
        _write("accounts_cache.json", cache)
        return a, proj
    raise FrameioError("none of your Frame.io accounts can see this project (is the link from another team? you need to be invited)")


FPS = 30                 # every Locanda render is 30 fps (_common.FPS); a client's old videos may differ (only used to find the moment)


def tc_of(ts, fps=FPS):
    """API timestamp -> 'HH:MM:SS:FF' like the browser reader. Strings (timestamp_as_timecode) pass through; frame numbers are
    written at `fps` (patch 168: was 25, so a 30 fps reel's comment landed up to a second late)."""
    if ts in (None, "", -1):
        return ""
    if isinstance(ts, str):
        return ts
    f = int(ts)
    s, ff = divmod(f, int(round(fps)) or FPS)
    return "%02d:%02d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60, ff)


def _who(u):
    u = u or {}
    return u.get("name") or (u.get("email") or "").split("@")[0]


def _comments(c, acc, file_id):
    path = f"/accounts/{acc}/files/{file_id}/comments"
    base = {"timestamp_as_timecode": "true", "sort": "created_at_asc"}
    for inc in ("owner,replies", ["owner", "replies"], "owner"):
        try:
            return list(c.pages(path, dict(base, include=inc)))
        except ApiError as e:
            if e.code not in (400, 422):
                raise
    return list(c.pages(path, base))


def file_record(c, acc, f, folder_path, version="", stack_id=""):
    """One file -> the extract shape frameio_notes.from_extract() reads (same as scripts/frameio_extract.js).
    Patch 168: each comment keeps Frame.io's own `id` (an edited comment is the same comment, a resolved one can be cleared),
    `created_at` / `updated_at` / `text_edited_at`, `frame` (the raw frame number when the API sends one) and `drawing` (the
    comment carries a draw-on-frame annotation; it is not rendered, only said)."""
    out = []
    for i, cm in enumerate(_comments(c, acc, f["id"]), 1):
        text = (cm.get("text") or "").strip()
        if not text:
            continue
        ts = cm.get("timestamp")
        out.append({"n": i, "id": cm.get("id", ""), "author": _who(cm.get("owner")), "tc": tc_of(ts), "text": text,
                    "frame": ts if isinstance(ts, int) and ts >= 0 else None,
                    "replies": [{"author": _who(r.get("owner")), "text": (r.get("text") or "").strip(), "id": r.get("id", "")}
                                for r in (cm.get("replies") or []) if (r.get("text") or "").strip()],
                    "done": bool(cm.get("completed_at")), "created_at": cm.get("created_at") or "",
                    "updated_at": cm.get("text_edited_at") or cm.get("updated_at") or "", "drawing": bool(cm.get("annotation"))})
    return {"asset": f.get("name", ""), "version": version, "folder_path": folder_path, "url": f.get("view_url", ""),
            "file_id": f["id"], "stack_id": stack_id, "created_at": f.get("created_at", ""), "file_size": f.get("file_size") or 0,
            "media_type": f.get("media_type", ""), "comments": out}


def _stack(c, acc, vs, folder_path, out, log):
    kids = [k for k in c.pages(f"/accounts/{acc}/version_stacks/{vs['id']}/children", {"sort": "created_at_asc"})
            if k.get("type", "file") == "file"]
    for i, k in enumerate(kids, 1):
        rec = file_record(c, acc, k, folder_path, f"{i} of {len(kids)}", vs.get("id", ""))
        out.append(rec)
        log(f"  {folder_path} / {rec['asset']} v{i}/{len(kids)}: {len(rec['comments'])} comment(s)")


def walk_folder(c, acc, folder_id, folder_path, out, log, depth=0):
    if depth > 12:
        return
    for a in c.pages(f"/accounts/{acc}/folders/{folder_id}/children", {"sort": "name_asc"}):
        t = a.get("type")
        if t == "folder":
            walk_folder(c, acc, a["id"], f"{folder_path} / {a.get('name', '')}", out, log, depth + 1)
        elif t == "version_stack":
            _stack(c, acc, a, folder_path, out, log)
        elif t == "file":
            rec = file_record(c, acc, a, folder_path)
            out.append(rec)
            log(f"  {folder_path} / {rec['asset']}: {len(rec['comments'])} comment(s)")


def folder_chain(c, acc, proj, parent_id):
    """Names from the project down to parent_id: 'Agency Q / 2026 / September / Client B'."""
    names, pid, guard = [], parent_id, 0
    while pid and pid != proj.get("root_folder_id") and guard < 15:
        guard += 1
        try:
            d = c.get(f"/accounts/{acc}/folders/{pid}")["data"]
        except ApiError as e:
            if e.code != 404:
                raise
            d = c.get(f"/accounts/{acc}/version_stacks/{pid}")["data"]   # a file inside a version stack
            pid = d.get("parent_id")
            continue
        names.append(d.get("name", ""))
        pid = d.get("parent_id")
    return " / ".join([proj.get("name", "")] + names[::-1])


def pull(url, client=None, log=print):
    """Read every comment under a next.frame.io link (or a share link). Returns the list of asset dicts (extract shape)."""
    c = client or Client()
    if is_share(url):
        return [a for link in share_links(url, c) for a in pull(link, c, log)]
    t = parse_url(url)
    acc, proj = find_account(c, t["project"])
    out = []
    if t["kind"] == "project":
        walk_folder(c, acc, proj["root_folder_id"], proj.get("name", ""), out, log)
    elif t["kind"] == "folder":
        try:
            d = c.get(f"/accounts/{acc}/folders/{t['id']}")["data"]
        except ApiError as e:
            if e.code != 404:
                raise
            d = None
            t["kind"] = "view"                          # some links put the file id right after the project
        if d is not None:
            path = folder_chain(c, acc, proj, d.get("parent_id"))
            if t["id"] != proj.get("root_folder_id") and d.get("name"):
                path += " / " + d["name"]
            walk_folder(c, acc, t["id"], path, out, log)
    if t["kind"] == "view":
        try:
            f = c.get(f"/accounts/{acc}/files/{t['id']}")["data"]
        except ApiError as e:
            if e.code not in (404, 422):                # 422 "is not a file": a version stack id
                raise
            vs = c.get(f"/accounts/{acc}/version_stacks/{t['id']}")["data"]
            _stack(c, acc, vs, folder_chain(c, acc, proj, vs.get("parent_id")), out, log)
            return out
        parent = f.get("parent_id")
        try:                                            # a file inside a version stack: read every version of it
            vs = c.get(f"/accounts/{acc}/version_stacks/{parent}")["data"] if parent and parent != proj.get("root_folder_id") else None
        except ApiError as e:
            if e.code not in (403, 404, 422):     # 422 "is not a version_stack": the file sits straight in a folder
                raise
            vs = None
        if vs:
            _stack(c, acc, vs, folder_chain(c, acc, proj, vs.get("parent_id")), out, log)
        else:
            rec = file_record(c, acc, f, folder_chain(c, acc, proj, parent))
            out.append(rec)
            log(f"  {rec['folder_path']} / {rec['asset']}: {len(rec['comments'])} comment(s)")
    return out


def _stack_of(c, acc, any_id, proj):
    """An id that is a version stack, or a file inside one -> the stack id; a loose file -> None (and its file dict)."""
    try:
        c.get(f"/accounts/{acc}/version_stacks/{any_id}")
        return any_id, None
    except ApiError as e:
        if e.code not in (403, 404, 422):
            raise
    f = c.get(f"/accounts/{acc}/files/{any_id}")["data"]
    parent = f.get("parent_id")
    if parent and parent != proj.get("root_folder_id"):
        try:
            c.get(f"/accounts/{acc}/version_stacks/{parent}")
            return parent, None
        except ApiError as e:
            if e.code not in (403, 404, 422):     # 422 "is not a version_stack": the file sits straight in a folder
                raise
    return None, f


def pull_record(rec, client=None, log=print, only_files=None):
    """Patch 168: the reel's OWN upload (03_plan/frameio_upload.json {project_id, stack_id, file_id}) -> every version of its stack
    (or the one file before a second upload made a stack). No URL, no walk: a project link used to pull every other reel's file
    into this reel's draft (frameio_notes.py changes kept the newest version of EVERY file under the link).
    rec may carry "any_id" (frameio_notes.py changes --file): a stack, or a file (its stack when it is in one).
    A first upload stacked by hand in Frame.io later (no stack_id in the record) is found through the file's parent.
    only_files = a set of file ids: read the comments of those versions + the newest only (the watcher: few calls)."""
    c = client or Client()
    if not rec.get("project_id") or not (rec.get("stack_id") or rec.get("file_id") or rec.get("any_id")):
        raise FrameioError("this reel has no Frame.io upload record yet (03_plan/frameio_upload.json): paste the reel's link instead")
    acc, proj = find_account(c, rec["project_id"])
    path = proj.get("name", "")
    stack, loose = rec.get("stack_id"), None
    if rec.get("any_id"):
        stack, loose = _stack_of(c, acc, rec["any_id"], proj)
    elif not stack:
        stack, loose = _stack_of(c, acc, rec["file_id"], proj)
    out = []
    if stack:
        kids = [k for k in c.pages(f"/accounts/{acc}/version_stacks/{stack}/children", {"sort": "created_at_asc"})
                if k.get("type", "file") == "file"]
        for i, k in enumerate(kids, 1):
            if only_files is not None and k["id"] not in only_files and i != len(kids):
                out.append({"asset": k.get("name", ""), "version": f"{i} of {len(kids)}", "folder_path": path, "url": k.get("view_url", ""),
                            "file_id": k["id"], "stack_id": stack, "created_at": k.get("created_at", ""),
                            "file_size": k.get("file_size") or 0, "media_type": k.get("media_type", ""), "comments": [], "skipped": True})
                continue
            r = file_record(c, acc, k, path, f"{i} of {len(kids)}", stack)
            out.append(r)
            log(f"  {path} / {r['asset']} v{i}/{len(kids)}: {len(r['comments'])} comment(s)")
    else:
        r = file_record(c, acc, loose, path, "1 of 1")
        out.append(r)
        log(f"  {path} / {r['asset']}: {len(r['comments'])} comment(s)")
    return out


def account_for(url, client=None):
    c = client or Client()
    if is_share(url):
        url = share_links(url, c)[0]
    acc, _ = find_account(c, parse_url(url)["project"])
    return c, acc


def download(c, acc, file_id, dest, quality="efficient", log=print):
    """Save one video to dest (a .part file renamed at the end). quality: efficient (small, enough to study) | high_quality |
    original. The signed link is fetched fresh and never printed; it is a plain GET without our Authorization header."""
    import shutil
    import urllib.request
    order = [quality] + [q for q in ("efficient", "high_quality", "original") if q != quality]
    d = c.get(f"/accounts/{acc}/files/{file_id}", {"include": ",".join("media_links." + q for q in order)})["data"]
    ml = d.get("media_links") or {}
    link = next(((ml.get(q) or {}).get("download_url") for q in order if (ml.get(q) or {}).get("download_url")), None)
    if not link:
        raise FrameioError(f"no download link for {d.get('name', file_id)} (still transcoding, or downloads are off for this project)")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    part = dest + ".part"
    req = urllib.request.Request(link, headers={"User-Agent": UA["User-Agent"]})
    with urllib.request.urlopen(req, timeout=120) as r, open(part, "wb") as fh:
        shutil.copyfileobj(r, fh, 1 << 20)
    os.replace(part, dest)
    log(f"  saved {os.path.basename(dest)} ({os.path.getsize(dest) / 1e6:.1f} MB)")
    return dest


if __name__ == "__main__":
    sys.exit("use: python frameio_notes.py setup | login | status | pull <client> <url> | refs <client> <url>")
