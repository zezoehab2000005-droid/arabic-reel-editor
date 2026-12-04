#!/usr/bin/env python3
"""«قبل ما تبدأ»: is everything the app needs on this PC? (patch 181, 2026-11-22)

    python health.py [--model large-v3]          -> JSON list of checks
    python health.py fix <id>                    -> runs that check's fix (prints its progress), exit 0 = fixed

Why: an editor (Ahmed Said) started working with cuBLAS missing and the whisper model half downloaded: the analysis hung, the voice
notes hung, and nobody knew why. Ziad: before anyone works, the app checks itself; anything missing is installed / downloaded from
here, and work does not start until every REQUIRED item is there.

Each check: {"id", "label", "required", "ok", "detail", "fix": "auto" | "model" | "manual" | None, "how"}.
The app runs this in a separate process (a fresh import state after a pip install) and caches the answer.
"""
import glob
import importlib.util
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
sys.path.insert(0, HERE)
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PKGS = (("faster_whisper", "faster-whisper"), ("cv2", "opencv-python"), ("numpy", "numpy"), ("PIL", "pillow"),
        ("webview", "pywebview"), ("playwright", "playwright"))
GPU_LOCK = os.path.join(SKILL, "_setup", "requirements-gpu-lock.txt")
REQS = os.path.join(SKILL, "_setup", "requirements.txt")
HF_ZIP = os.path.join(SKILL, "_setup", "vendor-hyperframes.zip")
HF_DIR = os.path.join(SKILL, "vendor", "hyperframes")
WINGET = ["--exact", "--accept-package-agreements", "--accept-source-agreements", "--silent", "--disable-interactivity"]


def refresh_path():
    """winget / pip change PATH in the registry: read it again (a running app keeps the PATH it started with)."""
    if os.name != "nt":
        return
    import winreg
    parts = []
    for hive, key in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                      (winreg.HKEY_CURRENT_USER, "Environment")):
        try:
            with winreg.OpenKey(hive, key) as k:
                parts.append(os.path.expandvars(winreg.QueryValueEx(k, "Path")[0]))
        except OSError:
            pass
    have = os.environ.get("PATH", "").split(os.pathsep)
    add = [p for p in os.pathsep.join(parts).split(os.pathsep) if p and p not in have]
    if add:
        os.environ["PATH"] = os.pathsep.join(have + add)


def run(cmd, t=20):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=t, creationflags=NOWIN)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:  # noqa: BLE001
        return 1, str(e)


def which(x):
    return shutil.which(x) or shutil.which(x + ".exe") or shutil.which(x + ".cmd")


def nvidia():
    smi = which("nvidia-smi") or (r"C:\Windows\System32\nvidia-smi.exe" if os.path.exists(r"C:\Windows\System32\nvidia-smi.exe") else None)
    if not smi:
        return None
    rc, out = run([smi, "--query-gpu=name,driver_version", "--format=csv,noheader"])
    try:
        name, drv = [x.strip() for x in out.strip().splitlines()[0].split(",")[:2]]
        return name, drv
    except Exception:  # noqa: BLE001
        return ("NVIDIA", "?")


def chosen_model(arg=None):
    if arg:
        return arg
    try:
        st = json.load(open(os.environ.get("LOCANDA_SETTINGS_FILE") or os.path.join(SKILL, "memory", "app_settings.json"), encoding="utf-8"))
        if st.get("whisper_model"):
            return st["whisper_model"]
    except (OSError, ValueError):
        pass
    return None


