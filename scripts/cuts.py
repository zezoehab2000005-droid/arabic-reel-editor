#!/usr/bin/env python3
"""Step 1b «الكاتات» (patch 187): after the analysis, before any idea. A shoot with many videos / many takes is split into reels
and the take of every repeated line (the hook first) is picked BY A HUMAN (Ziad or the editor) in the app.

    python cuts.py <reel> --propose [--analysed <file in 01_raw>] [--prompt "<names>"] [--force]
    python cuts.py <reel> --status
    python cuts.py <reel> --propose --zip <shoot.zip>   # a WeTransfer zip read in place (only the approved ranges are written)
    python cuts.py <reel> --approve          # what the app's «تمام، كمّل» does (after saving the edited plan)

Reads   01_raw/* (every video), 02_analysis/words.json + talk.mp4 (the video analyze.py analysed)
Writes  03_plan/cuts_plan.json   (NOT 05_build/cuts.json: that one is cut.py's seam list)
        02_analysis/cuts/<sid>/02_analysis/{talk.mp4, words.json, ...}   the other videos: a small play copy + their transcript
        03_plan/CUTS.md          (after approval) the decided takes, for Claude

Auto-skip: ONE video, no line said twice, and no split into several reels -> {"auto_skipped": true, "decided": true}: nothing to do.
The proposal never removes or reorders words inside a take: it only groups repeated lines (text similarity of the transcript lines),
picks a default take per line (fewest fillers / restarts, complete, the later take on a tie) and proposes where one reel ends.
The human decides; Claude plans a reel only after "decided": true (gate: chat_block()).

Approval:
  * one reel, all from the analysed video -> stays in this folder; its takes go into cuts_plan.json "reels"[0]["takes"] + CUTS.md
  * otherwise each reel becomes its own reel folder ("<title> - ريل N"): its video hard-linked into 01_raw (the analysis files are
    copied when it is the analysed video, so nothing is analysed twice); a reel that mixes videos gets ONE joined raw made from the
    chosen ranges (+0.6 s of handle each side, source size / bit depth / colour tags kept, x264 crf 12: no visible loss).
    This folder then only holds the split ("children"); Claude never starts on it.
"""
import argparse
import datetime
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from _common import die, load, need, proj_paths, save  # noqa: E402

VIDEO = (".mp4", ".mov", ".mxf", ".m4v", ".mkv", ".avi")
PAD_IN, PAD_OUT = 0.12, 0.22      # same pads as cut.py
HANDLE = 0.6                      # joined raw: extra source seconds kept each side of a range
LINE_GAP = 0.6
FILLERS = {"اه", "ااه", "اااه", "امم", "ام", "مم", "ممم", "هممم", "اممم", "um", "umm", "uh", "uhm", "eh", "hmm", "erm", "ah"}
RESTART = re.compile(r"(من تاني|تاني من الأول|من الأول|من الاول|نعيد|هعيد|أعيد|اعيد|استنى|لا لا|ثانية واحدة|one more|again|take two)")
CTA = re.compile(r"(تواصل|راسلنا|تابع|تابعونا|فولو|follow|كلمنا|كلموني|اتصل|واتساب|whatsapp|لينك|link|الرقم|رقمنا|احجز|زوروا|زورونا|في البايو|bio)", re.I)
SPLIT_SCORE = 3.0                 # a reel ends at a break scoring at least this ...
MIN_REEL_S = 20.0                 # ... once the reel already has this much speech
MAX_REEL_S = 110.0                # past this the best break is taken anyway (x2 for a camera shoot: unpicked broken takes)
SKIP_MAX_S = 150.0                # one video without repeats longer than this is not auto-skipped when a split is proposed


# ---------------------------------------------------------------- text
def norm(t):
    t = re.sub(r"[ً-ْٰـ]", "", t.lower())
    t = re.sub(r"[إأآٱ]", "ا", t).replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    return re.sub(r"[^\w\s]", " ", t)


def stem(x):
    """Light prefix strip so "بالاستراتيجية الصح" and "باستراتيجية صح" are the same words (Client F: retakes said a bit differently)."""
    if len(x) > 4 and x[0] == "و":
        x = x[1:]
    for pre in ("بال", "لل", "فال", "كال", "ال"):
        if x.startswith(pre) and len(x) - len(pre) >= 3:
            return x[len(pre):]
    if x.startswith("ب") and len(x) >= 7:
        return x[1:]
    return x


def toks(words, keep_fillers=False):
    out = []
    for w in words:
        for x in norm(w["w"]).split():
            if keep_fillers or x not in FILLERS:
                out.append(stem(x))
    return out


NUM_WORDS = set(norm("واحد اتنين اثنين تلاتة ثلاثة اربعة خمسة ستة سبعة تمانية ثمانية تسعة عشرة عشر عشرين تلاتين ثلاثين اربعين خمسين "
                     "ستين سبعين تمانين ثمانين تسعين مية مائة ميتين الف الاف مليون مليار").split())


def nums(a):
    return {x for x in a if any(ch.isdigit() for ch in x) or x in NUM_WORDS}


CHARS = [False]     # set by propose() for a camera shoot (5+ clips)


def cover(a, b):
    """Share of a's tokens found in order in b (a short false start inside the start of the full line)."""
    if not a or not b or (nums(a) and nums(b) and nums(a) - nums(b)):
        return 0.0
    return sum(m.size for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()) / len(a)


def ratio(a, b):
    """Token similarity. Two lines with DIFFERENT numbers are not takes of one line ("قسط يبدأ من 847" / "قسط يبدأ من 945": a list
    read item by item, Client C Hyundai 2026-11-18): a retake repeats its numbers."""
    if not a or not b:
        return 0.0
    r = difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()
    # letters too, spaces ignored: Whisper writes one name as "اكس بوز" in one take and "اكسبوز" in the next (Client F)
    if CHARS[0]:      # camera shoots only: on single videos it grouped a vox-pop question asked to two people (Client H)
        r = max(r, 0.92 * difflib.SequenceMatcher(None, "".join(a), "".join(b), autojunk=False).ratio())
    na, nb = nums(a), nums(b)
    if na and nb and na != nb:
        r *= 0.3
    return r


# ---------------------------------------------------------------- sources
def raws(P):
    d = P["raw"]
    return sorted(f for f in os.listdir(d) if f.lower().endswith(VIDEO)) if os.path.isdir(d) else []


