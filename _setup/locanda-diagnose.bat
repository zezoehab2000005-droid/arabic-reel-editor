@(python -x "%~f0" %* || py -x "%~f0" %*) & exit /b
# -*- coding: utf-8 -*-
# Locanda Reels: why is the analysis / voice-note transcription slow on this PC? (2026-11-22, patch 179)
# Double-click. Writes locanda-diagnose.txt on the Desktop and opens it: send that file to Locanda on WhatsApp.
# Reads only: it changes nothing on the PC. Works with any app version (it does not need the new code).
import glob
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time

OUT = []
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def say(s=""):
    OUT.append(str(s))
    try:
        print(s, flush=True)
    except Exception:  # noqa: BLE001
        pass


def run(cmd, t=30):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=t, creationflags=NOWIN)
        return (r.stdout or "") + (r.stderr or "")
    except Exception as e:  # noqa: BLE001
        return f"(failed: {e})"


def find_prog():
    here = os.path.dirname(os.path.abspath(sys.argv[0] if sys.argv and sys.argv[0] else __file__))
    cands = [os.path.dirname(here)] + [f"{d}:\\LOCANDA PRODUCTION\\LOCANDA REELS SKILL" for d in "CDEFGH"]
    return next((c for c in cands if os.path.exists(os.path.join(c, "SKILL.md")) and os.path.isdir(os.path.join(c, "scripts"))), None)


problems = []
say("Locanda Reels diagnose  " + time.strftime("%Y-%m-%d %H:%M"))
PROG = find_prog()
say(f"program: {PROG}")
if PROG:
    sys.path.insert(0, os.path.join(PROG, "scripts"))
    try:
        say("version: " + json.load(open(os.path.join(PROG, "version.json"), encoding="utf-8")).get("version", "?"))
    except Exception:  # noqa: BLE001
        pass
say(f"python: {sys.version.split()[0]}  {sys.executable}")
say(f"windows: {platform.platform()}")

