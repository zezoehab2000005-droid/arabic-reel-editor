#!/usr/bin/env python3
"""Owner tool: who may sign in to Locanda Reels (accounts.json in the GitHub repo zezoehab2000005-droid/locanda-accounts).

    python accounts.py list
    python accounts.py add <email> [--days 30] [--password <pw>]     (no --password = a strong one is generated and printed ONCE)
    python accounts.py renew <email> --days 30
    python accounts.py disable <email>   |   enable <email>   |   remove <email>
    python accounts.py password <email> [--password <pw>]

Uses the `gh` CLI (signed in as the repo owner). Only salted PBKDF2 hashes are stored, never a password.
The "e-mail" is only a sign-in name: nothing is ever mailed, so any address works (even one with no real mailbox).
Also importable (the app's control dashboard, app/admin.py): the functions below raise AccountsError instead of exiting.
"""
import base64
import datetime
import json
import os
import secrets
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
from auth import email_id, pw_hash  # noqa: E402
OWNER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "memory", "accounts_owner.json")  # your e-mail list, only on your PC

REPO = "zezoehab2000005-droid/locanda-accounts"
PATH = "accounts.json"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class AccountsError(Exception):
    pass


def gh_exe():
    g = shutil.which("gh")
    if g:
        return g
    for p in (r"C:\Program Files\GitHub CLI\gh.exe", os.path.expandvars(r"%LOCALAPPDATA%\Programs\GitHub CLI\gh.exe")):
        if os.path.exists(p):
            return p
    raise AccountsError("برنامج gh مش متسطّب على الجهاز ده (الحسابات بتتعمل من جهاز Locanda بس)")


def gh(*a, inp=None):
    r = subprocess.run([gh_exe(), *a], capture_output=True, text=True, encoding="utf-8", errors="replace", input=inp, timeout=60,
                       creationflags=NOWIN)
    if r.returncode:
        raise AccountsError("gh failed: " + (r.stderr or r.stdout)[-400:])
    return r.stdout


def load():
    out = json.loads(gh("api", f"repos/{REPO}/contents/{PATH}"))
    return json.loads(base64.b64decode(out["content"]).decode("utf-8")), out["sha"]


def store(data, sha, msg):
    body = {"message": msg, "content": base64.b64encode(json.dumps(data, ensure_ascii=False, indent=1).encode()).decode(), "sha": sha}
    gh("api", "-X", "PUT", f"repos/{REPO}/contents/{PATH}", "--input", "-", inp=json.dumps(body))


def names():
    try:
        return json.load(open(OWNER, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_names(n):
    os.makedirs(os.path.dirname(OWNER), exist_ok=True)
    with open(OWNER, "w", encoding="utf-8") as f:
        json.dump(n, f, indent=1)


def norm(email):
    e = (email or "").strip().lower()
    if not e or " " in e or len(e) > 120:
        raise AccountsError("اكتب إيميل (أو اسم دخول) من غير مسافات")
    return e


def list_accounts():
    """[{id, email (None when this PC never saw it), active, expires}]"""
    data, _ = load()
    n = names()
    return [{"id": x["id"], "email": n.get(x["id"]), "active": x.get("active", True), "expires": x.get("expires")}
            for x in data.get("accounts", [])]


def _find(accs, email):
    return next((x for x in accs if x.get("id") == email_id(email)), None)


def add(email, days=0, password=None):
    """New account. Returns the password (shown once, never stored)."""
    email = norm(email)
    data, sha = load()
    accs = data.setdefault("accounts", [])
    if _find(accs, email):
        raise AccountsError("الحساب ده موجود: غيّر الباسورد أو جدّد بدل ما تعمله تاني")
    pw = password or secrets.token_urlsafe(9)
    salt = secrets.token_hex(16)
    accs.append({"id": email_id(email), "active": True, "salt": salt, "hash": pw_hash(pw, salt),
                 "expires": (datetime.date.today() + datetime.timedelta(days=int(days))).isoformat() if days else None})
    store(data, sha, "add account")       # never the e-mail in the public history
    n = names()
    n[email_id(email)] = email
    _save_names(n)
    return pw


def set_password(email, password=None):
    email = norm(email)
    data, sha = load()
    acc = _find(data.get("accounts", []), email)
    if not acc:
        raise AccountsError("مفيش حساب بالإيميل ده")
    pw = password or secrets.token_urlsafe(9)
    salt = secrets.token_hex(16)
    acc.update(salt=salt, hash=pw_hash(pw, salt))
    store(data, sha, "password account")
    n = names()
    n[email_id(email)] = email
    _save_names(n)
    return pw


def _edit(email, fn, msg):
    email = norm(email)
    data, sha = load()
    accs = data.get("accounts", [])
    acc = _find(accs, email)
    if not acc:
        raise AccountsError("مفيش حساب بالإيميل ده")
    fn(accs, acc)
    store(data, sha, msg)
    return acc


def renew(email, days=30, until=None):
    """Extend by `days` from today or the current end (whichever is later), or set an exact date (until="YYYY-MM-DD"),
    or no end at all (days=0 and no until)."""
    def f(_, acc):
        if until:
            acc["expires"] = datetime.date.fromisoformat(until).isoformat()
        elif not days:
            acc["expires"] = None
        else:
            start = max(datetime.date.today(), datetime.date.fromisoformat(acc["expires"])) if acc.get("expires") else datetime.date.today()
            acc["expires"] = (start + datetime.timedelta(days=int(days))).isoformat()
    return _edit(email, f, "renew account").get("expires")


def set_active(email, on):
    _edit(email, lambda _, acc: acc.update(active=bool(on)), ("enable" if on else "disable") + " account")


def remove(email):
    _edit(email, lambda accs, acc: accs.remove(acc), "remove account")


def opt(a, name, default=None):
    return a[a.index(name) + 1] if name in a else default


def main():
    for _s in (sys.stdout, sys.stderr):     # Arabic names / e-mails on a cp1252 Windows console must not crash `list`
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    cmd = a[0]
    try:
        if cmd == "list":
            accs = list_accounts()
            for x in accs:
                print(f"{x['email'] or x['id'][:12] + '...':<36} {'active' if x['active'] else 'DISABLED':<9} until {x['expires'] or 'no end'}")
            print(f"{len(accs)} account(s)")
            return
        if len(a) < 2:
            sys.exit(__doc__)
        email = a[1]
        if cmd in ("add", "password"):
            pw = add(email, int(opt(a, "--days", 0) or 0), opt(a, "--password")) if cmd == "add" else set_password(email, opt(a, "--password"))
            print(f"OK {norm(email)}\npassword: {pw}\n(send it to them privately; it is not stored anywhere)")
            return
        if cmd == "renew":
            print(f"OK renew {norm(email)} until {renew(email, int(opt(a, '--days', 30)))}")
        elif cmd in ("disable", "enable"):
            set_active(email, cmd == "enable")
            print(f"OK {cmd} {norm(email)}")
        elif cmd == "remove":
            remove(email)
            print(f"OK remove {norm(email)}")
        else:
            sys.exit(__doc__)
    except AccountsError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
