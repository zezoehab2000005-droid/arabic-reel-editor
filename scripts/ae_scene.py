#!/usr/bin/env python3
"""After Effects as the engine of a motion-graphic scene (patch 155, phase 1 of _audit/ae-bridge-2026-11-11/bridge_design.md).

    python ae_scene.py <project>                 render every AE scene whose clip is missing or stale
    python ae_scene.py <project> --only S5       one beat (its "id")
    python ae_scene.py <project> --force         render again even when the clip is fresh
    python ae_scene.py <project> --status        which AE beat has a fresh clip (exit 1 if any has not); starts nothing
    python ae_scene.py <project> --dry           only write 05_build/ae/<id>/scene.jsx (no After Effects)
    python ae_scene.py <project> --frames 12     a look check: every 12th frame as jpg in 05_build/ae/<id>/look/ (no clip)

A beat opts in with "ae": {"type": "custom", "id": "S5", "full": true, "html": ..., "js": ..., "ae": "03_plan/ae/S5.jsx"}.
The beat's own html / js stays: it is the FALLBACK the page shows while the clip is missing, stale or failed.
03_plan/ae/<id>.jsx is the scene: free ExtendScript run inside AE.run(function (comp) { ... }) with the shared kit
templates/ae/kit.jsx (AE.word / AE.stack / AE.card / AE.cutout / AE.ground / AE.lights / AE.camera ...). Times are seconds from the
beat start; AE.DUR is the beat's length. See references/ae-scenes.md.

Order: build.py (writes plan_resolved.json: the beat's real length) -> ae_scene.py -> build.py again (the clip goes in the beat).
build.py never starts After Effects. The clip is reused while its signature holds (the scene file, the kit, the brand file, the
beat's frame count, every picture the scene names). render.py refuses a preview / final while an AE beat shows its fallback.

How After Effects is driven on this PC (measured, AE 26.3; `-noui` never runs a script here):
  1. this script starts AfterFX.exe itself (its window shows), 2. sends the scene with `AfterFX.com -r` into THAT instance,
  3. renders with aerender.exe, 4. ends the instance it started (app.quit() and a window close do not close it).
Safety: `-r` goes into whatever After Effects is open, so when an AfterFX.exe that this script did not start is running NOTHING is
sent (state `ae_busy`: close After Effects and run again). The kit also refuses to run in a project that has a file or any item.
After Effects preferences are never changed; a scene script writes only through app.project.save().
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time

from _common import FPS, H, SKILL_DIR, W, die, load, need, proj_paths, save, video_encoder
from _hf import resolve

GEN = "1"                      # generator version: part of every signature (a kit / wrapper change that alters the picture bumps it)
KIT = os.path.join(SKILL_DIR, "templates", "ae", "kit.jsx")
FALLBACK_FONT = "NotoSansArabic-ExtraBold"
OM_TEMPLATES = [("H.264 - Match Render Settings - 40 Mbps", "mp4"), ("H.264 - Match Render Settings - 15 Mbps", "mp4"),
                ("High Quality", "avi")]          # stock output modules, first one that renders (the page clip is re-encoded anyway)
START_TIMEOUT = 240            # seconds for the After Effects window to appear
SEND_TRIES = 5                 # a script sent before AE is ready is lost: send again
SEND_WAIT = 40                 # seconds to wait for the log of one send
MEDIA_RE = re.compile(r"""["']([^"'\r\n]+\.(?:png|jpe?g|webp|tiff?|psd|ai|mp4|mov|webm))["']""", re.I)


# ---------------------------------------------------------------- what build.py / render.py read
def scene_ref(b):
    v = b.get("ae")
    return (v.get("jsx") or v.get("scene")) if isinstance(v, dict) else v


def ae_beats(plan):
    """[(bid, beat, t, d)] in build.py's order (bNN = the index in the beats sorted by t)."""
    out = []
    for i, b in enumerate(sorted(plan.get("beats", []), key=lambda x: x["t"])):
        if b.get("ae"):
            out.append((f"b{i:02d}", b, round(float(b["t"]), 3), round(float(b.get("dur", 2.5)), 3)))
    return out


