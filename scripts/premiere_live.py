#!/usr/bin/env python3
"""The live bridge to the OPEN Premiere Pro (patch 156): Claude's hands on Ziad's timeline.

    python premiere_live.py status                      is the engine up, is the panel open, which project / sequence
    python premiere_live.py engine                      start the engine (no window) when the app is closed
    python premiere_live.py op <command> ['<json>']     one panel command, e.g.  op timeline '{"media": true}'
    python premiere_live.py timeline                    the open sequence, track by track
    python premiere_live.py place <reel>                the reel's CUT on the open project, in seconds, nothing rendered:
                                                        takes on V1 / A1 with their zoom, SFX clip by clip, the music
    python premiere_live.py open <reel>                 the reel's full .prproj sequence (native texts, scenes, sound) brought
                                                        INTO the open project (needs "بروجكت بريمير بس" once)

Ziad (2026-11-12, two reference reels: a chat panel that inserts a rough cut, and a Claude > Premiere bridge): "I want the skill and
the tool inside Premiere, helping me make stronger work with Premiere and After Effects, and I can still edit everything".

How it works: the Locanda panel inside Premiere (premiere-panel/, UXP) polls the engine (app/server.py) every 1.5 s. This script posts
one NAMED command with JSON arguments to /api/premiere/op; the panel runs it with Premiere's own API and posts the result back. The
commands are listed in premiere-panel/main.js (OPS): ping, sequences, timeline, selection, items, params, describe, import_files,
import_sequences, import_ae_comps, new_sequence, open_sequence, save, place, clear, motion, level, param_set, edit, mogrt, marker,
transition, transition_names, effect_add, effect_names, playhead. Every change is an undo step in Premiere ("Locanda: ...").
The token in ~/.locanda/bridge_token proves the caller runs on this PC; the endpoint refuses phone / remote requests.
"""
import argparse
import gzip
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
TOKEN_F = os.path.join(os.path.expanduser("~"), ".locanda", "bridge_token")
sys.path.insert(0, HERE)
from _common import app_port  # noqa: E402  (patch 159: the app moves off 8765 when another program holds it)
PORT = app_port()
API = f"http://127.0.0.1:{PORT}"


class BridgeError(RuntimeError):
    pass


