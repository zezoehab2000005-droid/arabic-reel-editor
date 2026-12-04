#!/usr/bin/env python3
"""MCP server: Claude's hands inside the open Premiere Pro, through the Locanda panel (patch 183).

Ziad (2026-11-22): «أهم حاجة عندي»: a version with small text problems -> "open the project in Premiere" -> the SAME timeline with
everything, and he (or Claude) changes a text, moves a thing, adds an effect. This server is what Claude calls for that.

    claude mcp add --scope user locanda-premiere -- python "<skill>/scripts/premiere_mcp.py"      (_setup/premiere_mcp.ps1 does it)

Transport: MCP over stdio (JSON-RPC 2.0, one JSON message per line), no extra packages. Every Premiere action goes through the same
road as premiere_live.py: engine (app/server.py, /api/premiere/op with the token in ~/.locanda/bridge_token) -> the panel inside
Premiere runs one NAMED command from premiere-panel/main.js (OPS) -> the result comes back. Each change is one undo step in Premiere
("Locanda: ..."), so Ctrl+Z in Premiere takes it back. Texts are the exception: Premiere 26.3's UXP cannot touch "Source Text",
so premiere_set_texts saves the project, closes it, rewrites only those texts in the file (prproj_edit.py) and opens it again
(~15 s, Premiere's undo history starts fresh; a backup .bak_text_<time> of the project is kept next to it).
"""
import base64
import glob
import json
import os
import subprocess
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import premiere_live as PL  # noqa: E402
import prproj_edit as PE  # noqa: E402

NAME, VERSION = "locanda-premiere", "1.0.0"
LOG = os.path.join(os.path.expanduser("~"), ".locanda", "premiere_mcp.log")


def log(msg):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


# ------------------------------------------------------------------------------------------------ helpers
class UserError(Exception):
    """A message for Claude / Ziad (no traceback)."""


def premiere_exe():
    env = os.environ.get("LOCANDA_PREMIERE")
    if env and os.path.exists(env):
        return env
    pats = [r"E:\Program Files\adobr\Adobe Premiere Pro*\Adobe Premiere Pro.exe",
            r"C:\Program Files\Adobe\Adobe Premiere Pro*\Adobe Premiere Pro.exe",
            r"D:\Program Files\Adobe\Adobe Premiere Pro*\Adobe Premiere Pro.exe",
            r"E:\Program Files\Adobe\Adobe Premiere Pro*\Adobe Premiere Pro.exe"]
    for p in pats:
        hits = sorted(glob.glob(p))
        if hits:
            return hits[-1]
    return None


def premiere_running():
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Adobe Premiere Pro.exe", "/NH"], capture_output=True, text=True,
                             timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return "Adobe Premiere Pro.exe" in out
    except Exception:  # noqa: BLE001
        return False