# ---- 1. the PC
say("\n== PC")
cpu = run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).Name; (Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB"]).split("\n")
say(f"CPU: {cpu[0].strip() if cpu else '?'}  ({os.cpu_count()} threads)   RAM: {round(float(cpu[1]), 1) if len(cpu) > 1 and cpu[1].strip() else '?'} GB")
say(run(["powershell", "-NoProfile", "-Command", "Get-PhysicalDisk | ForEach-Object { $_.FriendlyName + ' | ' + $_.MediaType + ' | ' + [math]::Round($_.Size/1GB) + ' GB' }"]).strip())

# ---- 2. the card
say("\n== NVIDIA card")
smi = shutil.which("nvidia-smi") or (r"C:\Windows\System32\nvidia-smi.exe" if os.path.exists(r"C:\Windows\System32\nvidia-smi.exe") else None)
card = None
if smi:
    q = run([smi, "--query-gpu=name,driver_version,memory.total,memory.used,utilization.gpu", "--format=csv,noheader"]).strip()
    say(f"nvidia-smi: {q}")
    card = q.split(",")[0].strip() if q and "failed" not in q else None
    head = run([smi]).splitlines()
    say(next((ln.strip() for ln in head if "CUDA Version" in ln), "(no CUDA Version line)"))
else:
    say("nvidia-smi NOT FOUND (no NVIDIA driver installed?)")
    problems.append("مفيش درايفر NVIDIA متسطّب (nvidia-smi مش موجود): نزّل الدرايفر من nvidia.com/drivers")

# ---- 3. whisper on the card?
say("\n== whisper (faster-whisper / ctranslate2)")
n_cuda, libs_missing = 0, []
try:
    import ctranslate2
    import faster_whisper
    say(f"faster-whisper {faster_whisper.__version__}  ctranslate2 {ctranslate2.__version__}")
    try:
        from _common import add_cuda_dlls
        add_cuda_dlls()
    except Exception as e:  # noqa: BLE001
        say(f"add_cuda_dlls: {e}")
    n_cuda = ctranslate2.get_cuda_device_count()
    say(f"CUDA devices seen by ctranslate2: {n_cuda}")
    import ctypes
    for dll in ("cublas64_12.dll", "cudnn64_9.dll"):
        try:
            ctypes.WinDLL(dll)
            say(f"  {dll}: loads")
        except OSError:
            libs_missing.append(dll)
            say(f"  {dll}: MISSING")
    try:
        import importlib.metadata as md
        say("nvidia pip packages: " + ", ".join(f"{d.metadata['Name']} {d.version}" for d in md.distributions()
                                                if (d.metadata['Name'] or '').lower().startswith('nvidia-')) or "none")
    except Exception:  # noqa: BLE001
        pass
except Exception as e:  # noqa: BLE001
    say(f"faster-whisper NOT importable: {e}")
    problems.append("faster-whisper مش متسطّب صح: شغّل _setup\\SETUP_LAPTOP.bat تاني")
if card and n_cuda == 0:
    problems.append(f"الكارت {card} موجود بس CUDA مش شايفاه: الدرايفر غالبًا قديم. نزّل أحدث درايفر من nvidia.com/drivers وريستارت")
if card and n_cuda and libs_missing:
    problems.append("ملفات CUDA ناقصة (" + ", ".join(libs_missing) + "): من CMD اكتب  python -m pip install nvidia-cublas-cu12 nvidia-cudnn-cu12")

# ---- 4. settings + model cache
say("\n== app settings + model")
st = {}
if PROG:
    try:
        st = json.load(open(os.path.join(PROG, "memory", "app_settings.json"), encoding="utf-8"))
    except Exception:  # noqa: BLE001
        pass
say(f"GPU setting in the app: {'ON' if st.get('gpu', True) else 'OFF'}   workspace: {st.get('root') or st.get('workspace') or '?'}")
if st.get("gpu") is False:
    problems.append("زرار الـ GPU مقفول في إعدادات البرنامج: افتحه (الريندر هيبقى أسرع)")
hub = os.environ.get("HF_HUB_CACHE") or os.path.join(os.environ.get("HF_HOME") or os.path.join(os.path.expanduser("~"), ".cache", "huggingface"), "hub")
models = sorted(os.path.basename(d) for d in glob.glob(os.path.join(hub, "models--Systran--faster-whisper-*")) + glob.glob(os.path.join(hub, "models--*whisper*turbo*")))
say(f"model cache: {hub}")
say("  " + (", ".join(models) or "NONE: the first analysis downloads large-v3 (~3 GB) before it starts"))
lv3 = os.path.join(hub, "models--Systran--faster-whisper-large-v3")
if not glob.glob(os.path.join(lv3, "snapshots", "*", "model.bin")):
    problems.append("موديل التفريغ large-v3 مش متنزّل كامل: أول تحليل بينزّل ~3 جيجا قبل ما يبدأ (ده لوحده بياخد وقت طويل على نت بطيء)")

# ---- 5. the last jobs: which step took the time
say("\n== last jobs (step times)")
root = None
try:
    import locanda
    root = locanda.root(required=False)
except Exception as e:  # noqa: BLE001
    say(f"(workspace: {e})")
logs = []
if root and os.path.isdir(root):
    say(f"workspace: {root}")
    alls = sorted(glob.glob(os.path.join(root, "*", "reels", "*", "00_logs", "app-*.log")), key=os.path.getmtime, reverse=True)
    pick = lambda pat, n: [f for f in alls if re.search(pat, os.path.basename(f))][:n]   # noqa: E731
    logs = pick(r"app-analy", 4) + pick(r"app-voices", 3) + pick(r"app-build", 2)
for f in logs:
    reel = os.path.dirname(os.path.dirname(f))
    dur = ""
    talk = os.path.join(reel, "02_analysis", "talk.mp4")
    if os.path.exists(talk) and shutil.which("ffprobe"):
        d = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", talk]).strip()
        dur = f"  video {float(d):.0f} s" if re.fullmatch(r"[\d.]+", d) else ""
    say(f"\n{os.path.relpath(f, root)}  ({time.strftime('%m-%d %H:%M', time.localtime(os.path.getmtime(f)))}){dur}")
    try:
        txt = open(f, encoding="utf-8", errors="replace").read()
    except OSError:
        continue
    step = None
    for ln in txt.splitlines():
        s = ln.strip()
        if s.startswith("... "):
            step = s[4:]
        elif re.match(r"(OK|FAILED|ERROR).* in \d+s", s) and step:
            say(f"   {step:<22} {s}")
            step = None
        elif re.search(r"whisper .* on (cuda|cpu)|GPU NOT USED|Traceback|Error|######## .*exit", s):
            say(f"   | {s[:220]}")

# ---- 6. a real 20 s test (only when large-v3 is already downloaded: never starts a 3 GB download)
say("\n== live test: 20 s of a real reel")
talk = next((os.path.join(os.path.dirname(os.path.dirname(f)), "02_analysis", "talk.mp4") for f in logs
             if os.path.exists(os.path.join(os.path.dirname(os.path.dirname(f)), "02_analysis", "talk.mp4"))), None)
if talk and glob.glob(os.path.join(lv3, "snapshots", "*", "model.bin")):
    try:
        from faster_whisper import WhisperModel
        for dev, ct in (("cuda", "float16"),) if (n_cuda and not libs_missing) else (("cpu", "int8"),):
            t0 = time.time()
            m = WhisperModel("large-v3", device=dev, compute_type=ct)
            t1 = time.time()
            segs, _ = m.transcribe(talk, language="ar", beam_size=5, clip_timestamps=[0, 20], condition_on_previous_text=False)
            txt = " ".join(s.text.strip() for s in segs)
            t2 = time.time()
            say(f"large-v3 on {dev}: load {t1 - t0:.0f} s, 20 s of audio in {t2 - t1:.0f} s   ({txt[:80]})")
            if dev == "cpu":
                problems.append(f"التفريغ شغّال على البروسيسور: 20 ثانية صوت أخدت {t2 - t1:.0f} ثانية (على الكارت بتاخد 2-4 ثواني)")
    except Exception as e:  # noqa: BLE001
        say(f"live test failed: {str(e)[:300]}")
        problems.append(f"التفريغ على الكارت وقع: {str(e)[:160]}")
else:
    say("skipped (no analysed reel yet, or the model is not downloaded)")

# ---- verdict
say("\n== النتيجة")
for p in problems or ["مفيش مشكلة واضحة في الكارت والموديل: ابعت الملف ده لـ Locanda يشوف الخطوات اللي فوق أنهي واحدة طوّلت"]:
    say("- " + p)

desk = os.path.join(os.path.expanduser("~"), "Desktop")
if not os.path.isdir(desk):
    desk = os.path.expanduser("~")
path = os.environ.get("LOCANDA_DIAG_OUT") or os.path.join(desk, "locanda-diagnose.txt")   # env: tests only
with open(path, "w", encoding="utf-8") as f:
    f.write("\n".join(OUT) + "\n")
print(f"\nsaved: {path}")
if not os.environ.get("LOCANDA_DIAG_OUT"):
    try:
        os.startfile(path)
    except Exception:  # noqa: BLE001
        pass
sys.exit(0)
