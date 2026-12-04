#!/usr/bin/env python3
"""Step 2 - Transcribe EVERY take with word timestamps (faster-whisper, local, GPU when present).

    python transcribe.py <project> [--model large-v3] [--lang ar] [--prompt "أسماء، ماركات، مصطلحات"] [--no-gaps]
    python transcribe.py <project> --gaps-only      # re-check an existing words.json for holes and fill them (words.json kept
                                                    # as words_before_gaps.json)

Reads   02_analysis/talk.mp4
Writes  02_analysis/words.json       [{"w": word, "s": start, "e": end, "p": prob}, ...]  (original seconds; "gap": true = filled
                                     by the gap re-run)
        02_analysis/transcript.txt   the TAKE TABLE: one whisper segment per line with times and gaps.
        02_analysis/gaps.json        every hole > 3 s with voice in it, and what the re-run found (patch 129)
        02_analysis/listen.txt       the words to check by ear before the board: numbers, Latin words, low confidence, gap words
Claude chooses takes from transcript.txt; it never scrubs the video.

Egyptian Arabic: large-v3 on GPU is the default. Whisper often writes MSA spelling or
mangles names; fix spelling later in reel.json -> captions.fixes (never here).
Low-probability words (p < 0.4) are marked with ? in the table: check them.
Holes (patch 129, backlog 2026-11-03 Client H: Whisper skipped an 18 s English line + counting): a silence of more than 3 s between
words that has voice energy in it (>= 1 s voiced, >= 30 %) is transcribed AGAIN on its own: in the reel's language (Arabic stays
primary) and in any other language a 3 s window of the hole is detected as; the surer pass wins (another language needs +0.10
mean word probability). An English line comes out in English, inline (Whisper forced to Arabic TRANSLATES it). What is still empty is listed as
`! TRANSCRIPT GAP`: listen to it. Words filled this way carry "gap": true and a ~ in the table.
"""
import argparse
import json
import os
import re
import sys

from _common import add_cuda_dlls, die, load, proj_paths, save

GAP_S = 3.0          # a hole longer than this between two words ...
GAP_VOICED_S = 1.0   # ... with at least this much voice in it ...
GAP_VOICED_F = 0.30  # ... and this share of its length voiced is re-transcribed on its own

RESTART = re.compile(r"(من تاني|تاني من الأول|من الأول|من الاول|نعيد|هعيد|أعيد|اعيد|استنى|لا لا|ثانية واحدة|one more|again|take two)")
# note: bare "تاني" is NOT a restart marker in Egyptian ("تاني حاجة" = "the second thing")