def media_seconds(path):
    try:
        r = subprocess.run([need("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                           capture_output=True, text=True, timeout=60)
        return float(r.stdout.strip() or 0)
    except Exception:  # noqa: BLE001
        return 0.0


def proxy(src, out):
    """A small H.264 play copy of a raw clip (the window cannot play HEVC / ProRes) that also feeds Whisper. Same timeline."""
    os.makedirs(os.path.dirname(out), exist_ok=True)
    vf = "scale='if(gt(iw,ih),960,-2)':'if(gt(iw,ih),-2,960)',format=yuv420p"
    r = subprocess.run([need("ffmpeg"), "-v", "error", "-y", "-i", src, "-map", "0:v:0", "-map", "0:a:0?", "-vf", vf,
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-c:a", "aac", "-b:a", "128k",
                        "-movflags", "+faststart", out + ".part.mp4"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        die(f"play copy failed for {os.path.basename(src)}: {(r.stderr or '')[-600:]}")
    os.replace(out + ".part.mp4", out)


def transcribe_source(mini, prompt):
    """transcribe.py on a mini project (02_analysis/talk.mp4 = the play copy): same Whisper, same offset fix, same hole re-run."""
    args = [sys.executable, os.path.join(HERE, "transcribe.py"), mini] + (["--prompt", prompt] if prompt else [])
    t0 = time.time()
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    if r.returncode:
        die(f"transcribe failed on {mini}:\n{((r.stdout or '') + (r.stderr or ''))[-1500:]}")
    print(f"    transcribed in {time.time() - t0:.0f}s", flush=True)


# A shoot that arrives as a big WeTransfer zip is read IN PLACE (the disk may not hold it unpacked: 2026-11-24 Client F, 39 GB zip, 31 GB
# free): 01_raw/_zip_sources.json = {"zip": path, "members": [{name, off, size}]} (stored members only). A source's "file" is then
# "zip:<name>"; only the ranges a human approves are ever written to disk (the joined raw of each reel).
ZIPS = "_zip_sources.json"
BIG = 2 ** 31            # ffmpeg's subfile protocol fails past 2 GB: such a member is copied out to a temp file while it is read


def zip_register(p, zpath):
    """01_raw/_zip_sources.json for the video members of a STORED zip (local header offsets computed once)."""
    import struct
    import zipfile
    z = zipfile.ZipFile(zpath)
    mem = []
    with open(zpath, "rb") as f:
        for i in z.infolist():
            if not i.filename.lower().endswith(VIDEO) or i.filename.endswith("/"):
                continue
            if i.compress_type != zipfile.ZIP_STORED:
                die(f"{i.filename} is compressed inside the zip: unpack it instead")
            f.seek(i.header_offset)
            h = f.read(30)
            n, e = struct.unpack("<HH", h[26:30])
            mem.append({"name": os.path.basename(i.filename), "off": i.header_offset + 30 + n + e, "size": i.file_size})
    mem.sort(key=lambda m: m["name"])
    save({"zip": os.path.abspath(zpath), "members": mem}, os.path.join(proj_paths(p)["raw"], ZIPS))
    print(f"{len(mem)} video(s) registered from {zpath} ({sum(m['size'] for m in mem) / 1e9:.1f} GB, not unpacked)")


def zip_members(P):
    f = os.path.join(P["raw"], ZIPS)
    if not os.path.exists(f):
        return None, []
    d = load(f)
    return d["zip"], d["members"]


class SrcInput:
    """with SrcInput(p, file) as path: an ffmpeg input for a source: the real file, a subfile:// view into the zip, or (a zip member
    over 2 GB) a temp copy that is deleted afterwards."""
    def __init__(self, p, file, tmpdir=None):
        self.p, self.file, self.tmp = p, file, None
        self.tmpdir = tmpdir or proj_paths(p)["raw"]

    def __enter__(self):
        if not self.file.startswith("zip:"):
            return os.path.join(self.p, self.file)
        z, mem = zip_members(proj_paths(self.p))
        m = next(x for x in mem if x["name"] == self.file[4:])
        if m["size"] < BIG:
            return f"subfile,,start,{m['off']},end,{m['off'] + m['size']},,:{z}"
        self.tmp = os.path.join(self.tmpdir, "_tmp_" + m["name"])
        print(f"    copying {m['name']} out of the zip for a moment ({m['size'] / 1e9:.1f} GB)", flush=True)
        with open(z, "rb") as f, open(self.tmp, "wb") as g:
            f.seek(m["off"])
            left = m["size"]
            while left:
                b = f.read(min(left, 64 << 20))
                g.write(b)
                left -= len(b)
        return self.tmp

    def __exit__(self, *a):
        if self.tmp and os.path.exists(self.tmp):
            os.remove(self.tmp)


def gather(p, analysed=None, prompt=""):
    """[{id, file, play, words_path, words, dur, analysed}] for every video in 01_raw (+ the zip's members; shoot order = name order)."""
    P = proj_paths(p)
    files = raws(P)
    z, mem = zip_members(P)
    items = [(f, "01_raw/" + f, None) for f in files] + [(m["name"], "zip:" + m["name"], m) for m in mem]
    items.sort(key=lambda x: x[0].lower())
    if not items:
        die(f"no video in {P['raw']}")
    if analysed is None and files and os.path.exists(os.path.join(P["analysis"], "words.json")):
        analysed = files[0]
    out, todo = [], []
    for i, (name, file, m) in enumerate(items, 1):
        sid = f"s{i}"
        if m is None and name == analysed:
            play, wp = "02_analysis/talk.mp4", "02_analysis/words.json"
            if not os.path.exists(os.path.join(p, wp)):
                die("02_analysis/words.json missing: run analyze.py first")
        else:
            mini = os.path.join(P["analysis"], "cuts", sid)
            play = f"02_analysis/cuts/{sid}/02_analysis/talk.mp4"
            wp = f"02_analysis/cuts/{sid}/02_analysis/words.json"
            stamp = os.path.join(mini, "source.json")
            if m is None:
                st = os.stat(os.path.join(P["raw"], name))
                key = {"file": name, "size": st.st_size, "mtime": int(st.st_mtime)}
            else:
                key = {"file": file, "size": m["size"], "zip": z}
            if not (os.path.exists(os.path.join(p, wp)) and os.path.exists(stamp) and load(stamp) == key):
                todo.append((name, file, mini, play, stamp, key))
        out.append({"id": sid, "file": file, "play": play, "words_path": wp, "analysed": m is None and name == analysed})

    def make(t):
        name, file, mini, play, stamp, key = t
        print(f"... {name}: play copy + transcript", flush=True)
        os.makedirs(os.path.join(mini, "02_analysis"), exist_ok=True)
        if not os.path.exists(os.path.join(p, play)) or not os.path.exists(stamp + ".play"):
            with SrcInput(p, file, tmpdir=mini) as inp:
                proxy(inp, os.path.join(p, play))
            save(key, stamp + ".play")
        transcribe_source(mini, prompt)
        save(key, stamp)
    if todo:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(2) as ex:       # 2 at a time: the GPU holds two Whisper models, decoding runs on the CPU meanwhile
            list(ex.map(make, todo))
    for s in out:
        s["words"] = [w for w in load(os.path.join(p, s["words_path"])) if str(w.get("w", "")).strip()]
        s["dur"] = round(media_seconds(os.path.join(p, s["play"])), 2)
    return out


# ---------------------------------------------------------------- lines -> slots
def split_lines(src):
    """Transcript lines of one source (same rule as transcribe.py's take table: pause > 0.6 s or sentence punctuation)."""
    ws, lines, cur = src["words"], [], []
    for i, w in enumerate(ws):
        cur.append(w)
        nxt = ws[i + 1] if i + 1 < len(ws) else None
        gap = (nxt["s"] - w["e"]) if nxt else 99
        if gap > LINE_GAP or (re.search(r"[.!?؟،,]$", w["w"]) and gap > 0.15):
            lines.append(cur)
            cur = []
    if cur:
        lines.append(cur)
    return mark_chatter([mk_line(src["id"], ln) for ln in lines])


def mk_line(sid, ws, chat=False):
    t, tw = [], []
    for k, w in enumerate(ws):
        for x in toks([w]):
            t.append(x)
            tw.append(k)
    return {"src": sid, "words": ws, "s": ws[0]["s"], "e": ws[-1]["e"], "t": t, "tw": tw, "text": " ".join(w["w"] for w in ws),
            "chat": chat}


# Whisper's inventions on silence / noise (Client F 2026-11-24: in 20 of 35 clips) and its repetition loops ("مو مو مو ...",
# "نجحنا في الأموال" x13): never content, so they never make a take longer or a line "said twice".
HALLU = [norm(x).split() for x in ("اشتركوا في القناة", "ترجمة نانسي قنقر", "نانسي قنقر", "شكرا للمشاهدة", "موسيقى", "مرحبا بكم",
                                    "الى اللقاء", "subtitles by")]
# the crew between takes ("مرة ثانية", "يلا", "عيد من أول", "اوكي"): its own line, dropped by default, visible in the app
CHAT1 = set(norm("اوكي اوك ok okay يلا يالا يله يللا حسنا حسناً لحظه لحظة شكرا جميل عيد اعيد اكشن action").split())
CHAT_N = [norm(x).split() for x in ("مرة ثانية", "مرة تانية", "مرة واحدة", "من جديد", "عيد من اول", "قول من اول", "خلنا نعيد",
                                     "مرة ثانيه")]


def clean_words(ws):
    """(words without Whisper's inventions, how many were dropped)."""
    wn = [" ".join(norm(w["w"]).split()) for w in ws]
    drop = [False] * len(ws)
    for ph in HALLU:
        n = len(ph)
        for i in range(len(ws) - n + 1):
            if wn[i:i + n] == ph:
                for k in range(i, i + n):
                    drop[k] = True
    for n in (1, 2, 3, 4):                    # a loop: the same 1-4 words again and again (n=1: 4+ times, longer: 6+ times)
        need = 4 if n == 1 else 6
        i = 0
        while i + n <= len(ws):
            k = i + n
            while k + n <= len(ws) and wn[k:k + n] == wn[i:i + n]:
                k += n
            if (k - i) // n >= need and any(wn[i:i + n]):
                for q in range(i + n, k):
                    drop[q] = True
                i = k
            else:
                i += 1
    keep = [w for w, d in zip(ws, drop) if not d]
    return keep, len(ws) - len(keep)


def mark_chatter(lines):
    """Cut the crew's words out of the lines: a run of chatter words becomes its own line with "chat": True. A chatter word inside a
    fluent sentence (both neighbours closer than 0.25 s and not chatter) stays content ("تمام" said in a line is the client's)."""
    out = []
    for ln in lines:
        ws = ln["words"]
        wn = [" ".join(norm(w["w"]).split()) for w in ws]
        flag = [x in CHAT1 for x in wn]
        for ph in CHAT_N:
            n = len(ph)
            for i in range(len(ws) - n + 1):
                if wn[i:i + n] == ph:
                    for k in range(i, i + n):
                        flag[k] = True
        for i in range(1, len(ws) - 1):
            if flag[i] and not flag[i - 1] and not flag[i + 1] and ws[i]["s"] - ws[i - 1]["e"] < 0.25 and ws[i + 1]["s"] - ws[i]["e"] < 0.25:
                flag[i] = False
        if not any(flag):
            out.append(ln)
            continue
        run, cur = [], None
        for w, f in zip(ws, flag):
            if run and f != cur:
                out.append(mk_line(ln["src"], run, chat=cur))
                run = []
            run.append(w)
            cur = f
        if run:
            out.append(mk_line(ln["src"], run, chat=cur))
    return out


def cut_line(ln, ti):
    """Split a line before token ti -> [left, right] (None when the split would leave an empty side)."""
    if ti <= 0 or ti >= len(ln["t"]):
        return None
    k = ln["tw"][ti]
    if k <= 0 or k >= len(ln["words"]):
        return None
    return [mk_line(ln["src"], ln["words"][:k], ln.get("chat")), mk_line(ln["src"], ln["words"][k:], ln.get("chat"))]


WIN = 6         # tokens: a passage this long said again = a retake (a line can start a retake in the MIDDLE of an earlier line)


def split_retakes(lines):
    """Lines come from pauses, and a speaker often restarts without one, or re-says only the end of a long line. Cut lines where a
    passage is said again so the line-level match below sees whole takes: (1) a restart inside one line ("لو قلت لك في لو قلت لك في
    مطور"), (2) line j re-says the tail of an earlier line i -> i is cut where that tail starts, and j where the re-said part ends."""
    for _ in range(5000):      # every cut restarts the scan (a 4-min clip of retakes needs hundreds)
        changed = False
        for j, ln in enumerate(lines):                       # (1) the same 4 tokens again within 30 tokens of the same line
            if ln.get("chat"):
                continue
            t = ln["t"]
            for p in range(2, len(t) - 3):
                q = next((q for q in range(max(0, p - 30), p) if t[q:q + 4] == t[p:p + 4]), None)
                if q is not None:
                    parts = cut_line(ln, p)
                    if parts:
                        lines[j:j + 1] = parts
                        changed = True
                    break
            if changed:
                break
        if changed:
            continue
        for j in range(len(lines)):                           # (2) j starts by re-saying the middle / end of an earlier line i
            tj = lines[j]["t"]
            if len(tj) < WIN or lines[j].get("chat"):
                continue
            head = tj[:WIN + 2]
            best = (0.0, None, None)
            for i in range(j):
                ti = lines[i]["t"]
                for p in range(0, len(ti) - 3):
                    if ti[p] not in head[:3]:
                        continue
                    r = ratio(head, ti[p:p + len(head)])
                    if r > best[0] + (0.02 if p else 0):     # the START of a line wins a tie: re-saying a whole line is not a cut
                        best = (r, i, p)
            r, i, p = best
            if i is not None and r >= 0.75 and p > 0:
                parts = cut_line(lines[i], p)
                if parts:
                    lines[i:i + 1] = parts
                    changed = True
                    break
        if changed:
            continue
        for j in range(len(lines)):                           # (3) j re-says a whole earlier line, then goes on with new words
            tj = lines[j]["t"]
            for i in range(j):
                ti = lines[i]["t"]
                if len(ti) < WIN or len(tj) <= len(ti) + 3 or ratio(ti, tj[:len(ti)]) < 0.75:
                    continue
                sm = difflib.SequenceMatcher(None, ti, tj, autojunk=False)
                end = max((b.b + b.size for b in sm.get_matching_blocks() if b.size), default=0)
                if end < len(tj) - 3:
                    parts = cut_line(lines[j], end)
                    if parts:
                        lines[j:j + 1] = parts
                        changed = True
                        break
            if changed:
                break
        if not changed:
            break
    return lines


def match(lines, j):
    """Best earlier match of line j: (score, i, k, kind). k = how many consecutive earlier lines j re-says (a take split differently)."""
    tj = lines[j]["t"]
    if len(tj) < 3 or lines[j].get("chat"):
        return (0, None, 1, "")
    best = (0, None, 1, "")
    for i in range(j):
        ti = lines[i]["t"]
        if len(ti) < 2 or lines[i].get("chat"):
            continue
        si, sj = int(lines[i]["src"][1:]), int(lines[j]["src"][1:])
        # near = the same clip within 45 s, or the next clips (a camera shoot = one clip per take: C0913, C0914 ...)
        near = (si == sj and lines[j]["s"] - lines[i]["e"] < 45) or 0 < sj - si <= 2
        thr = 0.7 if near else 0.78      # 0.6 grouped a vox-pop question asked to two people (Client H) once words were stemmed
        cand = []
        acc = []
        for k in range(1, 4):            # j re-says lines i .. i+k-1 (consecutive in the same source, all before j)
            q = i + k - 1
            if q >= j or lines[q]["src"] != lines[i]["src"]:
                break
            acc = acc + lines[q]["t"]
            cand.append((ratio(tj, acc), k, "full"))
        if len(tj) < len(ti):            # j is a part / false start of i
            cand.append((ratio(tj, ti[:len(tj) + 1]) * (0.85 if len(tj) >= 4 else 0.7), 1, "part"))
        elif len(ti) >= 3:               # i was a false start of j ("يعني لو قلت لك" -> "لو قلت لك في مطور ...")
            cand.append((cover(ti, tj[:len(ti) + 2]) * (0.9 if len(ti) >= 4 else 0.8), 1, "restart"))
        for sc, k, kind in cand:
            if sc >= thr and sc > best[0]:
                best = (sc, i, k, kind)
    return best


def build_slots(lines, many=False):
    """Slots in shoot order. Each slot: primary = the first time the content was said (line indexes), options = every take of it."""
    owner = {}                 # line index -> slot object
    slots = []
    for j in range(len(lines)):
        sc, i, k, kind = match(lines, j)
        if i is None:
            s = {"primary": [j], "options": [[j]]}
            slots.append(s)
            owner[j] = s
            continue
        targets = []
        for q in range(i, i + k):
            s = owner[q]
            if s not in targets:
                targets.append(s)
        if len(targets) > 1:     # j re-says several slots at once: merge them, every older option keeps the rest of the content
            order = sorted(targets, key=lambda s: slots.index(s))
            prim = [x for s in order for x in s["primary"]]
            opts = []
            for n, s in enumerate(order):
                for o in s["options"]:
                    if o == s["primary"]:
                        continue
                    opts.append([x for m, s2 in enumerate(order) for x in (o if m == n else s2["primary"])])
            m = {"primary": prim, "options": [prim] + opts}
            first = slots.index(order[0])
            for s in order:
                slots.remove(s)
            slots.insert(first, m)
            for x in [x for o in m["options"] for x in o]:
                owner[x] = m
            target = m
        else:
            target = targets[0]
        target["options"].append([j])
        owner[j] = target
    # a leftover single line that is mostly a part of a nearby multi-take slot (a broken / reworded take) joins it as one more take
    def near(a, b):
        sa, sb = int(lines[a]["src"][1:]), int(lines[b]["src"][1:])
        return (sa == sb and abs(lines[a]["s"] - lines[b]["s"]) < 90) or abs(sa - sb) <= 3
    for s in list(slots):
        if len(s["options"]) != 1 or lines[s["primary"][0]].get("chat"):
            continue
        tj = [t for x in s["primary"] for t in lines[x]["t"]]
        if len(tj) < 3:
            continue
        best, bt = 0.0, None
        for o in slots:
            if o is s or len(o["options"]) < 2:
                continue
            if not any(near(x, y) for x in s["primary"] for oo in o["options"] for y in oo):
                continue
            sc = max(cover(tj, [t for x in oo for t in lines[x]["t"]]) for oo in o["options"])
            if sc > best:
                best, bt = sc, o
        if bt is not None and best >= (0.5 if many else 0.7):     # a camera shoot is full of broken takes
            bt["options"].append(list(s["primary"]))
            slots = [x for x in slots if x is not s]
    # consecutive single-take slots that are also consecutive lines of one source = one body segment
    out = []
    for s in slots:
        prev = out[-1] if out else None
        if (prev and len(prev["options"]) == 1 and len(s["options"]) == 1
                and bool(lines[prev["primary"][0]].get("chat")) == bool(lines[s["primary"][0]].get("chat"))
                and lines[prev["primary"][-1]]["src"] == lines[s["primary"][0]]["src"]
                and s["primary"][0] == prev["primary"][-1] + 1):
            prev["primary"] = prev["primary"] + s["primary"]
            prev["options"] = [prev["primary"]]
        else:
            out.append(s)
    return out


def ranges_of(lines, idx, sources):
    """Line indexes -> [{src, in, out}] (consecutive lines of one source = one range; pads never reach a neighbouring word)."""
    out, run = [], []
    for x in idx:
        if run and (lines[x]["src"] != lines[run[-1]]["src"] or x != run[-1] + 1):
            out.append(run)
            run = []
        run.append(x)
    if run:
        out.append(run)
    res = []
    for r in out:
        sid = lines[r[0]]["src"]
        ws = next(s for s in sources if s["id"] == sid)["words"]
        w0, w1 = lines[r[0]]["words"][0], lines[r[-1]]["words"][-1]
        k0, k1 = ws.index(w0), ws.index(w1)
        lo = ws[k0 - 1]["e"] + 0.02 if k0 > 0 else 0.0
        hi = ws[k1 + 1]["s"] - 0.02 if k1 + 1 < len(ws) else w1["e"] + 1.0
        dur = next(s for s in sources if s["id"] == sid)["dur"] or hi
        a = round(max(lo, w0["s"] - PAD_IN, 0.0), 2)
        b = round(min(hi, w1["e"] + PAD_OUT, dur), 2)
        res.append({"src": sid, "in": a, "out": max(b, round(a + 0.2, 2))})
    return res


def score_option(lines, o, longest):
    ws = [w for x in o for w in lines[x]["words"]]
    allt = toks(ws, keep_fillers=True)
    t = [x for x in allt if x not in FILLERS]
    fill = len(allt) - len(t)
    rep = sum(1 for a, b in zip(t, t[1:]) if a == b)                 # "انا انا" stutter
    rst = len(RESTART.findall(" ".join(lines[x]["text"] for x in o)))
    lowp = sum(1 for w in ws if w.get("p", 1) < 0.4)
    comp = len(t) / max(1, longest)
    sc = 2.0 * min(1.0, comp) - 0.35 * fill - 0.4 * rep - 0.6 * rst - 0.15 * lowp
    why = []
    if comp < 0.8:
        why.append("ناقصة")
    if fill:
        why.append(f"{fill} تهتهة")
    if rep:
        why.append(f"{rep} تكرار كلمة")
    if rst:
        why.append("فيها إعادة")
    if lowp:
        why.append(f"{lowp} كلمة مش واضحة")
    return round(sc, 2), "، ".join(why) or "نضيفة"


# ---------------------------------------------------------------- reels
def propose_reels(slots, lines, many=False):
    """Split the slots (shoot order) into reels at the strongest breaks: a CTA just said, a new video, a long pause, a new topic.
    many = a camera shoot (5+ clips, one clip per take): a new clip or a pause between takes means little, a CTA a lot (Client F 2026-11-24:
    the old weights made 17 reels out of 3 scripts). The crew's lines (role chatter) ride along and never decide a break."""
    def dur(s):
        if s.get("drop"):
            return 0.0
        o = s["options"][s["pick"]]
        return sum(r["out"] - r["in"] for r in o["ranges"])

    def text(s):
        return s["options"][s["pick"]]["text"]

    real = [s for s in slots if s["role"] != "chatter"]
    reels, cur, cur_s, whys = [], [], 0.0, []
    for s in slots:
        prevs = [x for x in cur if x["role"] != "chatter"]
        if prevs and s["role"] != "chatter":
            prev = prevs[-1]
            pl, nl = lines[prev["primary"][-1]], lines[s["primary"][0]]
            score, why = 0.0, []
            if pl["src"] != nl["src"]:
                score += 0.5 if many else 2.0
                why.append("فيديو جديد")
            else:
                gap = nl["s"] - pl["e"]
                if gap >= 4:
                    score += min(1.0, gap / 20) if many else min(3.0, gap / 4)
                    why.append(f"سكتة {gap:.0f} ث")
            if CTA.search(" ".join(text(prev).split()[-14:])):
                score += 2.5 if many else 1.5
                why.append("الكلام اللي قبله دعوة للتواصل")
            if len(s["options"]) >= 3:
                score += 0.5 if many else 1.0
                why.append("جملة اتعادت كتير (شكلها هوك)")
            k = real.index(s)
            before = set(t for x in prevs[-4:] for i in x["primary"] for t in lines[i]["t"] if len(t) > 3)
            after = set(t for x in real[k:k + 4] for i in x["primary"] for t in lines[i]["t"] if len(t) > 3)
            if before and after:
                jac = len(before & after) / len(before | after)
                if jac < 0.06:
                    score += 1.0
                    why.append("موضوع مختلف")
            if (score >= SPLIT_SCORE and cur_s >= MIN_REEL_S) or cur_s >= MAX_REEL_S * (4 if many else 1):
                reels.append({"slots": cur, "why": whys})
                cur, cur_s = [], 0.0
                whys = why if score >= SPLIT_SCORE else ["الريل طول أكتر من دقيقتين"]
        cur.append(s)
        cur_s += dur(s)
    if cur:
        reels.append({"slots": cur, "why": whys})
    return reels


def propose(p, analysed=None, prompt="", force=False):
    P = proj_paths(p)
    out = os.path.join(P["plan"], "cuts_plan.json")
    if os.path.exists(out) and not force:
        plan = load(out)
        print(summary(plan) + "\n(already in 03_plan/cuts_plan.json: --force proposes again)")
        return plan
    mp = os.path.join(P["plan"], "meta.json")
    meta = load(mp) if os.path.exists(mp) else {}
    if not force and (meta.get("auto_sent") or os.path.exists(os.path.join(P["plan"], "reel.json"))):
        print("cuts: this reel is already being planned / built: no cuts step (--force to propose anyway)")
        return None
    if meta.get("kind") == "music":
        print("cuts: music-only reel: no cuts step")
        return None
    sources = gather(p, analysed, prompt)
    many = len(sources) > 4
    CHARS[0] = many
    dropped = 0
    for s in sources:
        s["words"], d = clean_words(s["words"])
        dropped += d
    if dropped:
        print(f"cuts: {dropped} invented word(s) left out (Whisper on silence: «اشتركوا في القناة», loops)")
    lines = []
    for s in sources:
        lines += split_lines(s)
    lines = split_retakes(lines)
    slots_raw = build_slots(lines, many=len(sources) > 4)
    slots = []
    for n, s in enumerate(slots_raw, 1):
        longest = max(len([t for x in o for t in lines[x]["t"]]) for o in s["options"])
        opts = []
        for o in s["options"]:
            sc, why = score_option(lines, o, longest)
            opts.append({"ranges": ranges_of(lines, o, sources), "text": " ".join(lines[x]["text"] for x in o), "score": sc, "why": why,
                         "lines": o})
        best = max(range(len(opts)), key=lambda k: (opts[k]["score"], k))          # tie -> the later take
        chat = all(lines[x].get("chat") for x in s["primary"])
        slots.append({"id": f"k{n}", "role": "chatter" if chat else "body", "pick": best, "drop": chat, "options": opts,
                      "primary": s["primary"]})
    if many:
        # a camera shoot: a leftover line whose words are already in a PICKED take nearby is a broken take of it -> off by default
        # (nothing said is lost: the picked take carries it); very short / unclear leftovers too. All stay visible, ↩ brings them back.
        picked = [(sl, [t for x in sl["primary"] for t in lines[x]["t"]],
                   [t for o in [slots_raw[k]["options"][sl["pick"]]] for x in o for t in lines[x]["t"]])
                  for k, sl in enumerate(slots)]
        for k, sl in enumerate(slots):
            if sl["role"] == "chatter" or len(sl["options"]) > 1:
                continue
            tj = picked[k][1]
            ws = [w for x in sl["primary"] for w in lines[x]["words"]]
            mp = sum(w.get("p", 1) for w in ws) / max(1, len(ws))
            src_k = int(lines[sl["primary"][0]]["src"][1:])
            red = any(cover(tj, pt) >= 0.6 for m, (o, _, pt) in enumerate(picked)
                      if m != k and len(o["options"]) > 1 and abs(int(lines[o["primary"][0]]["src"][1:]) - src_k) <= 3)
            if red or len(tj) <= 2 or mp < 0.5:
                sl["drop"] = True
                sl["options"][0]["why"] = "مكرر في تيك متختار" if red else "قصير / مش واضح"
    reels = propose_reels(slots, lines, many=many)
    plan_reels = []
    for n, r in enumerate(reels, 1):
        ss = r["slots"]
        real = [x for x in ss if x["role"] != "chatter"]
        if real:
            real[0]["role"] = "hook"
        if len(real) > 1 and CTA.search(" ".join(real[-1]["options"][real[-1]["pick"]]["text"].split()[-14:])):
            real[-1]["role"] = "cta"
        for s in ss:
            s.pop("primary", None)
            for o in s["options"]:
                o.pop("lines", None)
        plan_reels.append({"id": f"r{n}", "title": f"ريل {n}", "why": r["why"], "slots": ss})
    repeats = sum(1 for s in slots if len(s["options"]) > 1 and s["role"] != "chatter")
    speech = sum(r["out"] - r["in"] for s in slots if not s["drop"] for r in s["options"][s["pick"]]["ranges"])
    plan = {"version": 1, "made": datetime.datetime.now().isoformat(timespec="seconds"),
            "sources": [{k: s[k] for k in ("id", "file", "play", "words_path", "dur", "analysed")} for s in sources],
            "reels": plan_reels, "repeats": repeats, "decided": False, "auto_skipped": False}
    skip = len(sources) == 1 and repeats == 0 and (len(plan_reels) == 1 or speech <= SKIP_MAX_S)
    if skip:
        plan.update(auto_skipped=True, decided=True, decided_at=plan["made"], by="auto",
                    reels=[{"id": "r1", "title": "ريل 1", "why": [], "slots": [s for r in plan_reels for s in r["slots"]]}])
        for s in plan["reels"][0]["slots"][1:]:
            s["role"] = "body" if s["role"] == "hook" else s["role"]
    save(plan, out)
    print(summary(plan))
    return plan


# ---------------------------------------------------------------- read / approve
def summary(plan):
    if not plan:
        return "cuts: none"
    if plan.get("auto_skipped"):
        return "CUTS: auto-skipped (one video, no line said twice): nothing to choose, continue as usual."
    if plan.get("children"):
        return "CUTS: this shoot was SPLIT into reels: " + "، ".join(plan["children"]) + ". Never plan this folder: work in those reels."
    tk = [r for r in plan.get("reels") or [] if r.get("takes")]
    if plan.get("decided") and tk:
        r = tk[0]
        return ("CUTS: DECIDED by a human (03_plan/CUTS.md): reel.json \"takes\" = exactly these, in this order"
                + (f" (split from {plan['from_parent']})" if plan.get("from_parent") else "") + "\n"
                + "\n".join(f"  {t['role']:<4} {t['a']:7.2f} {t['b']:7.2f}  {t['note']}" for t in r["takes"]))
    s = [f"CUTS: {len(plan['sources'])} video(s), {plan.get('repeats', 0)} line(s) said more than once, {len(plan['reels'])} reel(s) proposed"
         f" -> {'DECIDED' if plan.get('decided') else 'WAITING for Ziad / the editor in the app (tab 1, «الكاتات»): do not plan yet'}"]
    for r in plan["reels"]:
        tot = sum(x["out"] - x["in"] for sl in r["slots"] if not sl.get("drop") for x in sl["options"][sl["pick"]]["ranges"])
        s.append(f"  {r['title']}: {len(r['slots'])} part(s), ~{tot:.0f} s" + (f"  (starts here because: {'، '.join(r['why'])})" if r.get("why") else ""))
        for sl in r["slots"]:
            o = sl["options"][sl["pick"]]
            alt = f"  [{len(sl['options'])} takes, picked {sl['pick'] + 1}]" if len(sl["options"]) > 1 else ""
            s.append(f"    {'x ' if sl.get('drop') else ''}{sl['role']:<4} {o['ranges'][0]['src']} {o['ranges'][0]['in']:7.2f}{alt}  {o['text'][:90]}")
    return "\n".join(s)


def read(p):
    f = os.path.join(p, "03_plan", "cuts_plan.json")
    try:
        return load(f) if os.path.exists(f) else None
    except Exception:  # noqa: BLE001
        return None


def chat_block(p):
    """None = Claude may start; "wait" = cuts proposed, a human has not approved them; "split" = this folder was split into reels."""
    plan = read(p)
    if not plan:
        return None
    if plan.get("children"):
        return "split"
    return None if plan.get("decided") else "wait"


ROLES = ("hook", "body", "cta", "chatter")


def validate(plan):
    """Shape + values of a cuts plan (the page saves it, and since patch 193 a remote editor can too). 193b: the page puts role into a
    class attribute: only a known role is kept (anything else = body), drop is a bool, titles / texts are capped strings."""
    if not isinstance(plan, dict) or not isinstance(plan.get("reels"), list) or not isinstance(plan.get("sources"), list):
        raise ValueError("cuts plan: bad shape")
    sids = {s["id"] for s in plan["sources"]}
    for r in plan["reels"]:
        if not isinstance(r, dict) or not isinstance(r.get("slots") or [], list):
            raise ValueError("cuts plan: bad shape")
        r["title"] = str(r.get("title") or "")[:200]
        for sl in r.get("slots") or []:
            if not isinstance(sl, dict) or not sl.get("options") or not isinstance(sl["options"], list):
                raise ValueError("cuts plan: a part without takes")
            sl["role"] = sl.get("role") if sl.get("role") in ROLES else "body"
            sl["drop"] = bool(sl.get("drop"))
            sl["pick"] = max(0, min(int(sl.get("pick") or 0), len(sl["options"]) - 1))
            for o in sl["options"]:
                if not isinstance(o, dict) or not isinstance(o.get("ranges"), list):
                    raise ValueError("cuts plan: a take without a cut")
                o["text"] = str(o.get("text") or "")[:4000]
                for x in o["ranges"]:
                    if not isinstance(x, dict):
                        raise ValueError("cuts plan: bad cut")
                    if x["src"] not in sids:
                        raise ValueError(f"cuts plan: unknown video {x['src']}")
                    x["in"], x["out"] = round(max(0.0, float(x["in"])), 2), round(float(x["out"]), 2)
                    if x["out"] - x["in"] < 0.1:
                        raise ValueError("cuts plan: a cut shorter than 0.1 s")
    return plan


def kept(r):
    """[(slot, range)] of a reel in order, dropped parts left out."""
    return [(sl, x) for sl in r.get("slots") or [] if not sl.get("drop") for x in sl["options"][sl["pick"]]["ranges"]]


def takes_md(title, takes, srcname):
    rows = "\n".join(f"| {n} | {t['role']} | {t['a']:.2f} | {t['b']:.2f} | {t['note']} |" for n, t in enumerate(takes, 1))
    return (f"# CUTS (decided by a human in the app, {datetime.datetime.now():%Y-%m-%d %H:%M}): {title}\n\n"
            f"Video: `{srcname}`. These ranges ARE the reel's content, in this order. reel.json \"takes\" = exactly these (a/b in "
            f"original seconds of 02_analysis/talk.mp4). You may split a range to drop a SILENCE inside it and cut.py moves edges to "
            f"the quiet; never drop, add or reorder words, never swap a take: Ziad picked them.\n\n"
            f"| # | role | a | b | said |\n|---|---|---|---|---|\n{rows}\n")


def link_or_copy(a, b):
    try:
        os.link(a, b)
    except OSError:
        shutil.copy2(a, b)


def join_raw(p, plan, reel_kept, out):
    """One raw made of the chosen ranges of several videos (+HANDLE s each side). Returns the takes re-timed to that file."""
    P = proj_paths(p)
    src = {s["id"]: s for s in plan["sources"]}
    pieces = []                       # [sid, a, b, [(slot, range)]]
    for sl, x in reel_kept:
        sd = src[x["src"]]["dur"] or x["out"] + HANDLE
        a, b = max(0.0, x["in"] - HANDLE), min(sd, x["out"] + HANDLE)
        if pieces and pieces[-1][0] == x["src"] and a <= pieces[-1][2] and x["in"] >= pieces[-1][1]:
            pieces[-1][2] = max(pieces[-1][2], b)
            pieces[-1][3].append((sl, x))
        else:
            pieces.append([x["src"], a, b, [(sl, x)]])
    import contextlib
    with contextlib.ExitStack() as stack:      # each video opened once (a zip member over 2 GB is copied out once, then deleted)
        inp = {sid: stack.enter_context(SrcInput(p, src[sid]["file"], tmpdir=os.path.dirname(out)))
               for sid in dict.fromkeys(pc[0] for pc in pieces)}
        first = inp[pieces[0][0]]
        pr = subprocess.run([need("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
                             "stream=width,height,pix_fmt,r_frame_rate,color_primaries,color_transfer,color_space:stream_side_data=rotation",
                             "-of", "json", first], capture_output=True, text=True)
        st = (json.loads(pr.stdout or "{}").get("streams") or [{}])[0]
        w, h = int(st.get("width") or 1080), int(st.get("height") or 1920)
        rot = next((abs(int(float(d.get("rotation", 0)))) for d in st.get("side_data_list") or [] if "rotation" in d), 0)
        if rot in (90, 270):
            w, h = h, w
        fps = st.get("r_frame_rate") or "30/1"
        ten = "10" in (st.get("pix_fmt") or "")
        cmd, fc = [need("ffmpeg"), "-v", "error", "-y"], []
        for n, (sid, a, b, _) in enumerate(pieces):          # one input per piece, seeked (frame-exact when re-encoding): no decode from 0
            cmd += ["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", inp[sid]]
            fc.append(f"[{n}:v:0]setpts=PTS-STARTPTS,scale={w}:{h}:force_original_aspect_ratio=decrease,"
                      f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps}[v{n}];"
                      f"[{n}:a:0]asetpts=PTS-STARTPTS,aresample=48000,apad,atrim=0:{b - a:.3f}[a{n}];")
        fc.append("".join(f"[v{n}][a{n}]" for n in range(len(pieces))) + f"concat=n={len(pieces)}:v=1:a=1[v][a]")
        tags = []
        for k, flag in (("color_primaries", "-color_primaries"), ("color_transfer", "-color_trc"), ("color_space", "-colorspace")):
            if st.get(k) and st[k] != "unknown":
                tags += [flag, st[k]]
        cmd += ["-filter_complex", "".join(fc), "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium", "-crf", "12",
                "-pix_fmt", "yuv420p10le" if ten else "yuv420p", *tags, "-c:a", "aac", "-b:a", "320k", "-ac", "2", "-movflags", "+faststart", out]
        print(f"... joining {len(pieces)} piece(s) from {len(inp)} video(s) -> {os.path.basename(out)}", flush=True)
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode:
            raise RuntimeError(f"join failed: {(r.stderr or '')[-800:]}")
    takes, t0 = [], 0.0
    for sid, a, b, ks in pieces:
        for sl, x in ks:
            takes.append({"a": round(t0 + x["in"] - a, 2), "b": round(t0 + min(x["out"], b) - a, 2), "role": sl["role"],
                          "note": sl["options"][sl["pick"]]["text"][:80]})
        t0 += b - a
    return takes


COPY_ANALYSIS = ("talk.mp4", "talk_hi.mp4", "words.json", "transcript.txt", "word_offset.json", "listen.txt", "gaps.json", "face.json",
                 "burned.json", "sheet_raw.jpg", "whisper.log", "color_check.json", "grade.txt")
COPY_PLAN = ("vision.md", "vision_ideas.json", "client_brief.md", "brief.md",
             "SHOOT.md", "client_scripts.txt", "brand.json", "style.json")   # patch 190: the shoot sheet + client script + identity go too
COPY_PLAN_DIRS = ("vision_frames", "client_chat", "fonts")
COPY_ASSET_DIRS = ("broll", "refs", "logo", "music")   # patch 190: real b-roll etc. follow the cut (hard links, no extra space)


def approve(p, plan=None, by=""):
    """Save + carry out the human's cuts. Returns {"mode": "here"|"split", "children": [folder names]}."""
    import locanda as L
    P = proj_paths(p)
    plan = validate(plan or read(p) or die("no cuts plan"))
    if plan.get("children"):
        raise ValueError("الكاتات دي اتعملت قبل كده والريلز اتعملت")
    reels = [r for r in plan["reels"] if kept(r)]
    if not reels:
        raise ValueError("مفيش ولا ريل فيه كلام: رجّع جزء على الأقل")
    src = {s["id"]: s for s in plan["sources"]}
    now = datetime.datetime.now().isoformat(timespec="seconds")
    plan.update(decided=True, decided_at=now, by=by or plan.get("by") or "")
    out_p = os.path.join(P["plan"], "cuts_plan.json")
    used = [{x["src"] for _, x in kept(r)} for r in reels]
    if len(reels) == 1 and len(used[0]) == 1 and src[next(iter(used[0]))]["analysed"]:
        r = reels[0]
        r["takes"] = [{"a": x["in"], "b": x["out"], "role": sl["role"], "note": sl["options"][sl["pick"]]["text"][:80]} for sl, x in kept(r)]
        save(plan, out_p)
        with open(os.path.join(P["plan"], "CUTS.md"), "w", encoding="utf-8") as f:
            f.write(takes_md(r["title"], r["takes"], src[next(iter(used[0]))]["file"]))
        return {"mode": "here", "children": []}
    meta = load(os.path.join(P["plan"], "meta.json")) if os.path.exists(os.path.join(P["plan"], "meta.json")) else {}
    client = meta.get("client") or os.path.basename(os.path.dirname(os.path.dirname(os.path.abspath(p))))
    base = meta.get("title") or re.sub(r"^\d{4}-\d{2}-\d{2} ", "", os.path.basename(os.path.abspath(p)))
    children = []
    for r, u in zip(reels, used):
        title = f"{base} - {r.get('title') or 'ريل'}"
        q = None
        for n in range(1, 30):
            t = title if n == 1 else f"{title} ({n})"
            if not os.path.exists(os.path.join(os.path.dirname(os.path.abspath(p)), f"{datetime.date.today():%Y-%m-%d} {L.safe(t)}")):
                q = L.cmd_new_reel(argparse.Namespace(client=client, title=t, video=[], move=False))
                break
        if not q:
            raise RuntimeError(f"no free name for {title}")
        Q = proj_paths(q)
        try:
            if len(u) == 1 and not src[next(iter(u))]["file"].startswith("zip:"):
                s = src[next(iter(u))]
                rawname = os.path.basename(s["file"])
                link_or_copy(os.path.join(p, s["file"]), os.path.join(Q["raw"], rawname))
                adir = P["analysis"] if s["analysed"] else os.path.join(p, os.path.dirname(s["words_path"]))
                for f in COPY_ANALYSIS:
                    if f == "talk.mp4" and not s["analysed"]:
                        continue                     # the play copy is small: prep makes the real talk.mp4 in the new reel
                    if os.path.exists(os.path.join(adir, f)):
                        shutil.copy2(os.path.join(adir, f), os.path.join(Q["analysis"], f))
                takes = [{"a": x["in"], "b": x["out"], "role": sl["role"], "note": sl["options"][sl["pick"]]["text"][:80]}
                         for sl, x in kept(r)]
            else:
                rawname = f"{L.safe(r.get('title') or 'reel')}_joined.mp4"
                takes = join_raw(p, plan, kept(r), os.path.join(Q["raw"], rawname))
            for f in COPY_PLAN:
                if os.path.exists(os.path.join(P["plan"], f)):
                    shutil.copy2(os.path.join(P["plan"], f), os.path.join(Q["plan"], f))
            for d in COPY_PLAN_DIRS:
                if os.path.isdir(os.path.join(P["plan"], d)) and not os.path.exists(os.path.join(Q["plan"], d)):
                    shutil.copytree(os.path.join(P["plan"], d), os.path.join(Q["plan"], d))
            for f in os.listdir(P["plan"]):                  # patch 190: the client's script file (.docx / .pdf) too
                if f.lower().endswith((".docx", ".pdf")) and os.path.isfile(os.path.join(P["plan"], f)):
                    shutil.copy2(os.path.join(P["plan"], f), os.path.join(Q["plan"], f))
            for d in COPY_ASSET_DIRS:
                sd = os.path.join(P["assets"], d)
                for root, _, files in (os.walk(sd) if os.path.isdir(sd) else ()):
                    td = os.path.join(Q["assets"], d, os.path.relpath(root, sd))
                    os.makedirs(td, exist_ok=True)
                    for fn in files:
                        if not os.path.exists(os.path.join(td, fn)):
                            link_or_copy(os.path.join(root, fn), os.path.join(td, fn))
            child = {"version": 1, "made": now, "decided": True, "decided_at": now, "by": plan.get("by", ""),
                     "from_parent": os.path.basename(os.path.abspath(p)), "auto_skipped": False,
                     "sources": [{"id": "s1", "file": "01_raw/" + rawname, "play": "02_analysis/talk.mp4",
                                  "words_path": "02_analysis/words.json", "dur": 0, "analysed": True}],
                     "reels": [{"id": "r1", "title": r.get("title"), "why": r.get("why") or [], "takes": takes,
                                "slots": [{"role": sl["role"], "text": sl["options"][sl["pick"]]["text"]} for sl in r["slots"] if not sl.get("drop")]}]}
            save(child, os.path.join(Q["plan"], "cuts_plan.json"))
            with open(os.path.join(Q["plan"], "CUTS.md"), "w", encoding="utf-8") as f:
                f.write(takes_md(r.get("title") or "", takes, "01_raw/" + rawname))
            cm = load(os.path.join(Q["plan"], "meta.json"))
            cm.update(cuts_parent=os.path.basename(os.path.abspath(p)), cuts_reel=r["id"])
            for k in ("kind", "pace", "ai_edit", "lang"):     # patch 189: "lang" too (an English shoot stays English)
                if meta.get(k):
                    cm[k] = meta[k]
            save(cm, os.path.join(Q["plan"], "meta.json"))
        except Exception:
            shutil.rmtree(q, ignore_errors=True)
            raise
        r["child"] = os.path.basename(q)
        children.append(os.path.basename(q))
    plan["children"] = children
    save(plan, out_p)
    meta["cuts_split"] = children
    save(meta, os.path.join(P["plan"], "meta.json"))
    return {"mode": "split", "children": children}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("reel")
    ap.add_argument("--propose", action="store_true")
    ap.add_argument("--approve", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--analysed")
    ap.add_argument("--prompt", default="")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--zip", help="read the videos straight from this (stored) zip, never unpacked: 01_raw/_zip_sources.json")
    a = ap.parse_args()
    from locanda import find
    p = find(a.reel)
    if a.zip:
        zip_register(p, a.zip)
    if a.approve:
        print(json.dumps(approve(p), ensure_ascii=False))
    elif a.propose:
        propose(p, a.analysed, a.prompt, a.force)
    else:
        print(summary(read(p)))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
