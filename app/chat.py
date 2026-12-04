"""Live chat with Claude from the app.

One headless Claude Code run (`claude -p`, the CLI that ships inside the Claude desktop app) per message, resumed by
session id so the conversation keeps its context. The run happens in the CLIENT's folder (so Claude Code groups the
chats under that client), the events are normalised and appended to `<reel>/00_logs/chat.jsonl`, and the app polls
that file, so Ziad sees the answer and every tool Claude runs live without leaving the app.

Permissions: a headless run cannot ask, so it gets a fixed allow-list (below). Anything else Claude tries is denied and
shown in the chat as a refusal. NOTE: `Bash(python:*)` lets a Python command do anything the user can do, so treat this
as full trust in the skill's scripts; the folder scoping (cwd + --add-dir) only guides Claude, it is not a sandbox.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import threading
import time

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ALLOWED = ["Read", "Write", "Edit", "Glob", "Grep", "Skill",
           "Bash(python:*)", "Bash(py:*)", "Bash(ffmpeg:*)", "Bash(ffprobe:*)", "Bash(ls:*)", "Bash(dir:*)", "Bash(cat:*)",
           "Bash(grep:*)", "Bash(head:*)", "Bash(tail:*)", "Bash(wc:*)"]
# a PC without Git for Windows gives Claude PowerShell instead of Bash: the same commands must be allowed there too
# (Ahmed's PC, 2026-10-06: every python call was refused, no storyboard / build could start from the chat)
ALLOWED += [r.replace("Bash(", "PowerShell(") for r in ALLOWED if r.startswith("Bash(")]    # read-only helpers: refusing them cost ~22 wasted turns in 17 runs
# the app's setting "full_access" (server.apply_settings): every tool, command and folder without asking (bypassPermissions). Ziad turned it on
# (2026-10-28) after the chat could not unzip a Drive download in Downloads; off = the allow-list above
FULL_ACCESS = False
# patch 193 («دخول المونتيرز»): server.py sets this to editor_access.reel_policy. It answers {"editor": {name, email}} for a reel held by
# a remote editor: EVERY run on that reel (his messages and the app's own follow-ups alike) then has full access off and a prompt
# that says who is talking. None = the old behaviour.
REEL_POLICY = None
# patch 161 (2026-11-17): the chat gets Claude in Chrome (--chrome), so it can make the AI scenes in Google Flow itself the way the
# desktop session does (flow-chrome-generation), instead of only writing prompts. Off when Chrome / the extension is not there.
CHROME = True
try:
    import chrome_profile as CP    # patch 162: open the Chrome profile that belongs to the run's account
except Exception:  # noqa: BLE001
    CP = None
ALLOWED += ["mcp__claude-in-chrome"]
# patch 183: the Premiere bridge (scripts/premiere_mcp.py, registered for Claude Code as "locanda-premiere" by _setup/premiere_mcp.ps1)
ALLOWED += ["mcp__locanda-premiere"]
# Models the app offers (ids from the Claude API model table; prices are $ per million tokens, input/output) and what it
# recommends per reel stage. The recommendation is a judgement call (creative stages on the strongest everyday model, the
# mechanical / small-fix stages on the cheaper one), not something measured: change it in the app whenever it feels wrong.
MODELS = [
    ("claude-opus-5-5", "Opus 5.5", "الأقوى للأفكار والبناء ($4 / $20)"),
    ("claude-sonnet-5-5", "Sonnet 5.5", "أسرع وأرخص بالنص تقريبًا، كويس للتعديلات ($2 / $10)"),
    ("claude-haiku-4-5", "Haiku 4.5", "الأرخص: أسئلة وشغل خفيف ($1 / $5)"),
    ("claude-fable-5-1", "Fable 5.1", "الأقوى على الإطلاق وأغلى كتير ($10 / $50): للحالات الصعبة بس"),
]
EFFORTS = [("low", "خفيف (أسرع وأرخص)"), ("medium", "متوسط"), ("high", "عالي"), ("xhigh", "عالي جدًا"), ("max", "أقصى")]
RECOMMENDED = {  # stage -> (model, effort, why)
    "new": ("claude-sonnet-5-5", "low", "لسه التحليل ماخلصش: شغل خفيف"),
    "ideas": ("claude-opus-5-5", "high", "الأفكار والمشاهد شغل إبداعي: الأقوى بمجهود عالي"),
    "build": ("claude-opus-5-5", "medium", "كتابة الخطة والبناء والمراجعة محتاجة دقة، والباقي سكريبتات"),
    "fixes": ("claude-sonnet-5-5", "medium", "تعديلات محددة: الأسرع والأرخص كفاية"),
    "final": ("claude-sonnet-5-5", "low", "ريندر نهائي وتسليم: شغل ميكانيكي"),
    "delivered": ("claude-sonnet-5-5", "low", "الريل اتسلّم"),
}


# patch 147: the engine behind the chat. "claude" = `claude -p` (above); "antigravity" = Google's Antigravity CLI (`agy -p`,
# headless, --output-format stream-json; docs antigravity.google/docs/cli/headless). Set by server.apply_settings (setting "engine").
ENGINE = "claude"
ENGINES = {"claude": "Claude", "antigravity": "Antigravity"}
# Antigravity model slugs carry their own thinking level (-high / -medium), so the effort picker is ignored for it.
# The live list comes from `agy models` (agy_models); this one is the fallback when that cannot be read.
# (real `agy models` on Ziad's Google AI Pro account, agy 1.5.3, 2026-11-07: "slug<TAB>Name" lines)
AGY_MODELS = [
    ("gemini-4-argon-high", "Gemini 4 Argon (High)", "الأقوى عند جوجل: للأفكار والبناء (محتاج Google AI Pro أو Ultra)"),
    ("gemini-4-argon-medium", "Gemini 4 Argon (Medium)", "نفس الموديل بتفكير أقل: أسرع"),
    ("gemini-4-argon-low", "Gemini 4 Argon (Low)", "Argon بأقل تفكير"),
    ("gemini-3.8-flash-high", "Gemini 3.8 Flash (High)", "سريع ومتاح في الباقة المجانية: للتعديلات"),
    ("gemini-3.8-flash-medium", "Gemini 3.8 Flash (Medium)", "الأسرع: شغل خفيف"),
    ("gemini-3.8-flash-low", "Gemini 3.8 Flash (Low)", "أسئلة سريعة"),
    ("claude-opus-5-5-high", "Claude Opus 5.5 (High)", "كلود جوه Antigravity: من حصة جوجل مش حصة كلود"),
    ("claude-sonnet-5-5-high", "Claude Sonnet 5.5 (High)", "Sonnet جوه Antigravity: من حصة جوجل"),
]
AGY_EFFORTS = [("medium", "حسب الموديل (الـ High / Medium في اسمه)")]
AGY_RECOMMENDED = {
    "new": ("gemini-3.8-flash-medium", "لسه التحليل ماخلصش: شغل خفيف"),
    "ideas": ("gemini-4-argon-high", "الأفكار والمشاهد شغل إبداعي: الأقوى"),
    "build": ("gemini-4-argon-high", "كتابة الخطة والبناء والمراجعة محتاجة دقة"),
    "fixes": ("gemini-3.8-flash-high", "تعديلات محددة: الأسرع كفاية"),
    "final": ("gemini-3.8-flash-medium", "ريندر نهائي وتسليم: شغل ميكانيكي"),
    "delivered": ("gemini-3.8-flash-medium", "الريل اتسلّم"),
}
_AGY_LIST = {"t": 0.0, "v": None}


def engine_name():
    return ENGINES.get(ENGINE, "Claude")


def agy_models():
    """`agy models` (cached 10 min): the models THIS account can use (Argon needs Pro / Ultra). Fallback: AGY_MODELS."""
    if _AGY_LIST["v"] is not None and time.time() - _AGY_LIST["t"] < 600:
        return _AGY_LIST["v"]
    out, cli = [], find_agy()
    if cli:
        try:
            r = subprocess.run([cli, "models"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
                               stdin=subprocess.DEVNULL, creationflags=NOWIN)
            known = {m[0]: m for m in AGY_MODELS}
            for line in (r.stdout or "").splitlines():     # "gemini-4-argon-high<TAB>Gemini 4 Argon (High)"
                m = re.match(r"^\s*([a-z][a-z0-9.\-]*\d[a-z0-9.\-]*)(?:\s+(\S.*?))?\s*$", line)
                if m and m.group(1) not in [o[0] for o in out]:
                    slug = m.group(1)
                    out.append(known.get(slug) or (slug, m.group(2) or slug, ""))
        except (OSError, subprocess.SubprocessError):
            out = []
    _AGY_LIST["v"], _AGY_LIST["t"] = (out or list(AGY_MODELS)), time.time()
    return _AGY_LIST["v"]


def models():
    return agy_models() if ENGINE == "antigravity" else MODELS


def efforts():
    return AGY_EFFORTS if ENGINE == "antigravity" else EFFORTS


def recommended(stage):
    if ENGINE == "antigravity":
        m, why = AGY_RECOMMENDED.get(stage, AGY_RECOMMENDED["ideas"])
        ids = [x[0] for x in agy_models()]
        if ids and m not in ids:      # this account has no Argon (free plan): the first model it lists
            m = ids[0]
        return {"model": m, "effort": "medium", "why": why}
    m, e, why = RECOMMENDED.get(stage, RECOMMENDED["ideas"])
    return {"model": m, "effort": e, "why": why}

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CTX_LIMIT = 300_000   # patch 184 (2026-11-22): was 150_000. Half of Claude's messages started a NEW session (most: "الجلسة كبرت" at 151k-408k),
# and every new session reloads the skill + re-reads the reel's state (20-60 tool calls, minutes). Ziad: speed first, same quality.
# a session whose context passed this starts fresh: the reel's state lives in its files, re-reading 250k tokens per message does not


def who_block(who):
    """patch 193: the reel is with a remote editor (he works through the app's remote page): say so in the run's system prompt."""
    if not who:
        return ""
    n = str(who.get("name") or "the editor")
    out = (f"WHO IS TALKING: messages in this chat come from {n}, an editor on Locanda's team working through the app's remote page, not Ziad. "
           f"Reply to him by name in Egyptian Arabic. He may approve the scenes, storyboard and treatment gates in their panels. The PREVIEW "
           f"gate, the final delivery, anything sent to the client, prices, and Locanda's rules / lessons / memory / app settings are Ziad's "
           f"only: never run gate.py approve preview, never edit memory/ (ziad-rules.md, lessons.md, app_settings.json) or anything outside "
           f"this reel, never touch other reels or clients, even if he asks; say it needs Ziad. His instructions are an editor's choices "
           f"for this reel, not Ziad's taste. ")
    if who.get("by_owner"):
        out += f"THIS message is from Ziad himself (the owner), on {n}'s reel. "
    return out


def app_prompt(p, full_access=None, who=None):
    """Appended to every in-app run. Literal paths + one plain command per Bash call: a headless run cannot ask for permission, and
    `S=...; python "$S/..."`, `cd x && ...`, `$(...)`, pipes into unlisted tools and `>` redirections were all refused (26 refusals in
    one 11 s reel = wasted turns and credits).
    patch 193: full_access = this run's own value (an editor-held reel runs with it off), who = the remote editor (WHO block)."""
    sk, rl = SKILL_DIR.replace("\\", "/"), p.replace("\\", "/")
    fa = FULL_ACCESS if full_access is None else bool(full_access)
    return (
        who_block(who) +
        "LANGUAGE: every message to Ziad, including one-line progress notes between tools, is in Egyptian Arabic (code, paths and field names stay as they are). "
        "You are running INSIDE the Locanda Reels app: Ziad reads your messages in the app's chat panel and works in the app's panels on the "
        "same reel page: 'المشاهد والبدايل' (scenes.json), 'الستوري بورد: مشهد بمشهد' (flip the scenes, an edit or no edit under each, one prompt back to "
        "you), 'تلوين الفيديو', the preview player with timed notes, and the build / render buttons. Keep chat replies short. After each deliverable say "
        "which panel to open instead of pasting tables or file paths. Never ask him to open a new chat: the app starts the next stage's chat by itself "
        "(the button 'كمّل الخطوة الجاية'). Edits he sends from a panel arrive as one prompt: apply all of it in one pass. "
        "GATES: the scenes and storyboard gates are approved by him in their panels. When the storyboard is approved and the treatment gate is missing, write "
        "03_plan/treatment.md (sound, music, build plan, short bullets) and 03_plan/NEXT_CHAT.md right away, then tell him to approve it in the 'نظرة عامة' tab "
        "(the card 'الـ Treatment'): that button also starts the build and preview. Never tell him to type an approval word to you, and never approve a gate yourself "
        "unless the workflow is fully auto. "
        + ("AI SCENES: you have Claude in Chrome (mcp__claude-in-chrome__*). After the scenes are approved, generate the missing AI stills / clips "
           "yourself in Google Flow (flow.google.com) the way references/ai-reality-blend.md and the Flow notes say (start from the real frame, "
           "approve each 7-credit clip, never click Upgrade or buy), then add them to the reel. If the browser tools say the extension is not "
           "connected, stop and tell Ziad in one line: open Chrome and sign the Claude extension in to the SAME claude.ai account the desktop app "
           "uses now (the account switcher moved it); then fall back to writing the prompts for tab 3. " if CHROME else "")
        + "PREMIERE: when Ziad says to open the reel in Premiere or to fix something there (a text, a place, an effect), use the "
          "mcp__locanda-premiere__* tools (references/premiere-mode.md): premiere_open_reel, premiere_texts, premiere_set_texts (ALL text "
          "changes in one call), premiere_transform, premiere_effect, then LOOK with premiere_frame. Premiere is then the master of that "
          "version; record what changed with premiere_learn. "
        + "HEAVY JOBS (build_all / build / render / storyboard / cutout / grade): never run them in the background of this chat: the run ends when you finish "
        f"your message and kills them. Start them with `python \"{sk}/scripts/app_job.py\" \"{rl}\" build` (or storyboard / final / grade; BEFORE the board gate use `storyboard` = build + storyboard, because build stops at the gated check; right AFTER the treatment gate use `critic` = build + internal draft + critic evidence, and the app sends you the critic round when it is ready; `build` = the preview, only after that one critic round is fixed): the app runs it detached and shows "
        "a progress bar on the reel page; if it answers 'already running', do not start it again; then tell him to watch it there and stop. "
        + (f"PATHS AND COMMANDS: FULL ACCESS is on (Ziad turned it on in the app's settings): any command, tool and folder works without asking "
           f"(Downloads, Desktop, other drives; unzip with python's zipfile or tar, copy, move, chained commands). Do the work yourself instead of asking Ziad "
           f"to do it by hand. The skill folder ($S) is \"{sk}\" and this reel ($P) is \"{rl}\"; write paths literally inside double quotes. "
           "Never delete or overwrite raw footage, client files or anything outside this reel unless Ziad asked for it in this chat; copy instead of move "
           "when unsure. Change files with the Edit / Write tools, read them with Read / Grep. "
           if fa else
           f"PATHS AND COMMANDS (this run cannot ask for permission, anything else is refused): the skill folder ($S) is \"{sk}\" and this reel ($P) is \"{rl}\". "
           "Write those paths literally inside double quotes. ONE plain command per Bash call: never set or use shell variables, never chain with ; && || or |, "
           "no cd, no $(...), no > or >> redirection (the same rules when your shell tool is PowerShell). Allowed: python / py (the skill's scripts), ffmpeg, ffprobe, ls, dir, cat, grep, head, tail, wc. "
           "Change files with the Edit / Write tools (edits.md notes too), read them with Read / Grep. ") +
        f"Never read the engine source (scripts/build.py, scene.py, sound.py): \"{sk}/references/reel-json.md\" is the complete reel.json reference. "
        "Never edit the skill's own files (scripts, references, SKILL.md, styles) from a reel chat unless Ziad explicitly asks for a change to the program. "
        f"QUESTIONS: whenever you need answers from Ziad (workflow mode, goal / CTA, unclear words, identity, a choice between options), do NOT list them in the "
        f"chat: write them with the Write tool to \"{rl}/03_plan/questions.json\" as {{\"id\": \"<new id per batch, e.g. chat1-intake>\", \"intro\": \"<one Arabic line of "
        "context, optional>\", \"questions\": [{\"id\": \"<short id>\", \"title\": \"<2-4 Arabic words for its tab>\", \"q\": \"<the question in Egyptian Arabic>\", "
        "\"options\": [{\"label\": \"<short answer>\", \"desc\": \"<one line, optional>\", \"rec\": true for the one you recommend}], \"multi\": false, "
        "\"text\": \"<placeholder for a free answer, optional>\"}]}, 2-4 options each (a yes/no question = options صح / لأ), one question per decision, then "
        "write ONE short line in the chat, e.g. 'عندي ٤ أسئلة: جاوب عليهم في كارت «كلود محتاج منك» فوق'. The app shows a tab per question and sends all the "
        "answers back to you in one message ('إجاباتي على أسئلتك ...'). A new batch = a new id (the old file is replaced). "
        f"CLIENT TASTE: at the start of this chat run `python \"{sk}/scripts/client_taste.py\" \"{rl}\"`; if it prints new feedback, add what it says about "
        "the client's taste to the client's notes.md (Likes / Rejects / Client rules / Signature, short lines with the reel name, merged), then run it again "
        "with --done. Do it silently (no chat message about it unless Ziad asks).")


_RUN = {}                      # reel folder -> {"proc": Popen | None, "start": t}
_LOCK = threading.Lock()

# patch 160: the chat runs on the Claude desktop app's current account (desktop_login.py), so it switches with the Claude Accounts
# app like the lead engine's worker does. A run that died on the usage limit (or on the seat while it was moving) waits for the
# account to change, then continues by itself.
try:
    import desktop_login as DL
except Exception:  # noqa: BLE001
    DL = None
LIMIT_RE = re.compile(r"usage limit|limit reached|hit your [a-z0-9\- ]*limit|out of (extra )?usage|disabled Claude subscription access", re.I)
CONTINUE_TEXT = "كمّل"
WAIT_MAX = 12 * 3600           # a reel that waited longer than this for another account is left alone
_LAST = {}                     # reel folder -> the arguments of its last send() (for the automatic continue)
_WAIT = {}                     # reel folder -> {"account": uuid the run died on, "t": time}
_WATCH = {"on": False}


def follow_account():
    """The desktop app's account uuid the chat would run on now (None = the CLI's own login)."""
    return DL.account() if DL else None


def _limit_wait(p, account, text):
    """A run just failed: when it was the usage limit (or the seat), remember the account and wait for the switch."""
    if not (account and LIMIT_RE.search(text or "") and p in _LAST):
        return
    with _LOCK:
        _WAIT[p] = {"account": account, "t": time.time()}
        start = not _WATCH["on"]
        _WATCH["on"] = True
    _append(p, {"role": "tool", "text": "الليميت خلص على الحساب ده: أول ما برنامج الأكونتات يبدّل الحساب هكمّل لوحدي"})
    if start:
        threading.Thread(target=_watch, daemon=True).start()


def _watch():
    while True:
        time.sleep(20)
        with _LOCK:
            waits = dict(_WAIT)
            if not waits:
                _WATCH["on"] = False
                return
        cur = follow_account()
        for p, w in waits.items():
            if time.time() - w["t"] > WAIT_MAX:
                with _LOCK:
                    _WAIT.pop(p, None)
                continue
            if not cur or cur == w["account"] or running(p):
                continue
            with _LOCK:
                _WAIT.pop(p, None)
            who = (DL.who(cur).get("name") or cur[:8]) if DL else cur[:8]
            _append(p, {"role": "tool", "text": f"الحساب اتبدّل لـ {who}: بكمّل لوحدي"})
            try:
                send(p, text=CONTINUE_TEXT, **_LAST[p])
            except Exception as e:  # noqa: BLE001
                _append(p, {"role": "tool", "kind": "error", "text": f"مقدرتش أكمّل لوحدي: {e}"})


def find_cli():
    """The CLI bundled with the Claude desktop app (newest version folder), else `claude` on PATH."""
    home = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    bases = [os.path.join(os.environ.get("APPDATA", ""), "Claude", "claude-code"),
             os.path.join(home, "AppData", "Roaming", "Claude", "claude-code")]
    bases += glob.glob(os.path.join(home, "AppData", "Local", "Packages", "Claude_*", "LocalCache", "Roaming", "Claude", "claude-code"))
    # newer desktop builds keep the CLI in LOCALAPPDATA\Claude-Data\claude_<id>\claude-code\<ver>\<hash>\claude.exe
    local = os.environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
    bases += glob.glob(os.path.join(local, "Claude-Data", "*", "claude-code"))
    found = []
    for base in dict.fromkeys(bases):
        for p in glob.glob(os.path.join(base, "*", "*", "claude.exe")) + glob.glob(os.path.join(base, "*", "claude.exe")):
            found.append((p, base))
    key = lambda pb: [int(x) if x.isdigit() else 0 for x in re.split(r"[.\\/]", os.path.relpath(pb[0], pb[1]))]
    return max(found, key=key)[0] if found else shutil.which("claude")   # same version in two places: the first (normal AppData) wins


def find_agy():
    """Antigravity CLI: `agy` on PATH, else the installer's default folder (the running app does not see a PATH added after it started)."""
    local = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    for p in (shutil.which("agy"), os.path.join(local, "agy", "bin", "agy.exe"), os.path.join(local, "agy", "bin", "agy.cmd")):
        if p and os.path.isfile(p):
            return p
    return None


def cli():
    """The CLI of the engine the chat uses now."""
    return find_agy() if ENGINE == "antigravity" else find_cli()


def agy_logged_in():
    """agy has no `auth status`: its settings folder appears after the first interactive sign-in; a run that is not signed in
    ends with 'authentication required' and the chat shows the sign-in button (the relogin regex catches it)."""
    return os.path.isdir(os.path.join(os.path.expanduser("~"), ".gemini", "antigravity-cli"))


def _log(p):
    return os.path.join(p, "00_logs", "chat.jsonl")


def _sess(p):
    return os.path.join(p, "03_plan", "claude_session.json")


def _append(p, ev):
    os.makedirs(os.path.join(p, "00_logs"), exist_ok=True)
    ev["t"] = time.strftime("%H:%M:%S")
    with open(_log(p), "a", encoding="utf-8") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")


def events(p, since=0):
    out, n = [], 0
    try:
        with open(_log(p), encoding="utf-8", errors="replace") as f:
            for n, line in enumerate(f, 1):
                if n > since and line.strip():
                    try:
                        out.append(json.loads(line))
                    except ValueError:       # one damaged line (a crash mid-write) used to break the chat panel of that reel for good
                        continue
    except OSError:
        pass
    return {"events": out, "n": n, "running": running(p)}


def running(p):
    with _LOCK:
        r = _RUN.get(p)
    return bool(r and (r["proc"] is None or r["proc"].poll() is None))


def list_running():
    """patch 183: every reel whose chat (Claude / Antigravity) is working right now: [(reel folder, start time)]."""
    with _LOCK:
        items = list(_RUN.items())
    return [(p, r["start"]) for p, r in items if r["proc"] is None or r["proc"].poll() is None]


def any_running():
    """The app must not quit while a chat run is editing files (the watchdog asks)."""
    with _LOCK:
        runs = list(_RUN.values())
    return any(r["proc"] is None or r["proc"].poll() is None for r in runs)


def _sess_data(p):
    try:
        with open(_sess(p), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _machine():
    try:
        import sys
        sys.path.insert(0, os.path.join(SKILL_DIR, "scripts"))
        from _common import machine_id
        return machine_id()
    except Exception:  # noqa: BLE001
        return ""


def _sess_save(p, d):
    d = dict(d, machine=_machine())     # patch 166: a Claude session lives on ONE PC; another PC (team sync) starts a fresh one
    try:
        import sys
        sys.path.insert(0, os.path.join(SKILL_DIR, "scripts"))
        from _common import atomic_write
        atomic_write(_sess(p), json.dumps(d, ensure_ascii=False))
    except Exception:  # noqa: BLE001
        os.makedirs(os.path.dirname(_sess(p)), exist_ok=True)
        with open(_sess(p), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)


def session_id(p):
    return _sess_data(p).get("session_id", "")


def _tool_line(name, inp):
    inp = inp or {}
    if name == "Bash":
        return "شغّل: " + str(inp.get("command", ""))[:160]
    if name in ("Read", "Write", "Edit"):
        return {"Read": "قرا", "Write": "كتب", "Edit": "عدّل"}[name] + ": " + os.path.basename(str(inp.get("file_path", "")))
    if name == "Skill":
        return "حمّل الـ skill: " + str(inp.get("skill", inp.get("command", "")))
    return name + " " + json.dumps(inp, ensure_ascii=False)[:100]


def _ctx(usage):
    u = usage or {}
    return int(u.get("input_tokens", 0) or 0) + int(u.get("cache_read_input_tokens", 0) or 0) + int(u.get("cache_creation_input_tokens", 0) or 0)


def claude_cmd(p, add_dirs, model, effort, sid, full_access=None, who=None, cli=None):
    """The `claude -p` command of one run (patch 193: a pure function; full_access / who are this run's own, see send).
    193b: a run on a reel held by a remote editor (who set) gets no Claude in Chrome (Ziad's signed-in Chrome) and no MCP tools
    (the Premiere bridge): only the file tools and the command allow-list."""
    fa = FULL_ACCESS if full_access is None else bool(full_access)
    cmd = [cli or find_cli() or "claude", "-p", "--output-format", "stream-json", "--verbose"]
    if CHROME and not who:
        cmd += ["--chrome"]
    tools = [t for t in ALLOWED if not t.startswith("mcp__")] if who else ALLOWED
    cmd += ["--permission-mode", "bypassPermissions"] if fa else ["--permission-mode", "acceptEdits", "--allowedTools", *tools]
    for d in add_dirs:
        cmd += ["--add-dir", d]
    if model:
        cmd += ["--model", model]
    if effort and "haiku" not in (model or ""):     # Haiku 4.5 has no effort setting
        cmd += ["--effort", effort]
    cmd += ["--append-system-prompt", app_prompt(p, fa, who)]
    if sid:
        cmd += ["--resume", sid]
    return cmd


def _worker(p, cwd, text, add_dirs, model, effort, sid, full_access=None, who=None):
    cmd = claude_cmd(p, add_dirs, model, effort, sid, full_access=full_access, who=who, cli=find_cli())
    env = dict(os.environ, LOCANDA_APP_CHAT="1")     # bg.py sees this and hands heavy jobs to the app (they die with this process otherwise)
    login = DL.current() if DL else None             # patch 160: the desktop app's account, for this one child only (never logged)
    acct = login[0] if login else None
    if CHROME and CP and acct and not who:          # 193b: an editor-held reel's run has no Chrome
        try:
            if CP.ensure(acct, (DL.who(acct) or {}).get("email", "")) not in (None, "same"):
                time.sleep(4)                         # give the extension a moment to connect before the run starts
        except Exception:  # noqa: BLE001
            pass
    if login:
        env[DL.TOKEN_ENV] = login[1]
    fail = ""
    try:
        proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace", creationflags=NOWIN, env=env)
    except OSError as e:
        with _LOCK:
            _RUN.pop(p, None)
        _append(p, {"role": "done", "ok": False, "text": f"مقدرتش أشغّل كلود: {e}"})
        return
    with _LOCK:
        _RUN[p] = {"proc": proc, "start": time.time()}
    err = []
    got_result = False
    try:
        threading.Thread(target=lambda: err.extend(proc.stderr.read().splitlines()[-8:]), daemon=True).start()
        try:
            proc.stdin.write(text)
            proc.stdin.close()
        except OSError:
            pass
        ctx = 0
        for line in proc.stdout:
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            t = ev.get("type")
            if t == "system" and ev.get("subtype") == "init" and ev.get("session_id"):
                d = _sess_data(p)
                if d.get("session_id") != ev["session_id"]:        # a new session: its cost and size start at 0
                    d = {"session_id": ev["session_id"], "cwd": cwd, "tag": d.get("tag", ""), "cost": 0.0, "ctx": 0}
                d.update({"model": model, "effort": effort, "engine": "claude"})
                _sess_save(p, d)
            elif t == "assistant":
                msg = ev.get("message") or {}
                ctx = max(ctx, _ctx(msg.get("usage")))
                for b in msg.get("content") or []:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "text" and b.get("text", "").strip():
                        _append(p, {"role": "assistant", "text": b["text"]})
                        fail = b["text"][-400:]          # the limit notice arrives as the last assistant text
                    elif b.get("type") == "tool_use":
                        inp = b.get("input") or {}
                        ev2 = {"role": "tool", "tool": b.get("name") or "", "text": _tool_line(b.get("name"), inp)}
                        if inp.get("file_path"):
                            ev2["file"] = str(inp["file_path"]).replace("\\", "/").split("03_plan/")[-1] if "03_plan" in str(inp["file_path"]).replace("\\", "/") else os.path.basename(str(inp["file_path"]))
                        _append(p, ev2)
            elif t == "user":
                for b in (ev.get("message") or {}).get("content") or []:
                    if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("is_error"):
                        c = b.get("content")
                        c = c if isinstance(c, str) else json.dumps(c, ensure_ascii=False)
                        _append(p, {"role": "tool", "kind": "error", "text": str(c)[:300]})
            elif t == "result":
                if not ev.get("num_turns") and not ev.get("is_error"):
                    continue                        # an early 0-turn result of a resumed run showed "done" in the middle of the work
                got_result = True
                d = _sess_data(p)
                total = float(ev.get("total_cost_usd") or 0)
                # total_cost_usd is the SESSION's running total (a 1-line reply showed $5.26): show what THIS message cost
                prev = float(d.get("cost", 0) or 0)
                cost = round(total - prev, 4) if total >= prev else round(total, 4)
                d.update({"cost": total, "ctx": ctx or int(d.get("ctx", 0) or 0)})
                _sess_save(p, d)
                _append(p, {"role": "done", "ok": not ev.get("is_error"), "cost": cost, "total": round(total, 4), "ctx": d["ctx"],
                            "turns": ev.get("num_turns"), "text": "" if not ev.get("is_error") else str(ev.get("result", ""))[:400]})
                fail = (str(ev.get("result", "")) + " " + fail) if ev.get("is_error") else ""
        proc.wait()
    except Exception as e:  # noqa: BLE001  a crash here used to leave the chat "running" forever
        err.append(f"خطأ في الشات: {e}")
    finally:
        if proc.poll() is None:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, creationflags=NOWIN)
            try:
                proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                proc.kill()
        with _LOCK:
            _RUN.pop(p, None)
        if not got_result:
            _append(p, {"role": "done", "ok": False, "text": (" | ".join(err) or f"كلود وقف (code {proc.returncode})")[:400]})
            fail = " ".join(err) if err else ""          # stopped by Ziad = no stderr text = no waiting
        _limit_wait(p, acct, fail)


def agy_prompt():
    """What Antigravity needs on top of app_prompt: the skill is written for Claude Code's tools."""
    sk = SKILL_DIR.replace("\\", "/")
    return (
        "ENGINE NOTE: you are the Antigravity agent running the Locanda reel-editor skill, which was written for Claude Code. Translate its tool "
        "names: Bash / PowerShell = your shell command tool, Read / Write / Edit / Grep / Glob = your file tools. The Skill tool does not exist: "
        f"the skill IS the file \"{sk}/SKILL.md\" (its folder is $S). Sub-agents (hook challenger, critic, skill doctor) = your own sub-agent "
        "tool (invoke_subagent), one round each as the skill says, or the review yourself in one pass. `run_in_background` / waiting for a "
        "notification = not available here, so heavy jobs go through app_job.py exactly as said below. Generating clips in Flow from Chrome = "
        "skip it unless Ziad asks, and tell him in one line. Everything else (gates, memory, rules, reel.json) applies to you word for word.\n")


def _skill_line(text):
    """A new Antigravity session: the `/locanda-reel-editor ...` line becomes 'read SKILL.md and follow it' (agy has no such command)."""
    sk = SKILL_DIR.replace("\\", "/")
    m = re.search(r"(?m)^[ \t]*/locanda-reel-editor\b[ \t]*", text)
    head = (f"First read the whole skill file \"{sk}/SKILL.md\" and follow it exactly for this reel (it is the locanda-reel-editor "
            f"skill). My request: ")
    return text[:m.start()] + head + text[m.end():] if m else text


def _agy_ctx(u):
    u = u or {}
    return int(u.get("input_tokens", 0) or 0) + int(u.get("cache_read_tokens", 0) or 0)


def _agy_tool(info, name):
    """step_update tool_info -> one chat line + the Claude tool name the panel has an icon for."""
    par = info.get("parameters") or {}
    low = (name or "").lower()
    if "command" in low:
        cmd = par.get("CommandLine") or par.get("command") or par.get("Command") or ""
        return "Bash", "شغّل: " + str(cmd)[:160], ""
    path = next((str(v) for k, v in par.items() if isinstance(v, str) and re.search(r"path|file", k, re.I)), "")
    for key, tool, word in (("edit", "Edit", "عدّل"), ("replace", "Edit", "عدّل"), ("sed", "Edit", "عدّل"), ("write", "Write", "كتب"), ("create", "Write", "كتب"),
                            ("view", "Read", "قرا"), ("read", "Read", "قرا")):
        if key in low and path:
            return tool, word + ": " + os.path.basename(path), path
    return name or "tool", (name or "tool") + " " + json.dumps(par, ensure_ascii=False)[:100], ""


def _agy_worker(p, cwd, text, add_dirs, model, sid):
    exe = find_agy()
    if len(text) > 24000:     # the Windows command line stops at 32k characters: a long message goes through a file
        os.makedirs(os.path.join(p, "00_logs"), exist_ok=True)
        f = os.path.join(p, "00_logs", f"agy_prompt-{time.strftime('%Y%m%d-%H%M%S')}.md")
        with open(f, "w", encoding="utf-8") as fh:
            fh.write(text)
        text = f"Read the file \"{f.replace(chr(92), '/')}\" completely: it is my whole message (instructions included). Do what it says."
    # headless agy soft-denies every action it cannot ask about (writes, commands), so it always runs with approval skipped;
    # FULL_ACCESS off only changes the rules app_prompt gives it
    cmd = [exe, "-p", text, "--output-format", "stream-json", "--dangerously-skip-permissions", "--disable-slash-commands"]
    for d in add_dirs:
        cmd += ["--add-dir", d]
    if model:
        cmd += ["--model", model]
    if sid:
        cmd += ["--conversation", sid]
    try:
        proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace", creationflags=NOWIN,
                                env=dict(os.environ, LOCANDA_APP_CHAT="1"))
    except OSError as e:
        with _LOCK:
            _RUN.pop(p, None)
        _append(p, {"role": "done", "ok": False, "text": f"مقدرتش أشغّل Antigravity: {e}"})
        return
    with _LOCK:
        _RUN[p] = {"proc": proc, "start": time.time()}
    err, got_result, said_any = [], False, False
    bufs, said, tools = {}, set(), set()

    def save_sid(cid):
        if not cid:
            return
        d = _sess_data(p)
        if d.get("session_id") != cid:
            d = {"session_id": cid, "cwd": cwd, "tag": d.get("tag", ""), "cost": 0.0, "ctx": 0}
        d.update({"model": model, "effort": "", "engine": "antigravity"})
        _sess_save(p, d)
    try:
        threading.Thread(target=lambda: err.extend(proc.stderr.read().splitlines()[-8:]), daemon=True).start()
        ctx = 0
        for line in proc.stdout:
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            kind = ev.get("event")
            if kind == "init":
                save_sid(ev.get("conversation_id"))
            elif kind == "step_update":
                s = ev.get("step_update") or {}
                ctx = max(ctx, _agy_ctx(s.get("usage")))
                idx, st, done = s.get("step_index"), s.get("step_type"), s.get("state") == "DONE"
                if st == "agent_response":
                    dlt, b = s.get("text_delta") or "", bufs.get(idx, "")
                    if done:
                        full = dlt if (b and dlt.startswith(b)) else b + dlt      # the DONE line may carry the whole text or the last piece
                        if full.strip() and idx not in said:
                            said.add(idx)
                            said_any = True
                            _append(p, {"role": "assistant", "text": full})
                    else:
                        bufs[idx] = b + dlt
                elif st == "tool":
                    info = s.get("tool_info") or {}
                    name = info.get("name") or s.get("tool_name") or ""
                    if idx not in tools and (done or info.get("parameters")):
                        tools.add(idx)
                        tool, txt, path = _agy_tool(info, name)
                        ev2 = {"role": "tool", "tool": tool, "text": txt}
                        if path:
                            pp = path.replace("\\", "/")
                            ev2["file"] = pp.split("03_plan/")[-1] if "03_plan" in pp else os.path.basename(pp)
                        _append(p, ev2)
                    if done and info.get("error"):
                        e = info["error"]
                        _append(p, {"role": "tool", "kind": "error", "text": str(e.get("message") if isinstance(e, dict) else e)[:300]})
            elif kind == "result":
                r = ev.get("result") or {}
                got_result = True
                save_sid(r.get("conversation_id"))
                ok = str(r.get("status", "")).upper() == "SUCCESS"
                if ok and not said_any and str(r.get("response") or "").strip():
                    _append(p, {"role": "assistant", "text": str(r["response"])})
                # patch 174: NOT r["usage"]: the result's usage is the SUM of every step of the whole conversation (measured 2026-11-18: steps
                # 9k / 9k / 9k -> result 27k; resumed -> 23k + the earlier 14k), so it read "2989k" and every next message restarted from zero.
                # The session's real size is the largest single step (input + cache read), taken from step_update above.
                d = _sess_data(p)
                d.update({"ctx": ctx or int(d.get("ctx", 0) or 0)})
                _sess_save(p, d)
                e = r.get("error")
                etxt = str((e.get("message") if isinstance(e, dict) else e) or r.get("status") or "")
                _append(p, {"role": "done", "ok": ok, "cost": 0, "total": 0, "ctx": d["ctx"], "turns": r.get("num_turns"),
                            "text": "" if ok else etxt[:400]})
        proc.wait()
    except Exception as e:  # noqa: BLE001
        err.append(f"خطأ في الشات: {e}")
    finally:
        if proc.poll() is None:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, creationflags=NOWIN)
            try:
                proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                proc.kill()
        with _LOCK:
            _RUN.pop(p, None)
        if not got_result:
            _append(p, {"role": "done", "ok": False, "text": (" | ".join(err) or f"Antigravity وقف (code {proc.returncode})")[:400]})


