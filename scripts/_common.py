"""Shared helpers for the Locanda Reel Editor scripts (Windows / macOS / Linux)."""
import json
import os
import re
import shutil
import subprocess
import sys

# Windows 11 opens a Terminal window for every child console process that has no console to inherit (3 parallel snapshot runs = 3 windows):
# every Popen/run from the scripts gets CREATE_NO_WINDOW unless the caller passed its own flags
if os.name == "nt" and not getattr(subprocess.Popen, "_locanda_nowin", False):
    _P = subprocess.Popen

    class _NoWinPopen(_P):
        _locanda_nowin = True

        def __init__(self, *a, **k):
            if not k.get("creationflags"):
                k["creationflags"] = subprocess.CREATE_NO_WINDOW
                # a CREATE_NO_WINDOW child has no console, so an INHERITED stdout/stderr went nowhere: every step of build_all / finish /
                # qa_fix / analyze lost its whole report (WARNINGS, SAFE MARGINS, CAPTION SYNC) and the logs held only the step names.
                # Hand the child our own handles explicitly instead.
                for name, std in (("stdout", sys.stdout), ("stderr", sys.stderr)):
                    if k.get(name) is None:
                        try:
                            std.flush()
                            std.fileno()
                            k[name] = std
                        except (AttributeError, OSError, ValueError):
                            pass
            # text output decoded as UTF-8 everywhere: the Windows default (cp1252) crashed on ffmpeg lines that quote an Arabic path
            # (review.py died before metrics.json on فاطمة IMG_1515, so the critic step could not run)
            if (k.get("text") or k.get("universal_newlines")) and not k.get("encoding"):
                k["encoding"] = "utf-8"
                k.setdefault("errors", "replace")
            super().__init__(*a, **k)

    subprocess.Popen = _NoWinPopen

# Arabic prints crash the Windows console (cp1252) without this; every script imports _common.
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ.setdefault("PYTHONIOENCODING", "utf-8")       # child python processes
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")


def _model_cache():
    """Whisper models live outside C: (memory/workspace.json "hf_cache"); used only when the env var is not set and the folder exists."""
    try:
        cfg = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "memory", "workspace.json")
        c = json.load(open(cfg, encoding="utf-8")).get("hf_cache", "")
        if c and os.path.isdir(c):
            os.environ.setdefault("HF_HUB_CACHE", c)
    except Exception:
        pass


_model_cache()


def add_cuda_dlls():
    """Windows: pip's nvidia-cublas-cu12 / nvidia-cudnn-cu12 put their DLLs in site-packages/nvidia/*/bin,
    which is not on the DLL search path, so ctranslate2 fails with 'cublas64_12.dll not found'."""
    if os.name != "nt":
        return
    try:
        import nvidia
    except ImportError:
        return
    for root in nvidia.__path__:
        for pkg in os.listdir(root):
            b = os.path.join(root, pkg, "bin")
            if not os.path.isdir(b) or b in _DLL_DIRS:
                continue
            # 2026-11-22: ALWAYS register the folder in THIS process. The app's server had already put these folders on PATH
            # (it calls this too), the analysis inherited that PATH, the old "not in PATH" test skipped add_dll_directory, the
            # cuBLAS load test failed and whisper ran on the CPU (and started downloading turbo) on Ziad's RTX 3060.
            _DLL_DIRS.add(b)
            os.add_dll_directory(b)
            if b not in os.environ.get("PATH", ""):
                os.environ["PATH"] = b + os.pathsep + os.environ.get("PATH", "")


_DLL_DIRS = set()


SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


HF_VERSION = "0.8.114"   # patch 132 (ENG-10): the exact tested HyperFrames; render.py relies on its internals (GPU probe env, the
                         # hang killer, the vendored .bak_gpuprobe fix). An upgrade is its own tested patch, never a silent @latest.


def hf_cmd():
    """HyperFrames CLI: a local copy in vendor/hyperframes (the offline laptop kit) wins; else npx hyperframes@HF_VERSION (pinned)."""
    local = os.path.join(SKILL_DIR, "vendor", "hyperframes", "node_modules", ".bin", "hyperframes.cmd" if os.name == "nt" else "hyperframes")
    if os.path.exists(local):
        return [local]
    npx = shutil.which("npx") or shutil.which("npx.cmd")
    if not npx:
        die("Node.js 22+ not found (npx). See references/tools-setup.md")
    return [npx, "--yes", f"hyperframes@{HF_VERSION}"]
W, H, FPS = 1080, 1920, 30
VOICE_LUFS = -14.0   # voice is normalised to the delivery target in prep
VOICE_TP = -1.5


def die(msg):
    sys.exit(f"ERROR: {msg}")


def need(tool):
    p = shutil.which(tool)
    if not p:
        die(f"{tool} not found on PATH. Run: python scripts/doctor.py")
    return p