def nvidia_card():
    """(name, driver) of an NVIDIA card from nvidia-smi, or None (no NVIDIA card / no driver)."""
    import shutil
    import subprocess
    smi = shutil.which("nvidia-smi") or next((p for p in (r"C:\Windows\System32\nvidia-smi.exe",) if os.path.exists(p)), None)
    if not smi:
        return None
    try:
        r = subprocess.run([smi, "--query-gpu=name,driver_version", "--format=csv,noheader"], capture_output=True, text=True,
                           timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        name, drv = [x.strip() for x in r.stdout.strip().splitlines()[0].split(",")[:2]]
        return name, drv
    except Exception:  # noqa: BLE001
        return ("NVIDIA", "?")


def detect_device(quiet=False):
    """patch 179: an editor with an RTX 3060 waited ages for the analysis + voice notes: whisper silently fell back to the CPU.
    Now a card that is there but unusable says WHY in the job log (old driver / missing CUDA files), and a GPU whose cuBLAS / cuDNN
    cannot load goes to the CPU instead of crashing mid-transcript."""
    forced = os.environ.get("REEL_WHISPER_DEVICE")
    if forced:
        return forced, ("float16" if forced == "cuda" else "int8")
    add_cuda_dlls()
    why = ""
    try:
        import ctranslate2
        n = ctranslate2.get_cuda_device_count()
    except Exception as e:  # noqa: BLE001
        n, why = 0, f"ctranslate2: {e}"
    if n > 0:
        missing = []
        if os.name == "nt":
            import ctypes
            for dll in ("cublas64_12.dll", "cudnn64_9.dll"):
                try:
                    ctypes.WinDLL(dll)
                except OSError:
                    missing.append(dll)
        if not missing:
            return "cuda", "float16"
        why = ("ملفات CUDA ناقصة (" + ", ".join(missing) + "): من CMD اكتب  python -m pip install nvidia-cublas-cu12 nvidia-cudnn-cu12"
               "  وبعدين اقفل البرنامج وافتحه")
    card = nvidia_card()
    if card and not quiet:
        if not why:
            why = (f"الدرايفر {card[1]} مش شايف CUDA 12 (غالبًا قديم): نزّل أحدث درايفر من nvidia.com/drivers (Game Ready أو Studio)"
                   " وريستارت الجهاز")
        _wlog(f"!!! GPU NOT USED: {card[0]} موجود بس التفريغ شغّال على البروسيسور (أبطأ بكتير). السبب: {why}")
    return "cpu", "int8"


CPU_MODEL = "large-v3-turbo"   # patch 179: an editor's PC with no NVIDIA card ran large-v3 on the CPU: analysis + voice notes took ages


def whisper_model(name=None):
    """(WhisperModel, label). GPU: large-v3. CPU: large-v3-turbo (same encoder, 4 decoder layers instead of 32: several times faster,
    close quality on Egyptian Arabic) on ALL cores (faster-whisper used 4). REEL_WHISPER_MODEL / --model still win."""
    from faster_whisper import WhisperModel
    dev, ct = detect_device()
    chosen = name or os.environ.get("REEL_WHISPER_MODEL")
    want = chosen or ("large-v3" if dev == "cuda" else CPU_MODEL)

    def on_disk(n):
        try:
            import model_dl
            return model_dl.local_path(n) or (n if model_dl.in_hf_cache(n) else None)
        except Exception:  # noqa: BLE001
            return None

    # 2026-11-22 (0.9.68 regression): on Ziad's RTX 3060 the analysis landed on the CPU branch and started downloading turbo
    # (1.6 GB) INSIDE the job, which hung. Rule now: never download another model inside a job when one is already on disk;
    # an automatic pick falls back to a model that is already here (large-v3 first), on the card when it works.
    src = on_disk(want)
    if not src and not chosen:
        for alt in ("large-v3", "large-v3-turbo", "medium", "small"):
            src = on_disk(alt)
            if src:
                _wlog(f"{want} is not on this PC: using {alt} (already downloaded) instead of downloading inside the job")
                want = alt
                break
    if not src:
        src = want
        _wlog(f"!!! the model {want} is not downloaded yet: it downloads now inside this job (no pause). Better: "
              "الإعدادات > موديل التفريغ > نزّل (بيتوقف ويكمّل)")
    kw = {"cpu_threads": os.cpu_count() or 4} if dev == "cpu" else {}
    _wlog(f"loading {want} on {dev} ({ct}) from {src}")
    try:
        return WhisperModel(src, device=dev, compute_type=ct, **kw), f"{want} on {dev} ({ct})"
    except Exception as e:  # noqa: BLE001
        if dev != "cuda":
            raise
        # the SAME model (already on disk) on the CPU: never switch to a model that would download now
        _wlog(f"!!! GPU NOT USED: whisper couldn't load on the card ({str(e)[:200]}): {want} on the CPU instead")
        return (WhisperModel(src, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4),
                f"{want} on cpu (int8, GPU failed)")


def _wlog(msg):
    """Print + keep the line in <reel>/02_analysis/whisper.log (REEL_WHISPER_LOG): a hang inside the job left no trace before."""
    print(msg, flush=True)
    f = os.environ.get("REEL_WHISPER_LOG")
    if f:
        try:
            import time as _t
            with open(f, "a", encoding="utf-8") as fh:
                fh.write(_t.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
        except OSError:
            pass


def fix_offset(src, words, P):
    """Whisper's word times carry a GLOBAL offset (measured +0.21 s on فاطمة IMG_1515: every caption late-corrected by hand with
    captions.sync_offset, and take ends placed at "last word + 0.25 s" chopped the real word tails). Measure it once against the
    voice energy and move the words, so take choice, cut points, captions and anchors all start from the real voice.
    Only a clear offset (>= 40 ms that explains >= 2% more voiced frames) is applied; 02_analysis/word_offset.json keeps the value."""
    try:
        import sync_audit
        lag, _, s0, sb = sync_audit.measure(sync_audit.envelope(src), words)
    except Exception as e:  # noqa: BLE001  (never block the transcript on the check)
        print(f"(word-offset check skipped: {e})")
        return words
    wframes = sum(max(0.0, w["e"] - w["s"]) for w in words) / 0.01
    # a clear offset: >= 40 ms AND it puts noticeably more word time on the voice (a flat curve = no reliable offset)
    applied = round(lag, 2) if abs(lag) >= 0.04 and (sb - s0) >= max(30, 0.01 * wframes) else 0.0   # measure() already returns 0 when unclear
    save({"applied_s": applied, "measured_s": round(lag, 2), "score_at_0": s0, "score_best": sb},
         os.path.join(P["analysis"], "word_offset.json"))
    if not applied:
        print(f"word times vs voice: OK (offset {lag * 1000:+.0f} ms, not applied)")
        return words
    print(f"word times vs voice: Whisper was {abs(applied) * 1000:.0f} ms {'early' if applied > 0 else 'late'}: every word moved {applied:+.2f} s "
          f"(captions.sync_offset should stay 0 for this reel)")
    return [{**w, "s": round(max(0.0, w["s"] + applied), 3), "e": round(max(0.0, w["e"] + applied), 3)} for w in words]


def voice_gaps(env, words, dur, offset=0.0):
    """Holes in the transcript that have a voice in them: [(a, b, voiced_s)]. env = sync_audit's 10 ms envelope of talk.mp4.
    The voice mask is the one sync_audit uses (above floor + 12 % of the floor-to-peak range). offset = the word offset fix_offset
    applied (word time = audio time + offset), so the hole is looked up in the audio at a - offset .. b - offset."""
    import numpy as np
    if not len(env):
        return []
    hop = 0.01
    srt = np.sort(env)
    floor, peak = srt[int(len(srt) * 0.10)], srt[int(len(srt) * 0.95)]
    voice = env > floor + 0.12 * (peak - floor)
    edges, prev = [], 0.0
    for w in sorted(words, key=lambda x: x["s"]):
        edges.append((prev, w["s"]))
        prev = max(prev, w["e"])
    edges.append((prev, dur))
    out = []
    for a, b in edges:
        if b - a <= GAP_S:
            continue
        i0, i1 = max(0, int((a - offset) / hop)), max(0, int((b - offset) / hop))
        v = float(np.count_nonzero(voice[i0:i1])) * hop
        if v >= GAP_VOICED_S and v >= GAP_VOICED_F * (b - a):
            out.append((round(a, 2), round(b, 2), round(v, 1)))
    return out


def _run_span(model, audio, a, b, lang, prompt):
    """Transcribe audio[a:b] alone: (words in reel seconds, detected language, its probability)."""
    sr = 16000
    seg = audio[int(a * sr):int(b * sr)]
    segs, info = model.transcribe(seg, language=lang or None, word_timestamps=True, vad_filter=False,
                                  condition_on_previous_text=False, beam_size=5, initial_prompt=prompt or None)
    got = []
    for s in segs:
        for w in s.words or []:
            t = w.word.strip()
            if t:
                got.append({"w": t, "s": round(a + w.start, 3), "e": round(a + w.end, 3), "p": round(w.probability, 3), "gap": True})
    return got, info.language, info.language_probability


def fill_gaps(P, src, words, lang, prompt, get_model, offset=0.0):
    """Re-run every voiced hole on its own (patch 129). The hole is transcribed in the reel's --lang AND in every other language
    a 3 s window of it was detected as (an English line in an Arabic reel); the pass with the highest mean word probability wins,
    another language only by 0.10 or more (Arabic stays primary, English comes out inline). A pass whose mean word probability is
    under 0.35 is dropped (Whisper invents text over music). Returns (words, report rows)."""
    try:
        import sync_audit
        env = sync_audit.envelope(src)
    except Exception as e:  # noqa: BLE001 (never block the transcript on the check)
        print(f"(gap check skipped: {e})")
        return words, []
    dur = len(env) * 0.01
    gaps = voice_gaps(env, words, dur + offset, offset)
    rows = []
    if not gaps:
        print(f"transcript holes: none (no silence > {GAP_S:g} s with a voice in it)")
        return words, rows
    model = get_model()
    if model is None:
        for a, b, v in gaps:
            rows.append({"a": a, "b": b, "voiced_s": v, "filled": 0, "lang": None, "rerun": False})
        return words, rows
    from faster_whisper import decode_audio
    audio = decode_audio(src, sampling_rate=16000)
    new = list(words)
    for a, b, v in gaps:
        a0, b0 = max(0.0, a - 0.2), min(dur + offset, b + 0.2)
        def span(L):
            # the audio is cut in audio time (word time - offset); the words come back in word time (+ offset)
            got, dl, dp = _run_span(model, audio, max(0.0, a0 - offset), max(0.0, b0 - offset), L, prompt if L == lang else "")
            got = [{**w, "s": round(max(0.0, w["s"] + offset), 3), "e": round(max(0.0, w["e"] + offset), 3)} for w in got]
            # never on top of the words around the hole: a word must reach 0.1 s into it (Whisper starts a word up to ~0.2 s early:
            # Client H's «How» began before the hole and was lost with a strict start test) and is clamped inside it
            got = [{**w, "s": max(w["s"], a), "e": min(w["e"], b)} for w in got if w["e"] > a + 0.1 and w["s"] < b - 0.1]
            if got and sum(w["p"] for w in got) / len(got) < 0.35:
                got = []
            return got, dl, dp

        # Which language is spoken in the hole: Whisper forced to "ar" on an English line TRANSLATES it (Client H test: «How many machines
        # for Dr. Scent?» came back as «كم هي المساعدات لدكتور سينتا؟», mean word p 0.60; the English pass had p 0.85), and one
        # detection over the whole hole said "ar 0.75" (crowd around him). So: detect per 3 s window, run the reel's language AND each
        # other language a window heard (p >= 0.5, at most 2), keep the pass with the highest mean word probability; another
        # language must beat the reel's by 0.10 (Arabic stays primary).
        heard = {}
        if lang and hasattr(model, "detect_language"):
            for c0 in [x / 10 for x in range(int(a0 * 10), int(b0 * 10) - 10, 30)]:
                try:
                    dl, dp, _ = model.detect_language(audio[max(0, int((c0 - offset) * 16000)):max(0, int((c0 - offset + 3) * 16000))])
                except Exception:  # noqa: BLE001 (older faster-whisper: no per-window detection)
                    break
                if dl != lang and dp >= 0.5:
                    heard[dl] = max(heard.get(dl, 0), dp)
        best, best_lang, best_p, dl, dp = [], None, -1.0, None, 0.0
        for L in ([lang] if lang else []) + sorted(heard, key=lambda k: -heard[k])[:2] + ([] if lang else [None]):
            got, dl_, dp_ = span(L)
            mp = sum(w["p"] for w in got) / len(got) if got else -1.0
            if L is None:
                dl, dp = dl_, dp_
            if got and (mp > best_p + (0.10 if best_lang == lang and L != lang else 0)):
                best, best_lang, best_p = got, (L or dl_), mp
        dl = dl or (max(heard, key=heard.get) if heard else None)
        dp = dp or heard.get(dl, 0.0)
        rows.append({"a": a, "b": b, "voiced_s": v, "filled": len(best), "lang": best_lang if best else None,
                     "detected": f"{dl} {dp:.2f}" if dl else None, "text": " ".join(w["w"] for w in best)[:300]})
        new += best
        print(f"transcript hole {a:.2f}-{b:.2f} s ({v:.1f} s voiced): " +
              (f"{len(best)} word(s) found again ({best_lang}): {' '.join(w['w'] for w in best)[:160]}" if best
               else "nothing found by the re-run"))
    return sorted(new, key=lambda w: w["s"]), rows


LISTEN_RE = re.compile(r"[0-9٠-٩%٪]|[A-Za-z]")


def listen_list(words, gap_rows):
    """The words a 10-second listen should check before the board: numbers, Latin words, low confidence, gap-filled ones, holes."""
    out = [f"! TRANSCRIPT GAP {r['a']:.2f}-{r['b']:.2f} s: voice heard ({r['voiced_s']:.1f} s), no words "
           + ("(not re-run: --raw; run --gaps-only)" if r.get("rerun") is False else "even after a re-run")
           + ": LISTEN, then write the line into words.json by hand" for r in gap_rows if not r["filled"]]
    for w in words:
        why = [k for k, ok in (("number", re.search(r"[0-9٠-٩%٪]", w["w"])), ("latin", re.search(r"[A-Za-z]", w["w"])),
                               ("low p", w.get("p", 1) < 0.4), ("gap re-run", w.get("gap"))) if ok]
        if why:
            out.append(f"{w['s']:7.2f}  {w['w']}  ({', '.join(why)})")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--model", default=None, help="default: large-v3 on GPU, large-v3-turbo on CPU (REEL_WHISPER_MODEL overrides)")
    ap.add_argument("--lang", default=None, help="default: the reel's 03_plan/meta.json \"lang\" (patch 189), else ar")
    ap.add_argument("--prompt", default="", help="initial prompt: names, brands, terms the speaker uses")
    ap.add_argument("--raw", help="reuse an existing words.json instead of transcribing (holes are listed, not re-run)")
    ap.add_argument("--no-gaps", action="store_true", help="do not re-run the voiced holes (patch 129)")
    ap.add_argument("--gaps-only", action="store_true", help="re-run only the voiced holes of the existing words.json")
    a = ap.parse_args()
    P = proj_paths(a.project)
    if not a.lang:
        # patch 189 (2026-11-28, Gateaux English shoot): the reel's language from its meta.json "lang". A cuts mini project
        # (<reel>/02_analysis/cuts/<sid>) has no 03_plan: read the parent reel's. Default stays Arabic.
        a.lang = "ar"
        here = os.path.abspath(a.project)
        for cand in (here, os.path.dirname(os.path.dirname(os.path.dirname(here)))):
            mp = os.path.join(cand, "03_plan", "meta.json")
            if os.path.exists(mp):
                a.lang = load(mp).get("lang") or "ar"
                break
    os.environ["REEL_WHISPER_LOG"] = os.path.join(P["analysis"], "whisper.log")    # what whisper picked and why (a hang leaves a trace)
    src = os.path.join(P["analysis"], "talk.mp4")
    out_words = os.path.join(P["analysis"], "words.json")
    MODEL = []

    def get_model():
        if MODEL:
            return MODEL[0]
        try:
            import faster_whisper  # noqa: F401
        except ImportError:
            die("pip install faster-whisper   (GPU: also install CUDA 12 cuBLAS + cuDNN 9, see references/tools-setup.md)")
        print("whisper: loading (the first time it downloads the model, 1.6-3 GB) ...", flush=True)
        m, label = whisper_model(a.model)
        print(f"whisper {label}", flush=True)
        MODEL.append(m)
        return MODEL[0]

    if not a.raw and not os.path.exists(src):
        die("run prep.py first")
    if a.gaps_only:
        words = load(a.raw or out_words)
        if not os.path.exists(os.path.join(P["analysis"], "words_before_gaps.json")):
            save(words, os.path.join(P["analysis"], "words_before_gaps.json"))
    elif a.raw:
        words = load(a.raw)
    else:
        model = get_model()
        segs, info = model.transcribe(src, language=a.lang or None, word_timestamps=True, vad_filter=False,
                                      condition_on_previous_text=False, beam_size=5,
                                      initial_prompt=a.prompt or None)
        words = []
        for s in segs:
            for w in s.words or []:
                t = w.word.strip()
                if t:
                    words.append({"w": t, "s": round(w.start, 3), "e": round(w.end, 3), "p": round(w.probability, 3)})
        print(f"language={info.language} p={info.language_probability:.2f}")
        words = fix_offset(src, words, P)
    gap_rows = []
    if not a.no_gaps and os.path.exists(src):     # patch 129: holes with a voice in them are transcribed again on their own
        wo = os.path.join(P["analysis"], "word_offset.json")
        off = float((load(wo) if os.path.exists(wo) else {}).get("applied_s", 0) or 0)
        words, gap_rows = fill_gaps(P, src, words, a.lang, a.prompt,
                                    (lambda: None) if (a.raw and not a.gaps_only) else get_model, off)
        with open(os.path.join(P["analysis"], "gaps.json"), "w", encoding="utf-8") as f:
            json.dump(gap_rows, f, ensure_ascii=False, indent=1)
    save(words, out_words)
    listen = listen_list(words, gap_rows)
    with open(os.path.join(P["analysis"], "listen.txt"), "w", encoding="utf-8") as f:
        f.write("# LISTEN before the board (10 s by ear): holes, numbers, Latin words, low-confidence and gap-filled words "
                "(original seconds). Fix spelling in reel.json captions.fixes, missing lines in words.json.\n" + "\n".join(listen) + "\n")

    # take table: split on pauses > 0.6 s or sentence punctuation
    lines, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        gap = (nxt["s"] - w["e"]) if nxt else 99
        if gap > 0.6 or (re.search(r"[.!?؟،,]$", w["w"]) and gap > 0.15):
            lines.append(cur)
            cur = []
    if cur:
        lines.append(cur)
    out = ["# TAKE TABLE  (original seconds)  gap = silence before the line,  * = restart marker,  ?word = low confidence,  "
           "~word = found by the hole re-run",
           "#  start    end   gap  text"]
    prev = 0.0
    for ln in lines:
        txt = " ".join(("~" if w.get("gap") else "") + (("?" + w["w"]) if w.get("p", 1) < 0.4 else w["w"]) for w in ln)
        mark = "*" if RESTART.search(txt) else " "
        out.append(f"{ln[0]['s']:7.2f} {ln[-1]['e']:7.2f} {ln[0]['s'] - prev:5.1f} {mark}{txt}")
        prev = ln[-1]["e"]
    tt = os.path.join(P["analysis"], "transcript.txt")
    with open(tt, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print("\n".join(out))
    print(f"\n{len(words)} words -> {out_words}\ntable -> {tt}")
    holes = [x for x in listen if x.startswith("!")]
    print(f"listen list -> {os.path.join(P['analysis'], 'listen.txt')} ({len(listen) - len(holes)} words to check by ear"
          + (f", {len(holes)} hole(s) still empty" if holes else "") + ")")
    for h in holes:
        print(h)
    if a.gaps_only and any(r["filled"] for r in gap_rows) and os.path.exists(os.path.join(P["analysis"], "words_cut.json")):
        print("words.json changed: run cut.py again so words_cut.json (captions, anchors) has the new words")


if __name__ == "__main__":
    main()