def frames_of(d):
    return max(1, int(round(float(d) * FPS)))


def safe_id(b):
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(b.get("id") or ""))


def beat_dir(P, b):
    return os.path.join(P["build"], "ae", safe_id(b))


def clip_path(P, b):
    return os.path.join(beat_dir(P, b), safe_id(b) + ".mp4")


def covers(b):
    """Phase 1 renders an OPAQUE clip: the beat must cover the speaker ("full": true, or a `scene` with a background)."""
    if b.get("behind"):
        return False
    return bool(b.get("full")) or (b.get("type") == "scene" and b.get("bg", "gradient") != "none")


def problem(P, b):
    """Why this beat cannot be an AE scene at all ('' = it can)."""
    if not b.get("id"):
        return 'an "ae" beat needs an "id" (its files are keyed by it)'
    if b.get("type") not in ("custom", "scene"):
        return '"ae" works on custom / scene beats'
    if not covers(b):
        return 'the AE clip is opaque (phase 1): the beat needs "full": true and no "behind"'
    ref = scene_ref(b)
    if not ref or not os.path.exists(resolve(str(ref), P["root"])):
        return f"scene file missing: {ref}"
    return ""


def _stat(p):
    try:
        st = os.stat(p)
        return f"{st.st_size}-{int(st.st_mtime)}"
    except OSError:
        return "missing"


def brand_path(P, plan):
    return resolve(plan.get("brand", "03_plan/brand.json"), P["root"])


def scene_sig(P, plan, b, d):
    """One line that changes whenever the picture would: the scene file, the kit, the brand file, the frame count and every picture
    the scene names (size + mtime). The same function is used by build.py to decide whether the clip may go into the page."""
    sp = resolve(str(scene_ref(b)), P["root"])
    with open(sp, encoding="utf-8-sig") as f:
        src = f.read()
    with open(KIT, encoding="utf-8-sig") as f:
        kit = f.read()
    h = hashlib.sha1()
    for part in (GEN, src, kit, str(frames_of(d)), f"{W}x{H}@{FPS}"):
        h.update(part.encode("utf-8"))
        h.update(b"\0")
    bp = brand_path(P, plan)
    if os.path.exists(bp):
        with open(bp, "rb") as f:
            h.update(f.read())
    for m in sorted(set(MEDIA_RE.findall(src))):
        p = m if os.path.isabs(m) else os.path.join(P["root"], m)
        h.update(f"{m}={_stat(p)}".encode("utf-8"))
    return h.hexdigest()


def clip_state(P, plan, b, d):
    """('fresh' | 'stale' | 'missing' | 'blocked', why). blocked = the beat cannot be an AE scene as written."""
    why = problem(P, b)
    if why:
        return "blocked", why
    cp = clip_path(P, b)
    if not os.path.exists(cp):
        return "missing", "no clip yet"
    sigp = cp[:-4] + ".sig"
    if not os.path.exists(sigp):
        return "stale", "no signature"
    with open(sigp, encoding="utf-8") as f:
        ok = f.read().strip() == scene_sig(P, plan, b, d)
    return ("fresh", "") if ok else ("stale", "the scene, the kit, the brand, a picture or the beat's length changed")


def pending(P):
    """AE beats the preview / final cannot render yet: [(bid, id, t, d, why)]. why = missing / stale / blocked (run ae_scene.py)
    or 'rebuild' (the clip is fresh but the page was built without it: run build.py). [] = all good (or no AE beat)."""
    rp = os.path.join(P["build"], "plan_resolved.json")
    idx = os.path.join(P["build"], "hf", "index.html")
    if not os.path.exists(rp):
        return []
    plan = load(rp)
    page = ""
    if os.path.exists(idx):
        with open(idx, encoding="utf-8", errors="replace") as f:
            page = f.read()
    out = []
    for bid, b, t, d in ae_beats(plan):
        st, _ = clip_state(P, plan, b, d)
        if st != "fresh":
            out.append((bid, str(b.get("id")), t, d, st))
        elif f'data-ae="{safe_id(b)}"' not in page:
            out.append((bid, str(b.get("id")), t, d, "rebuild"))
    return out


