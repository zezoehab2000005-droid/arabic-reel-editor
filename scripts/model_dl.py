#!/usr/bin/env python3
"""Whisper models: download with progress, pause and resume (patch 180, 2026-11-22).

    python model_dl.py status [name]     -> JSON
    python model_dl.py get <name>        -> downloads (Ctrl+C = pause; run again = resume from where it stopped)

Why: an editor on slow internet (Ahmed Said) never got large-v3 (3 GB) in full: the analysis downloaded it silently inside the job, he
cancelled the job, and every try started the wait again with nothing on screen. Now the model is its own download in the settings, with
a % and «وقّف» / «كمّل», and turbo (1.6 GB) / small (0.5 GB) are there for slow lines.

Files go to <models>/<name>/ (a plain folder WhisperModel loads by path): each file is written as <file>.part with HTTP Range resume,
renamed when complete; _ready is written when every file has its full size. A model already in the Hugging Face cache counts as ready.
"""
import glob
import json
import os
import sys
import time
import urllib.request

MODELS = {   # name -> (repo, label for the settings)
    "large-v3": ("Systran/faster-whisper-large-v3", "large-v3: الأدق (3 جيجا)"),
    "large-v3-turbo": ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", "turbo: أخف وأسرع، دقة قريبة (1.6 جيجا)"),
    "small": ("Systran/faster-whisper-small", "small: للطوارئ، العربي أضعف (0.5 جيجا)"),
}
FILES = ("config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.json", "vocabulary.txt")
UA = {"User-Agent": "locanda-reels"}
CHUNK = 1 << 20


class Paused(Exception):
    pass


def hf_home():
    return os.environ.get("HF_HOME") or os.path.join(os.path.expanduser("~"), ".cache", "huggingface")


def models_dir():
    return os.environ.get("LOCANDA_MODELS") or os.path.join(hf_home(), "locanda-whisper")


def mdir(name):
    return os.path.join(models_dir(), name)


def in_hf_cache(name):
    """The model was already downloaded the old way (faster-whisper / huggingface_hub cache)."""
    repo = MODELS.get(name, (None,))[0]
    if not repo:
        return False
    hub = os.environ.get("HF_HUB_CACHE") or os.path.join(hf_home(), "hub")
    return bool(glob.glob(os.path.join(hub, "models--" + repo.replace("/", "--"), "snapshots", "*", "model.bin")))


def local_path(name):
    """The folder to load the model from (ours, complete), or None (then faster-whisper uses its own cache / download)."""
    d = mdir(name)
    return d if os.path.exists(os.path.join(d, "_ready")) else None


def _meta(name):
    """[(file, size)] of the repo, cached in <dir>/_files.json (one API call per model)."""
    d = mdir(name)
    f = os.path.join(d, "_files.json")
    try:
        return [tuple(x) for x in json.load(open(f, encoding="utf-8"))]
    except (OSError, ValueError):
        pass
    repo = MODELS[name][0]
    req = urllib.request.Request(f"https://huggingface.co/api/models/{repo}/tree/main", headers=UA)
    tree = json.load(urllib.request.urlopen(req, timeout=30))
    files = [(x["path"], int((x.get("lfs") or {}).get("size") or x.get("size") or 0)) for x in tree
             if x.get("type") == "file" and x["path"] in FILES]
    if not any(p == "model.bin" for p, _ in files):
        raise RuntimeError(f"{repo}: no model.bin")
    os.makedirs(d, exist_ok=True)
    json.dump(files, open(f, "w", encoding="utf-8"))
    return files


def _have(d, fname):
    p = os.path.join(d, fname)
    if os.path.exists(p):
        return os.path.getsize(p)
    return os.path.getsize(p + ".part") if os.path.exists(p + ".part") else 0


def status(name):
    """{"name", "state": ready | partial | none, "done", "total", "label"} from the disk only (survives an app restart)."""
    out = {"name": name, "label": MODELS.get(name, ("", name))[1], "done": 0, "total": 0}
    if name not in MODELS:
        return {**out, "state": "unknown"}
    if local_path(name) or in_hf_cache(name):
        return {**out, "state": "ready"}
    d = mdir(name)
    try:
        files = [tuple(x) for x in json.load(open(os.path.join(d, "_files.json"), encoding="utf-8"))]
    except (OSError, ValueError):
        return {**out, "state": "none"}
    done = sum(min(_have(d, p), s) for p, s in files)
    return {**out, "state": "partial" if done else "none", "done": done, "total": sum(s for _, s in files)}


def download(name, stop=None, on_progress=None):
    """Download (or resume) every file of the model. stop: a threading.Event (pause). Raises Paused when stopped."""
    if name not in MODELS:
        raise ValueError(f"unknown model {name}")
    if local_path(name) or in_hf_cache(name):
        return mdir(name)
    d = mdir(name)
    files = _meta(name)
    total = sum(s for _, s in files)
    repo = MODELS[name][0]
    last = [0.0]

    def tick(force=False):
        if on_progress and (force or time.time() - last[0] > 0.5):
            last[0] = time.time()
            on_progress(sum(min(_have(d, p), s) for p, s in files), total)

    for fname, size in files:
        dst = os.path.join(d, fname)
        if os.path.exists(dst) and (not size or os.path.getsize(dst) == size):
            continue
        part = dst + ".part"
        have = os.path.getsize(part) if os.path.exists(part) else 0
        if size and have >= size:
            os.replace(part, dst)
            continue
        hdr = dict(UA)
        if have:
            hdr["Range"] = f"bytes={have}-"
        r = urllib.request.urlopen(urllib.request.Request(f"https://huggingface.co/{repo}/resolve/main/{fname}", headers=hdr), timeout=60)
        if have and r.status != 206:          # the server ignored the Range: start this file again
            have = 0
        with r, open(part, "ab" if have else "wb") as f:
            while True:
                if stop is not None and stop.is_set():
                    tick(True)
                    raise Paused()
                b = r.read(CHUNK)
                if not b:
                    break
                f.write(b)
                tick()
        if size and os.path.getsize(part) != size:
            raise RuntimeError(f"{fname}: got {os.path.getsize(part)} of {size} bytes (the line dropped): press «كمّل»")
        os.replace(part, dst)
    open(os.path.join(d, "_ready"), "w").write(time.strftime("%Y-%m-%d %H:%M:%S"))
    tick(True)
    return d


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")    # Arabic labels on a cp1252 console
    except Exception:  # noqa: BLE001
        pass
    a = sys.argv[1:]
    if not a or a[0] == "status":
        names = a[1:] or list(MODELS)
        print(json.dumps({n: status(n) for n in names}, ensure_ascii=False, indent=1))
        return 0
    if a[0] == "get" and len(a) > 1:
        try:
            download(a[1], on_progress=lambda dn, t: print(f"\r{a[1]}: {dn >> 20} / {t >> 20} MB ({100 * dn // max(t, 1)}%)", end="", flush=True))
            print(f"\n{a[1]}: ready in {mdir(a[1])}")
        except KeyboardInterrupt:
            print("\npaused: run the same command again to continue")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