def checks(model=None):
    refresh_path()
    out = []

    def add(id_, label, required, ok, detail="", fix=None, how=""):
        out.append({"id": id_, "label": label, "required": required, "ok": bool(ok), "detail": detail, "fix": None if ok else fix,
                    "how": "" if ok else how})

    # 1. Python packages
    miss = [pip for mod, pip in PKGS if importlib.util.find_spec(mod) is None]
    add("pkgs", "مكتبات بايثون", True, not miss, "ناقص: " + ", ".join(miss) if miss else f"Python {sys.version.split()[0]}",
        "auto", "بيسطّبهم بـ pip (محتاج نت)")
    # 2. ffmpeg
    ff = bool(which("ffmpeg") and which("ffprobe"))
    add("ffmpeg", "ffmpeg (قص وريندر الفيديو)", True, ff, "" if ff else "مش لاقي ffmpeg / ffprobe", "auto", "بيسطّبه بـ winget")
    # 3. node
    nv = run([which("node") or "node", "-v"])[1].strip() if which("node") else ""
    try:
        nok = nv.startswith("v") and int(nv[1:].split(".")[0]) >= 22
    except ValueError:
        nok = False
    add("node", "Node.js 22+ (محرك الموشن)", True, nok, nv or "مش متسطّب", "auto", "بيسطّب Node LTS بـ winget")
    # 4. HyperFrames engine
    hf = os.path.exists(os.path.join(HF_DIR, "node_modules", ".bin", "hyperframes.cmd")) or \
        os.path.exists(os.path.join(HF_DIR, "node_modules", "hyperframes", "package.json"))
    add("hyperframes", "محرك الريندر (HyperFrames)", True, hf, "" if hf else "vendor\\hyperframes ناقص",
        "auto" if os.path.exists(HF_ZIP) else "manual", "بيفك _setup\\vendor-hyperframes.zip" if os.path.exists(HF_ZIP) else "شغّل _setup\\SETUP_LAPTOP.bat")
    # 5. the NVIDIA card (only on a PC that has one)
    card = nvidia()
    gpu_ok = False
    if card:
        n, why = 0, ""
        try:
            import ctranslate2
            try:
                from _common import add_cuda_dlls
                add_cuda_dlls()
            except Exception:  # noqa: BLE001
                pass
            n = ctranslate2.get_cuda_device_count()
        except Exception as e:  # noqa: BLE001
            why = str(e)[:120]
        add("cuda", f"كارت الشاشة {card[0]} شغّال مع التفريغ", True, n > 0,
            f"درايفر {card[1]}" + ("" if n > 0 else f": CUDA مش شايفة الكارت{' (' + why + ')' if why else ''}"),
            "manual", "نزّل أحدث درايفر من nvidia.com/drivers (Game Ready أو Studio) وسطّبه، وريستارت الجهاز، وبعدين «افحص تاني»")
        if n > 0:
            # look for the FILES (pip's site-packages/nvidia/*/bin, then PATH) instead of loading them: cublasLt is ~500 MB and a
            # load can fail for a moment when memory is tight, which wrongly blocked a PC that has them (seen on Ziad's PC 2026-11-22)
            missing = []
            if os.name == "nt":
                import site
                dirs = []
                for sp in set(site.getsitepackages() + [site.getusersitepackages()]):
                    dirs += glob.glob(os.path.join(sp, "nvidia", "*", "bin"))
                dirs += os.environ.get("PATH", "").split(os.pathsep)
                for dll in ("cublas64_12.dll", "cudnn64_9.dll"):
                    if not any(d and os.path.exists(os.path.join(d, dll)) for d in dirs):
                        missing.append(dll)
            gpu_ok = not missing
            add("cudalibs", "ملفات CUDA للتفريغ على الكارت", True, not missing, "ناقص: " + ", ".join(missing) if missing else "cuBLAS + cuDNN",
                "auto", "بيسطّب nvidia-cublas + nvidia-cudnn بـ pip (حوالي 700 ميجا)")
    # 6. the whisper model
    try:
        import model_dl
        name = chosen_model(model) or ("large-v3" if gpu_ok else "large-v3-turbo")
        st = model_dl.status(name)
        pct = f" ({100 * st['done'] // max(st['total'], 1)}%)" if st.get("total") else ""
        add("model", f"موديل التفريغ {name}", True, st["state"] == "ready",
            {"ready": "متنزّل", "partial": f"متنزّل جزء منه{pct}", "none": "مش متنزّل"}.get(st["state"], st["state"]),
            "model", "بينزّله وتقدر توقفه وتكمّله بعدين")
        out[-1]["model"] = name
    except Exception as e:  # noqa: BLE001
        add("model", "موديل التفريغ", True, False, str(e)[:160], None, "")
    # 7. optional: the browser for the safe-margin check, free disk
    pw = bool(glob.glob(os.path.join(os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or os.path.join(os.environ.get("LOCALAPPDATA", ""), "ms-playwright"), "chromium-*")))
    add("chromium", "متصفح فحص هوامش الأمان (اختياري)", False, pw, "" if pw else "مش متسطّب", "auto", "playwright install chromium")
    try:
        import locanda
        root = locanda.root(required=False) or SKILL
    except Exception:  # noqa: BLE001
        root = SKILL
    free = shutil.disk_usage(root).free / 2 ** 30
    add("disk", "مساحة فاضية للشغل", False, free >= 20, f"{free:.0f} جيجا فاضية على {os.path.splitdrive(root)[0] or root}", "manual",
        "فضّي مساحة: الريندر والريل الواحد ممكن ياخدوا 5-15 جيجا")
    return out


def fix(id_):
    """Run one check's automatic fix. Prints as it goes (the app shows the last lines). Returns the exit code."""
    py = sys.executable.replace("pythonw.exe", "python.exe")
    if id_ == "pkgs":
        cmd = [py, "-m", "pip", "install", "-r", REQS]
    elif id_ == "cudalibs":
        cmd = [py, "-m", "pip", "install", "-r", GPU_LOCK]
    elif id_ == "chromium":
        cmd = [py, "-m", "playwright", "install", "chromium"]
    elif id_ in ("ffmpeg", "node"):
        if not which("winget"):
            print("winget مش موجود على الجهاز: سطّبه يدوي (ffmpeg من gyan.dev، Node من nodejs.org)")
            return 1
        cmd = ["winget", "install", "--id", "Gyan.FFmpeg" if id_ == "ffmpeg" else "OpenJS.NodeJS.LTS"] + WINGET
    elif id_ == "hyperframes":
        import zipfile
        print("unzipping the HyperFrames engine ...", flush=True)
        os.makedirs(HF_DIR, exist_ok=True)
        with zipfile.ZipFile(HF_ZIP) as z:
            z.extractall(HF_DIR)
        print("done", flush=True)
        return 0
    else:
        print(f"no automatic fix for {id_}")
        return 1
    print("$ " + " ".join(cmd), flush=True)
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                         creationflags=NOWIN)
    for ln in p.stdout:
        print(ln.rstrip(), flush=True)
    rc = p.wait()
    print(f"exit {rc}", flush=True)
    return rc


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    a = sys.argv[1:]
    if a and a[0] == "fix" and len(a) > 1:
        return fix(a[1])
    model = a[a.index("--model") + 1] if "--model" in a else None
    print(json.dumps(checks(model), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
