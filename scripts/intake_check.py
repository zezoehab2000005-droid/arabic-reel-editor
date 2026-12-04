#!/usr/bin/env python3
"""What is MISSING or UNSURE before the scene plan, so Claude ASKS Ziad (one questions.json card) instead of guessing.
Client G 2026-10-12: the "raw" was a downloaded, already edited Instagram reel (720x1280, 1 Mbps, burned captions), the Rawasi font
and the logo were missing, the 12 reference videos linked in the identity PDF were never downloaded, the look asked for collage with
no picture to cut, and the talk had two numbers. The plan went ahead on guesses; the scenes came out as small stock icons.

    python intake_check.py <reel>                                  list the open items (gate.py prints them before the board gate)
    python intake_check.py <reel> --done raw links --said "<Ziad's answer>"   record his answer: that item stops printing

Item ids: vision (Ziad's requests before work: 03_plan/vision.md), raw, brief, tbd, logo, fonts, links, refs (client-wide: recorded in <client>/_learn/intake.json) and material, abstract,
words (this reel: 03_plan/intake.json). build.py repeats `material` as a WARNING and flags scenes built from stock icons only. Exit 0 always.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys

from _common import load, proj_paths, save

CLIENT_IDS = ("logo", "fonts", "links", "refs")
PICTURE_LOOK = re.compile(r"collage|كولاج|cut[- ]?outs?|كات ?آ?وت|كت ?اوت|مقصوص|قصاصات|scrapbook|mixed media|ميكسد ميديا|torn paper|"
                          r"ورق ممزق|photo ?montage|فوتو ?مونتاج", re.I)
DOWNLOADER = re.compile(r"snapgram|snapinsta|savefrom|ssstik|snaptik|sssinstagram|igram|fastdl|saveig|tikmate|musicaldown|y2mate|"
                        r"yt1s|ssyoutube|instadownload|reelsaver|savetik|tiktokio|insta_?save|_ig_|^ig_", re.I)
PIC_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif", ".heic")
VID_EXT = (".mp4", ".mov", ".m4v", ".webm", ".mkv")


def client_dir(P):
    reels = os.path.dirname(P["root"].rstrip("/\\"))
    return os.path.dirname(reels) if os.path.basename(reels) == "reels" else None


def _read(f):
    try:
        return open(f, encoding="utf-8").read()
    except OSError:
        return ""


def look_text(cdir):
    """Everything that says how the client's reels should LOOK: style.json look (approved or proposed), client.json do / tone,
    notes.md likes and client rules."""
    if not cdir:
        return ""
    parts = []
    st = os.path.join(cdir, "style.json")
    if os.path.exists(st):
        lk = load(st).get("look") or ""
        parts.append(lk if isinstance(lk, str) else " ".join(str(v) for k, v in lk.items() if k != "approved"))
    cj = os.path.join(cdir, "client.json")
    if os.path.exists(cj):
        c = load(cj)
        parts += [str(x) for x in c.get("do", [])] + [str(c.get("tone", ""))]
    parts.append(_read(os.path.join(cdir, "notes.md")))
    return "\n".join(parts)


def pictures(P):
    """Picture / video material this reel can cut into scenes: 04_assets (not refs/, the start frames for AI prompts) + img items."""
    n = 0
    for dp, dn, fn in os.walk(P["assets"]):
        dn[:] = [d for d in dn if d != "refs"]
        n += sum(f.lower().endswith(PIC_EXT + VID_EXT) for f in fn)
    rp = os.path.join(P["plan"], "reel.json")
    if os.path.exists(rp):
        for b in load(rp).get("beats", []):
            if isinstance(b, dict):
                n += sum(1 for it in (b.get("items") or []) if isinstance(it, dict) and it.get("img"))
    return n


def answered(P):
    out = {}
    cdir = client_dir(P)
    for f in ([os.path.join(cdir, "_learn", "intake.json")] if cdir else []) + [os.path.join(P["plan"], "intake.json")]:
        if os.path.exists(f):
            out.update(load(f))
    return out


def _raw_info(f):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=bit_rate",
                            "-of", "json", f], capture_output=True, text=True, timeout=30)
        d = json.loads(r.stdout or "{}")
        s = (d.get("streams") or [{}])[0]
        return int(s.get("width") or 0), int(s.get("height") or 0), float((d.get("format") or {}).get("bit_rate") or 0) / 1e6
    except Exception:  # noqa: BLE001
        return 0, 0, 0.0


def checks(P, all_items=False):
    """[(id, "MISSING"|"UNSURE", text)] for everything Claude should ask before planning scenes; answered ids are dropped."""
    out, cdir = [], client_dir(P)
    raws = [f for f in (os.listdir(P["raw"]) if os.path.isdir(P["raw"]) else []) if f.lower().endswith(VID_EXT)]
    for f in raws:
        w, h, mbps = _raw_info(os.path.join(P["raw"], f))
        why = []
        if DOWNLOADER.search(f):
            why.append("the file name comes from a social-media downloader")
        if w and min(w, h) < 1080:
            why.append(f"it is {w}x{h} (soft once scaled to 1080x1920)")
        if mbps and mbps < 4 and min(w, h) >= 1:
            why.append(f"{mbps:.1f} Mbps (a camera file is 8-50)")
        if why:
            out.append(("raw", "MISSING", f"the raw '{f}' looks like a downloaded copy, not the camera original: {'; '.join(why)}. Already "
                        "edited (burned captions, graphics, music)? Ask for the clean camera file; if there is none, agree with Ziad what "
                        "the scenes must cover BEFORE planning them (covering old graphics decides where scenes go, not the idea)."))
            break
    try:      # patch 132 (CRIT-4): burned_text.py found captions / titles printed in the footage (02_analysis/burned.json)
        bj = os.path.join(P["analysis"], "burned.json")
        bands = [b for b in (json.load(open(bj, encoding="utf-8")).get("bands") or []) if b.get("kind") == "changing"] if os.path.exists(bj) else []
        if bands:
            out.append(("burned", "UNSURE", "the footage has text burned into it (" + ", ".join(f"y {b['y0']}-{b['y1']} for {b['seconds']} s"
                        for b in bands[:3]) + ", 02_analysis/burned.json): ask for a clean file; if there is none, decide with Ziad BEFORE "
                        "the scenes: the captions move off that band or a plate covers it (overlap_check.py reports new text on it)."))
    except Exception:  # noqa: BLE001
        pass
    vis = _read(os.path.join(P["plan"], "vision.md"))
    if not re.sub(r"(?m)^#.*$|^\s*[-*]\s*$", "", vis).strip():
        out.append(("vision", "UNSURE", "Ziad's vision for this video is not written yet (03_plan/vision.md): ask him FIRST, before any idea, for "
                    "everything he wants (requests, how he imagines the video and its edit, must / never, the mood, a moment he already sees) "
                    "and for a Frame.io link of the client's earlier videos with review notes (references/frameio.md). He may say 'مفيش': "
                    "then write that line and go on."))
    brief = _read(os.path.join(P["plan"], "brief.md"))
    m = re.search(r"\*\*Missing:\*\*\s*(.+)", brief)
    if m and m.group(1).strip(" .-"):
        out.append(("brief", "MISSING", f"brief.md lists as missing: {m.group(1).strip()[:220]}. Ask for each, with what you use meanwhile."))
    tbd = [t.strip(" -*") for t in re.findall(r"([\w؀-ۿ /]+?):\**\s*(?:TBD\b|\?\?)", brief)]
    if tbd:
        out.append(("tbd", "UNSURE", "brief.md still says TBD for: " + ", ".join(t[:30] for t in tbd[:6]) + ". Ask (one line each) or state the default."))
    if cdir:
        cj = os.path.join(cdir, "client.json")
        c = load(cj) if os.path.exists(cj) else {}
        if c and not str(c.get("logo") or "").strip():
            out.append(("logo", "MISSING", "the client's logo file (client.json 'logo' is empty): ask for it (SVG / PNG) or confirm reels go without a logo."))
        from _hf import resolve
        gone = sorted({ff.get("file", "") for role in (c.get("fonts") or {}).values() if isinstance(role, dict)
                       for ff in role.get("faces", []) if ff.get("file") and not os.path.exists(resolve(ff["file"], cdir))})
        if gone:
            out.append(("fonts", "MISSING", "font files named in client.json are not on disk: " + ", ".join(os.path.basename(g) for g in gone[:4])))
        import brand_links
        bl = brand_links.summary(cdir)
        if bl:
            out.append(("links", "MISSING", bl))
        elif not brand_links.ref_videos(cdir):
            out.append(("refs", "UNSURE", "no reference reels for this client: ask Ziad for 2-3 reels the client likes (or say you use the "
                        "general library: references/ref-index.md)."))
    look = look_text(cdir)
    pics = pictures(P)
    hit = PICTURE_LOOK.search(look)
    if hit and not pics:
        out.append(("material", "MISSING", f"the client's look asks for '{hit.group(0)}' and this reel has no picture to cut (04_assets is empty, no img "
                    "items). Code alone draws flat stock icons, not collage. Ask for material: the client's product / app screens, photos, "
                    "screenshots, a paper texture, or approve AI stills (nano-banana-prompts.md); cut-outs with cutout.py."))
    wj = os.path.join(P["analysis"], "words.json")
    words = load(wj) if os.path.exists(wj) else []
    nums = sum(1 for x in words if re.search(r"[0-9٠-٩]", str(x.get("w", ""))))
    if words and nums < 3 and not pics:
        out.append(("abstract", "UNSURE", f"the talk is abstract ({nums} number(s) in {len(words)} words) and there is no picture material yet. Ask what "
                    "the scenes can be made of (screens, products, data, the client's photos, AI stills). Without it, plan typography- and "
                    "speaker-led scenes with ONE big idea each, never small icons on an empty background."))
    tx = "\n".join(ln for ln in _read(os.path.join(P["analysis"], "transcript.txt")).splitlines() if not ln.startswith("#"))
    low = len(re.findall(r"(?:^|\s)\?[^\s=]", tx))
    if low >= 5:
        out.append(("words", "UNSURE", f"{low} low-confidence words in the transcript (?word in 02_analysis/transcript.txt): ask Ziad to check names, "
                    "terms and the dialect (Whisper sometimes writes fusha for dialect), or proofread the captions against the audio."))
    if all_items:
        return out
    done = answered(P)
    return [x for x in out if x[0] not in done]


def collage_warning(P):
    """build.py WARNING: the look wants pictures and the reel has none (unless Ziad answered the `material` item)."""
    x = [c for c in checks(P) if c[0] == "material"]
    return ("COLLAGE LOOK WITHOUT PICTURES: " + x[0][2]) if x else ""


def report(P):
    items = checks(P)
    if not items:
        return []
    return (["ASK ZIAD FIRST (missing / unsure): put these in ONE 03_plan/questions.json card, each with the default you will use if he "
             "skips it; never plan around a guess. After he answers: intake_check.py $P --done <id...> --said \"<his words>\""]
            + [f"  - [{i}] {lvl}: {txt}" for i, lvl, txt in items])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--done", nargs="*", default=[])
    ap.add_argument("--said", default="")
    a = ap.parse_args()
    P = proj_paths(a.project)
    if a.done:
        if len(a.said.strip()) < 2:
            sys.exit("--said: quote Ziad's answer")
        cdir = client_dir(P)
        now = datetime.datetime.now().isoformat(timespec="seconds")
        for scope in ("client", "reel"):
            ids = [i for i in a.done if (i in CLIENT_IDS) == (scope == "client")]
            if not ids:
                continue
            f = os.path.join(cdir, "_learn", "intake.json") if scope == "client" and cdir else os.path.join(P["plan"], "intake.json")
            d = load(f) if os.path.exists(f) else {}
            d.update({i: {"said": a.said, "at": now} for i in ids})
            os.makedirs(os.path.dirname(f), exist_ok=True)
            save(d, f)
        print(f"[OK] recorded: {', '.join(a.done)}")
    print("\n".join(report(P)) or "intake: nothing missing or unsure")


if __name__ == "__main__":
    main()