def pending_text(rows):
    why = {"missing": "no AE clip yet", "stale": "the AE clip was made for another version of the scene", "blocked": "not a valid AE beat",
           "rebuild": "AE clip ready, page built before it"}
    return "; ".join(f"{bid} ({i}) {t:.2f}s +{d:.2f}s: {why.get(w, w)}" for bid, i, t, d, w in rows)


# ---------------------------------------------------------------- the generated script
def _fonts(brand):
    out = {}
    for role, f in (brand.get("fonts") or {}).items():
        if isinstance(f, dict) and f.get("family"):
            ws = [int(x.get("weight", 400)) for x in f.get("faces", []) if isinstance(x, dict)]
            out[role] = {"family": f["family"], "weight": max(ws) if ws else 800, "weights": sorted(set(ws))}
    return out


def write_jsx(P, plan, b, d):
    """05_build/ae/<id>/scene.jsx = AE_CTX + the kit + AE.run(the beat's scene). UTF-8 WITH BOM (ExtendScript reads a file without
    one in the system code page and Arabic turns into garbage)."""
    bd = beat_dir(P, b)
    os.makedirs(bd, exist_ok=True)
    bp = brand_path(P, plan)
    brand = load(bp) if os.path.exists(bp) else {}
    fr = frames_of(d)
    ctx = {"id": safe_id(b), "W": W, "H": H, "FPS": FPS, "frames": fr, "DUR": round(fr / FPS, 4), "kit": GEN,
           "root": P["root"].replace("\\", "/"), "out": bd.replace("\\", "/"),
           "colors": {k: v for k, v in (brand.get("colors") or {}).items() if isinstance(v, str)},
           "fonts": _fonts(brand), "fallbackFont": FALLBACK_FONT, "brand": brand.get("name", "")}
    with open(resolve(str(scene_ref(b)), P["root"]), encoding="utf-8-sig") as f:
        scene = f.read()
    with open(KIT, encoding="utf-8-sig") as f:
        kit = f.read()
    text = ("// GENERATED by scripts/ae_scene.py (do not edit: edit " + str(scene_ref(b)) + " or templates/ae/kit.jsx)\n"
            "var AE_CTX = " + json.dumps(ctx, ensure_ascii=False) + ";\n" + kit + "\nAE.run(function (comp) {\n" + scene + "\n});\n")
    out = os.path.join(bd, "scene.jsx")
    with open(out, "w", encoding="utf-8-sig", newline="\n") as f:
        f.write(text)
    return out


def read_log(aepx):
    """The kit's log rows (folder names `LOG nnn text` in the saved .aepx)."""
    try:
        with open(aepx, encoding="utf-8", errors="replace") as f:
            t = f.read()
    except OSError:
        return []
    rows = sorted(set(re.findall(r"LOG (\d{3}) ([^<\"]*)", t)))
    return [r[1].strip() for r in rows]


# ---------------------------------------------------------------- driving After Effects (Windows)
def find_ae():
    from mogrt import find_ae as _f
    exe = _f()
    if not exe:
        return None
    d = os.path.dirname(exe)
    com, rnd = os.path.join(d, "AfterFX.com"), os.path.join(d, "aerender.exe")
    return (exe, com, rnd) if os.path.exists(com) and os.path.exists(rnd) else None


def ae_pids():
    """After Effects instances a person (or this tool) opened. Not the windowless ones Premiere's Dynamic Link starts
    (`AfterFX.exe -m`, child of dynamiclinkmanager.exe): they serve AE comps to Premiere and are no one's project (patch 186)."""
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq AfterFX.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True)
    pids = [int(m) for m in re.findall(r'"AfterFX\.exe","(\d+)"', r.stdout or "")]
    if not pids:
        return pids
    try:
        q = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "Get-CimInstance Win32_Process -Filter \"Name='AfterFX.exe'\" | ForEach-Object { \"$($_.ProcessId)|$($_.CommandLine)\" }"],
                           capture_output=True, text=True, timeout=20)
        dl = {int(x.split("|", 1)[0]) for x in (q.stdout or "").splitlines()
              if "|" in x and re.search(r"(^|\s)-m(\s|$)", x.split("|", 1)[1])}
        return [p for p in pids if p not in dl]
    except Exception:  # noqa: BLE001
        return pids