def run(cmd, capture=False, check=True):
    r = subprocess.run(cmd, capture_output=capture, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        tail = (r.stderr or "")[-1500:] if capture else ""
        die(f"command failed ({r.returncode}): {' '.join(map(str, cmd[:6]))} ...\n{tail}")
    return r


_ENC = None


def video_encoder():
    """NVIDIA NVENC when the card supports it, otherwise libx264."""
    global _ENC
    if _ENC is not None:
        return _ENC
    enc = ["-c:v", "libx264", "-crf", "17", "-preset", "fast"]
    if os.environ.get("REEL_NO_GPU") != "1":
        # NVIDIA (NVENC), then AMD (AMF), then Intel (QSV): the first one that really encodes on this PC
        for name, args in (("h264_nvenc", ["-preset", "p5", "-rc", "vbr", "-cq", "19", "-b:v", "16M"]),
                           ("h264_amf", ["-quality", "quality", "-rc", "vbr_peak", "-b:v", "16M", "-maxrate", "24M"]),
                           ("h264_qsv", ["-preset", "medium", "-global_quality", "20"])):
            r = subprocess.run([need("ffmpeg"), "-hide_banner", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.2",
                                "-c:v", name, "-f", "null", "-"], capture_output=True, text=True)
            if r.returncode == 0:
                enc = ["-c:v", name, *args]
                break
    _ENC = enc
    return enc


def probe(path):
    r = run([need("ffprobe"), "-v", "error", "-show_entries",
             "stream=codec_type,width,height,r_frame_rate:stream_side_data=rotation:format=duration",
             "-of", "json", path], capture=True)
    return json.loads(r.stdout)


def duration(path):
    return float(probe(path)["format"]["duration"])


def video_fps(path):
    """The source frame rate of a video's first stream (avg_frame_rate, else r_frame_rate), or None (an image / unreadable).
    Patch 131: the build retimes 24 / 25 fps clips to a speed whose frames land 1:1 on the 30 fps grid; prep warns on a 24 / 25 fps
    talking head."""
    try:
        r = run([need("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate,r_frame_rate",
                 "-of", "json", path], capture=True, check=False)
        st = (json.loads(r.stdout or "{}").get("streams") or [{}])[0]
    except Exception:
        return None
    for k in ("avg_frame_rate", "r_frame_rate"):
        try:
            n, _, dd = str(st.get(k, "0/0")).partition("/")
            f = float(n) / float(dd or 1)
            if 1 <= f <= 240:
                return f
        except (ValueError, ZeroDivisionError):
            pass
    return None


def loudness(path):
    """Integrated loudness (LUFS) and true peak (dBTP) via ebur128."""
    r = run([need("ffmpeg"), "-hide_banner", "-nostats", "-i", path, "-af", "ebur128=peak=true",
             "-f", "null", "-"], capture=True, check=False)
    txt = r.stderr
    i = re.findall(r"I:\s+(-?[\d.]+) LUFS", txt)
    tp = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", txt)
    return (float(i[-1]) if i else None, float(tp[-1]) if tp else None)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# Patch 159: the app's port. Another local program can sit on 8765 (the "Claude Accounts" switcher did, 2026-11-14 and again 2026-11-15):
# the app then thought it was already running and opened its window on that program. Now the app checks WHO answers, moves to the next
# free port when it is someone else, and writes the port it really serves on to this file so the scripts find it.
APP_PORT = 8765
APP_PORT_F = os.path.join(os.path.expanduser("~"), ".locanda", "app_port")


def port_owner(port, timeout=0.6):
    """Who answers on 127.0.0.1:<port>? "locanda" (this app), "other" (another program answered) or "none" (no answer / too slow)."""
    import urllib.error
    import urllib.request
    try:
        raw = urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=timeout).read()
    except urllib.error.HTTPError:
        return "other"          # it speaks HTTP but has no /api/ping like ours
    except Exception:  # noqa: BLE001  (refused, timed out, not HTTP)
        return "none"
    try:
        d = json.loads(raw.decode("utf-8", "replace") or "{}")
    except ValueError:
        return "other"
    # "stale" is in every app version's ping since patch 102c; "app" since patch 159
    return "locanda" if isinstance(d, dict) and (d.get("app") == "locanda-reels" or "stale" in d) else "other"


def app_port():
    """The port the running app serves on: LOCANDA_APP_PORT (set for the app's own chat), else the file the app wrote at start, else 8765."""
    v = os.environ.get("LOCANDA_APP_PORT", "")
    if not v:
        try:
            with open(APP_PORT_F, encoding="utf-8") as f:
                v = f.read().strip()
        except OSError:
            v = ""
    try:
        return int(v)
    except ValueError:
        return APP_PORT


def atomic_write(path, text):
    """Write a text file so a reader never sees half of it and a crash never leaves it truncated (approvals.json, notes, edits.md
    are read by the app every few seconds): write a temp file next to it, then replace. Windows refuses the replace while another
    process has the file open, so retry for ~2 s."""
    import threading
    import time
    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    for _ in range(40):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.05)
    try:
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def save(obj, path):
    atomic_write(path, json.dumps(obj, ensure_ascii=False, indent=1))


