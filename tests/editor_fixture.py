"""Shared fixture for the «دخول المونتيرز» tests (patch 193).

A temp AI EDIT root (client "TRIAL test" with four reels + "Other client"), temp settings / team_people / editor_access dir /
owner key, fake accounts (PBKDF2 at 1000 rounds), and ONE in-process app server on 127.0.0.1:<free port>. Every path the app
reads from the environment is set BEFORE server is imported, so the real AI EDIT folder, memory/ and ~/.locanda are never touched.
Heavy things are stubbed: chat.send (no Claude run), server.start_job (no job), tailscale_state, chat_auth.
"""
import atexit
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="lr_editors_")
WS = os.path.join(TMP, "AI EDIT")
os.environ.update({
    "LOCANDA_SETTINGS_FILE": os.path.join(TMP, "app_settings.json"),
    "LOCANDA_WORKSPACE": WS,
    "LOCANDA_TEAM_PEOPLE": os.path.join(TMP, "team_people.json"),
    "LOCANDA_EDITOR_DIR": os.path.join(TMP, "editor_access"),
    "LOCANDA_OWNER_KEY_FILE": os.path.join(TMP, "owner_key"),
    "LOCANDA_TEAM_MEMORY_ROOT": os.path.join(TMP, "mem"),
})
os.environ.pop("LOCANDA_ACCOUNTS_FILE", None)
sys.path.insert(0, os.path.join(SKILL, "app"))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

REMOTE_HOST = "pc.tail.ts.net"
CLIENT, OTHER = "TRIAL test", "Other client"
R_MARWAN, R_TAMER, R_HOLDER_ONLY, R_REG_ONLY, R_FREE = "2026-12-02 Marwan 629", "2026-12-02 Tamer 630", "2026-12-02 holder only", "2026-12-02 registry only", "2026-12-02 free"
MARWAN, TAMER, ZIAD = "marwan@test.locanda", "tamer@test.locanda", "ziad@test.locanda"
ZIAD_TS = "ziad@github"                      # 193b: the Tailscale login of Ziad's phone (config owner_ts)
CUSTOMER, DISABLED, EXPIRED = "customer@test.locanda", "disabled@test.locanda", "expired@test.locanda"
PW = "pw-Test-193"
SUBDIRS = ["01_raw", "02_analysis", "03_plan", "04_assets", "05_build", "06_render", "00_logs"]

with open(os.environ["LOCANDA_SETTINGS_FILE"], "w", encoding="utf-8") as f:
    json.dump({"remote_hosts": [REMOTE_HOST], "auto_claude": False, "engine": "claude", "full_access": True}, f)
PEOPLE = {MARWAN: {"name": "Marwan", "role": "editor"}, TAMER: {"name": "Tamer", "role": "editor"},
          DISABLED: {"name": "Disabled", "role": "editor"}, EXPIRED: {"name": "Expired", "role": "editor"}}
with open(os.environ["LOCANDA_TEAM_PEOPLE"], "w", encoding="utf-8") as f:
    json.dump(PEOPLE, f)
FFMPEG = shutil.which("ffmpeg")