def _has_window(pid, handles=False):
    """True once the process shows the After Effects main window (its handles with handles=True)."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _l):
        p = wintypes.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and u.IsWindowVisible(h):
            buf = ctypes.create_unicode_buffer(128)
            u.GetClassNameW(h, buf, 128)
            if buf.value.startswith("AE_CApplication"):
                found.append(h)
        return True
    u.EnumWindows(cb, 0)
    return found if handles else bool(found)


class AE:
    """One After Effects instance that THIS process started. Nothing is ever sent to another one."""

    def __init__(self, exe, com):
        self.exe, self.com, self.proc = exe, com, None

    def ours(self):
        """True while the only AfterFX.exe on the machine is the one we started."""
        return self.proc is not None and self.proc.poll() is None and ae_pids() == [self.proc.pid]

    def start(self):
        if ae_pids():
            return "ae_busy"
        t0 = time.time()
        # no inherited pipes: an AE left open (ae_text.py) must not hold the app job's output open
        self.proc = subprocess.Popen([self.exe], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while time.time() - t0 < START_TIMEOUT:
            if self.proc.poll() is not None:      # it handed over to another instance, or it died
                return "ae_busy" if ae_pids() else "ae_exited"
            if _has_window(self.proc.pid):
                break
            time.sleep(1)
        else:
            return "stuck"
        if not self.ours():
            return "ae_busy"
        time.sleep(4)      # the window is up a little before scripts are accepted
        print(f"  After Effects started (pid {self.proc.pid}, {time.time() - t0:.0f} s)")
        return ""

    def send(self, jsx, log):
        """Run one generated script in our instance; '' when its log came back, else why not."""
        for k in range(SEND_TRIES):
            if not self.ours():
                return "ae_busy"      # the user opened / closed After Effects meanwhile: stop, send nothing
            t0 = time.time()
            try:
                subprocess.run([self.com, "-r", jsx], capture_output=True, text=True, timeout=90)
            except subprocess.TimeoutExpired:
                return "send_timeout"
            while time.time() - t0 < SEND_WAIT:
                if os.path.exists(log) and os.path.getmtime(log) >= t0 - 1:
                    time.sleep(1.0)      # the save is two files: let the second one finish
                    return ""
                time.sleep(0.5)
            print(f"  no log after {SEND_WAIT} s (try {k + 1} of {SEND_TRIES}), sending again")
        return "no_log"

    def stop(self):
        """End the instance we started (and only that pid). Its project is already closed by the kit."""
        if self.proc is not None and self.proc.poll() is None:
            # 2026-11-25: a normal close first. A forced end leaves After Effects' crash flag, so the NEXT start opens on the
            # «Crash Repair Options» box, the main window never shows and the run comes back "stuck" (Client F نسخة 1, 22:24)
            try:
                import ctypes
                for h in _has_window(self.proc.pid, handles=True):
                    ctypes.windll.user32.PostMessageW(h, 0x0010, 0, 0)      # WM_CLOSE
                self.proc.wait(timeout=25)
            except Exception:  # noqa: BLE001  (no window, a save prompt, or still closing: end it below)
                pass
        if self.proc is not None and self.proc.poll() is None:
            subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], capture_output=True, text=True)
            try:
                self.proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                pass
        self.proc = None


def aerender(rnd, aep, out_base, frames, extra=None, log=None):
    """Render comp `scene`. Returns (file, template, seconds) or (None, why, seconds)."""
    budget = max(420, frames * 8)
    t0, last = time.time(), "no output module template worked"
    for tpl, ext in OM_TEMPLATES:
        out = f"{out_base}.{ext}"
        if os.path.exists(out):
            os.remove(out)       # our own intermediate from the last run
        cmd = [rnd, "-project", aep, "-comp", "scene", "-RStemplate", "Best Settings", "-OMtemplate", tpl, "-output", out,
               "-v", "ERRORS_AND_PROGRESS"] + (extra or [])
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=budget, errors="replace")
        except subprocess.TimeoutExpired:
            return None, f"render over its {budget} s budget", time.time() - t0
        txt = (r.stdout or "") + (r.stderr or "")
        if log:
            with open(log, "a", encoding="utf-8") as f:
                f.write(f"--- {tpl}\n{txt}\n")
        if r.returncode == 0 and os.path.exists(out) and os.path.getsize(out) > 1000:
            return out, tpl, time.time() - t0
        last = next((l.strip() for l in txt.splitlines() if "error" in l.lower()), f"aerender exit {r.returncode}")[:200]
    return None, last, time.time() - t0


def to_page_clip(raw, dst, frames):
    """1080x1920, 30 fps, a keyframe per second (the format build.py gives every B-roll: HyperFrames seeks it cleanly)."""
    fit = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS}"
    tmp = dst + ".tmp.mp4"
    r = subprocess.run([need("ffmpeg"), "-v", "error", "-y", "-i", raw, "-an", "-vf", fit, "-frames:v", str(frames), *video_encoder(),
                        "-g", str(FPS), "-keyint_min", str(FPS), "-pix_fmt", "yuv420p", "-movflags", "+faststart", tmp],
                       capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(tmp):
        return f"ffmpeg: {(r.stderr or '').strip()[:200]}"
    try:
        r = subprocess.run([need("ffprobe"), "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                            "stream=width,height,nb_read_packets", "-of", "csv=p=0", tmp], capture_output=True, text=True)
        w_, h_, n = (int(x) for x in r.stdout.strip().split(",")[:3])
        if (w_, h_) != (W, H) or abs(n - frames) > 1:
            return f"clip is {w_}x{h_}, {n} frames (wanted {W}x{H}, {frames})"
    except Exception as e:      # noqa: BLE001
        return f"cannot read the clip: {e}"
    os.replace(tmp, dst)
    return ""


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("project")
    ap.add_argument("--only", default=None, help='one beat by its "id"')
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--frames", type=int, default=0, metavar="N", help="look check: every Nth frame as jpg, no clip")
    a = ap.parse_args()
    P = proj_paths(a.project)
    rp = os.path.join(P["build"], "plan_resolved.json")
    if not os.path.exists(rp):
        die("run build.py first (ae_scene.py reads the beat's real length from 05_build/plan_resolved.json)")
    plan = load(rp)
    beats = [x for x in ae_beats(plan) if not a.only or str(x[1].get("id")) == a.only]
    if not beats:
        print('no beat with "ae"' + (f' and "id": "{a.only}"' if a.only else "") + " in the plan")
        return 0
    status_p = os.path.join(P["build"], "ae_status.json")
    rows, todo = [], []
    for bid, b, t, d in beats:
        st, why = clip_state(P, plan, b, d)
        row = {"bid": bid, "id": str(b.get("id")), "t": t, "dur": d, "frames": frames_of(d), "state": st, "why": why}
        rows.append(row)
        if st != "blocked" and (st != "fresh" or a.force or a.frames):
            todo.append((row, b, d))

    def report():
        print("\n# AE SCENES (patch 155)")
        for r in rows:
            print(f"{r['t']:6.2f} +{r['dur']:4.2f}s  {r['bid']} {r['id']:8s} {r['frames']:4d} fr  {r['state']:8s} {r.get('why', '')}"
                  + (f"  render {r['render_s']:.0f} s" if r.get("render_s") else ""))
        if not a.status and not a.dry and not a.frames:
            save({"rows": rows, "at": time.strftime("%Y-%m-%d %H:%M:%S")}, status_p)
        bad = [r for r in rows if r["state"] != "fresh"]
        if bad and not (a.dry or a.frames):
            print("! " + str(len(bad)) + " AE beat(s) without a fresh clip: the page shows their fallback html, the preview / final refuse")
        return 1 if bad else 0

    if a.status or not todo:
        return report()
    for row, b, d in todo:
        row["jsx"] = write_jsx(P, plan, b, d)
    if a.dry:
        for row, _, _ in todo:
            print(f"  {row['id']}: {row['jsx']}")
        return report()
    tools = find_ae()
    if not tools:
        for row, _, _ in todo:
            row.update(state="no_ae", why="After Effects (AfterFX.exe + AfterFX.com + aerender.exe) not found")
        return report()
    exe, com, rnd = tools
    ae = AE(exe, com)
    err = ae.start()
    if err:
        msg = {"ae_busy": "After Effects is open: close it and run again (nothing is ever sent into an After Effects this script did not start)",
               "stuck": f"the After Effects window did not appear in {START_TIMEOUT} s (a sign-in / update / recovery window? open it once by hand)",
               "ae_exited": "After Effects closed right after starting"}.get(err, err)
        ae.stop()
        for row, _, _ in todo:
            row.update(state=err, why=msg)
        return report()
    built = []
    try:
        for row, b, d in todo:
            bd = beat_dir(P, b)
            log = os.path.join(bd, "scene_log.aepx")
            t0 = time.time()
            err = ae.send(row["jsx"], log)
            if err:
                row.update(state=err, why={"ae_busy": "another After Effects appeared: stopped, nothing more sent",
                                           "no_log": "the script did not report back (see scene.jsx)"}.get(err, err))
                if err == "ae_busy":
                    break
                continue
            lines = read_log(log)
            with open(os.path.join(bd, "scene_log.txt"), "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
            errs = [l for l in lines if l.startswith(("ERROR", "SAVE ERROR"))]
            warns = [l for l in lines if l.startswith(("WARN", "FONT FALLBACK"))]
            for l in warns:
                print(f"  {row['id']}: {l}")
            if errs or not any("ok=true" in l for l in lines):
                row.update(state="script_error", why=(errs[0] if errs else "the scene did not finish")[:220])
                continue
            row["build_s"] = round(time.time() - t0, 1)
            row["warnings"] = warns
            built.append((row, b, d, bd))
    finally:
        ae.stop()      # aerender does not need the window; our instance is ended before the render
    for row, b, d, bd in built:
        aep = os.path.join(bd, "scene.aep")
        rlog = os.path.join(bd, "aerender.log")
        if os.path.exists(rlog):
            os.remove(rlog)
        fr = frames_of(d)
        if a.frames:
            look = os.path.join(bd, "look")
            os.makedirs(look, exist_ok=True)
            cmd = [rnd, "-project", aep, "-comp", "scene", "-s", "0", "-e", str(fr - 1), "-i", str(max(1, a.frames)),
                   "-RStemplate", "Best Settings", "-OMtemplate", "TIFF Sequence with Alpha", "-output", os.path.join(look, "f_[#####].tif"),
                   "-v", "ERRORS"]
            t0 = time.time()
            r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
            tifs = sorted(x for x in os.listdir(look) if x.endswith(".tif"))
            for k, x in enumerate(tifs):
                subprocess.run([need("ffmpeg"), "-v", "error", "-y", "-i", os.path.join(look, x), "-q:v", "3",
                                os.path.join(look, f"f{k * max(1, a.frames):04d}.jpg")], capture_output=True)
                os.remove(os.path.join(look, x))
            row.update(state="look", why=f"{len(tifs)} frames in {look} ({time.time() - t0:.0f} s, aerender exit {r.returncode})")
            continue
        raw, tpl, secs = aerender(rnd, aep, os.path.join(bd, "raw"), fr, log=rlog)
        row["render_s"] = round(secs, 1)
        if not raw:
            row.update(state="render_failed", why=tpl)
            continue
        cp = clip_path(P, b)
        err = to_page_clip(raw, cp, fr)
        if err:
            row.update(state="render_failed", why=err)
            continue
        with open(cp[:-4] + ".sig", "w", encoding="utf-8") as f:
            f.write(scene_sig(P, plan, b, d))
        os.remove(raw)       # the intermediate; the page clip and the .aep stay
        row.update(state="fresh", why=f"rendered ({tpl})")
    rc = report()
    if any(r["state"] == "fresh" for r in rows):
        print("next: python build.py <project> again (the fresh clips go into their beats)")
    return rc


if __name__ == "__main__":
    sys.exit(main())
