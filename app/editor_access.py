"""«دخول المونتيرز» (patch 193, 2026-12-02): editors work on the reels assigned to them from a browser, on Ziad's PC.

Thin editors (Phase 0 of the studio plan): an editor installs only Tailscale, opens this app's page remotely, signs in with his own
account and can touch ONLY the reels assigned to him («ابعت فيديو لإيديتور» in the mode «على جهازي»). Everything (AI chats,
analysis, renders) runs on this PC.

OFF by default (config "on": false, never armed): every request then takes the app's old path, untouched. Once it was ON, OFF keeps
it "armed" (193b): editors are out, but a remote page still needs an owner session, until Ziad disarms it from his window. ON:
  - classify(h): the owner's window (cookie lr_owner, set by GET /owner?k=<owner key> when the app opens its window), the Premiere
    panel and programs on this PC are "local" (owner). Every other request is "remote" and needs a per-browser session (cookie lr_s)
    made by POST /api/auth/login. The app-wide sign-in (server.AUTH, app/.auth.json) is never touched.
  - an owner session (email in config remote_owners AND, 193b, a Tailscale login of Ziad's: config owner_ts or this PC's own login:
    Ziad's phone) keeps today's remote rights; an editor session (tied to the first Tailscale login it signed in from) gets the ROUTES
    allowlist (default deny) and only his own reels: <root>/_team_log/assign.json AND <reel>/03_plan/holder.json must both name him.
  - every remote request is one line in <root>/_team_log/remote-YYYY-MM.jsonl (never a password, cookie or body).
NOT a sandbox: the reel chat runs code on this PC (Claude's Bash(python:*), Antigravity skips every permission), and a python call
from it to 127.0.0.1 is a "local program". The guards stop casual / accidental access and make every action accountable. Trusted
editors only until the studio runs in its own Windows user or VM.

Patch 197 (one sign-in through the studio portal, «الدخول من بوابة الاستوديو»): with config "vps_sso" on, a request through the VPS
carries the editor's identity signed by the VPS (X-Locanda-Editor / -Uid / -Ts / -Nonce / -Sig, made by the studio-edit-auth Edge
Function behind Caddy forward_auth, HMAC with a secret only the VPS and this PC hold: ~/.locanda/editor_access/sso_secret). That
signed identity IS the session; a missing / forged / old / replayed one is 403, the password sign-in is off on the VPS path, and the
owner is still never let in there.

Storage: ~/.locanda/editor_access/ (config.json, secret, sso_secret, sessions.json, caps.json; env LOCANDA_EDITOR_DIR for tests) and
~/.locanda/owner_key (env LOCANDA_OWNER_KEY_FILE), outside SKILL and the client folders, so the reel chat's Write / Edit tools
(cwd = the client folder, --add-dir SKILL) cannot reach them. This module never imports server: server.py calls init().
"""
import collections
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import subprocess
import threading
import time
import urllib.parse

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _home():
    return os.path.join(os.path.expanduser("~"), ".locanda")


def conf_dir():
    return os.environ.get("LOCANDA_EDITOR_DIR") or os.path.join(_home(), "editor_access")


def owner_key_file():
    return os.environ.get("LOCANDA_OWNER_KEY_FILE") or os.path.join(_home(), "owner_key")


# armed (193b): set the first time the switch goes on. Off + armed = editors are out but a remote page still needs an owner session
# (the editors stay on the tailnet after node sharing, so "off" must never fall back to the old no-sign-in phone path). Only
# «رجّع الموبايل زي الأول» in the owner's window (editor_access_disarm) or "armed": false by hand goes back to the old path.
# owner_ts (193b): the Tailscale logins an owner session may come from (+ this PC's own login, read from `tailscale status`).
# vps_host / vps_ips (patch 194): the editors' link through the studio VPS (https://edit.locandaprod.com -> Caddy on the VPS -> the VPS's
# own TAGGED Tailscale node -> `tailscale serve` on this PC -> here). vps_ips = that node's Tailscale addresses (tailscale ip -4 / -6).
# vps_sso (patch 197): the VPS path takes only the identity signed by the studio portal's Edge Function (no password sign-in there).
CONF_DEFAULT = {"on": False, "armed": False, "remote_owners": [], "owner_ts": [], "chat_cap": 40, "editor_hours": 12, "owner_days": 30,
                "vps_host": "", "vps_ips": [], "vps_sso": False}
CONF_KEYS = ("editor_access", "remote_owners", "editor_chat_cap", "editor_revoke_all", "editor_access_disarm", "owner_ts",
             "editor_vps_host", "editor_vps_ips", "editor_vps_sso")  # /api/settings keys
