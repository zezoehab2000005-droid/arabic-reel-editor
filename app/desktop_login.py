"""patch 160: the app chat follows the Claude desktop app's account (Ziad 2026-11-16: «زي ما بيبدل في موقع الليدز يبدل جوا
برنامج المونتاج»). Same idea as the lead engine's worker/lle/ai/desktop_login.py.

The Locandaprod team has ONE Claude Code seat and the Claude Accounts app moves it with every switch of the desktop app; an
account without the seat answers «Your organization has disabled Claude subscription access for Claude Code». So `claude -p`
runs on whatever account the desktop app is signed in to right now:

- current() reads the desktop app's config.json (`oauth:tokenCacheV2`, then `oauth:tokenCache`), decrypts it the way the app
  stored it (Chromium os_crypt: AES-GCM key in `Local State`, unlocked by Windows DPAPI for this Windows user only) and returns
  (account uuid, token). Re-read only when config.json changes.
- The token goes into ONE child process's environment (CLAUDE_CODE_OAUTH_TOKEN); never logged, never written to a file.
- Nothing readable (no desktop app, no cryptography package, not Windows) -> None: the CLI's own login is used, as before.
"""
import base64
import glob
import json
import os
import sys
import threading
import time

TOKEN_ENV = "CLAUDE_CODE_OAUTH_TOKEN"
MIN_LEFT_MS = 10 * 60 * 1000          # a token with less than 10 min left is not handed to a run
CACHE_KEYS = ("oauth:tokenCacheV2", "oauth:tokenCache")
_LOCK = threading.Lock()
_S = {"key": None, "stamp": None, "caches": []}


def desktop_dir():
    """Store app (%LOCALAPPDATA%\\Claude-Data\\claude_*) first, then the classic install (%APPDATA%\\Claude)."""
    local = os.environ.get("LOCALAPPDATA")
    if local:
        for d in sorted(glob.glob(os.path.join(local, "Claude-Data", "claude_*"))):
            if os.path.exists(os.path.join(d, "config.json")):
                return d
    d = os.path.join(os.environ.get("APPDATA", ""), "Claude")
    return d if os.path.exists(os.path.join(d, "config.json")) else None


def pick(caches, now_ms):
    """Keys look like `acct:<account>|<client>:<org>:<url>:<scopes>`. Current account = the freshest `user:profile` entry;
    its token = the longest-lived `user:inference` one with at least MIN_LEFT_MS left."""
    entries = []
    for cache in caches:
        for key, value in cache.items():
            if isinstance(key, str) and isinstance(value, dict) and value.get("token"):
                account = key.split("|", 1)[0]
                account = account[5:] if account.startswith("acct:") else account
                entries.append((account, key, str(value["token"]), float(value.get("expiresAt") or 0)))
    if not entries:
        return None
    profile = sorted((e for e in entries if "user:profile" in e[1]), key=lambda e: -e[3])
    account = (profile or sorted(entries, key=lambda e: -e[3]))[0][0]
    usable = sorted((e for e in entries if e[0] == account and "user:inference" in e[1]
                     and (not e[3] or e[3] - now_ms >= MIN_LEFT_MS)), key=lambda e: -e[3])
    return (account, usable[0][2]) if usable else None


def _dpapi(data):
    import ctypes
    import ctypes.wintypes as wt

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    src = Blob(len(data), ctypes.create_string_buffer(data, len(data)))
    out = Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError("DPAPI could not unlock the Claude desktop key")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def _decrypt(value, key):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    raw = base64.b64decode(value)
    if raw[:3] != b"v10":
        raise ValueError("unknown format")
    return AESGCM(key).decrypt(raw[3:15], raw[15:], None).decode("utf-8")


def current():
    """(account uuid, token) of the desktop app's signed-in account, or None. Never raises."""
    if sys.platform != "win32":
        return None
    with _LOCK:
        try:
            folder = desktop_dir()
            if not folder:
                return None
            cfg = os.path.join(folder, "config.json")
            stamp = (cfg, os.path.getmtime(cfg))
            if stamp != _S["stamp"]:
                with open(cfg, encoding="utf-8") as f:
                    doc = json.load(f)
                if _S["key"] is None:
                    with open(os.path.join(folder, "Local State"), encoding="utf-8") as f:
                        state = json.load(f)
                    _S["key"] = _dpapi(base64.b64decode(state["os_crypt"]["encrypted_key"])[5:])   # strip the "DPAPI" prefix
                caches = []
                for name in CACHE_KEYS:
                    if isinstance(doc.get(name), str):
                        try:
                            caches.append(json.loads(_decrypt(doc[name], _S["key"])))
                        except Exception:  # noqa: BLE001  one unreadable cache must not hide the other
                            continue
                _S["caches"], _S["stamp"] = caches, stamp
            return pick(_S["caches"], time.time() * 1000)
        except Exception:  # noqa: BLE001  never stop a chat run: the CLI's own login is the fallback
            _S["stamp"] = None
            return None


def account():
    c = current()
    return c[0] if c else None


def env(base=None):
    """The environment for one `claude` child: the desktop account's token when there is one, else unchanged."""
    e = dict(os.environ if base is None else base)
    c = current()
    if c:
        e[TOKEN_ENV] = c[1]
    return e


def who(uuid=None):
    """Name + email of an account from the Claude Accounts app's notes (~/.claude-switcher/accounts/<uuid>/meta.json), for display."""
    uuid = uuid or account()
    if not uuid:
        return {}
    try:
        with open(os.path.join(os.path.expanduser("~"), ".claude-switcher", "accounts", uuid, "meta.json"), encoding="utf-8") as f:
            m = json.load(f)
        return {"uuid": uuid, "name": m.get("name") or "", "email": m.get("email") or ""}
    except (OSError, ValueError):
        return {"uuid": uuid, "name": "", "email": ""}
