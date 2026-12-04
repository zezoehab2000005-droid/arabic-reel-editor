#!/usr/bin/env python3
"""Patch 165: the frame-cache hooks inside the vendored HyperFrames engine (vendor/hyperframes, pinned 0.8.114).

    python hf_patch.py            apply (idempotent; render.py calls ensure() before every render)
    python hf_patch.py --check    say whether the hooks are in
    python hf_patch.py --undo     put the original engine file back

Small hooks in dist/chunk-G2T2X6FZ.js, all inert unless LOCANDA_FRAME_CACHE_JS is set (render.py sets it):
  1. load scripts/hf_frame_cache.cjs at start-up;
  2. the video-frame injector exposes which video frames a moment shows (__lcActive) and can forget what it injected (__lcReset);
  3. captureFrameSurface -> prepareFrameForCapture: right after the seek, BEFORE the video frames are injected, ask the cache;
     a hit returns the stored JPEG (no injection, no screenshot; the injector re-injects at the next captured frame),
     a miss injects + screenshots as usual and stores the JPEG.
A different HyperFrames build (anchors not found) = no hooks, and render.py renders without the cache, exactly as before.
"""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
DIST = os.path.join(SKILL, "vendor", "hyperframes", "node_modules", "hyperframes", "dist")
TARGET = os.path.join(DIST, "chunk-G2T2X6FZ.js")
MARK = "/*LOCANDA-FC v2*/"
OLD_MARKS = ("/*LOCANDA-FC v1*/",)
BAK = TARGET + ".bak_framecache_20261117"
NL = "\n"

HOOKS = [
    # 1. load the cache module (only when render.py asked for it)
    ("var require = __hf_createRequire(import.meta.url);",
     "var require = __hf_createRequire(import.meta.url);" + NL + MARK +
     "if (process.env.LOCANDA_FRAME_CACHE_JS && !globalThis.__LOCANDA_FC) { try { globalThis.__LOCANDA_FC = "
     "require(process.env.LOCANDA_FRAME_CACHE_JS); } catch (e) { console.log(\"[locanda-cache] off: \" + e.message); } }"),
    # 2. the injector tells which video frames a moment shows (before injecting them) and can forget what it injected
    (NL.join(["  return async (page, time) => {",
              "    for (const cacheDir of frameLookup.frameDirs()) renewCacheLease(cacheDir);"]),
     NL.join(["  const __lcFn = async (page, time) => {",
              "    for (const cacheDir of frameLookup.frameDirs()) renewCacheLease(cacheDir);"])),
    (NL.join(["    }", "  };", "}", "async function hideVideoElements(page, videoIds) {"]),
     NL.join(["    }", "  };",
              "  __lcFn.__lcActive = (t) => frameLookup.getActiveFramePayloads(t);",
              "  __lcFn.__lcReset = () => lastInjectedFrameByVideo.clear();",
              "  return __lcFn;", "}", "async function hideVideoElements(page, videoIds) {"])),
    # 3. right after the seek, BEFORE the video frames are injected: a hit skips the injection (and, in 4, the screenshot)
    (NL.join(["  const seekMs = Date.now() - seekStart;",
              "  const beforeCaptureStart = Date.now();",
              "  if (session.onBeforeCapture) {",
              "    await session.onBeforeCapture(page, quantizedTime);",
              "  }"]),
     NL.join(["  const seekMs = Date.now() - seekStart;",
              "  session.__lcR = null;",
              "  if (globalThis.__LOCANDA_FC && session.__lcWant) {",
              "    session.__lcR = await globalThis.__LOCANDA_FC.lookup(session, page, options, quantizedTime);",
              "    if (session.__lcR && session.__lcR.buffer) {",
              "      session.onBeforeCapture?.__lcReset?.();",
              "      return { quantizedTime, seekMs, beforeCaptureMs: 0 };",
              "    }",
              "  }",
              "  const beforeCaptureStart = Date.now();",
              "  if (session.onBeforeCapture) {",
              "    await session.onBeforeCapture(page, quantizedTime);",
              "  }"])),
    # 4. only the normal capture path asks the cache (other callers of prepareFrameForCapture never do)
    (NL.join(["async function captureFrameSurface(session, frameIndex, time, seekOptions) {",
              "  const { page, options } = session;",
              "  const { quantizedTime, seekMs, beforeCaptureMs } = await prepareFrameForCapture(",
              "    session,", "    frameIndex,", "    time,", "    seekOptions", "  );", ""]),
     NL.join(["async function captureFrameSurface(session, frameIndex, time, seekOptions) {",
              "  const { page, options } = session;",
              "  let __lcP;",
              "  session.__lcWant = true;",
              "  try {",
              "    __lcP = await prepareFrameForCapture(session, frameIndex, time, seekOptions);",
              "  } finally {",
              "    session.__lcWant = false;",
              "  }",
              "  const { quantizedTime, seekMs, beforeCaptureMs } = __lcP;",
              "  const __lc = session.__lcR;",
              "  session.__lcR = null;",
              "  if (__lc && __lc.buffer) return { buffer: __lc.buffer, quantizedTime, seekMs, beforeCaptureMs, screenshotMs: 0 };",
              ""])),
    # 5. a miss stores the screenshot under its key
    (NL.join(["  const screenshotMs = Date.now() - screenshotStart;",
              "  return { buffer: screenshotBuffer, quantizedTime, seekMs, beforeCaptureMs, screenshotMs };"]),
     NL.join(["  const screenshotMs = Date.now() - screenshotStart;",
              "  if (__lc && __lc.key) globalThis.__LOCANDA_FC.store(__lc.key, screenshotBuffer);",
              "  return { buffer: screenshotBuffer, quantizedTime, seekMs, beforeCaptureMs, screenshotMs };"])),
]


def _read():
    with open(TARGET, encoding="utf-8", newline="") as f:
        return f.read()


def status():
    """'on' / 'off' (patchable) / 'old' (an earlier hook version: re-applied from the backup) / 'unknown' (no cache)."""
    if not os.path.exists(TARGET):
        return "unknown"
    src = _read()
    if MARK in src:
        return "on"
    if any(m in src for m in OLD_MARKS):
        return "old"
    return "off" if all(src.count(a) == 1 for a, _ in HOOKS) else "unknown"


def ensure():
    """Apply the hooks once. True = the engine has them (the cache can be used)."""
    st = status()
    if st == "old" and os.path.exists(BAK):
        shutil.copy2(BAK, TARGET)
        st = status()
    if st != "off":
        return st == "on"
    src = _read()
    if not os.path.exists(BAK):
        shutil.copy2(TARGET, BAK)
    for a, b in HOOKS:
        src = src.replace(a, b, 1)
    tmp = TARGET + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(src)
    os.replace(tmp, TARGET)
    return status() == "on"


def undo():
    if os.path.exists(BAK):
        shutil.copy2(BAK, TARGET)
        return True
    return False


if __name__ == "__main__":
    if "--undo" in sys.argv:
        print("restored" if undo() else "no backup: nothing to restore")
    elif "--check" in sys.argv:
        print(status())
    else:
        print("hooks on" if ensure() else f"hooks NOT applied ({status()}): renders run without the frame cache")
