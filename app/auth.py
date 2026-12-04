"""Sign-in to Locanda Reels with an e-mail and a password (accounts live in a GitHub repo the owner manages).

The accounts file (ACCOUNTS_URL, public) is JSON: {"accounts": [{"id" (sha256 of the e-mail), "salt", "hash", "active", "expires"}]}, hash =
PBKDF2-SHA256(password, salt, 300k rounds). The app keeps the signed-in e-mail in app/.auth.json and checks the account again
at every start: removed / disabled / expired = signed out. Offline: a successful check from the last 7 days is enough.
The owner adds and removes people with `python scripts/accounts.py` (see there).
"""
import datetime
import hashlib
import hmac
import json
import os
import time
import urllib.request

ACCOUNTS_URL = "https://raw.githubusercontent.com/zezoehab2000005-droid/locanda-accounts/main/accounts.json"
ROUNDS = 300_000
GRACE_DAYS = 7
APP = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(APP, ".auth.json")


def pw_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), ROUNDS).hex()


def fetch_accounts():
    test_file = os.environ.get("LOCANDA_ACCOUNTS_FILE")      # patch 193: test servers only (a fake accounts list, never GitHub)
    if test_file:
        with open(test_file, encoding="utf-8") as f:
            return json.load(f).get("accounts", [])
    req = urllib.request.Request(f"{ACCOUNTS_URL}?t={int(time.time())}", headers={"User-Agent": "locanda-reels", "Cache-Control": "no-cache"})
    return json.load(urllib.request.urlopen(req, timeout=15)).get("accounts", [])


def email_id(email):
    """The accounts file is public: it holds a fingerprint of the e-mail, never the e-mail itself."""
    return hashlib.sha256(("locanda:" + (email or "").strip().lower()).encode("utf-8")).hexdigest()


def _find(accounts, email):
    i = email_id(email)
    return next((a for a in accounts if a.get("id") == i), None)


def _valid(acc):
    if not acc or not acc.get("active", True):
        return False, "الحساب ده موقوف. كلّم Locanda."
    exp = acc.get("expires")
    if exp and datetime.date.fromisoformat(exp) < datetime.date.today():
        return False, f"الاشتراك خلص يوم {exp}. كلّم Locanda للتجديد."
    return True, ""


def _save(d):
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(d, f)


def state():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def verify(email, password, accounts=None):
    """The account of this e-mail when the password is right (ValueError otherwise). No state is written: patch 193's per-browser
    editor sessions (editor_access.login) use it without signing the whole app in."""
    if accounts is None:
        try:
            accounts = fetch_accounts()
        except Exception:  # noqa: BLE001
            raise ValueError("مفيش نت أو السيرفر مش متاح: الدخول أول مرة محتاج نت")
    acc = _find(accounts, email)
    if not acc or not hmac.compare_digest(pw_hash(password, acc["salt"]), acc["hash"]):
        raise ValueError("الإيميل أو الباسورد غلط")
    return acc


def login(email, password):
    acc = verify(email, password)
    ok, why = _valid(acc)
    if not ok:
        raise ValueError(why)
    _save({"email": email.strip().lower(), "hash": acc["hash"], "checked": time.time(), "expires": acc.get("expires")})
    return status()


def logout():
    try:
        os.remove(STATE)
    except OSError:
        pass


def status(recheck=False):
    """{"ok": bool, "email", "expires", "why"}. recheck = ask the accounts file again (the app does it once per start)."""
    s = state()
    if not s.get("email"):
        return {"ok": False, "why": ""}
    if recheck:
        try:
            acc = _find(fetch_accounts(), s["email"])
            ok, why = _valid(acc)
            if not ok or acc.get("hash") != s.get("hash"):       # removed, disabled, expired or password changed
                logout()
                return {"ok": False, "why": why or "لازم تسجّل دخول تاني"}
            s.update(checked=time.time(), expires=acc.get("expires"))
            _save(s)
        except Exception:  # noqa: BLE001  (offline: the grace period decides)
            pass
    if time.time() - float(s.get("checked", 0)) > GRACE_DAYS * 86400:
        return {"ok": False, "why": "محتاج نت عشان أتأكد من الاشتراك"}
    exp = s.get("expires")
    if exp and datetime.date.fromisoformat(exp) < datetime.date.today():
        return {"ok": False, "why": f"الاشتراك خلص يوم {exp}"}
    return {"ok": True, "email": s["email"], "expires": exp}