def proj_paths(p):
    p = os.path.abspath(p)
    return {
        "root": p,
        "raw": os.path.join(p, "01_raw"),
        "analysis": os.path.join(p, "02_analysis"),
        "plan": os.path.join(p, "03_plan"),
        "assets": os.path.join(p, "04_assets"),
        "build": os.path.join(p, "05_build"),
        "out": os.path.join(p, "06_render"),
    }


# ---- colour: iPhone HDR (HLG / PQ) footage must become SDR bt709 once, in prep, and every derived file must say so ----
HDR_TRANSFERS = ("arib-std-b67", "smpte2084")
HDR_TO_SDR = ("zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,"
              "zscale=t=bt709:m=bt709:r=tv,format=yuv420p")                       # same chain as prep.py
SDR_OUT_FLAGS = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-bsf:v",
                 "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1"]


def color_tags(path):
    """pix_fmt / colour tags of the first video stream ({} when unreadable)."""
    r = subprocess.run([need("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=pix_fmt,color_space,color_transfer,color_primaries,color_range", "-of", "json", path],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        return (json.loads(r.stdout).get("streams") or [{}])[0]
    except (ValueError, IndexError):
        return {}


def is_hdr_pixels(tags):
    """Really HDR pixels (HLG/PQ transfer on 10-bit or bt2020 matrix). An 8-bit bt709 file that merely CARRIES an HLG tag is
    SDR pixels with wrong labels: that needs a tag fix (color_check.py --fix), not a second tone-map."""
    return tags.get("color_transfer") in HDR_TRANSFERS and ("10" in (tags.get("pix_fmt") or "") or (tags.get("color_space") or "").startswith("bt2020"))


def hdr_to_sdr_filter(path):
    """The tone-map filter to put in front of any still/preview taken from an HDR file, else ''."""
    return HDR_TO_SDR if is_hdr_pixels(color_tags(path)) else ""


def hash01(*key):
    """Deterministic 0..1 from a key: the same reel always builds the same numbers (renders and the Premiere export match)."""
    import hashlib
    return int(hashlib.md5(repr(key).encode("utf-8")).hexdigest()[:8], 16) / 0xFFFFFFFF


def seam_scales(n_seams, snap=1.1, vary=True, seed=0, keys=None):
    """A-roll scale after each jump cut (one value per seam; the first take is 1.0).

    The old rule (1.0 / snap / 1.0 / snap ... at the same snap every cut) is a metronome a viewer feels as 'auto-edited'.
    An editor works with three framings, wide / medium / tight, and picks the next one: every cut still changes the framing
    (so the jump cut reads as intentional), sometimes it steps in twice (wide -> medium -> tight), and it comes back to wide
    at least every third cut. vary=False keeps the old alternation (style or reel.json "zoom": {"vary": false})."""
    snap = float(snap)
    if not vary or snap <= 1.0:
        out, cur = [], 1.0
        for _ in range(n_seams):
            cur = snap if cur == 1.0 else 1.0
            out.append(cur)
        return out
    tight = round(min(1.18, snap + max(0.04, (snap - 1.0) * 0.5)), 3)
    wide, med = 1.0, round(snap, 3)
    out, cur, since_wide = [], wide, 0
    for i in range(n_seams):
        # patch 165: keys = the source frame of the take after each seam (cuts.json "seed": "take"): a trim elsewhere no longer
        # re-rolls this cut's framing (the old key, the seam index, shifted every later cut when a take was added / removed)
        r = hash01("seam", seed, keys[i]) if keys and i < len(keys) else hash01("seam", seed, i)
        if cur == wide:
            nxt = med if r < 0.6 else tight
        elif cur == med:
            nxt = wide if r < 0.55 or since_wide >= 2 else tight
        else:
            nxt = wide if r < 0.75 or since_wide >= 2 else med
        since_wide = 0 if nxt == wide else since_wide + 1
        cur = nxt
        out.append(cur)
    return out


# ---- team (patch 166): files that several PCs would write -> one file per PC ----------------------------------------------------
def machine_id():
    """A short stable id for this PC (~/.locanda/machine_id): per-PC file names, the chat session's owner."""
    f = os.path.join(os.path.expanduser("~"), ".locanda", "machine_id")
    try:
        v = open(f, encoding="utf-8").read().strip()
        if re.fullmatch(r"[a-f0-9]{8}", v):
            return v
    except OSError:
        pass
    import secrets
    v = secrets.token_hex(4)
    try:
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, "w", encoding="utf-8") as fh:
            fh.write(v)
    except OSError:
        pass
    return v


def owner_pc():
    return os.path.exists(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", ".owner"))


def learn_files(client_dir):
    """(feedback log, digest state) of THIS PC in <client>/_learn. Locanda's PC keeps the old names; every other PC writes its own
    pair (feedback.<id>.jsonl / state.<id>.json), so two editors on one client never write the same file (sync conflicts)."""
    d = os.path.join(client_dir, "_learn")
    if owner_pc():
        return os.path.join(d, "feedback.jsonl"), os.path.join(d, "state.json")
    m = machine_id()
    return os.path.join(d, f"feedback.{m}.jsonl"), os.path.join(d, f"state.{m}.json")