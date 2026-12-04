#!/usr/bin/env python3
"""MCP server: Claude makes AI clips / stills in Google Flow with the account's OWN credits (patch 189).

Ziad (2026-11-27): «MCP تربط ما بين الشات في كلود وتول المونتاج بـ Omni Flash ... أو جوجل فلو، بدون ما يبقى كريدت يوسج أو حاجة بدفع
لها فلوس أو API، يكون باليوسج كريدت اللي جوه الأكونت ذات نفسه».

How: Flow runs in its OWN Chrome (profile E:\\locanda-flow\\chrome, Ziad signs in to Google there once by hand) started with a local
control port (9333). This server attaches to it with Playwright (connect_over_cdp) and works the Flow page the way a person does:
new project, settings chip (Video > Frames > 9:16 > model > length), Start / End frames by upload, prompt, wait, download. No API
key, no Gemini API billing: Flow spends the account's AI credits exactly as when Ziad clicks.

Rules built in: never click Upgrade / Buy / Subscribe; a daily cap on generations (~/.locanda/flow.json "daily_cap", default 30);
every generation is logged with the credits Flow showed (~/.locanda/flow_usage.jsonl).

    claude mcp add --scope user locanda-flow -- python "<skill>/scripts/flow_mcp.py"      (_setup/flow_mcp.ps1 does it)
"""
import base64
import datetime as dt
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import traceback
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
sys.path.insert(0, HERE)

NAME, VERSION = "locanda-flow", "1.0.0"
HOME = os.path.join(os.path.expanduser("~"), ".locanda")
LOG = os.path.join(HOME, "flow_mcp.log")
USAGE = os.path.join(HOME, "flow_usage.jsonl")
CONF_F = os.path.join(HOME, "flow.json")
DEFAULTS = {
    "chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "profile": r"E:\locanda-flow\chrome",
    "port": 9333,
    "url": "https://flow.google.com/",
    "daily_cap": 30,
    "timeout": 600,
}
BANNED = re.compile(r"upgrade|subscribe|buy|purchase|get more credits|add credits|try .*(pro|ultra)|ترقية|اشترك|شراء", re.I)


def log(msg):
    try:
        os.makedirs(HOME, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


class UserError(Exception):
    """A message for Claude / Ziad (no traceback)."""


def conf():
    c = dict(DEFAULTS)
    try:
        with open(CONF_F, encoding="utf-8") as f:
            c.update(json.load(f))
    except (OSError, ValueError):
        pass
    return c


# ------------------------------------------------------------------------------------------------ usage / cap
def usage_today():
    today = dt.date.today().isoformat()
    n, credits = 0, 0
    try:
        with open(USAGE, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("day") == today:
                    n += int(r.get("count", 1))
                    credits += int(r.get("credits") or 0)
    except OSError:
        pass
    return n, credits


def record(kind, count, credits, out, prompt):
    os.makedirs(HOME, exist_ok=True)
    with open(USAGE, "a", encoding="utf-8") as f:
        f.write(json.dumps({"day": dt.date.today().isoformat(), "time": time.strftime("%H:%M:%S"), "kind": kind, "count": count,
                            "credits": credits, "out": out, "prompt": prompt[:300]}, ensure_ascii=False) + "\n")


def check_cap(count):
    n, _ = usage_today()
    cap = int(conf()["daily_cap"])
    if n + count > cap:
        raise UserError(f"daily cap reached: {n} generations today, cap {cap} (~/.locanda/flow.json daily_cap). Ask Ziad before raising it.")


# ------------------------------------------------------------------------------------------------ Chrome
def port_open(port):
    s = socket.socket()
    s.settimeout(0.5)
    try:
        s.connect(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def ensure_chrome():
    c = conf()
    if port_open(c["port"]):
        return
    if not os.path.exists(c["chrome"]):
        raise UserError(f"Chrome not found at {c['chrome']} (set \"chrome\" in ~/.locanda/flow.json)")
    os.makedirs(c["profile"], exist_ok=True)
    subprocess.Popen([c["chrome"], f"--remote-debugging-port={c['port']}", f"--user-data-dir={c['profile']}", "--no-first-run",
                      "--no-default-browser-check", c["url"]], close_fds=True,
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    for _ in range(60):
        if port_open(c["port"]):
            time.sleep(1.5)
            return
        time.sleep(0.5)
    raise UserError("Flow's Chrome did not open its control port (close every window of that Chrome profile and try again)")


_PW = {"pw": None, "browser": None}


def browser():
    ensure_chrome()
    from playwright.sync_api import sync_playwright
    b = _PW["browser"]
    if b is not None:
        try:
            if b.is_connected():
                return b
        except Exception:  # noqa: BLE001
            pass
    if _PW["pw"] is None:
        _PW["pw"] = sync_playwright().start()
    _PW["browser"] = _PW["pw"].chromium.connect_over_cdp(f"http://127.0.0.1:{conf()['port']}")
    return _PW["browser"]


def flow_page(fresh=False):
    """The Flow tab (opened when missing)."""
    b = browser()
    ctx = b.contexts[0] if b.contexts else b.new_context()
    for pg in ctx.pages:
        if "flow.google.com" in pg.url and not fresh:
            pg.bring_to_front()
            return pg
    pg = ctx.new_page()
    pg.goto(conf()["url"], wait_until="domcontentloaded")
    return pg


def shot(pg, name="flow"):
    os.makedirs(os.path.join(HOME, "flow_shots"), exist_ok=True)
    p = os.path.join(HOME, "flow_shots", f"{name}_{time.strftime('%H%M%S')}.png")
    pg.screenshot(path=p)
    return p


def image_result(path, note=""):
    with open(path, "rb") as f:
        return {"__image__": base64.b64encode(f.read()).decode(), "mime": "image/png", "path": path + (("\n" + note) if note else "")}


def guard(text):
    """Refuse a click whose label is a payment / plan step."""
    if text and BANNED.search(text):
        raise UserError(f"refused to click «{text.strip()[:60]}»: paid step. Ziad decides that himself.")