def ensure_bridge(launch=True, wait=150):
    """Engine up + panel answering. Starts the engine and (when launch) Premiere. Returns the ping data."""
    if not PL.start_engine():
        raise UserError("the Locanda engine did not start (open the Locanda Reels app once)")
    st = PL.status()
    if not st["panel"]:
        if not premiere_running():
            if not launch:
                raise UserError("Premiere is closed (call premiere_open_reel, or open Premiere)")
            exe = premiere_exe()
            if not exe:
                raise UserError("Premiere Pro was not found on this PC (set LOCANDA_PREMIERE to its .exe)")
            subprocess.Popen([exe], close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
            log(f"started Premiere: {exe}")
        end = time.time() + wait
        while time.time() < end and not PL.status()["panel"]:
            time.sleep(2)
        if not PL.status()["panel"]:
            raise UserError("Premiere is open but the Locanda panel is not: in Premiere open Window > UXP Plugins > Locanda Reels "
                            "once (Premiere remembers it), then try again")
    return PL.op("ping", timeout=30)


def op(name, args=None, timeout=120):
    try:
        return PL.op(name, args or {}, timeout=timeout)
    except PL.BridgeError as e:
        raise UserError(str(e)) from None


def reels_root():
    try:
        import locanda as L
        return L.root()
    except Exception:  # noqa: BLE001
        return os.path.join(os.path.dirname(SKILL), "AI EDIT")


def find_reel(reel):
    """A reel folder from an absolute path, "client/reel", or a part of the reel's name (newest match)."""
    if reel and os.path.isdir(os.path.join(reel, "03_plan")):
        return os.path.abspath(reel)
    root = reels_root()
    if "/" in reel or "\\" in reel:
        c, _, r = reel.replace("\\", "/").partition("/")
        p = os.path.join(root, c, "reels", r)
        if os.path.isdir(os.path.join(p, "03_plan")):
            return p
    hits = [p for p in glob.glob(os.path.join(root, "*", "reels", "*")) if reel.lower() in p.lower() and os.path.isdir(os.path.join(p, "03_plan"))]
    if not hits:
        raise UserError(f"no reel matches {reel!r} under {root}")
    return max(hits, key=os.path.getmtime)


def reel_prproj(p):
    name = os.path.basename(p.rstrip("/\\"))
    return os.path.join(p, "06_render", "premiere", f"{name}.prproj")


def newest_build(p):
    ts = [os.path.getmtime(f) for f in glob.glob(os.path.join(p, "05_build", "hf*", "index.html"))]
    return max(ts) if ts else 0


def active_project():
    ping = ensure_bridge(launch=False)
    pr = ping.get("project") or {}
    path = (pr.get("path") or "").replace("\\\\?\\", "")
    if not path:
        raise UserError("no project is open in Premiere")
    return ping, path


# ------------------------------------------------------------------------------------------------ tools
def t_status(a):
    st = PL.status()
    st["premiere_running"] = premiere_running()
    if st["panel"]:
        try:
            st["premiere"] = PL.op("ping", timeout=20)
        except PL.BridgeError as e:
            st["premiere"] = {"error": str(e)}
    return st


def t_reels(a):
    root = reels_root()
    out = []
    for p in sorted(glob.glob(os.path.join(root, "*", "reels", "*")), key=os.path.getmtime, reverse=True)[: int(a.get("limit") or 25)]:
        if not os.path.isdir(os.path.join(p, "03_plan")):
            continue
        pp = reel_prproj(p)
        nb = newest_build(p)
        out.append({"reel": os.path.relpath(p, root).replace("\\", "/").replace("/reels/", "/"), "path": p,
                    "premiere_project": pp if os.path.exists(pp) else None,
                    "project_older_than_build": bool(os.path.exists(pp) and nb and os.path.getmtime(pp) < nb - 60)})
    return out


def t_open_reel(a):
    p = find_reel(str(a["reel"]))
    pp = reel_prproj(p)
    nb = newest_build(p)
    need = not os.path.exists(pp) or (a.get("rebuild") and nb)
    if need and not a.get("build", True):
        raise UserError(f"this reel has no Premiere project yet ({pp})")
    if need and PL.status()["engine"]:
        # the app's own road (patch 183): the build shows in the app's queue and the project opens by itself when it is done
        c, r = os.path.basename(os.path.dirname(os.path.dirname(p))), os.path.basename(p)
        try:
            res = PL._http("/api/premiere/open", {"c": c, "r": r, "rebuild": bool(a.get("rebuild"))}, timeout=30)
            return {"building": True, "reel": p, "app": res,
                    "say": "the app is making the Premiere project now (its queue shows it) and opens it in Premiere when it is done "
                           "(a few minutes). Check with premiere_status."}
        except PL.BridgeError as e:
            log(f"app open route failed, building directly: {e}")       # an app still on the old code: build here instead
    if need:
        subprocess.Popen([sys.executable, os.path.join(HERE, "bg.py"), "finish.py", p, "--premiere-only"], cwd=HERE,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return {"building": True, "reel": p,
                "say": "the Premiere project of this reel is being made now (finish.py --premiere-only: layers + .prproj, a few "
                       "minutes; log in the reel's 00_logs). Call premiere_open_reel again when it is done."}
    stale = bool(nb and os.path.getmtime(pp) < nb - 60)
    ensure_bridge(launch=True)
    res = op("open_project", {"path": pp}, timeout=240)
    seqs = op("sequences")
    if seqs:
        try:
            op("open_sequence", {"sequence": seqs[0]["name"]})
        except UserError:
            pass
    old = not os.path.exists(pp + ".locanda.json")
    return {"opened": res, "sequences": seqs, "older_than_last_build": stale, "made_before_patch_183": old,
            "note": ("the project is OLDER than the reel's last build: call with rebuild=true to make it again from the new version "
                     "(Ziad's edits in this file would then stay only in the old file, which is kept). " if stale else "")
                    + ("It was made before patch 183: word-by-word lines may sit on top of each other; rebuild=true makes an exact one "
                       "(check with premiere_frame first)." if old else "")}


def t_open_project(a):
    path = os.path.abspath(str(a["path"]))
    if not path.lower().endswith(".prproj") or not os.path.exists(path):
        raise UserError(f"not a Premiere project file: {path}")
    ensure_bridge(launch=True)
    res = op("open_project", {"path": path}, timeout=240)
    return {"opened": res, "sequences": op("sequences")}


def t_timeline(a):
    ensure_bridge(launch=False)
    return op("timeline", {"media": bool(a.get("media")), **({"sequence": a["sequence"]} if a.get("sequence") else {})})


def t_texts(a):
    ping, path = active_project()
    op("save", timeout=120)                    # the file must hold what Ziad sees now
    seq = (ping.get("sequence") or {}).get("name")
    return PE.list_texts(PE.Project(path), a.get("sequence") or seq)


def t_set_texts(a):
    edits = a.get("edits") or []
    if not edits:
        raise UserError("edits is empty")
    ping, path = active_project()
    seq = (ping.get("sequence") or {}).get("name")
    try:
        at = op("playhead").get("at")
    except UserError:
        at = None
    op("close_project", {"save": True}, timeout=180)
    err, done = None, []
    try:
        done = PE.set_texts(path, edits, a.get("sequence") or seq)
    except Exception as e:  # noqa: BLE001  (the project is reopened whatever happens)
        err = str(e)
    op("open_project", {"path": path}, timeout=240)
    if seq:
        try:
            op("open_sequence", {"sequence": seq})
        except UserError:
            pass
    if at is not None:
        try:
            op("playhead", {"at": at})
        except UserError:
            pass
    if err:
        raise UserError(f"nothing changed (the project is open again as it was): {err}")
    return {"changed": done, "note": "Premiere's undo history starts fresh after a text change; the file before it is kept as "
                                     "<project>.bak_text_<time>"}


def t_transform(a):
    ensure_bridge(launch=False)
    keys = {k: a[k] for k in ("v", "at", "index", "scale", "position", "rotation", "opacity", "keys", "ease", "sequence") if k in a}
    return op("motion", keys)


def t_clip(a):
    ensure_bridge(launch=False)
    return op("edit", {k: a[k] for k in ("v", "a", "at", "index", "name", "disabled", "start", "end", "in", "out", "move", "sequence") if k in a})


def t_effect(a):
    ensure_bridge(launch=False)
    if a.get("list") or not a.get("match"):
        names = op("effect_names")
        q = str(a.get("search") or "").lower()
        return [n for n in names if q in str(n).lower()] if q else names
    return op("effect_add", {k: a[k] for k in ("v", "at", "index", "match", "order", "sequence") if k in a})


def t_transition(a):
    ensure_bridge(launch=False)
    if a.get("list"):
        return op("transition_names")
    return op("transition", {k: a[k] for k in ("v", "at", "index", "match", "start", "dur", "sequence") if k in a})


def t_param(a):
    ensure_bridge(launch=False)
    base = {k: a[k] for k in ("v", "a", "at", "index", "sequence") if k in a}
    if "value" not in a and "keys" not in a:
        return op("params", base)
    return op("param_set", {**base, **{k: a[k] for k in ("component", "param", "value", "keys", "ease") if k in a}})


def t_volume(a):
    ensure_bridge(launch=False)
    return op("level", {k: a[k] for k in ("a", "at", "index", "gain", "keys", "sequence") if k in a})


def t_marker(a):
    ensure_bridge(launch=False)
    return op("marker", {k: a[k] for k in ("at", "name", "comment", "dur", "sequence") if k in a})


def t_playhead(a):
    ensure_bridge(launch=False)
    return op("playhead", {k: a[k] for k in ("at", "sequence") if k in a})


def t_frame(a):
    ensure_bridge(launch=False)
    d = tempfile.mkdtemp(prefix="locanda_frame_")
    name = f"f_{int(time.time() * 1000)}.png"
    w = int(a.get("width") or 540)
    op("frame", {"at": float(a.get("at") or 0), "dir": d, "name": name, "w": w, "h": int(round(w * 16 / 9)),
                 **({"sequence": a["sequence"]} if a.get("sequence") else {})}, timeout=120)
    end = time.time() + 30
    f, data, last = None, None, -1
    while time.time() < end:            # Premiere writes the file after answering: wait until it is complete and readable
        hits = glob.glob(os.path.join(d, "*"))
        if hits:
            f = hits[0]
            try:
                sz = os.path.getsize(f)
                if sz > 0 and sz == last:
                    with open(f, "rb") as fh:
                        data = fh.read()
                    break
                last = sz
            except OSError:
                pass
        time.sleep(0.3)
    if not data:
        raise UserError("Premiere said OK but no picture arrived")
    mime = "image/png" if f.lower().endswith(".png") else "image/jpeg"
    return {"__image__": base64.b64encode(data).decode(), "mime": mime, "path": f}


def t_save(a):
    ensure_bridge(launch=False)
    return op("save", timeout=180)


def t_export(a):
    ensure_bridge(launch=False)
    if not a.get("path"):
        raise UserError("path (the .mp4 to write) is required")
    return op("export", {k: a[k] for k in ("path", "preset", "queue", "sequence") if k in a}, timeout=60)


def t_command(a):
    ensure_bridge(launch=False)
    return op(str(a["name"]), a.get("args") or {}, timeout=float(a.get("timeout") or 120))


def t_learn(a):
    """Ziad's Premiere edits of a reel -> recorded for the tool (premiere_sync.py): takes / scenes / SFX moved, cut, deleted."""
    p = find_reel(str(a["reel"]))
    ensure_bridge(launch=False)
    tl = op("timeline", {"media": True})
    import premiere_sync
    res = premiere_sync.run(p, tl, bool(a.get("apply")))
    return {"lines": res.get("lines"), "applied": res.get("applied"), "next": res.get("next")}


TRACK = {"v": {"type": "integer", "description": "video track, 0 = V1"},
         "index": {"type": "integer", "description": "the clip's place on the track by time, 0 = first (see premiere_timeline)"},
         "at": {"type": "number", "description": "or: seconds on the timeline inside the clip"},
         "sequence": {"type": "string", "description": "sequence name (default: the open one)"}}


def schema(props=None, req=()):
    return {"type": "object", "properties": props or {}, "required": list(req)}


TOOLS = [
    ("premiere_status", t_status, "Is the Locanda engine up, is Premiere open with the Locanda panel, which project / sequence is open.", schema()),
    ("premiere_reels", t_reels, "Recent reels and whether each has a Premiere project (and whether it is older than the reel's last build).",
     schema({"limit": {"type": "integer"}})),
    ("premiere_open_reel", t_open_reel,
     "Open a reel's Premiere project (the same timeline: takes, scenes, native editable texts and captions, SFX, music). Starts Premiere "
     "when it is closed. With no project yet (or rebuild=true) it starts making one (a few minutes) and asks to be called again.",
     schema({"reel": {"type": "string", "description": "reel folder path, 'Client/reel name', or part of the reel name"},
             "rebuild": {"type": "boolean", "description": "make the project again from the reel's newest version"},
             "build": {"type": "boolean", "description": "false = never start a build"}}, ["reel"])),
    ("premiere_open_project", t_open_project, "Open any .prproj file in Premiere (starts Premiere when it is closed).",
     schema({"path": {"type": "string"}}, ["path"])),
    ("premiere_timeline", t_timeline, "The open sequence track by track: every clip with start / end (seconds), name, off.",
     schema({"media": {"type": "boolean"}, "sequence": {"type": "string"}})),
    ("premiere_texts", t_texts, "Every native text graphic of the open sequence: v, index, start, end, words, font, size, colour. Saves the project first.",
     schema({"sequence": {"type": "string"}})),
    ("premiere_set_texts", t_set_texts,
     "Change texts: words, size, colour (#RRGGBB), font (PostScript name). Several at once in ONE call (each call reopens the project, "
     "~15 s). Keeps every other edit. Find v / index with premiere_texts.",
     schema({"edits": {"type": "array", "items": {"type": "object", "properties": {
         "v": {"type": "integer"}, "index": {"type": "integer"}, "param": {"type": "string"}, "text": {"type": "string"},
         "size": {"type": "number"}, "color": {"type": "string"}, "font": {"type": "string"}}}},
         "sequence": {"type": "string"}}, ["edits"])),
    ("premiere_transform", t_transform,
     "Move / scale / rotate / fade a clip (texts too) with its Motion and Opacity: position [x, y] in 0..1 of the frame (0.5, 0.5 = "
     "centre), scale %, rotation degrees, opacity %; or keys {scale: [[t, v]], position: [[t, [x, y]]]} (t = seconds from the clip's start).",
     schema({**TRACK, "position": {"type": "array", "items": {"type": "number"}}, "scale": {"type": "number"},
             "rotation": {"type": "number"}, "opacity": {"type": "number"}, "keys": {"type": "object"}, "ease": {"type": "boolean"}}, ["v"])),
    ("premiere_clip", t_clip, "Rename, switch off / on, trim (in / out of the source, start / end on the timeline), or slide (move = new start) one clip.",
     schema({**TRACK, "a": {"type": "integer", "description": "audio track, 0 = A1 (instead of v)"}, "name": {"type": "string"},
             "disabled": {"type": "boolean"}, "start": {"type": "number"}, "end": {"type": "number"}, "in": {"type": "number"},
             "out": {"type": "number"}, "move": {"type": "number"}})),
    ("premiere_effect", t_effect, "Add a video effect to a clip by its match name; list=true (with search) lists the installed ones.",
     schema({**TRACK, "match": {"type": "string"}, "order": {"type": "integer"}, "list": {"type": "boolean"}, "search": {"type": "string"}})),
    ("premiere_transition", t_transition, "Add a video transition at a clip's start (start=true) or end; list=true lists them.",
     schema({**TRACK, "match": {"type": "string"}, "start": {"type": "boolean"}, "dur": {"type": "number"}, "list": {"type": "boolean"}})),
    ("premiere_param", t_param, "Read every effect field of a clip (no value given), or set one: component + param display names, value or keys.",
     schema({**TRACK, "a": {"type": "integer"}, "component": {"type": "string"}, "param": {"type": "string"}, "value": {},
             "keys": {"type": "array"}, "ease": {"type": "boolean"}})),
    ("premiere_volume", t_volume, "An audio clip's level: gain (1 = 0 dB, 0.5 = about -6 dB) or keys [[t, gain]].",
     schema({"a": {"type": "integer"}, "at": {"type": "number"}, "index": {"type": "integer"}, "gain": {"type": "number"},
             "keys": {"type": "array"}, "sequence": {"type": "string"}}, ["a"])),
    ("premiere_marker", t_marker, "Add a marker (a note for Ziad) on the sequence.",
     schema({"at": {"type": "number"}, "name": {"type": "string"}, "comment": {"type": "string"}, "dur": {"type": "number"}}, ["at"])),
    ("premiere_playhead", t_playhead, "Move the playhead (at, seconds) or read it.", schema({"at": {"type": "number"}})),
    ("premiere_frame", t_frame, "A picture of the sequence at a time, as Premiere renders it: LOOK after every visible change.",
     schema({"at": {"type": "number"}, "width": {"type": "integer"}, "sequence": {"type": "string"}}, ["at"])),
    ("premiere_save", t_save, "Save the open project.", schema()),
    ("premiere_export", t_export, "Export the open sequence: path (.mp4), preset (.epr; default Premiere's), queue=true sends it to Media Encoder.",
     schema({"path": {"type": "string"}, "preset": {"type": "string"}, "queue": {"type": "boolean"}}, ["path"])),
    ("premiere_learn", t_learn, "Read Ziad's edits of a reel's sequence back into the tool (takes, scenes, SFX moved / cut / deleted); apply=true changes reel.json.",
     schema({"reel": {"type": "string"}, "apply": {"type": "boolean"}}, ["reel"])),
    ("premiere_command", t_command, "Any other named panel command (premiere-panel/main.js OPS, e.g. items, selection, import_files, place, clear, mogrt, describe).",
     schema({"name": {"type": "string"}, "args": {"type": "object"}, "timeout": {"type": "number"}}, ["name"])),
]
BY = {n: f for n, f, _, _ in TOOLS}


# ------------------------------------------------------------------------------------------------ MCP over stdio
def send(msg):
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def handle(m):
    mid, meth, params = m.get("id"), m.get("method"), m.get("params") or {}
    try:                                   # the app may have moved to another port since this server started (patch 159)
        from _common import app_port
        PL.PORT = app_port()
        PL.API = f"http://127.0.0.1:{PL.PORT}"
    except Exception:  # noqa: BLE001
        pass
    if meth == "initialize":
        return {"protocolVersion": params.get("protocolVersion") or "2025-06-18", "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": NAME, "version": VERSION},
                "instructions": "Locanda's bridge to the open Premiere Pro. Open a reel with premiere_open_reel, read premiere_timeline / "
                                "premiere_texts, change things, then LOOK with premiere_frame. Batch text changes in one premiere_set_texts call."}
    if meth == "ping":
        return {}
    if meth == "tools/list":
        return {"tools": [{"name": n, "description": d, "inputSchema": s} for n, _, d, s in TOOLS]}
    if meth == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        fn = BY.get(name)
        if not fn:
            return {"content": [{"type": "text", "text": f"unknown tool {name}"}], "isError": True}
        t0 = time.time()
        try:
            res = fn(args)
            log(f"{name} ok {time.time() - t0:.1f}s")
            if isinstance(res, dict) and "__image__" in res:
                return {"content": [{"type": "image", "data": res["__image__"], "mimeType": res["mime"]},
                                    {"type": "text", "text": res["path"]}]}
            return {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=1)}]}
        except UserError as e:
            log(f"{name} error {e}")
            return {"content": [{"type": "text", "text": str(e)}], "isError": True}
        except Exception as e:  # noqa: BLE001
            log(f"{name} crash {traceback.format_exc()}")
            return {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True}
    if mid is None:
        return None                       # a notification (initialized, cancelled ...)
    raise KeyError(meth)


def main():
    try:
        sys.stdin.reconfigure(encoding="utf-8")
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    log("start")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            m = json.loads(line)
        except ValueError:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
            continue
        try:
            res = handle(m)
            if m.get("id") is not None:
                send({"jsonrpc": "2.0", "id": m["id"], "result": res if res is not None else {}})
        except KeyError as e:
            if m.get("id") is not None:
                send({"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": f"method not found: {e}"}})
        except Exception as e:  # noqa: BLE001
            log(traceback.format_exc())
            if m.get("id") is not None:
                send({"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32603, "message": str(e)}})


if __name__ == "__main__":
    main()