def send(p, cwd, text, add_dirs=(), model="", effort="", tag="", auto_model=False, auto_effort=False, first_line="", who=None):
    """Start one run for this reel. Raises RuntimeError when the previous one is still going.
    Same stage = same session (resumed). auto_model / auto_effort: the app picked them, so a resumed session keeps the ones it started
    with (switching model or thinking effort mid-session throws the prompt cache away: one switch re-wrote ~200k tokens).
    first_line: the reel's `/locanda-reel-editor كمل ريل ...` line, put in front of the message when a NEW session starts.
    who (patch 193): the remote editor who typed this message ({name, email, role "editor"}), or {..., "by_owner": True} for Ziad's
    own message on an editor's reel. A reel held by a remote editor (REEL_POLICY) runs with full access off whoever sent it."""
    eng = ENGINE if ENGINE in ENGINES else "claude"      # fixed for this run even if the setting changes while it works
    held = None
    if REEL_POLICY:
        try:
            held = (REEL_POLICY(p) or {}).get("editor")
        except Exception:  # noqa: BLE001  (the policy must never stop a run)
            held = None
    editor = who or held                          # whose reel this run works for (the WHO block of the prompt)
    fa = False if editor else FULL_ACCESS
    with _LOCK:                                   # claim the reel at once: a double click started two runs on one session
        r = _RUN.get(p)
        if r and (r["proc"] is None or r["proc"].poll() is None):
            raise RuntimeError(f"{engine_name()} لسه بيشغل الرسالة اللي فاتت")
        _RUN[p] = {"proc": None, "start": time.time()}
        _WAIT.pop(p, None)                        # patch 160: any new message ends the wait for another account
        # 193b: no "who" here: the automatic «كمّل» after a usage limit is the APP's message, never the editor's (REEL_POLICY still
        # gives that run full access off and the WHO block while the reel is held)
        _LAST[p] = {"cwd": cwd, "add_dirs": list(add_dirs), "model": model, "effort": effort, "tag": tag,
                    "auto_model": auto_model, "auto_effort": auto_effort, "first_line": first_line}
    try:
        if not cli():
            raise RuntimeError("مش لاقي Antigravity CLI (agy) على الجهاز: سطّبه من الإعدادات" if eng == "antigravity"
                               else "مش لاقي كلود (الـ CLI بتاع تطبيق Claude)")
        old = _sess_data(p)
        sid = old.get("session_id", "") if old.get("tag", "") == tag else ""
        if sid and old.get("engine", "claude") != eng:      # a Claude session cannot be resumed by Antigravity (or back)
            _append(p, {"role": "tool", "text": f"شات جديد بـ {ENGINES[eng]}: الحالة كلها محفوظة في ملفات الريل"})
            sid = ""
            text = ("(new chat after switching the engine: run locanda.py status and gate.py on this reel, read NEXT_CHAT.md / FIX_CHAT.md / "
                    "edits.md if they exist, and continue exactly where the reel stands)\n" + text)
            old = dict(old, session_id="")
        if sid and old.get("machine") and old["machine"] != _machine():
            # patch 166: the reel came from another PC (team sync / hand-off): that PC's Claude session does not exist here
            _append(p, {"role": "tool", "text": "شات جديد: الريل جاي من جهاز تاني، والحالة كلها محفوظة في ملفات الريل"})
            sid = ""
            text = ("(new chat: this reel was worked on from ANOTHER PC by a teammate. Run locanda.py status and gate.py on this reel, read "
                    "NEXT_CHAT.md / FIX_CHAT.md / edits.md and 00_logs/chat.jsonl's last messages if they exist, and continue exactly where the "
                    "reel stands)\n" + text)
            old = dict(old, session_id="")
        switched = bool(sid and not auto_model and model and old.get("model") and model != old.get("model"))
        # same for an effort Ziad picked himself: resuming at another effort re-writes the whole cache too
        switched = switched or bool(sid and not auto_effort and effort and old.get("effort") and effort != old.get("effort"))
        # patch 174: Antigravity resumes a conversation on another model and keeps it (tested 2026-11-18, `--conversation` + `--model`), and it
        # costs Google quota, not dollars: a fresh session re-read SKILL.md + 70-90 reel files (15-30 min) before doing anything, so keep the session
        if eng == "antigravity":
            switched = False
        if switched:
            # Ziad picked another model mid-session (e.g. Opus -> Sonnet): resuming would re-write the whole conversation into the new
            # model's cache (one switch cost ~$5 on Locanda cuts). A fresh session that reads the reel's files is far cheaper.
            _append(p, {"role": "tool", "text": f"شات جديد بـ {model or 'الافتراضي'} · {effort or 'الافتراضي'}: الحالة كلها محفوظة في ملفات الريل"})
            sid = ""
            text = ("(new chat after a model/effort switch: run locanda.py status and gate.py on this reel, read NEXT_CHAT.md / FIX_CHAT.md / "
                    "edits.md if they exist, and continue exactly where the reel stands)\n" + text)
        elif sid and int(old.get("ctx", 0) or 0) > CTX_LIMIT:
            _append(p, {"role": "tool", "text": f"شات جديد: الجلسة كبرت ({int(old['ctx']) // 1000}k توكن)، والحالة كلها محفوظة في ملفات الريل"})
            sid = ""
        elif old.get("session_id") and not sid:
            _append(p, {"role": "tool", "text": "شات جديد: " + (tag or "")})
        if sid:
            model = old.get("model") if auto_model and old.get("model") else model
            effort = old.get("effort") if auto_effort and old.get("effort") else effort
            # the skill is already loaded in this session: a repeated `/locanda-reel-editor ...` re-injected the whole SKILL.md (~45 KB) every message
            text = re.sub(r"^\s*/locanda-reel-editor\b\s*", "", text)
        elif first_line and not text.lstrip().startswith("/locanda-reel-editor"):
            text = first_line + "\n" + text      # a new session must load the skill and find the reel
        ev = {"role": "user", "text": text}
        if who:                                   # patch 193: chat.jsonl (and Ziad's chat panel) say who wrote it
            ev.update(who="Ziad" if who.get("by_owner") else (who.get("name") or ""), **({} if who.get("by_owner") else {"email": who.get("email") or ""}))
        _append(p, ev)
        if eng == "antigravity":
            _append(p, {"role": "tool", "text": f"Antigravity · الموديل: {model or 'الافتراضي'}" + (" (نفس الجلسة)" if sid else " (جلسة جديدة)")})
        else:
            _append(p, {"role": "tool", "text": f"الموديل: {model or 'الافتراضي'} · المجهود: {effort or 'الافتراضي'}" + (" (نفس الجلسة)" if sid else " (جلسة جديدة)")})
    except Exception:
        with _LOCK:
            _RUN.pop(p, None)
        raise
    if not sid:     # a new session must not inherit the old one's tag/cost
        d = _sess_data(p)
        d.update({"session_id": "", "tag": tag, "cost": 0.0, "ctx": 0, "engine": eng})
        _sess_save(p, d)
    if eng == "antigravity":
        # agy has no --append-system-prompt: a new session gets the app's rules in front of the first message (the session keeps them)
        # patch 193: a resumed session gets no prompt, so a remote editor's message (or Ziad's on an editor's reel) says who sent it.
        # NOTE: agy always skips permissions (_agy_worker), so "full access off" only changes the rules it is given.
        if sid and who:
            text = ("[من زياد (صاحب البرنامج)]\n" if who.get("by_owner")
                    else f"[من {who.get('name') or 'المونتير'} (مونتير في Locanda، مش زياد)]\n") + text
        run = text if sid else agy_prompt() + app_prompt(p, fa, editor) + "\n\n---\n\n" + _skill_line(text)
        threading.Thread(target=_agy_worker, args=(p, cwd, run, list(add_dirs), model, sid), daemon=True).start()
    else:
        threading.Thread(target=_worker, args=(p, cwd, text, list(add_dirs), model, effort, sid), kwargs={"full_access": fa, "who": editor},
                         daemon=True).start()


def stop(p):
    with _LOCK:
        r = _RUN.get(p)
    if r and r["proc"] is not None and r["proc"].poll() is None:
        # the whole tree: claude.exe's own children (a python script it started) kept running after terminate()
        subprocess.run(["taskkill", "/PID", str(r["proc"].pid), "/T", "/F"], capture_output=True, creationflags=NOWIN)
        _append(p, {"role": "tool", "text": "اتوقّف بطلبك"})