TS_NETS = (ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48"))    # Tailscale's address ranges
HOST_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
MSG_VPS_OWNER = "حساب زياد مش بيدخل من لينك المونتيرز: افتح البرنامج من جهازك أو الموبايل"
# patch 197: the signed identity from the studio portal (studio-edit-auth). SSO_SKEW: the ts may be this many seconds from our clock.
SSO_SKEW = 60
SSO_HDRS = ("X-Locanda-Editor", "X-Locanda-Uid", "X-Locanda-Ts", "X-Locanda-Nonce", "X-Locanda-Sig")
SSO_PORTAL = "https://studio.locandaprod.com/e"
SSO_EMAIL_RE = re.compile(r"^[a-z0-9._%+'-]+@[a-z0-9.-]+\.[a-z]{2,63}$")
SSO_UID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
MSG_SSO = "افتح الشغل من بوابة الاستوديو: studio.locandaprod.com"
MSG_SSO_LOGIN = "الدخول هنا من بوابة الاستوديو بس (studio.locandaprod.com): ادخل بحسابك هناك ودوس «افتح الشغل»"
MSG_SSO_SETUP = "لينك المونتيرز مش متظبط على جهاز Locanda لسه: كلّم زياد"
MSG_SSO_ACCOUNT = "حسابك في برنامج الريلز مش شغّال: كلّم زياد"
MSG_SSO_NOKEY = "ملف مفتاح البوابة مش موجود على الجهاز ده (~/.locanda/editor_access/sso_secret): شغّل خطوة نسخ المفتاح الأول"
LOOPBACK = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
# any of these = the request went through a proxy (tailscale serve always sets X-Forwarded-For, whatever Host it claims)
PROXY_HEADERS = ("X-Forwarded-For", "X-Forwarded-Host", "X-Forwarded-Proto", "X-Real-IP", "Forwarded", "Via", "Tailscale-User-Login",
                 "Tailscale-User-Name", "Tailscale-User-Profile-Pic", "Tailscale-Headers-Info", "CF-Connecting-IP")
BROWSER_HEADERS = ("Cookie", "Referer", "Sec-Fetch-Site", "Sec-Fetch-Mode", "Sec-Fetch-Dest")
EDITOR_ACTIONS = {"analyze", "storyboard", "board_clips", "critic", "build", "final", "qa_fix", "cover"}
EDITOR_GATES = {"scenes", "board", "treatment"}
MEDIA_EXT = (".mp4", ".webm", ".png", ".jpg", ".jpeg", ".webp", ".gif")
OWNER_MAX_AGE = 34560000           # 400 days: the owner window's cookie
SESSION_MAX = 5                    # sessions per e-mail (the oldest is dropped)
RECHECK_S = 600                    # the accounts file is asked again after 10 min
FAIL_MAX, FAIL_WINDOW = 5, 900     # sign-in: 5 wrong tries per e-mail / per source in 15 min
VPS_EMAIL_MAX = 30                 # 194b: through the VPS, all IPs together: 30 wrong tries per e-mail in 15 min (VPS path only)
VPS_KNOWN_S = 30 * 86400           # 194b: an editor IP that signed in OK through the VPS skips that all-IP limit for 30 days
BODY_MAX_AUTH = 64 * 1024          # 193b: a remote JSON body is capped before it is read (sign-in / an editor's request)
BODY_MAX_EDITOR = 4 * 1024 * 1024
REMOTE_TIMEOUT = 120               # 193b: a remote connection's socket timeout (a stalled body / idle keep-alive frees its thread)
# 193b: 2xx GETs the open page polls: one log line per session + route (+ reel / file) every POLL_EVERY s, not one per poll
POLL_GETS = {"/api/ping", "/api/chat", "/api/questions", "/api/scenes", "/api/storyboard", "/api/reel", "/api/job", "/api/reel/cuts",
             "/api/reel/vision", "/api/editor/reels", "/api/auth/status", "/api/chat/auth", "/api/chat/models", "/media", "/",
             "/index.html"}
POLL_EVERY = 300

MSG_LOGIN = "سجّل دخول الأول"
MSG_ROUTE = "مش مسموح من حساب المونتير"
MSG_REEL = "الريل ده مش متسلّملك"
MSG_ACTION = "الخطوة دي بيعملها زياد"
MSG_GATE = "اعتماد البريفيو بيعمله زياد"
MSG_MEDIA = "الملف ده مش متاح من حساب المونتير"
MSG_LOCAL = "ده من شباك البرنامج على جهاز Locanda بس (لو انت عليه: اقفل البرنامج وافتحه تاني)"
MSG_OFF = "دخول المونتيرز مقفول دلوقتي: كلّم زياد"
MSG_ERROR = "حصل خطأ في الطلب ده: كلّم زياد"
# an error text that shows a path / OS error of this PC (never sent to an editor as is)
PATHY = re.compile(r"[A-Za-z]:[\\/]|\\\\|WinError|Errno|Traceback|[\\/](Users|home|Temp)[\\/]", re.I)

# Every route of server.py, for an EDITOR session: "allow" (no reel), "reel" (only a reel assigned to him) or "deny".
# Anything missing is denied; tests/test_editor_access.py parses server.py and fails on a route that is not listed here.
_R = {
    "GET": {
        "allow": ["/", "/index.html", "/fonts/*", "/brand/*", "/api/auth/status", "/api/ping", "/api/editor/reels", "/api/chat/auth"],
        "reel": ["/api/reel", "/api/questions", "/api/chat", "/api/chat/models", "/api/storyboard", "/api/scenes", "/api/job",
                 "/api/reel/cuts", "/api/reel/vision", "/media"],
        "deny": ["/owner", "/api/update/check", "/api/update/progress", "/api/model", "/api/health", "/api/settings",
                 "/api/premiere/status", "/api/premiere/next", "/api/premiere/result", "/api/premiere/reels", "/api/state", "/api/client",
                 "/api/grade", "/api/grade/auto", "/api/grade/still", "/api/now", "/api/queue", "/api/templates", "/api/refs",
                 "/api/client/direction", "/api/frameio", "/api/wachat", "/api/wachat/media", "/client-media", "/api/rules",
                 "/api/lessons", "/api/client/brandfiles", "/api/presets", "/local-image", "/api/ba", "/api/ba/video"],
    },
    "POST": {
        "allow": ["/api/auth/login", "/api/auth/logout"],
        "reel": ["/api/chat/send", "/api/chat/stop", "/api/run", "/api/gate", "/api/storyboard/feedback", "/api/scenes/feedback",
                 "/api/reel/notes", "/api/questions/answer", "/api/reel/intake_go", "/api/queue/cancel", "/api/job/retry",
                 "/api/reel/cuts", "/api/reel/cuts/approve"],
        "deny": ["/api/upload", "/api/upload/have", "/api/phone", "/api/team", "/api/admin", "/api/deliver", "/api/deliver/message",
                 "/api/client_status", "/api/inbox/take", "/api/inbox/poll", "/api/client/delivery", "/api/frameio/up",
                 "/api/frameio/link", "/api/frameio/pull", "/api/frameio/done", "/api/client/new", "/api/client/create",
                 "/api/client/save", "/api/client/brandfiles", "/api/reel/new", "/api/reel/video", "/api/reel/client_changes",
                 "/api/reel/client_changes/file", "/api/reel/client_changes/frameio", "/api/reel/client_round", "/api/reel/variants",
                 "/api/reel/vision", "/api/reel/vision/ideas", "/api/reel/pace", "/api/reel/aiedit", "/api/grade", "/api/chat/login",
                 "/api/chat/install-agy", "/api/run-script", "/api/bulk", "/api/open-claude", "/api/template/save",
                 "/api/template/default", "/api/template/delete", "/api/identity/from-refs", "/api/identity/info",
                 "/api/wachat/import", "/api/wachat/save", "/api/wachat/clear", "/api/refs/add", "/api/refs/study",
                 "/api/update/apply", "/api/update/pause", "/api/update/rollback", "/api/health/fix", "/api/model",
                 "/api/premiere/open", "/api/premiere/request", "/api/premiere/op", "/api/premiere/result", "/api/premiere/send",
                 "/api/premiere/sync", "/api/handover", "/api/ai-scene/add", "/api/learn", "/api/open", "/api/open-path",
                 "/api/settings", "/api/support-zip", "/api/workspace", "/api/pick", "/api/logo-colors", "/api/rules",
                 "/api/lessons", "/api/ba/*"],
    },
}
ROUTES = {(m, p): rule for m, rules in _R.items() for rule, paths in rules.items() for p in paths}
JOB_ROUTES = {("GET", "/api/job"), ("POST", "/api/queue/cancel"), ("POST", "/api/job/retry")}    # the reel comes from the job id
PUBLIC_GET = ("/", "/index.html", "/api/ping")       # + /fonts/*, /brand/*: what a remote browser may load before signing in


class Denied(Exception):
    """An editor asked for something the allowlist refuses (server.py answers it with code + {"error", "editor": true})."""

    def __init__(self, msg=MSG_ROUTE, why="route", code=403):
        super().__init__(msg)
        self.msg, self.why, self.code = msg, why, code


# ---------------- hooks (server.py calls init) ----------------
_H = {"reel_path": None, "job_folder": None, "root": None, "people": None, "tailscale": None, "ts_login": None}


def init(**kw):
    _H.update({k: v for k, v in kw.items() if k in _H})


def _root():
    try:
        return _H["root"]() if _H["root"] else None
    except Exception:  # noqa: BLE001
        return None


def _people():
    try:
        if _H["people"]:
            return _H["people"]() or {}
        import admin
        return admin.people()
    except Exception:  # noqa: BLE001
        return {}


def _name(x):
    x = str(x or "").strip()
    if not x or x in (".", "..") or os.path.isabs(x) or any(ch in x for ch in '/\\:*?"<>|\x00'):
        raise ValueError(f"bad name: {x!r}")
    return x


def _reel_path(c, r):
    if _H["reel_path"]:
        return _H["reel_path"](c, r)
    root = _root()
    p = os.path.join(root or "", _name(c), "reels", _name(r))
    if not (root and os.path.isdir(os.path.join(p, "03_plan"))):
        raise FileNotFoundError(f"no reel {c} / {r}")
    return p


def _job_folder(i):
    try:
        return _H["job_folder"](i) if _H["job_folder"] else None
    except Exception:  # noqa: BLE001
        return None


def _same(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _inside(base, f):
    try:
        b = os.path.normcase(os.path.abspath(base))
        return os.path.commonpath([b, os.path.normcase(os.path.abspath(f))]) == b
    except ValueError:
        return False


# ---------------- small files ----------------
_LOCK = threading.RLock()


def _atomic(path, text):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    try:
        from _common import atomic_write
    except ImportError:
        atomic_write = None
    if atomic_write:
        return atomic_write(path, text)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def _jload(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _jsave(path, obj):
    _atomic(path, json.dumps(obj, ensure_ascii=False, indent=1))


def _token_file(path, nbytes=32):
    """A random hex token kept in a file (made once)."""
    try:
        with open(path, encoding="utf-8") as f:
            t = f.read().strip()
        if len(t) >= nbytes * 2:
            return t
    except OSError:
        pass
    t = secrets.token_hex(nbytes)
    _atomic(path, t)
    return t


# ---------------- config ----------------
_C = {"f": None, "mt": None, "v": None}


def _conf_file():
    return os.path.join(conf_dir(), "config.json")


def _read_conf(f):
    """(dict, state): state "ok", "missing" (never set up) or "bad" (there but unreadable / not a JSON object)."""
    try:
        with open(f, encoding="utf-8") as fh:
            raw = json.load(fh)
    except FileNotFoundError:
        return {}, "missing"
    except (OSError, ValueError):
        return None, "bad"
    return (raw, "ok") if isinstance(raw, dict) else (None, "bad")


def conf():
    """The config (re-read when the file changes: setting "on": false by hand turns it off at once).
    193b: fails CLOSED. A config.json that is there but cannot be read keeps the last good value of this file, or (none yet) is
    "armed": a remote page needs an owner session and editors stay out. Only a missing file is the old, never-set-up path."""
    f = _conf_file()
    try:
        mt = os.path.getmtime(f)
    except OSError:
        mt = None
    with _LOCK:
        if _C["v"] is None or _C["f"] != f or _C["mt"] != mt:
            raw, state = _read_conf(f)
            if state == "bad":
                d = dict(_C["v"]) if (_C["v"] is not None and _C["f"] == f) else dict(CONF_DEFAULT, armed=True)
                d["broken"] = True
                print("editor_access: config.json cannot be read: kept closed", flush=True)
            else:
                d = dict(CONF_DEFAULT)
                d.update({k: raw[k] for k in CONF_DEFAULT if k in raw})
            try:
                d = _typed_conf(d)
            except Exception:  # noqa: BLE001  194b: a hand-edited value of the wrong type never makes conf() raise
                good = _C["v"] if (_C["v"] is not None and _C["f"] == f) else None     # same rule as an unreadable file
                d = _typed_conf(dict(good) if good else dict(CONF_DEFAULT, armed=True))
                d["broken"] = True
                print("editor_access: config.json has a value of the wrong type: kept closed", flush=True)
            _C.update(f=f, mt=mt, v=d)
        return dict(_C["v"])


def _strlist(v):
    """194b: a list field of config.json as clean lowercase strings. Anything but a list / null (e.g. "remote_owners": 1) raises."""
    if v is None:
        return []
    if not isinstance(v, (list, tuple)):
        raise TypeError("not a list")
    return [str(x).strip().lower() for x in v if str(x).strip()]


def _typed_conf(d):
    d = dict(d)
    d["remote_owners"] = _strlist(d.get("remote_owners"))
    d["owner_ts"] = _strlist(d.get("owner_ts"))
    d["vps_host"] = _vps_host(d.get("vps_host"))                       # patch 194: a bad value on disk = not set (VPS closed)
    d["vps_ips"] = _vps_ips(d.get("vps_ips"))
    d["armed"] = bool(d.get("armed") or d.get("on"))
    d["vps_sso"] = d.get("vps_sso") is True                            # patch 197: only a real true turns it on
    return d


def _vps_host(v, strict=False):
    """patch 194: the editors' public host (e.g. edit.locandaprod.com): lowercase, a plain hostname with a dot, no port / path."""
    h = str(v or "").strip().lower().rstrip(".")
    if not h:
        return ""
    if HOST_RE.match(h):
        return h
    if strict:
        raise ValueError("ده مش اسم دومين (زي edit.locandaprod.com)")
    return ""


def _ts_ip(x):
    """A Tailscale address (100.64.0.0/10 or fd7a:115c:a1e0::/48) as its canonical text, else ''."""
    try:
        ip = ipaddress.ip_address(str(x or "").strip().strip("[]"))
    except ValueError:
        return ""
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return str(ip) if any(ip in n for n in TS_NETS if n.version == ip.version) else ""


def _vps_ips(v, strict=False):
    """patch 194: the VPS node's Tailscale addresses (a list, or one comma / space separated string); at most 4."""
    items = v if isinstance(v, list) else re.split(r"[,\s;]+", str(v or ""))
    out = []
    for x in items:
        x = str(x or "").strip()
        if not x:
            continue
        ip = _ts_ip(x)
        if not ip:
            if strict:
                raise ValueError(f"ده مش عنوان Tailscale: {x[:60]}")
            continue
        if ip not in out:
            out.append(ip)
    if strict and len(out) > 4:
        raise ValueError("ده مش عنوان Tailscale: 4 عناوين بالكتير")
    return out[:4]


def save_conf(upd):
    with _LOCK:
        cur = conf()
        cur.pop("broken", None)
        cur.update(upd)
        _jsave(_conf_file(), {k: cur[k] for k in CONF_DEFAULT if k in cur})
        _C.update(v=None)
        return conf()


def enabled():
    """Editors may come in (the switch is on)."""
    try:
        return bool(conf().get("on"))
    except Exception:  # noqa: BLE001
        return False


def guarded():
    """Remote requests go through the sign-in (on, or off after it was ever on). Any error = guarded (fail closed)."""
    try:
        c = conf()
        return bool(c.get("on") or c.get("armed"))
    except Exception:  # noqa: BLE001
        return True


def pc_ts_login():
    """This PC's own Tailscale login (server hook, cached there): Ziad's phone on the same account is an owner device by default."""
    try:
        return str((_H["ts_login"]() if _H["ts_login"] else "") or "").strip().lower()
    except Exception:  # noqa: BLE001
        return ""


def owner_ts_allowed():
    return {x for x in set(conf()["owner_ts"]) | {pc_ts_login()} if x and not x.startswith(("@", "#"))}


# ---------------- the editors' link through the VPS (patch 194) ----------------
# What tailscale serve hands us for a request from the VPS (read in tailscale ipn/ipnlocal/serve.go): peer 127.0.0.1, Host = what the
# VPS's Caddy sent (edit.locandaprod.com), X-Forwarded-For = the WireGuard source address (SET by serve: an inbound one is dropped, so
# another tailnet peer cannot forge it), and NO Tailscale-User-* headers because the VPS node is tagged. A Tailscale-User-Login next to
# the VPS address means the node is NOT tagged (it would carry Ziad's own login): refused, so a password can never become owner rights
# from the internet.
def vps_conf():
    c = conf()
    return c.get("vps_host") or "", set(c.get("vps_ips") or [])


def _host(h):
    """The request's Host, lowercase, without the port."""
    v = (h.headers.get("Host") or "").strip().lower()
    if v.startswith("["):
        return v[1:].partition("]")[0]
    return v.rpartition(":")[0] if v.count(":") == 1 else v


def _xff_last(h):
    """The last X-Forwarded-For item (the one tailscale serve wrote), canonical, or ''."""
    raw = (h.headers.get("X-Forwarded-For") or "").split(",")[-1].strip()
    try:
        ip = ipaddress.ip_address(raw.strip("[]"))
    except ValueError:
        return ""
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return str(ip)


def via_vps(h):
    """True only for a request that really came from the studio VPS through tailscale serve (see above)."""
    try:
        host, ips = vps_conf()
        if not (host and ips) or _peer(h) not in LOOPBACK:
            return False
        if h.headers.get("Tailscale-Funnel-Request") is not None or h.headers.get("Tailscale-User-Login") is not None:
            return False
        return _host(h) == host and _xff_last(h) in ips
    except Exception:  # noqa: BLE001  (fail closed)
        return False


def vps_claim(h):
    """The request SAYS it is the VPS path (its Host, or the VPS's Tailscale address). A claim without via_vps = a spoof or a broken
    setup: 403, never the old path."""
    try:
        host, ips = vps_conf()
        return bool((host and _host(h) == host) or (ips and _xff_last(h) in ips))
    except Exception:  # noqa: BLE001
        # 194b: fail closed for anything that could be the VPS, but never for Ziad's own window / a program on this PC (a clean
        # loopback request with no proxy header): those go on to the guarded flow, which decides as before patch 194.
        try:
            return not _loopback_clean(h)
        except Exception:  # noqa: BLE001
            return True


def client_ip(h):
    """The editor's own address (X-Locanda-Client-IP, set by the VPS's Caddy) for a request through the VPS; '' otherwise / garbage."""
    if not via_vps(h):
        return ""
    try:
        return str(ipaddress.ip_address((h.headers.get("X-Locanda-Client-IP") or "").strip().strip("[]")))
    except ValueError:
        return ""


def public_conf():
    """What the settings page shows (no secrets)."""
    c = conf()
    now = time.time()
    with _LOCK:
        n = sum(1 for s in _sessions().values() if float(s.get("exp") or 0) > now)
    return {"editor_access": bool(c["on"]), "editor_armed": bool(c["armed"] and not c["on"]), "editor_conf_broken": bool(c.get("broken")),
            "remote_owners": c["remote_owners"], "owner_ts": c["owner_ts"], "owner_ts_auto": pc_ts_login(),
            "editor_chat_cap": int(c["chat_cap"] or 40), "editor_sessions": n,
            "vps_host": c["vps_host"], "vps_ips": c["vps_ips"],                    # patch 194
            "vps_sso": bool(c["vps_sso"]), "vps_sso_key": bool(sso_key()),          # patch 197
            "editor_vps_url": (SSO_PORTAL if c["vps_sso"] else f"https://{c['vps_host']}/") if c["vps_host"] else ""}


def _owners(v):
    items = v if isinstance(v, list) else re.split(r"[,\s;]+", str(v or ""))
    out = []
    for x in items:
        x = str(x or "").strip().lower()
        if x and " " not in x and len(x) <= 120 and x not in out:
            out.append(x)
    return out


def tcp_forward_warning(port):
    """`tailscale serve status --json` forwards raw TCP to the app port? Such a forward adds no X-Forwarded-For, so a program on another
    device could pass as a program on this PC. The JSON shape is not verified: any "TCPForward" value that ends with the port counts."""
    try:
        exe = _H["tailscale"]() if _H["tailscale"] else ""
    except Exception:  # noqa: BLE001
        exe = ""
    if not exe:
        return ""
    try:
        r = subprocess.run([exe, "serve", "status", "--json"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=15, creationflags=NOWIN)
        st = json.loads(r.stdout or "{}")
    except Exception:  # noqa: BLE001  (an older tailscale / not running: cannot tell, do not block)
        return ""
    hits = []

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == "TCPForward" and str(v).rstrip("/").endswith(f":{port}"):
                    hits.append(str(v))
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(st)
    if hits:
        return ("Tailscale بيحوّل TCP على طول لبورت البرنامج (tailscale serve --tcp): كده أي برنامج على جهاز تاني يقدر يبان كأنه على "
                "جهازك. اقفل التحويل ده (tailscale serve reset) واستخدم «الشغل من الموبايل» بس، وبعدين شغّل دخول المونتيرز.")
    return ""


def set_conf(h, b):
    """POST /api/settings with editor_access / remote_owners / editor_chat_cap / editor_revoke_all: only from the owner's window
    on this PC (a phone or editor session never changes who may come in). Also proves the window's cookie works before the
    switch can go on, so Ziad cannot lock his own window out.
    193b: the owner WINDOW only (its cookie), never a "program" on this PC: a reel chat's python call cannot flip it with a plain POST.
    Turning it off ends every editor session at once; it stays "armed" (remote = owner sessions only) until editor_access_disarm."""
    if _classify(h) != ("local", "window"):
        raise Denied(MSG_LOCAL, "settings")
    upd = {}
    if "editor_access" in b:
        on = bool(b["editor_access"])
        if on and not conf()["on"]:
            w = tcp_forward_warning(h.server.server_address[1])
            if w:
                raise ValueError(w)
        upd["on"] = on
        if on:
            upd["armed"] = True
    if b.get("editor_access_disarm"):
        if upd.get("on", conf()["on"]):
            raise ValueError("اقفل دخول المونتيرز الأول")
        upd["armed"] = False
    if "remote_owners" in b:
        upd["remote_owners"] = _owners(b["remote_owners"])
    if "owner_ts" in b:
        upd["owner_ts"] = _owners(b["owner_ts"])
    if "editor_chat_cap" in b:
        try:
            upd["chat_cap"] = max(1, min(1000, int(b["editor_chat_cap"] or 40)))
        except (TypeError, ValueError):
            raise ValueError("حد الرسايل لازم يكون رقم") from None
    if "editor_vps_host" in b:                  # patch 194: the editors' link through the VPS (window only, like every key here)
        upd["vps_host"] = _vps_host(b["editor_vps_host"], strict=True)
    if "editor_vps_ips" in b:
        upd["vps_ips"] = _vps_ips(b["editor_vps_ips"], strict=True)
    if "editor_vps_sso" in b:                   # patch 197: one sign-in through the studio portal (window only)
        want = b["editor_vps_sso"] is True
        if want and not upd.get("vps_host", conf()["vps_host"]):
            raise ValueError("سجّل «لينك المونتيرز من السيرفر» الأول")
        if want and not sso_key():
            raise ValueError(MSG_SSO_NOKEY)
        upd["vps_sso"] = want
    if upd:
        save_conf(upd)
    if upd.get("vps_sso"):
        revoke_ts("@vps")                       # patch 197: the password sessions made through the VPS end now
    if upd.get("on") is False:
        revoke_role("editor")
    if b.get("editor_revoke_all"):
        revoke_all()
    return public_conf()


# ---------------- the owner's window ----------------
def owner_key():
    with _LOCK:
        return _token_file(owner_key_file())


def owner_cookie():
    return hmac.new(owner_key().encode(), b"lr-owner-v1", hashlib.sha256).hexdigest()


def bootstrap_url(url):
    """The window's first address: /owner?k=<key> sets the owner cookie and goes on to the page (the key never shows in the page)."""
    return url.rstrip("/") + "/owner?k=" + owner_key()


def _cookies(h):
    out = {}
    for part in (h.headers.get("Cookie") or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k and k not in out:
            out[k] = v.strip()
    return out


def _port(h):
    return h.server.server_address[1]


def _peer(h):
    try:
        return str(h.client_address[0])
    except Exception:  # noqa: BLE001
        return ""


def _loopback_clean(h):
    """Steps 2-4 of classify: a loopback peer, no proxy header at all, and the Host of this server."""
    if h.headers.get("Tailscale-Funnel-Request") is not None or _peer(h) not in LOOPBACK:
        return False
    if any(h.headers.get(x) is not None for x in PROXY_HEADERS):
        return False
    port = _port(h)
    return (h.headers.get("Host") or "").strip().lower() in (f"127.0.0.1:{port}", f"localhost:{port}")


def _owner_cookie_ok(h):
    v = _cookies(h).get("lr_owner") or ""
    return bool(v) and hmac.compare_digest(v, owner_cookie())


def owner_bootstrap(h):
    """GET /owner?k=<key> (only from this PC, never through a proxy) -> the owner cookie + 302 to the page. Works with the switch off
    too, so the window already has the cookie when Ziad turns it on."""
    q = urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query)
    k = (q.get("k") or [""])[0]
    ok = _loopback_clean(h) and bool(k) and hmac.compare_digest(k, owner_key())
    if not ok:
        _reply(h, 403, {"error": "forbidden"})
        if guarded():
            try:
                log_remote(h, None, time.time(), "owner", "/owner", {}, {}, False)
            except Exception:  # noqa: BLE001
                pass
        return
    try:
        h.send_response(302)
        h.send_header("Location", "/")
        h.send_header("Set-Cookie", f"lr_owner={owner_cookie()}; Path=/; HttpOnly; SameSite=Strict; Max-Age={OWNER_MAX_AGE}")
        h.send_header("Content-Length", "0")
        h.send_header("Cache-Control", "no-store")
        h.end_headers()
    except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
        h.close_connection = True


def _classify(h):
    """(kind, reason): kind "local" (owner: the window, the panel, a program on this PC), "remote" or "funnel"."""
    H = h.headers
    if H.get("Tailscale-Funnel-Request") is not None:
        return "funnel", "funnel"
    if _peer(h) not in LOOPBACK:
        return "remote", "peer"
    if any(H.get(x) is not None for x in PROXY_HEADERS):
        return "remote", "proxy"
    port = _port(h)
    if (H.get("Host") or "").strip().lower() not in (f"127.0.0.1:{port}", f"localhost:{port}"):
        return "remote", "host"
    origin = (H.get("Origin") or "").strip().lower().rstrip("/")
    if _owner_cookie_ok(h) and origin in ("", f"http://127.0.0.1:{port}", f"http://localhost:{port}"):
        return "local", "window"
    if H.get("X-Locanda-Panel") == "1":
        return "local", "panel"       # the Premiere panel's POSTs (UXP sends its own Origin); a remote request never gets here
    # a browser tab without the owner cookie (plain Chrome on this PC, a cross-site page): it sends Sec-Fetch-* / an http(s) Origin.
    # A non-http Origin (the UXP panel's GETs) is not a browser signal: modern browsers send Sec-Fetch-* for those contexts anyway.
    if origin.startswith(("http://", "https://")) or any(H.get(x) for x in BROWSER_HEADERS):
        return "remote", "browser"
    return "local", "program"         # bg.py / app_job.py / premiere_live.py / port_owner / adopt() / a 2nd launch


def classify(h):
    return _classify(h)[0]


# ---------------- sessions ----------------
_S = {"sess": None, "sess_f": None, "secret": None, "secret_f": None}
_TL = threading.local()
_FAILS = {}
_VPS_KNOWN = {}                    # 194b: {email: {editor ip: last good VPS sign-in}} (memory only)
_ACC = {"t": 0.0, "v": None}


def _secret():
    f = os.path.join(conf_dir(), "secret")
    with _LOCK:
        if _S["secret_f"] != f or not _S["secret"]:
            _S.update(secret=_token_file(f), secret_f=f)
        return _S["secret"]


def _sign(sid):
    return hmac.new(_secret().encode(), sid.encode(), hashlib.sha256).hexdigest()[:32]


def _sess_file():
    return os.path.join(conf_dir(), "sessions.json")


def _sessions():
    f = _sess_file()
    if _S["sess"] is None or _S["sess_f"] != f:
        raw = _jload(f, {})
        _S.update(sess=raw if isinstance(raw, dict) else {}, sess_f=f)
    return _S["sess"]


def _sess_save():
    now = time.time()
    s = _sessions()
    for k in [k for k, v in s.items() if float(v.get("exp") or 0) <= now]:
        s.pop(k, None)
    _jsave(_sess_file(), s)


def _key(sid):
    return hashlib.sha256(sid.encode()).hexdigest()


def _cookie_str(name, value, max_age, secure=False):
    return f"{name}={value}; Path=/; HttpOnly; SameSite=Strict; Max-Age={int(max_age)}" + ("; Secure" if secure else "")


CLEAR = "lr_s=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"


def _reply(h, code, body, cookies=()):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    try:
        h.send_response(code)
        h.send_header("Content-Type", "application/json; charset=utf-8")
        h.send_header("Content-Length", str(len(data)))
        h.send_header("Cache-Control", "no-store")
        for c in cookies:
            h.send_header("Set-Cookie", c)
        h.end_headers()
        h.wfile.write(data)
    except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
        h.close_connection = True


def _norm(email):
    e = str(email or "").strip().lower()
    if not e or " " in e or len(e) > 120:
        raise ValueError("الإيميل أو الباسورد غلط")
    return e


def _source(h):
    if via_vps(h):              # patch 194: every editor behind the VPS shares one Tailscale address: limit per editor IP instead
        return "vps:" + (client_ip(h) or "?")
    return h.headers.get("Tailscale-User-Login") or h.headers.get("X-Forwarded-For") or _peer(h)


def _ts(h):
    """The request's Tailscale login. patch 194: '@vps' (never a real login) through the VPS, so a session made there works only
    there, and a tailnet / phone session never works through it."""
    if via_vps(h):
        return "@vps"
    v = (h.headers.get("Tailscale-User-Login") or "").strip().lower()
    return "#" + v if v.startswith("@") else v          # a header that says "@vps" never matches a VPS session


def _binds_file():
    return os.path.join(conf_dir(), "ts_bind.json")


def ts_binds():
    d = _jload(_binds_file(), {})
    return d if isinstance(d, dict) else {}


def ts_bind(email, ts):
    with _LOCK:
        d = ts_binds()
        d[email] = ts
        _jsave(_binds_file(), d)


def ts_unbind(email):
    with _LOCK:
        d = ts_binds()
        if d.pop(str(email or "").strip().lower(), None) is not None:
            _jsave(_binds_file(), d)


def _limited(keys, limit=FAIL_MAX):
    now = time.time()
    with _LOCK:
        for k in keys:
            _FAILS[k] = [t for t in _FAILS.get(k, []) if now - t < FAIL_WINDOW]
        return any(len(_FAILS[k]) >= limit for k in keys)


def _vps_known(email, ip):
    """194b: this editor signed in OK through the VPS from this IP in the last 30 days."""
    if not ip:
        return False
    with _LOCK:
        return time.time() - float((_VPS_KNOWN.get(email) or {}).get(ip) or 0) < VPS_KNOWN_S


def _fail(keys):
    with _LOCK:
        for k in keys:
            _FAILS.setdefault(k, []).append(time.time())


def _accounts(fresh=False):
    """The accounts file (auth.fetch_accounts), cached 5 min. Raises when it cannot be read (offline)."""
    import auth as AU
    with _LOCK:
        if fresh or _ACC["v"] is None or time.time() - _ACC["t"] > 300:
            v = AU.fetch_accounts()
            _ACC.update(v=v, t=time.time())
        return _ACC["v"]


def _role_of(email):
    """owner (Ziad's own list, remote_owners) / editor (team_people role editor or admin) / None (anyone else in the accounts file:
    the file also holds paid app users who are not Locanda's editors)."""
    if email in conf()["remote_owners"]:
        return "owner"
    p = _people().get(email)
    if isinstance(p, dict) and (p.get("role") or "editor") in ("editor", "admin"):
        return "editor"
    return None


def _display_name(email):
    p = _people().get(email)
    return ((p or {}).get("name") if isinstance(p, dict) else "") or email.split("@")[0]


def login(h, b, info):
    """POST /api/auth/login from a remote browser: a session of its own (never AU.login, which would sign the whole app in)."""
    import auth as AU
    raw = str((b or {}).get("email") or "")
    try:
        email = _norm(raw)
    except ValueError as e:
        info["why"] = "login"
        return _reply(h, 400, {"error": str(e)})
    info["who"] = email
    vps = via_vps(h)
    if vps and sso_mode():                      # patch 197: no password sign-in through the VPS in SSO mode (serve() answers first)
        info["why"] = "sso login"
        return _reply(h, 403, {"error": MSG_SSO_LOGIN})
    # 194b: separate failure buckets per path, so nobody on the internet can lock Ziad's phone or an editor's tailnet sign-in:
    #   tailnet / phone: "e:<email>" + "s:<source>" (5 each, as in 193b);
    #   VPS: "ev:<email>|<editor ip>" + "s:vps:<editor ip>" (5 each) + "e:vps:<email>" over all IPs (VPS_EMAIL_MAX, VPS path only).
    if vps:
        ip_key = "s:" + _source(h)
        keys = ["ev:" + email + "|" + (client_ip(h) or "?"), ip_key, "e:vps:" + email]
        # an IP this editor already signed in from is not held by the all-IP limit, so a flood from other IPs cannot lock him out
        limited = _limited(keys[:2]) or (not _vps_known(email, client_ip(h)) and _limited(keys[2:], VPS_EMAIL_MAX))
    else:
        ip_key = None
        keys = ["e:" + email, "s:" + _source(h)]
        limited = _limited(keys)
    if limited:
        info["why"] = "rate"
        return _reply(h, 429, {"error": "جرّبت كتير، استنى ربع ساعة"})
    if vps and _role_of(email) == "owner":
        # patch 194: an owner session is never made through the VPS (no Tailscale identity there). Refused BEFORE the password is
        # checked (no password oracle). 194b: counted only against the caller's IP, never against Ziad's e-mail.
        _fail([ip_key])
        info["why"] = "owner via vps"
        return _reply(h, 403, {"error": MSG_VPS_OWNER})
    try:
        accounts = _accounts(fresh=True)
    except Exception:  # noqa: BLE001
        info["why"] = "offline"
        return _reply(h, 400, {"error": "مفيش نت على جهاز Locanda أو سيرفر الحسابات مش متاح: جرّب كمان شوية"})
    try:
        acc = AU.verify(email, str((b or {}).get("password") or ""), accounts)
    except ValueError as e:
        _fail(keys)
        info["why"] = "login"
        return _reply(h, 400, {"error": str(e)})
    ok, why = AU._valid(acc)
    if not ok:
        info["why"] = "login"
        return _reply(h, 400, {"error": why})
    role = _role_of(email)
    if not role:
        info["why"] = "not team"
        return _reply(h, 403, {"error": "الحساب ده مش من فريق Locanda"})
    if role == "editor" and not enabled():
        info["why"] = "switch off"
        return _reply(h, 403, {"error": MSG_OFF})
    ts = _ts(h)
    # 193b: the password alone never makes an owner (the accounts file is public: its hashes can be cracked offline). An owner session
    # needs one of Ziad's own Tailscale logins; an editor's account is tied to the first Tailscale login it signed in from.
    if role == "owner" and (not ts or ts not in owner_ts_allowed()):
        _fail(keys)
        info["why"] = "owner ts"
        return _reply(h, 403, {"error": f"الجهاز ده داخل بحساب Tailscale «{ts or 'مش معروف'}»، ومش من حساباتك. ضيفه من شباك البرنامج: "
                                        "الإعدادات › دخول المونتيرز › حسابات Tailscale بتاعتك"})
    if role == "owner" and vps:                         # patch 194: belt and braces (the role was checked above)
        _fail([ip_key])
        info["why"] = "owner via vps"
        return _reply(h, 403, {"error": MSG_VPS_OWNER})
    # patch 194: through the VPS there is no Tailscale identity (every editor comes from the one tagged VPS node), so the 193b tie is
    # neither checked nor made there; a Phase 0 tie stays as it is for the tailnet path. The session itself is tied to '@vps'.
    if role == "editor" and not vps:
        bound = ts_binds().get(email)
        if bound and ts != bound:
            _fail(keys)
            info["why"] = "ts bind"
            return _reply(h, 403, {"error": "الحساب ده متسجّل من حساب Tailscale تاني: كلّم زياد"})
        if ts and not bound:
            ts_bind(email, ts)
    c = conf()
    secs = int(float(c["owner_days"] or 30) * 86400) if role == "owner" else int(float(c["editor_hours"] or 12) * 3600)
    sid = secrets.token_urlsafe(32)
    now = time.time()
    rec = {"email": email, "name": _display_name(email), "role": role, "created": now, "exp": now + secs, "checked": now,
           "acc_hash": acc.get("hash") or "", "ts": ts,
           "ip": (client_ip(h) or "vps:?") if vps else (h.headers.get("X-Forwarded-For") or _peer(h)),
           "ua": (h.headers.get("User-Agent") or "")[:80]}
    with _LOCK:
        s = _sessions()
        mine = sorted((v["created"], k) for k, v in s.items() if v.get("email") == email)
        for _, k in mine[:max(0, len(mine) - SESSION_MAX + 1)]:
            s.pop(k, None)
        s[_key(sid)] = rec
        _sess_save()
    info["sess"] = rec
    if vps and client_ip(h):
        with _LOCK:
            _VPS_KNOWN.setdefault(email, {})[client_ip(h)] = now
    secure = (h.headers.get("X-Forwarded-Proto") or "").lower() == "https"
    return _reply(h, 200, {"ok": True, "role": role, "name": rec["name"]}, [_cookie_str("lr_s", f"{sid}.{_sign(sid)}", secs, secure)])


def _cookie_sid(h):
    """(sid, bad): sid when the lr_s cookie is well signed; bad = a cookie was there but is not ours."""
    raw = _cookies(h).get("lr_s") or ""
    if not raw:
        return None, False
    sid, _, sig = raw.rpartition(".")
    if not sid or not hmac.compare_digest(sig, _sign(sid)):
        return None, True
    return sid, False


def _drop(key):
    with _LOCK:
        if _sessions().pop(key, None) is not None:
            _sess_save()


def _recheck(rec):
    """True = the account is still fine, False = removed / disabled / expired / password changed, None = could not ask (offline)."""
    import auth as AU
    try:
        accounts = _accounts()
    except Exception:  # noqa: BLE001
        return None
    acc = AU._find(accounts, rec["email"])
    ok, _ = AU._valid(acc)
    return bool(ok and acc.get("hash") == rec.get("acc_hash"))


def session_get(h):
    """(session record, bad cookie) for this request. patch 197: through the VPS in SSO mode the signed identity (checked in serve())
    is the session, and a cookie session never counts there."""
    rec = getattr(h, "_sso", None)
    if rec:
        return rec, False
    if sso_mode() and via_vps(h):
        return None, False
    sid, bad = _cookie_sid(h)
    if not sid:
        return None, bad
    key = _key(sid)
    with _LOCK:
        rec = _sessions().get(key)
    if not rec:
        return None, True
    now = time.time()
    if float(rec.get("exp") or 0) <= now:
        _drop(key)
        return None, True
    if _ts(h) != str(rec.get("ts") or "").strip().lower():
        _drop(key)                       # signed in as one Tailscale user (or none: 193b), now used by another
        return None, True
    if rec.get("role") == "owner" and via_vps(h):
        _drop(key)                       # patch 194: an owner session is never used through the VPS (the ts check already fails)
        return None, True
    if rec.get("role") == "editor" and not enabled():
        _drop(key)                       # 193b: the switch went off (armed): editors are out at once
        return None, True
    if _role_of(rec["email"]) != rec.get("role"):
        _drop(key)                       # removed from the team / from remote_owners
        return None, True
    if now - float(rec.get("checked") or 0) > RECHECK_S:
        ok = _recheck(rec)
        if ok is False:
            _drop(key)
            return None, True
        if ok:
            with _LOCK:
                rec["checked"] = now
                _sess_save()
    return rec, False


def logout(h, info):
    sid, _ = _cookie_sid(h)
    if sid:
        with _LOCK:
            info["sess"] = _sessions().get(_key(sid))
        _drop(_key(sid))
    return _reply(h, 200, {"ok": True}, [CLEAR])


def revoke(email, unbind=False):
    """Every session of this e-mail ends now (admin: stopped / removed / new password). unbind (removed / new password): his
    account may sign in from another Tailscale login next time."""
    email = str(email or "").strip().lower()
    with _LOCK:
        s = _sessions()
        gone = [k for k, v in s.items() if v.get("email") == email]
        for k in gone:
            s.pop(k, None)
        if gone:
            _sess_save()
    if unbind:
        ts_unbind(email)
    return len(gone)


def revoke_role(role):
    with _LOCK:
        s = _sessions()
        gone = [k for k, v in s.items() if v.get("role") == role]
        for k in gone:
            s.pop(k, None)
        if gone:
            _sess_save()
    return len(gone)


def revoke_ts(ts):
    """patch 197: every session made from this Tailscale identity ('@vps' = the password sessions made through the VPS) ends now."""
    with _LOCK:
        s = _sessions()
        gone = [k for k, v in s.items() if str(v.get("ts") or "") == ts]
        for k in gone:
            s.pop(k, None)
        if gone:
            _sess_save()
    return len(gone)


def revoke_all():
    with _LOCK:
        _sessions().clear()
        _sess_save()


# ---------------- who is acting (the request's thread) ----------------
def actor():
    return getattr(_TL, "actor", None)


def is_editor():
    a = actor()
    return bool(a and a.get("role") == "editor")


def editor_name():
    a = actor()
    return a["name"] if a and a.get("role") == "editor" else ""


def actor_name():
    return (actor() or {}).get("name") or ""


def no_keepalive():
    """An editor's (or a signed-out remote page's) pings must not keep the app alive after Ziad closed his window."""
    return getattr(_TL, "remote", None) in ("anon", "editor")


# ---------------- assignment («على جهازي») ----------------
_REG_LOCK = threading.Lock()


def _reg_file(root=None):
    root = root or _root()
    return os.path.join(root, "_team_log", "assign.json") if root else None


def registry(root=None):
    f = _reg_file(root)
    d = _jload(f, {}) if f else {}
    return d if isinstance(d, dict) else {}


def assign(root, c, r, email, name, by=""):
    """The authoritative record: <root>/_team_log/assign.json (outside every client folder: a reel chat cannot write it)."""
    f = _reg_file(root)
    with _REG_LOCK:
        d = registry(root)
        d[f"{_name(c)}/{_name(r)}"] = {"email": str(email).strip().lower(), "name": name, "since": int(time.time()), "by": by or ""}
        _jsave(f, d)
    return d[f"{c}/{r}"]


def unassign(root, c, r):
    f = _reg_file(root)
    with _REG_LOCK:
        d = registry(root)
        rec = d.pop(f"{c}/{r}", None)
        if rec is not None:
            _jsave(f, d)
    return rec


def holder(p):
    d = _jload(os.path.join(p, "03_plan", "holder.json"), None)
    return d if isinstance(d, dict) else None


def can_reel(email, c, r):
    """Both files must say this reel is his, in the local mode, and the reel must exist. Any hand-off that rewrites holder.json
    (admin.handoff, «خده») ends his access by itself."""
    try:
        c, r = _name(c), _name(r)
        rec = registry().get(f"{c}/{r}")
        if not rec or not email or rec.get("email") != email:
            return False
        h = holder(_reel_path(c, r))
        return bool(h and h.get("email") == email and h.get("mode") == "local")
    except Exception:  # noqa: BLE001
        return False


def editor_reels(email):
    out = []
    for k, rec in sorted(registry().items(), key=lambda kv: -int((kv[1] or {}).get("since") or 0)):
        c, _, r = k.partition("/")
        if isinstance(rec, dict) and rec.get("email") == email and can_reel(email, c, r):
            out.append((c, r, rec))
    return out


def reel_policy(p):
    """chat.REEL_POLICY: {"editor": {name, email, role}} when this reel is with a remote editor (every chat run on it, the app's own
    messages too, then runs with full access off and knows who it works for); None otherwise or with the switch off."""
    if not enabled():
        return None
    try:
        p = os.path.abspath(p)
        c, r = os.path.basename(os.path.dirname(os.path.dirname(p))), os.path.basename(p)
        rec = registry().get(f"{c}/{r}")
        if rec and can_reel(rec.get("email"), c, r) and _same(_reel_path(c, r), p):
            return {"editor": {"name": rec.get("name") or rec["email"].split("@")[0], "email": rec["email"], "role": "editor"}}
    except Exception:  # noqa: BLE001
        pass
    return None


# ---------------- the chat's daily cap ----------------
def _caps_file():
    return os.path.join(conf_dir(), "caps.json")


def cap_left(email):
    cap = int(conf()["chat_cap"] or 40)
    with _LOCK:
        d = _jload(_caps_file(), {})
    used = int(((d.get(time.strftime("%Y-%m-%d")) or {}) if isinstance(d, dict) else {}).get(email, 0) or 0)
    return cap - used, cap


def cap_add(email, n=1):
    """One editor message counted (n=-1: given back)."""
    day = time.strftime("%Y-%m-%d")
    with _LOCK:
        d = _jload(_caps_file(), {})
        d = {k: v for k, v in (d if isinstance(d, dict) else {}).items() if k >= time.strftime("%Y-%m-%d", time.localtime(time.time() - 7 * 86400))}
        d.setdefault(day, {})[email] = max(0, int(d.get(day, {}).get(email, 0) or 0) + n)
        _jsave(_caps_file(), d)
        return d[day][email]


def cap_take(email):
    """193b: check AND count in one step (parallel sends cannot pass a cap of 1 twice). (ok, cap). serve() gives the slot back when
    the request did not answer 200 (a busy chat, a refused gate)."""
    with _LOCK:
        left, cap = cap_left(email)
        if left <= 0:
            return False, cap
        cap_add(email)
        return True, cap


# ---------------- the allowlist ----------------
def route_rule(method, path):
    r = ROUTES.get((method, path))
    if r:
        return r
    for (m, p), v in ROUTES.items():
        if m == method and p.endswith("/*") and path.startswith(p[:-1]):
            return v
    return "deny"


def media_ok(rel, reel=None):
    """/media for an editor: a preview / frame / still of his reel only: no raw footage (01_raw), no logs (00_logs), no absolute
    path, no '..', and only video / image files."""
    rel = str(rel or "")
    if not rel or "\x00" in rel or ":" in rel:
        return False
    r = rel.replace("\\", "/")
    if r.startswith("/"):
        return False
    parts = [x for x in r.split("/") if x not in ("", ".")]
    if not parts or any(x.rstrip(" .") in ("", "..") or x == ".." for x in parts):
        return False
    if parts[0].rstrip(" .").lower() in ("01_raw", "00_logs"):
        return False
    if not parts[-1].lower().endswith(MEDIA_EXT):
        return False
    if reel:
        # 193b: no link inside the reel (a junction / symlink a chat run made, or one that came by sync), and the REAL file must be
        # inside the real reel folder (os.path.abspath alone followed 06_render/<junction> to another client's files)
        cur = reel
        for x in parts:
            cur = os.path.join(cur, x)
            if os.path.islink(cur) or _isjunction(cur):
                return False
        base = os.path.realpath(reel)
        full = os.path.realpath(os.path.join(reel, *parts))
        if not _inside(base, full) or _inside(os.path.join(base, "01_raw"), full) or _inside(os.path.join(base, "00_logs"), full):
            return False
    return True


def _isjunction(p):
    f = getattr(os.path, "isjunction", None)          # Python 3.12+
    try:
        return bool(f(p)) if f else False
    except OSError:
        return False


def _folder_cr(folder):
    if not folder:
        return None
    folder = os.path.abspath(folder)
    if os.path.basename(os.path.dirname(folder)) != "reels":
        return None
    return os.path.basename(os.path.dirname(os.path.dirname(folder))), os.path.basename(folder)


def target(method, path, q, b):
    """(client, reel, job folder) a request is about."""
    src = q if method == "GET" else (b if isinstance(b, dict) else {})
    if (method, path) in JOB_ROUTES and src.get("id"):
        folder = _job_folder(str(src.get("id")))
        cr = _folder_cr(folder)
        return (cr[0], cr[1], folder) if cr else (None, None, folder or "?")
    c, r = src.get("c"), src.get("r")
    return (c if isinstance(c, str) else None), (r if isinstance(r, str) else None), None


def check(h, method, path, q, b, sess):
    """None = an editor may do this; else (code, why, message)."""
    rule = route_rule(method, path)
    if rule == "allow":
        return None
    if rule != "reel":
        return 403, "route", MSG_ROUTE
    email = sess["email"]
    c, r, folder = target(method, path, q, b)
    if any(isinstance(x, str) and x != x.strip() for x in (c, r)):
        return 403, "name", MSG_REEL             # 193b: the guard and the handlers must see the same folder name
    if not (c and r and can_reel(email, c, r)):
        return 403, "not your reel", MSG_REEL
    try:
        p = _reel_path(c, r)
    except Exception:  # noqa: BLE001
        return 403, "not your reel", MSG_REEL
    if folder and not _same(p, folder):
        return 403, "not your reel", MSG_REEL
    b = b if isinstance(b, dict) else {}
    if path == "/media" and not media_ok(q.get("f"), p):
        return 403, "media path", MSG_MEDIA
    if path == "/api/run" and b.get("action") not in EDITOR_ACTIONS:
        return 403, "action", MSG_ACTION
    if path == "/api/gate" and b.get("gate") not in EDITOR_GATES:
        return 403, "gate", MSG_GATE
    # 193b: a chat message, and a treatment approval (it starts up to 3 critic runs of the app), take one slot of his daily cap,
    # reserved here atomically and given back by serve() unless the request answered 200
    if path == "/api/chat/send" or (path == "/api/gate" and b.get("gate") == "treatment"):
        ok, cap = cap_take(email)
        if not ok:
            return 429, "cap", f"خلصت رسايل الشات بتاعة النهارده ({cap}). كلّم زياد."
        _TL.cap = email
    return None


def safe_error(msg):
    """193b: an error text for the request's actor: an editor never sees a path or OS error of this PC."""
    msg = str(msg or "")
    return MSG_ERROR if (is_editor() and PATHY.search(msg)) else msg


def redact_reel(d):
    """/api/reel for an editor: no paths on this PC, nothing about the client's delivery / Frame.io / WhatsApp, no sibling reels."""
    for k in ("path", "client_path", "deliv", "cc_fio", "has_fio_rec", "inbox", "client_changes", "variants", "cstat", "team"):
        d.pop(k, None)
    return d


def redact_chat_auth(d):
    """/api/chat/auth for an editor: whether the chat works, never Ziad's AI account."""
    return {"cli": d.get("cli"), "loggedIn": d.get("loggedIn"), "engine": d.get("engine") or ""}


# ---------------- the remote log ----------------
_LOG_LOCK = threading.Lock()


def _log_dir():
    root = _root()
    return os.path.join(root, "_team_log") if root and os.path.isdir(root) else conf_dir()


_POLL = {}


def _sampled(m, code, path, who, c, r, f):
    """193b: True = skip this line: a 2xx GET of a polling route already logged for this session + route (+ reel / file) in the last
    POLL_EVERY s. Every POST, every refusal / error and every first poll are still logged."""
    if m != "GET" or path not in POLL_GETS or not (isinstance(code, int) and 200 <= code < 300 or code == 304):
        return False
    k = (who, path, c, r, f)
    now = time.time()
    with _LOG_LOCK:
        if now - _POLL.get(k, 0.0) < POLL_EVERY:
            return True
        if len(_POLL) > 5000:
            _POLL.clear()
        _POLL[k] = now
    return False


def log_remote(h, sess, t0, why, path, q, b, post, who="", method=None):
    """One line per remote request in <root>/_team_log/remote-YYYY-MM.jsonl (never a password, a cookie or a body)."""
    m = method or ("POST" if post else "GET")
    c, r, _ = target(m, path, q or {}, b if isinstance(b, dict) else {})
    src = (q or {}) if not post else (b if isinstance(b, dict) else {})
    if not c:
        c = src.get("client") if isinstance(src.get("client"), str) else ""
    if not r:
        r = src.get("reel") if isinstance(src.get("reel"), str) else ""
    act = next((src.get(k) for k in ("action", "gate", "op") if isinstance(src.get(k), str) and src.get(k)), "")
    vps = via_vps(h)                    # patch 194: "via" = "vps" for the editors' link through the VPS; ip = the editor's own address
    line = {"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "who": (sess or {}).get("email") or who or "", "name": (sess or {}).get("name") or "",
            "role": (sess or {}).get("role") or "anon", "ts": h.headers.get("Tailscale-User-Login") or "", "via": "vps" if vps else "",
            "ip": client_ip(h) if vps else (h.headers.get("X-Forwarded-For") or _peer(h)), "m": m, "path": path[:200], "c": str(c or "")[:120],
            "r": str(r or "")[:160], "f": str((q or {}).get("f") or "")[:200] if path == "/media" else "", "act": str(act)[:40],
            "code": getattr(h, "_code", None), "why": why or "", "ms": int((time.time() - t0) * 1000),
            "sso": bool((sess or {}).get("sso"))}
    if _sampled(m, line["code"], path, line["who"] or line["ts"] or line["ip"], line["c"], line["r"], line["f"]):
        return
    d = _log_dir()
    os.makedirs(d, exist_ok=True)
    with _LOG_LOCK, open(os.path.join(d, f"remote-{time.strftime('%Y-%m')}.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")


# ---------------- one sign-in through the studio portal (patch 197) ----------------
_SSO = {"f": None, "mt": None, "key": None}
_NONCES = collections.OrderedDict()            # nonce -> when it was seen (memory only; kept 2 x SSO_SKEW)


def sso_secret_file():
    return os.path.join(conf_dir(), "sso_secret")


def sso_mode():
    """The VPS path takes only the portal's signed identity (config vps_sso). Any error = on (fail closed)."""
    try:
        return bool(conf().get("vps_sso"))
    except Exception:  # noqa: BLE001
        return True


def sso_key():
    """The header key HMAC(secret, "lle-edit-hdr-v1") from ~/.locanda/editor_access/sso_secret (64+ hex characters, copied from the
    VPS by the studio repo's infra/pc/copy_edit_sso_secret.ps1), or None. Re-read when the file changes (a rotated secret)."""
    f = sso_secret_file()
    try:
        mt = os.path.getmtime(f)
    except OSError:
        return None
    with _LOCK:
        if _SSO["f"] != f or _SSO["mt"] != mt:
            key = None
            try:
                with open(f, encoding="ascii") as fh:
                    raw = fh.read().strip().lower()
                if re.fullmatch(r"[0-9a-f]{64,128}", raw) and len(raw) % 2 == 0:
                    key = hmac.new(bytes.fromhex(raw), b"lle-edit-hdr-v1", hashlib.sha256).digest()
            except (OSError, ValueError, UnicodeDecodeError):
                key = None
            _SSO.update(f=f, mt=mt, key=key)
        return _SSO["key"]


def sso_message(email, uid, ts, nonce, method, path):
    """What the VPS signs (studio-edit-auth logic.ts identityMessage: the same text, byte for byte)."""
    return "\n".join(["lle-edit-v1", email, uid, str(ts), nonce, str(method).upper(), path])


def sso_path(raw):
    """The request path as the VPS signed it: before '?', percent-decoded (raw when it does not decode)."""
    p = str(raw or "").split("?", 1)[0]
    try:
        return urllib.parse.unquote(p, errors="strict")
    except UnicodeDecodeError:
        return p


def _one(h, name):
    vals = h.headers.get_all(name) or []
    return vals[0].strip() if len(vals) == 1 else None


def sso_verify(h, now=None):
    """(email, uid) of the identity the VPS signed for THIS request; else raises Denied (why: sso no key / missing / bad / time / sig /
    replay). The nonce is taken only once the signature is good, so garbage cannot fill the replay list."""
    key = sso_key()
    if not key:
        raise Denied(MSG_SSO_SETUP, "sso no key")
    v = {k: _one(h, k) for k in SSO_HDRS}
    if not all(v.values()):
        raise Denied(MSG_SSO, "sso missing")
    email, uid, ts, nonce, sig = (v[k] for k in SSO_HDRS)
    if not (SSO_EMAIL_RE.match(email) and len(email) <= 254 and SSO_UID_RE.match(uid) and re.fullmatch(r"[0-9]{9,12}", ts)
            and re.fullmatch(r"[0-9a-f]{32}", nonce) and re.fullmatch(r"[0-9a-f]{64}", sig)):
        raise Denied(MSG_SSO, "sso bad")
    now = time.time() if now is None else now
    if abs(now - int(ts)) > SSO_SKEW:
        raise Denied(MSG_SSO, "sso time")
    want = hmac.new(key, sso_message(email, uid, ts, nonce, h.command, sso_path(h.path)).encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(want, sig):
        raise Denied(MSG_SSO, "sso sig")
    with _LOCK:
        while _NONCES and next(iter(_NONCES.values())) < now - 2 * SSO_SKEW:
            _NONCES.popitem(last=False)
        if nonce in _NONCES:
            raise Denied(MSG_SSO, "sso replay")
        _NONCES[nonce] = now
    return email, uid


def _sso_account_ok(email):
    """The editor's account in the reel app's accounts file: True / False (missing, disabled, expired) / None (cannot ask: offline)."""
    import auth as AU
    try:
        accounts = _accounts()
    except Exception:  # noqa: BLE001
        return None
    ok, _ = AU._valid(AU._find(accounts, email))
    return bool(ok)


def _sso_refused(h, path, post):
    """patch 197: a request through the VPS in SSO mode. A good signed identity of a Locanda editor becomes the request's session
    (h._sso); anything else is answered 403 here (never the app's handler, never the password sign-in) and logged. True = answered."""
    try:
        email, uid = sso_verify(h)
        role = _role_of(email)
        if role == "owner":
            raise Denied(MSG_VPS_OWNER, "owner via vps")       # the owner is never let in through the VPS, signed or not
        if role != "editor":
            raise Denied("الحساب ده مش من فريق Locanda", "not team")
        if _sso_account_ok(email) is False:
            raise Denied(MSG_SSO_ACCOUNT, "sso account")
    except Denied as d:
        _timeout(h)
        t0 = time.time()
        h.close_connection = True                   # its body (if any) is never read
        try:
            _reply(h, 403, {"error": d.msg, "editor": True})
        finally:
            try:
                log_remote(h, None, t0, d.why, path, {}, {}, post, who=str(h.headers.get("X-Locanda-Editor") or "")[:120])
            except Exception as e:  # noqa: BLE001
                print("remote log:", repr(e), flush=True)
        return True
    h._sso = {"email": email, "uid": uid, "name": _display_name(email), "role": "editor", "ts": "@vps", "sso": True,
              "ip": client_ip(h) or "vps:?", "created": time.time()}
    return False


# ---------------- the request flow ----------------
def _public(path):
    return path in PUBLIC_GET or path.startswith(("/fonts/", "/brand/"))


def _auth_route(h, path, post, b, info):
    if path == "/api/auth/status" and not post:
        sess, bad = session_get(h)
        info["sess"] = sess
        body = ({"ok": True, "role": sess["role"], "email": sess["email"], "name": sess["name"], "owner": sess["role"] == "owner", "why": ""}
                if sess else {"ok": False, "role": "", "owner": False, "why": ""})
        if sess and sess.get("sso"):
            body["sso"] = True                  # patch 197: the page's sign-out goes to the portal's /__logout
        return _reply(h, 200, body, [CLEAR] if bad else [])
    if path == "/api/auth/login" and post:
        if getattr(h, "_sso", None):
            info["why"] = "sso login"
            return _reply(h, 403, {"error": MSG_SSO_LOGIN})
        return login(h, b, info)
    if path == "/api/auth/logout" and post:
        if getattr(h, "_sso", None):            # patch 197: signing out = the portal's cookie on the edit host (Caddy /__logout)
            info["sess"] = h._sso
            return _reply(h, 200, {"ok": True, "sso_logout": "/__logout"}, [CLEAR])
        return logout(h, info)
    info["why"] = "route"
    return _reply(h, 404, {"error": "not found"})


def _too_big(h, limit):
    try:
        n = int(h.headers.get("Content-Length") or 0)
    except ValueError:
        return True
    return n < 0 or n > limit


def _read_json(h, limit, info):
    """(ok, body) of a remote JSON request; limit None = no cap (an owner session). A refusal already answered."""
    if limit is not None and _too_big(h, limit):
        info["why"] = "body size"
        h.close_connection = True                   # its body is never read
        _reply(h, 413, {"error": "الطلب كبير قوي"})
        return False, {}
    try:
        b = h.body()
        return True, b if isinstance(b, dict) else {}
    except (ValueError, UnicodeDecodeError):
        info["why"] = "body"
        _reply(h, 400, {"error": "bad json"})
        return False, {}


def _timeout(h):
    try:
        h.connection.settimeout(REMOTE_TIMEOUT)     # 193b: a stalled remote body / idle keep-alive no longer holds a thread forever
    except Exception:  # noqa: BLE001
        pass


def _vps_refused(h, path, post, method=None):
    """patch 194: a request that claims the VPS path (its Host or the VPS's address) is answered 403 here unless it really came from
    the VPS (via_vps) AND the switch is ON with a readable config. True = answered (and logged)."""
    if not via_vps(h):
        why, msg = "vps spoof", "forbidden"
    elif not enabled() or conf().get("broken"):
        why, msg = "vps off", MSG_OFF
    else:
        return False
    _timeout(h)
    t0 = time.time()
    h.close_connection = True                   # its body (if any) is never read
    try:
        if (method or h.command) == "HEAD":
            try:
                h.send_response(403)
                h.send_header("Content-Length", "0")
                h.end_headers()
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                pass
        else:
            _reply(h, 403, {"error": msg})
    finally:
        try:
            log_remote(h, None, t0, why, path, {}, {}, post, method=method)
        except Exception as e:  # noqa: BLE001
            print("remote log:", repr(e), flush=True)
    return True


def serve(h, fn, post):
    """Every request (server.H.do_GET / do_POST). The switch never turned on (not guarded) or a local request: fn() exactly as before.
    193b: no remote body is read before a session (sign-in excepted) and an editor's / the sign-in's body is size-capped."""
    h._b, h._code, h._why, h._sso = None, None, "", None
    _TL.actor, _TL.remote, _TL.cap = None, None, None
    u = urllib.parse.urlparse(h.path)
    path = u.path
    if not post and path == "/owner":
        return owner_bootstrap(h)
    if vps_claim(h) and _vps_refused(h, path, post):
        return                          # patch 194: the VPS path never reaches the old no-sign-in path
    if sso_mode() and via_vps(h) and _sso_refused(h, path, post):
        return                          # patch 197: through the VPS only the identity signed by the studio portal counts
    if not guarded():
        return fn()
    kind = _classify(h)[0]
    if kind == "local":
        return fn()
    _timeout(h)
    t0 = time.time()
    info = {"why": "", "sess": None, "who": "", "fn": False}
    q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
    b = {}
    is_json = post and (h.headers.get("Content-Type") or "").split(";")[0].strip().lower() == "application/json"

    def go():
        info["fn"] = True
        return fn()
    try:
        if kind == "funnel":
            info["why"] = "funnel"
            return _reply(h, 403, {"error": "forbidden"})
        if h.refused(post):
            info["why"] = "host"
            return
        if path.startswith("/api/auth/"):
            if is_json:
                ok, b = _read_json(h, BODY_MAX_AUTH, info)
                if not ok:
                    return
            return _auth_route(h, path, post, b, info)
        sess, bad = session_get(h)
        info["sess"] = sess
        _TL.remote = sess["role"] if sess else "anon"
        if not sess:
            if not post and _public(path):
                return go()
            info["why"] = "no session"
            return _reply(h, 401, {"error": MSG_LOGIN, "login": True}, [CLEAR] if bad else [])
        _TL.actor = {"email": sess["email"], "name": sess["name"], "role": sess["role"]}
        if is_json:
            ok, b = _read_json(h, None if sess["role"] == "owner" else BODY_MAX_EDITOR, info)
            if not ok:
                return
        if sess["role"] == "owner":
            return go()
        bad_req = check(h, "POST" if post else "GET", path, q, b, sess)
        if bad_req:
            code, why, msg = bad_req
            info["why"] = why
            return _reply(h, code, {"error": msg, "editor": True})
        return go()
    finally:
        if post and getattr(h, "_b", None) is None and not info["fn"]:
            h.close_connection = True               # answered without reading its body: the connection cannot carry another request
        if getattr(_TL, "cap", None) and getattr(h, "_code", None) != 200:
            try:
                cap_add(_TL.cap, -1)                # the reserved cap slot goes back (busy chat, refused gate, error)
            except Exception as e:  # noqa: BLE001
                print("cap refund:", repr(e), flush=True)
        try:
            log_remote(h, info["sess"], t0, info["why"] or getattr(h, "_why", ""), path, q, b, post, info["who"])
        except Exception as e:  # noqa: BLE001  (a log line must never break the answer)
            print("remote log:", repr(e), flush=True)
        _TL.actor, _TL.remote, _TL.cap = None, None, None


def serve_other(h):
    """HEAD / PUT / OPTIONS / DELETE / PATCH (193b). Not guarded or local: the old answer (501, BaseHTTPRequestHandler's own).
    Remote while guarded: 405, the connection closes, and one remote-log line (these were invisible before)."""
    h._b, h._code, h._why, h._sso = None, None, "", None
    if vps_claim(h) and _vps_refused(h, urllib.parse.urlparse(h.path).path, False, method=h.command):
        return                                  # patch 194: 403 instead of 501 for a failed VPS claim
    if not guarded() or _classify(h)[0] == "local":
        return h.send_error(501, "Unsupported method (%r)" % h.command)
    _timeout(h)
    t0 = time.time()
    u = urllib.parse.urlparse(h.path)
    sess = None
    try:
        try:
            sess, _ = session_get(h)
        except Exception:  # noqa: BLE001
            sess = None
        h.close_connection = True
        if h.command == "HEAD":
            try:
                h.send_response(405)
                h.send_header("Content-Length", "0")
                h.end_headers()
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                pass
        else:
            _reply(h, 405, {"error": "method not allowed"})
    finally:
        try:
            log_remote(h, sess, t0, "method", u.path, {}, {}, False, method=h.command)
        except Exception as e:  # noqa: BLE001
            print("remote log:", repr(e), flush=True)