def make_video(path):
    """A real 1 s black mp4 when ffmpeg is here (frames can be grabbed), else a few fake bytes."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if FFMPEG:
        r = subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=54x96:d=1", "-pix_fmt", "yuv420p", path],
                           capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode == 0 and os.path.exists(path):
            return path
    with open(path, "wb") as f:
        f.write(bytes(range(256)) * 8)
    return path


def make_client(name):
    d = os.path.join(WS, name)
    os.makedirs(os.path.join(d, "reels"), exist_ok=True)
    for fn, obj in (("client.json", {"name": name, "colors": {}}), ("style.json", {})):
        with open(os.path.join(d, fn), "w", encoding="utf-8") as f:
            json.dump(obj, f)
    return d


def make_reel(client, reel):
    p = os.path.join(WS, client, "reels", reel)
    for s in SUBDIRS:
        os.makedirs(os.path.join(p, s), exist_ok=True)
    with open(os.path.join(p, "03_plan", "meta.json"), "w", encoding="utf-8") as f:
        json.dump({"client": client, "title": reel}, f)
    with open(os.path.join(p, "03_plan", "reel.json"), "w", encoding="utf-8") as f:
        json.dump({"beats": []}, f)
    with open(os.path.join(p, "01_raw", "raw.mov"), "wb") as f:
        f.write(b"RAW CLIENT FOOTAGE")
    with open(os.path.join(p, "00_logs", "chat.jsonl"), "w", encoding="utf-8") as f:
        f.write(json.dumps({"role": "assistant", "text": "hi"}) + "\n")
    with open(os.path.join(p, "05_build", "x.html"), "w", encoding="utf-8") as f:
        f.write("<script>alert(1)</script>")
    make_video(os.path.join(p, "06_render", "preview.mp4"))
    return p


def holder_local(p, email, name):
    with open(os.path.join(p, "03_plan", "holder.json"), "w", encoding="utf-8") as f:
        json.dump({"since": int(time.time()), "by": "Locanda", "email": email, "name": name, "device": "remote", "mode": "local"}, f)


make_client(CLIENT)
make_client(OTHER)
P_MARWAN = make_reel(CLIENT, R_MARWAN)
P_TAMER = make_reel(CLIENT, R_TAMER)
P_HOLDER_ONLY = make_reel(CLIENT, R_HOLDER_ONLY)
P_REG_ONLY = make_reel(CLIENT, R_REG_ONLY)
P_FREE = make_reel(CLIENT, R_FREE)
P_OTHER = make_reel(OTHER, "2026-12-02 other")

import server  # noqa: E402
import editor_access as EA  # noqa: E402
import chat as CH  # noqa: E402
import auth as AU  # noqa: E402
import admin  # noqa: E402

AU.STATE = os.path.join(TMP, ".auth.json")          # the app-wide sign-in file: never the real app/.auth.json
AU.ROUNDS = 1000


def acct(email, active=True, expires=None, pw=PW):
    salt = os.urandom(8).hex()
    return {"id": AU.email_id(email), "salt": salt, "hash": AU.pw_hash(pw, salt), "active": active, "expires": expires}


ACCOUNTS = {e: acct(e) for e in (MARWAN, TAMER, ZIAD, CUSTOMER)}
ACCOUNTS[DISABLED] = acct(DISABLED, active=False)
ACCOUNTS[EXPIRED] = acct(EXPIRED, expires="2020-01-01")
AU.fetch_accounts = lambda: [dict(a) for a in ACCOUNTS.values()]

# heavy / external things the routes would start
REAL_SEND = CH.send
SENT, STARTED = [], []
SEND_RAISE = []


def fake_send(p, cwd, text, **kw):
    if SEND_RAISE:
        raise SEND_RAISE.pop(0)
    SENT.append({"p": p, "text": text, **kw})


def fake_start_job(p, action, label="", auto=True):
    STARTED.append((p, action))
    return f"jfake{len(STARTED)}"


CH.send = fake_send
server.start_job = fake_start_job
server.tailscale_state = lambda: {"installed": False}
EA._H["tailscale"] = lambda: ""                    # never ask the real tailscale from a test
server.chat_auth = lambda: {"cli": True, "loggedIn": True, "email": "ziad-ai@example.com", "name": "Ziad AI", "engine": "claude"}

SRV = server.Server(("127.0.0.1", 0), server.H)
PORT = SRV.server_address[1]
threading.Thread(target=SRV.serve_forever, daemon=True).start()


def _stop():
    try:
        SRV.shutdown()
        SRV.server_close()
    except Exception:  # noqa: BLE001
        pass
    shutil.rmtree(TMP, ignore_errors=True)


atexit.register(_stop)


# ---------------- helpers ----------------
def set_flag(on, **kw):
    """on=False = the switch was never on (armed False: the old path) unless armed=True is passed (193b)."""
    EA.save_conf({"on": on, "armed": on, "remote_owners": [ZIAD], "owner_ts": [ZIAD_TS], "chat_cap": 40, **kw})


def assign(p, email, name, registry=True, holder=True):
    c, r = os.path.basename(os.path.dirname(os.path.dirname(p))), os.path.basename(p)
    if holder:
        holder_local(p, email, name)
    if registry:
        EA.assign(WS, c, r, email, name, by="test")


def reset():
    """Between tests: no sessions, no failed sign-ins, no caps, empty logs / recorders, the base assignments."""
    time.sleep(0.2)                       # the last request's log line lands first
    EA.revoke_all()
    EA._FAILS.clear()
    EA._ACC.update(v=None, t=0.0)
    getattr(EA, "_POLL", {}).clear()                     # getattr: the same fixture also runs against the 193 build (proof runs)
    for f in (EA._caps_file(), os.path.join(EA.conf_dir(), "ts_bind.json")):
        try:
            os.remove(f)
        except OSError:
            pass
    for f in log_files():
        os.remove(f)
    SENT.clear()
    STARTED.clear()
    SEND_RAISE.clear()
    for e, a in list(ACCOUNTS.items()):
        if e not in (DISABLED, EXPIRED):
            a["active"] = True
    reg = os.path.join(WS, "_team_log", "assign.json")
    if os.path.exists(reg):
        os.remove(reg)
    assign(P_MARWAN, MARWAN, "Marwan")
    assign(P_TAMER, TAMER, "Tamer")
    assign(P_HOLDER_ONLY, MARWAN, "Marwan", registry=False)
    assign(P_REG_ONLY, MARWAN, "Marwan", holder=False)
    with open(os.path.join(P_REG_ONLY, "03_plan", "holder.json"), "w", encoding="utf-8") as f:
        json.dump({"since": 1, "by": "Locanda", "email": None, "name": "Locanda", "device": "me"}, f)
    set_flag(True)


def log_files():
    d = os.path.join(WS, "_team_log")
    return [os.path.join(d, n) for n in os.listdir(d) if n.startswith("remote-")] if os.path.isdir(d) else []


def _read_log():
    out = []
    for f in log_files():
        with open(f, encoding="utf-8") as fh:
            out += [json.loads(x) for x in fh if x.strip()]
    return out


def log_lines(n=None, wait=3.0):
    """The remote log. It is written right after the answer went out, so wait until n lines are there (then a moment more, so an
    extra line would show up too)."""
    if n is None:
        return _read_log()
    t0 = time.time()
    while len(_read_log()) < n and time.time() - t0 < wait:
        time.sleep(0.05)
    time.sleep(0.2)
    return _read_log()


class Resp:
    def __init__(self, status, headers, body):
        self.status, self.headers, self.raw = status, headers, body
        try:
            self.json = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self.json = None

    def header(self, name):
        return [v for k, v in self.headers if k.lower() == name.lower()]


def req(method, path, body=None, kind="remote", cookie="", headers=None, xff="100.64.0.7", ts=None):
    """kind: remote (through tailscale serve), window (the owner's window with its cookie), program (a script on this PC).
    ts: the Tailscale-User-Login header (tailscale serve sets it for a user device)."""
    h = {"Tailscale-User-Login": ts} if ts else {}
    if kind == "remote":
        h.update({"Host": REMOTE_HOST, "X-Forwarded-For": xff, "X-Forwarded-Proto": "https", "Sec-Fetch-Site": "same-origin"})
        if method == "POST":
            h["Origin"] = f"https://{REMOTE_HOST}"
    elif kind == "window":
        h.update({"Host": f"127.0.0.1:{PORT}", "Sec-Fetch-Site": "same-origin"})
        cookie = (f"lr_owner={EA.owner_cookie()}; " + cookie).strip("; ")
        if method == "POST":
            h["Origin"] = f"http://127.0.0.1:{PORT}"
    else:
        h["Host"] = f"127.0.0.1:{PORT}"
    if cookie:
        h["Cookie"] = cookie
    data = None
    if method == "POST":
        h["Content-Type"] = "application/json"
        data = json.dumps({} if body is None else body).encode("utf-8")
    h.update(headers or {})
    h = {k: v for k, v in h.items() if v is not None}
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=30)
    try:
        conn.request(method, path, body=data, headers=h)
        r = conn.getresponse()
        return Resp(r.status, r.getheaders(), r.read())
    finally:
        conn.close()


def login(email, pw=PW, ts=None, xff="100.64.0.7"):
    """The session cookie. Ziad's phone signs in from ZIAD_TS (an owner needs one of his Tailscale logins, 193b)."""
    ts = ts or (ZIAD_TS if email == ZIAD else None)
    r = req("POST", "/api/auth/login", {"email": email, "password": pw}, xff=xff, ts=ts)
    assert r.status == 200, (r.status, r.json)
    sc = [c for c in r.header("Set-Cookie") if c.startswith("lr_s=")][0]
    return sc.split(";")[0]


def q(**kw):
    import urllib.parse
    return urllib.parse.urlencode(kw)