def _http(path, body=None, timeout=10):
    req = urllib.request.Request(API + path, data=None if body is None else json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"} if body is not None else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode("utf-8")).get("error") or str(e)
        except Exception:  # noqa: BLE001
            msg = str(e)
        raise BridgeError(msg) from None
    except (urllib.error.URLError, OSError) as e:
        raise BridgeError(f"the engine is not running on {API} (open Locanda Reels, or: premiere_live.py engine): {e}") from None


def token():
    """The shared secret file. Whoever needs it first (this script or the engine) writes it; both read the same file."""
    try:
        t = open(TOKEN_F, encoding="utf-8").read().strip()
        if len(t) >= 32:
            return t
    except OSError:
        pass
    import secrets
    t = secrets.token_hex(24)
    os.makedirs(os.path.dirname(TOKEN_F), exist_ok=True)
    with open(TOKEN_F, "w", encoding="utf-8") as f:
        f.write(t)
    return t


def status():
    """{"engine": bool, "panel": bool, "v": panel version, ...} without raising."""
    try:
        s = _http("/api/premiere/status", timeout=4)
    except BridgeError as e:
        return {"engine": False, "panel": False, "v": "", "why": str(e)}
    return {"engine": True, "panel": bool(s.get("panel")), "v": s.get("v", ""), "queued": s.get("queued", 0)}


def start_engine(wait=25):
    """The app's server without a window (it quits by itself after 30 idle minutes). Returns True when it answers."""
    if status()["engine"]:
        return True
    py = sys.executable
    pyw = os.path.join(os.path.dirname(py), "pythonw.exe")
    exe = pyw if os.path.exists(pyw) else py
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([exe, os.path.join(SKILL, "app", "server.py"), "--engine", "--port", str(PORT)], cwd=SKILL,
                     creationflags=flags, close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.time() + wait
    while time.time() < end:
        time.sleep(0.7)
        if status()["engine"]:
            return True
    return False


def op(name, args=None, timeout=120, say=""):
    """Run one panel command inside Premiere and return its result (raises BridgeError with Premiere's message)."""
    j = _http("/api/premiere/op", {"op": name, "args": args or {}, "token": token(), "say": say})
    jid = j["id"]
    end = time.time() + timeout
    while time.time() < end:
        r = _http(f"/api/premiere/result?id={jid}").get("result")
        if r:
            if not r.get("ok"):
                raise BridgeError(f"{name}: {r.get('msg') or 'failed'}")
            return r.get("data")
        time.sleep(0.15)
    raise BridgeError(f"{name}: no answer from the panel in {timeout} s (is Premiere busy or showing a dialog?)")


# ------------------------------------------------------------------------------------------------ a reel on the open project
def _reel(path):
    sys.path.insert(0, HERE)
    from _common import proj_paths
    return proj_paths(path)


def seq_guids(prproj):
    """The sequences inside a .prproj (gzip XML): [(name, guid)]. The guid is what Premiere's importSequences asks for."""
    with gzip.open(prproj, "rb") as f:
        xml = f.read().decode("utf-8", "replace")
    out = []
    for m in re.finditer(r'<Sequence ObjectUID="([0-9a-fA-F-]{36})"[^>]*>(.*?)</Sequence>', xml, re.S):
        nm = re.search(r"<Name>([^<]*)</Name>", m.group(2))
        out.append((nm.group(1) if nm else "", m.group(1)))
    return out


def cmd_open(a):
    """The full native project of the reel, imported as a sequence into the project that is open now."""
    P = _reel(a.reel)
    name = os.path.basename(P["root"].rstrip("/\\"))
    pp = os.path.join(P["out"], "premiere", f"{name}.prproj")
    if not os.path.exists(pp):
        raise BridgeError(f"no Premiere project for this reel yet ({pp}): run «بروجكت بريمير بس» (finish.py --premiere-only) once")
    seqs = seq_guids(pp)
    if not seqs:
        raise BridgeError("no sequence found inside the .prproj")
    res = op("import_sequences", {"prproj": pp, "guids": [g for _, g in seqs], "open": seqs[0][0] or True}, timeout=300,
             say=f"الريل «{name}» اتفتح في البروجكت")
    print(json.dumps(res, ensure_ascii=False, indent=1))


def cut_plan(P):
    """What `place` puts on the timeline, from the reel's own files (no render): takes + zoom, SFX, music.
    Same sources as premiere.py: 03_plan/reel.json (takes), 05_build/cuts.json (the real cut points), 05_build/seam_scales.json
    (framing per cut), 05_build/hf*/index.html (the <audio> elements the build wrote: SFX and music with their levels)."""
    from _common import SKILL_DIR, duration, load
    plan = load(os.path.join(P["plan"], "reel.json"))
    talk = os.path.join(P["analysis"], "talk.mp4")
    if not os.path.exists(talk):
        raise BridgeError(f"no talk.mp4 for this reel ({talk}): analyse it first")
    cj = os.path.join(P["build"], "cuts.json")
    real = load(cj).get("takes") if os.path.exists(cj) else None
    takes = real if real and len(real) == len(plan["takes"]) else plan["takes"]
    try:
        style = load(os.path.join(SKILL_DIR, "styles", f'{plan.get("style", "A")}.json'))
        snap = 100 * float(style.get("zoom", {}).get("snap", 1.1))
    except Exception:  # noqa: BLE001
        snap = 110.0
    sp = os.path.join(P["build"], "seam_scales.json")
    seam = load(sp).get("scales", []) if os.path.exists(sp) else []
    clips, pos, scale = [], 0.0, 100.0
    for i, t in enumerate(takes):
        ln = float(t["b"]) - float(t["a"])
        if i:
            scale = 100 * float(seam[i - 1]) if i - 1 < len(seam) else (snap if scale == 100 else 100.0)
        clips.append({"path": talk, "in": float(t["a"]), "out": float(t["b"]), "at": pos, "scale": round(scale, 2), "name": f"take {i}"})
        pos += ln
    total = pos
    sfx, music = [], None
    for sub in ("hf_overlay", "hf"):
        idx = os.path.join(P["build"], sub, "index.html")
        if not os.path.exists(idx):
            continue
        src = open(idx, encoding="utf-8").read()
        for m in re.finditer(r'<audio id="(sfx\d+)" src="([^"]+)" data-start="([\d.]+)" data-duration="([\d.]+)" data-track-index="(\d+)" data-volume="([\d.]+)"', src):
            sid, rel, st, du, ti, vol = m.groups()
            f = os.path.normpath(os.path.join(P["build"], sub, rel))
            if os.path.exists(f) and float(st) < total:
                sfx.append({"path": f, "at": float(st), "dur": min(float(du), duration(f)), "track": int(ti), "gain": float(vol), "id": sid})
        mm = re.search(r'<audio id="music" src="([^"]+)" data-start="0" data-duration="([\d.]+)" data-track-index="\d+" data-volume="([\d.]+)"'
                       r"(?: data-automation='([^']*)')?", src)
        if mm:
            f = os.path.normpath(os.path.join(P["build"], sub, mm.group(1)))
            if os.path.exists(f):
                keys = []
                if mm.group(4):      # the ducking under the voice (same reading as premiere.py)
                    try:
                        for lane in json.loads(mm.group(4)).get("lanes", []):
                            if lane.get("target") == "volume":
                                keys = [[float(p_["t"]), float(p_["v"])] for p_ in lane.get("points", [])]
                    except Exception:  # noqa: BLE001
                        keys = []
                music = {"path": f, "dur": min(total, duration(f)), "gain": float(mm.group(3)), "keys": keys}
        break
    return {"talk": talk, "clips": clips, "total": total, "sfx": sfx, "music": music}


def cmd_place(a):
    P = _reel(a.reel)
    name = os.path.basename(P["root"].rstrip("/\\"))
    cp = cut_plan(P)
    if a.dry:
        print(json.dumps(cp, ensure_ascii=False, indent=1))
        return
    t0 = time.time()
    seq = f"{name} (cut)"
    files = [cp["talk"]] + sorted({s["path"] for s in cp["sfx"]}) + ([cp["music"]["path"]] if cp["music"] else [])
    op("import_files", {"paths": files, "bin": f"Locanda/{name}"}, timeout=300)
    made = op("new_sequence", {"name": seq, "media": cp["talk"]})
    sq = {"guid": made["guid"]}
    op("clear", sq)                               # createSequenceFromMedia put the whole file on the timeline: start empty
    op("place", {**sq, "clips": [{"path": c["path"], "in": c["in"], "out": c["out"], "at": c["at"], "v": 0, "a": 0} for c in cp["clips"]]},
       timeout=600)
    zoomed = 0
    for c in cp["clips"]:
        if abs(c["scale"] - 100) > 0.01:
            op("motion", {**sq, "v": 0, "at": c["at"] + min(0.2, (c["out"] - c["in"]) / 2), "scale": c["scale"]})
            zoomed += 1
    # SFX: each on the first audio track (from A3 up) that is free at its time; then the music on the next track
    lanes = []
    for s in sorted(cp["sfx"], key=lambda s: s["at"]):
        k = next((i for i, e in enumerate(lanes) if e <= s["at"]), len(lanes))
        if k == len(lanes):
            lanes.append(0.0)
        lanes[k] = s["at"] + s["dur"]
        tr = 2 + k
        op("place", {**sq, "clips": [{"path": s["path"], "in": 0, "out": s["dur"], "at": s["at"], "v": 0, "a": tr}]})
        if abs(s["gain"] - 1) > 0.01:
            op("level", {**sq, "a": tr, "at": s["at"] + min(0.2, s["dur"] / 2), "gain": s["gain"]})
    if cp["music"]:
        m = cp["music"]
        tr = 2 + len(lanes)
        op("place", {**sq, "clips": [{"path": m["path"], "in": 0, "out": m["dur"], "at": 0, "v": 0, "a": tr}]})
        if m["keys"]:
            op("level", {**sq, "a": tr, "at": 0.2, "keys": [[t, v * m["gain"]] for t, v in m["keys"] if t <= m["dur"]]})
        elif abs(m["gain"] - 1) > 0.01:
            op("level", {**sq, "a": tr, "at": 0.2, "gain": m["gain"]})
    print(f"-> «{seq}» in the open project: {len(cp['clips'])} takes ({zoomed} zoomed), {len(cp['sfx'])} SFX, "
          f"music {'yes' if cp['music'] else 'no'}, {cp['total']:.1f} s, placed in {time.time() - t0:.1f} s")


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(description="live bridge to the open Premiere Pro")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("engine")
    o = sub.add_parser("op")
    o.add_argument("name")
    o.add_argument("args", nargs="?", default="{}", help="JSON arguments, or @file.json")
    o.add_argument("--timeout", type=float, default=120)
    sub.add_parser("timeline")
    p = sub.add_parser("place")
    p.add_argument("reel")
    p.add_argument("--dry", action="store_true", help="print what would be placed, touch nothing")
    q = sub.add_parser("open")
    q.add_argument("reel")
    a = ap.parse_args()
    try:
        if a.cmd == "status":
            s = status()
            if s["engine"] and s["panel"] and s["v"]:
                try:
                    s["premiere"] = op("ping", timeout=15)
                except BridgeError as e:
                    s["premiere"] = {"error": str(e)}
            print(json.dumps(s, ensure_ascii=False, indent=1))
        elif a.cmd == "engine":
            print("engine up" if start_engine() else "engine did not start")
        elif a.cmd == "op":
            raw = open(a.args[1:], encoding="utf-8").read() if a.args.startswith("@") else a.args
            print(json.dumps(op(a.name, json.loads(raw), timeout=a.timeout), ensure_ascii=False, indent=1))
        elif a.cmd == "timeline":
            tl = op("timeline", {"media": True})
            print(f"{tl['sequence']}  ({tl['end']:.2f} s)")
            for kind in ("video", "audio"):
                for i, tr in enumerate(tl[kind]):
                    if tr:
                        print(f" {kind[0].upper()}{i + 1}: " + " | ".join(f"{c['start']:.2f}-{c['end']:.2f} {c['name']}" + (" (off)" if c.get("disabled") else "") for c in tr))
        elif a.cmd == "place":
            cmd_place(a)
        elif a.cmd == "open":
            cmd_open(a)
    except BridgeError as e:
        print(f"✗ {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
