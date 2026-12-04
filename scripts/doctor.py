#!/usr/bin/env python3
"""Check the toolchain once per session. Prints each missing piece with its fix.

    python doctor.py
"""
import importlib
import json
import os
import shutil
import subprocess
import sys

from _common import SKILL_DIR, video_encoder

ok = True


def chk(label, cond, fix):
    global ok
    print(f"[{'OK' if cond else '!!'}] {label}" + ("" if cond else f"\n      fix: {fix}"))
    ok = ok and cond


def ver(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True).stdout.strip().splitlines()[0]
    except Exception:
        return ""


chk("python >= 3.10", sys.version_info >= (3, 10), "install Python 3.11+")
chk("ffmpeg / ffprobe", bool(shutil.which("ffmpeg") and shutil.which("ffprobe")), "winget install Gyan.FFmpeg")
node = ver(["node", "-v"])
chk(f"node >= 22 ({node or 'missing'})", node.startswith("v2") and int(node[1:3]) >= 22, "winget install OpenJS.NodeJS.LTS")
for mod, fix in (("faster_whisper", "pip install faster-whisper"), ("cv2", "pip install opencv-python")):
    try:
        importlib.import_module(mod)
        chk(mod, True, "")
    except ImportError:
        chk(mod, False, fix)
try:
    import ctranslate2
    from _common import add_cuda_dlls
    add_cuda_dlls()
    n = ctranslate2.get_cuda_device_count()
    libs_ok = True
    if n > 0 and os.name == "nt":   # a GPU count > 0 does not mean cuBLAS/cuDNN can load
        import ctypes
        for dll in ("cublas64_12.dll", "cudnn64_9.dll"):
            try:
                ctypes.WinDLL(dll)
            except OSError:
                libs_ok = False
    chk(f"CUDA for whisper ({n} GPU, cuBLAS/cuDNN {'load' if libs_ok else 'MISSING'})", n > 0 and libs_ok,
        "optional but 5-10x faster: pip install nvidia-cublas-cu12 nvidia-cudnn-cu12 (references/tools-setup.md)")
except Exception:
    chk("CUDA for whisper", False, "pip install faster-whisper (brings ctranslate2)")
enc = " ".join(video_encoder())
chk(f"ffmpeg encoder: {'NVENC (GPU)' if 'nvenc' in enc else 'libx264 (CPU)'}", True, "")
chk("SFX kit", os.path.exists(os.path.join(SKILL_DIR, "library", "sfx", "manifest.json")), "library/sfx/manifest.json is missing: restore it from a backup (recorded sounds only; add more with sfx_import.py)")
chk("HyperFrames CLI (npx hyperframes)", bool(shutil.which("npx") or shutil.which("npx.cmd")), "comes with Node; first run downloads it")
try:   # patch 132 (ENG-10): the vendored engine must be the exact tested version (_common.HF_VERSION)
    from _common import HF_VERSION
    _hv = json.load(open(os.path.join(SKILL_DIR, "vendor", "hyperframes", "node_modules", "hyperframes", "package.json"), encoding="utf-8")).get("version")
    chk(f"HyperFrames version {_hv} (pinned {HF_VERSION})", _hv == HF_VERSION,
        f"vendor/hyperframes has {_hv}, the skill is tested on {HF_VERSION}: restore it from _setup/vendor-hyperframes.zip; an upgrade is its own tested patch")
except (OSError, ValueError):
    print("[--] HyperFrames: no vendored copy (vendor/hyperframes): npx downloads the pinned version on the first render")
try:
    importlib.import_module("playwright")
    print("[OK] playwright (runtime safe-margin check)")
except ImportError:
    print("[--] playwright not installed: safe_check.py will be skipped (pip install playwright)")
_sam2_py = os.environ.get("LOCANDA_SAM2_PY", r"D:\locanda-cache\sam2\venv\Scripts\python.exe")   # patch 176
_sam2_ck = os.environ.get("LOCANDA_SAM2_CKPT", r"D:\locanda-cache\sam2\ckpt\sam2.1_hiera_large.pt")
if os.path.exists(_sam2_py) and os.path.exists(_sam2_ck):
    print("[OK] SAM 2 object masks (sam2_mask.py)")
else:
    print("[--] SAM 2 not installed: sam2_mask.py off (references/tools-setup.md 'SAM 2 object masks')")
try:
    import json as _j
    _m = _j.load(open(os.path.join(SKILL_DIR, "library", "sfx", "manifest.json"), encoding="utf-8"))
    _imp = sum(1 for k in _m if k.startswith("imp-"))
    print(f"[OK] SFX library: {len(_m)} sounds ({_imp} imported)" + ("" if _imp else "  tip: import a real pack with sfx_import.py"))
except Exception:
    pass
print("\nGEMINI_API_KEY:", "set (reference study + Omni Flash API ready)" if os.environ.get("GEMINI_API_KEY") else "not set (optional)")
print("\nALL GOOD" if ok else "\nFix the !! lines, then run doctor again.")
