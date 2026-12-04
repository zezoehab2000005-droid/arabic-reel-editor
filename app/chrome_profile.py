"""patch 162 (2026-11-17): open the Chrome profile of the Claude account the app chat runs on.

Claude in Chrome only reaches a Chrome whose Claude extension is signed in to the SAME claude.ai account as the run. The Claude
Accounts app moves the desktop app (and so the chat, patch 160) between accounts, but never Chrome. The fix: one Chrome profile per
account, each with the extension signed in once. Before a run, this opens the profile that belongs to the run's account.

Which profile belongs to which account:
1. ~/.locanda/chrome_profiles.json  {"<account email or uuid>": "<profile folder, e.g. Profile 2>"}  (wins), else
2. a Chrome profile whose name (the name shown in Chrome's profile menu) contains the account's email.
No match -> nothing is opened (the run says «not connected» and falls back to prompts, patch 161).
"""
import json
import os
import subprocess
import threading

_LOCK = threading.Lock()
_LAST = {"account": None}        # the account whose profile this app process opened last (opened once per switch, not per run)


def _user_data():
    return os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "User Data")


def chrome_exe():
    for base in (os.environ.get("PROGRAMFILES", ""), os.environ.get("PROGRAMFILES(X86)", ""), os.environ.get("LOCALAPPDATA", "")):
        p = os.path.join(base, "Google", "Chrome", "Application", "chrome.exe")
        if base and os.path.isfile(p):
            return p
    return None


def profiles():
    """{profile folder: {"name", "user_name"}} from Chrome's Local State."""
    try:
        with open(os.path.join(_user_data(), "Local State"), encoding="utf-8") as f:
            cache = json.load(f).get("profile", {}).get("info_cache", {})
        return {k: {"name": v.get("name") or "", "user_name": v.get("user_name") or ""} for k, v in cache.items()}
    except (OSError, ValueError):
        return {}


def profile_for(uuid, email):
    try:
        with open(os.path.join(os.path.expanduser("~"), ".locanda", "chrome_profiles.json"), encoding="utf-8") as f:
            m = {str(k).lower(): v for k, v in json.load(f).items()}
        hit = m.get((uuid or "").lower()) or m.get((email or "").lower())
        if hit:
            return hit
    except (OSError, ValueError, AttributeError):
        pass
    email = (email or "").lower()
    if not email:
        return None
    for folder, p in profiles().items():
        if email in p["name"].lower():
            return folder
    return None


def ensure(uuid, email):
    """Open the account's Chrome profile once per account switch. Returns the profile folder opened / already handled, or None."""
    if not uuid:
        return None
    with _LOCK:
        if _LAST["account"] == uuid:
            return "same"
        folder, exe = profile_for(uuid, email), chrome_exe()
        if not (folder and exe):
            return None
        try:
            subprocess.Popen([exe, f"--profile-directory={folder}", "https://flow.google.com"],
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), close_fds=True)
        except OSError:
            return None
        _LAST["account"] = uuid
        return folder
