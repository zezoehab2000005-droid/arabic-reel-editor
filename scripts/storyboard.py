#!/usr/bin/env python3
"""Storyboard of the motion scenes: 3 real frames per scene (setup / action / payoff) BEFORE the full build.

    python storyboard.py <project> [--all]

Run after build.py. For every motion beat (scene, custom, kinetic; --all = every beat) it snapshots three moments,
then writes
  05_build/storyboard/board.jpg       one row per scene, 3 frames, Latin labels (Claude LOOKS at this)
  05_build/storyboard/storyboard.html the same frames + the spoken line + the idea / frame notes in Arabic (Ziad opens it)
Frame notes come from the beat's optional fields:
  "idea": "one line: what the scene means",   "story": ["setup ...", "action ...", "payoff ..."]
Takes ~20-40 s (snapshots only, no video render). Ziad approves the board before the preview render.
Behind-the-speaker beats (patch 128): build.py puts a still matte of him on exactly these 3 moments (cutout.py board_stills),
so the board shows the text BEHIND him as the final will; each such frame is tagged "still matte" (board.jpg) / a note in the
figcaption, and "CUT-OUT PENDING" when there is none (REEL_BOARD_MATTE=0, or a still failed). Reads 05_build/behind_status.json.

Transition clips (patch 126, OPT-IN so the board does not get slower by default):
    python storyboard.py <project> --clips        the board + the clips
    python storyboard.py <project> --clips-only   only the clips, added to the board that exists (the app's button)
One ~1.2 s low-res clip (360x640, 15 fps, no sound) around every full-scene start / end and animated speaker grow from
05_build/boundaries.json (build.py, patch 125): 05_build/storyboard/tx/txNN.mp4 + tx/clips.json, and a "الانتقالات" section at the
end of storyboard.html (a play button each; a yellow playhead bar, the red tick = the boundary). Stills cannot show how a scene
comes in or leaves; these do, before the preview. build_all.py --board makes them too, ON by default since patch 134 (Ziad); reel.json "board_clips": false (or
REEL_BOARD_CLIPS=0) turns them off. Never fails the board: a clip that cannot be made is reported and skipped.
"""
import argparse
import glob
import html
import os
import re
import shutil
import subprocess
import sys

from _common import hf_cmd, load, proj_paths
from sync import Sync

MOTION = ("scene", "custom", "kinetic", "broll")


def npx():
    return shutil.which("npx") or shutil.which("npx.cmd") or sys.exit("Node.js not found (npx)")


def moments(t, d):
    a = t + min(0.45, d * 0.18)
    b = t + d * 0.55
    c = t + max(d - 0.35, d * 0.8)
    return [round(a, 2), round(b, 2), round(c, 2)]


def behind_status(P):
    """Patch 128: build.py's 05_build/behind_status.json rows ({bid, t, dur, cut, stills}); [] when missing (an older build)."""
    try:
        return load(os.path.join(P["build"], "behind_status.json")).get("rows") or []
    except Exception:  # noqa: BLE001
        return []


def behind_tag(r, x):
    """(Latin tag for board.jpg, Arabic note for storyboard.html) of one frame of a behind beat, or None."""
    st = r.get("beh")
    if not st:
        return None
    if st.get("cut") == "fresh":
        return ("cut-out", "قص المتكلم الكامل")
    if any(abs(float(m) - x) < 0.006 for m in st.get("stills") or []):
        return ("still matte", "قص ثابت للفريم ده بس (القص الكامل بعد موافقة البورد)")
    return ("CUT-OUT PENDING", "القص لسه ما اتعملش: الكلام مرسوم فوقه في الفريم ده")


def data_uri(png, width=360):
    """The frame as a small JPEG data URI: storyboard.html must be ONE self-contained file, because viewers that open a
    local html (the Claude browser pane, a phone, an email attachment) do not load the sibling png files."""
    import base64
    import io
    from PIL import Image
    im = Image.open(png).convert("RGB")
    im = im.resize((width, round(im.height * width / im.width)))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=82)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


# ---------------------------------------------------------------- transition clips (patch 126, FINDINGS #16 / MGV-6)
CLIP_HALF, CLIP_W, CLIP_H = 0.6, 360, 640


def boundaries(P, plan):
    """[{t, kind, enter: [...], leave: [...]}] from 05_build/boundaries.json: every full-scene start / end (not in the reel's first /
    last 0.15 s; two within 0.1 s = one) and every animated speaker grow. enter / leave name the beats that start / end there with
    their in / out ("-" = none set: a hard cut unless the scene's own js moves it)."""
    bp = os.path.join(P["build"], "boundaries.json")
    if not os.path.exists(bp):
        return []
    bd = load(bp)
    D = float(bd.get("D") or 0)
    held = {k: float(v) for k, v in (bd.get("held") or {}).items()}
    beats = sorted(plan.get("beats", []), key=lambda x: float(x["t"]))     # same order (and bNN ids) as build.py

    def name(i, b):
        return str(b.get("id") or f"b{i:02d}")

    def end(i, b):
        return float(b["t"]) + float(b.get("dur", 2.5))
    # a held end sits under the next scene's entrance (patch 125): the visible boundary there is that start, not the held end
    marks = [(float(x), "start") for x in bd.get("starts", [])]
    marks += [(float(x), "end") for x in bd.get("ends", []) if not any(abs(float(x) - h) <= 0.01 for h in held.values())]
    marks += [(float(g[0]), "grow") for g in bd.get("grows", [])]
    # every full-scene end as planned (a held scene's planned end = where the next one starts)
    full_ends = [x for x, k in marks if k == "end"] + [end(i, b) for i, b in enumerate(beats) if f"b{i:02d}" in held]
    out, seen = [], []
    for x, kind in sorted(marks):
        if x <= 0.15 or (D and x >= D - 0.15) or any(abs(x - y) < 0.1 for y in seen):
            continue
        seen.append(x)
        near = lambda k: any(abs(y - x) < 0.1 for y, k_ in marks if k_ == k)   # noqa: E731
        if near("grow"):
            kind = "grow"
        elif near("start") and any(abs(y - x) < 0.1 for y in full_ends):
            kind = "swap"     # one full scene hands over to the next
        elif near("start"):
            kind = "start"
        enter = [f'{name(i, b)} {b.get("type")} · in: {b.get("in") or "-"}' for i, b in enumerate(beats)
                 if abs(float(b["t"]) - x) <= 0.06]
        leave = [f'{name(i, b)} {b.get("type")} · out: {b.get("out") or "-"}' for i, b in enumerate(beats)
                 if abs(end(i, b) - x) <= 0.06 or abs(held.get(f"b{i:02d}", -9) - x) <= 0.06]
        if kind == "grow":
            enter.insert(0, "speaker grows to full")
        out.append({"t": round(x, 3), "kind": kind, "enter": enter, "leave": leave})
    return out


def _snap(hfdir, ts, outdir):
    """{t: png} for every moment: hyperframes snapshot in parallel runs (REEL_SNAP_PARALLEL, default 3), like the board frames."""
    shutil.rmtree(outdir, ignore_errors=True)
    n = max(1, min(int(os.environ.get("REEL_SNAP_PARALLEL", "3")), len(ts)))
    procs = [subprocess.Popen([*hf_cmd(), "snapshot", "--at", ",".join(f"{x:.3f}" for x in ts[k::n]), "--no-end", "--describe", "false",
                               "-o", os.path.join(outdir, f"p{k}")], cwd=hfdir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
             for k in range(n)]
    for pr in procs:
        try:
            pr.wait(timeout=900)
        except subprocess.TimeoutExpired:
            pr.kill()
    found = {}
    for f in glob.glob(os.path.join(outdir, "**", "frame-*-at-*.png"), recursive=True):
        m = re.search(r"-at-([\d.]+)s\.png$", f)
        if m:
            k = min(ts, key=lambda x: abs(x - float(m.group(1))))
            if abs(k - float(m.group(1))) < 0.01:
                found[k] = f
    return found


def _save_clips(out, res):
    import json
    with open(os.path.join(out, "clips.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    return res


def boundary_clips(P, plan):
    """The clips: snapshots at 15 fps (REEL_BOARD_CLIP_FPS) over +-0.6 s of each boundary, resized to 360x640 with a playhead bar
    (red tick = the boundary), encoded H.264 by ffmpeg. Writes tx/clips.json and returns it; never raises."""
    import tempfile
    import time
    t0 = time.time()
    out = os.path.join(P["build"], "storyboard", "tx")
    os.makedirs(out, exist_ok=True)
    idx = os.path.join(P["build"], "hf", "index.html")
    res = {"made_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "page_mtime": round(os.path.getmtime(idx), 1) if os.path.exists(idx) else 0,
           "fps": 0, "clips": [], "boundaries": 0, "error": ""}
    try:
        bl = boundaries(P, plan)
        res["boundaries"] = len(bl)
        if not bl:
            res["error"] = "no full-scene boundary (05_build/boundaries.json missing or empty: run build.py, patch 125+)"
            print("board clips: " + res["error"])
            return _save_clips(out, res)
        ff = shutil.which("ffmpeg")
        if not ff:
            res["error"] = "ffmpeg not found"
            print("! board clips: ffmpeg not found")
            return _save_clips(out, res)
        fps = max(6, min(30, int(os.environ.get("REEL_BOARD_CLIP_FPS", "15"))))
        res["fps"] = fps
        D = float(load(os.path.join(P["build"], "boundaries.json")).get("D") or 1e9)
        nfr = int(round(2 * CLIP_HALF * fps)) + 1
        per = [[round(min(max(0.0, x["t"] - CLIP_HALF + j / fps), D - 0.034), 3) for j in range(nfr)] for x in bl]
        ts = sorted({t for v in per for t in v})
        snapdir = os.path.join(out, "_snap")
        shots = _snap(os.path.join(P["build"], "hf"), ts, snapdir)
        from PIL import Image, ImageDraw
        for k, x in enumerate(bl):
            fr = [shots.get(t) for t in per[k]]
            have = sum(1 for f in fr if f)
            name = f"tx{k + 1:02d}.mp4"
            if have < len(fr) * 0.8:
                print(f"! board clip at {x['t']:.2f}s: only {have} of {len(fr)} frames were captured, skipped")
                continue
            with tempfile.TemporaryDirectory() as td:
                last = next(f for f in fr if f)
                for j, f in enumerate(fr):
                    last = f or last
                    im = Image.open(last).convert("RGB").resize((CLIP_W, CLIP_H))
                    dr = ImageDraw.Draw(im)
                    dr.rectangle([0, CLIP_H - 8, CLIP_W, CLIP_H], fill=(20, 20, 20))
                    dr.rectangle([0, CLIP_H - 8, round(CLIP_W * j / max(1, len(fr) - 1)), CLIP_H], fill=(245, 213, 71))
                    bx = round(CLIP_W * (x["t"] - per[k][0]) / max(0.01, per[k][-1] - per[k][0]))
                    dr.rectangle([bx - 1, CLIP_H - 16, bx + 1, CLIP_H], fill=(255, 70, 70))
                    im.save(os.path.join(td, f"f{j:03d}.png"))
                r = subprocess.run([ff, "-v", "error", "-y", "-framerate", str(fps), "-i", os.path.join(td, "f%03d.png"), "-c:v", "libx264",
                                    "-preset", "veryfast", "-crf", "27", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                                    os.path.join(out, name)], capture_output=True, text=True, timeout=120)
            if r.returncode or not os.path.exists(os.path.join(out, name)):
                print(f"! board clip at {x['t']:.2f}s: ffmpeg failed: {(r.stderr or '')[-200:]}")
                continue
            res["clips"].append({**x, "file": "tx/" + name, "t0": per[k][0], "t1": per[k][-1]})
        shutil.rmtree(snapdir, ignore_errors=True)
        print(f"board clips (patch 126): {len(res['clips'])} of {len(bl)} boundaries, {len(ts)} frames at {fps} fps, "
              f"{time.time() - t0:.0f}s -> 05_build/storyboard/tx/")
    except Exception as e:  # noqa: BLE001  (an extra never fails the board)
        res["error"] = str(e)[:300]
        print(f"! board clips failed: {e}")
    return _save_clips(out, res)


def tx_section(P, res):
    """The clips as one self-contained section at the end of storyboard.html (data URIs, like the frames: the board is ONE file).
    It is not a `<section><h2>مشهد` row, so the app's parser skips it (the app reads tx/clips.json)."""
    import base64
    clips = (res or {}).get("clips") or []
    if not clips:
        return ""
    sb = os.path.join(P["build"], "storyboard")
    figs = []
    for c in clips:
        f = os.path.join(sb, c["file"])
        if not os.path.exists(f):
            continue
        with open(f, "rb") as fh:
            uri = "data:video/mp4;base64," + base64.b64encode(fh.read()).decode("ascii")
        kind = {"start": "دخول مشهد", "end": "خروج مشهد", "swap": "مشهد ← مشهد", "grow": "المتكلم بيكبر"}.get(c["kind"], c["kind"])
        lines = "".join(f"<br>⟵ {html.escape(x)}" for x in c.get("leave", [])) + "".join(f"<br>⟶ {html.escape(x)}" for x in c.get("enter", []))
        figs.append(f'<figure><video src="{uri}" controls loop muted playsinline preload="metadata" '
                    f'style="width:270px;height:480px;border-radius:10px;background:#333"></video>'
                    f'<figcaption><b>{kind}</b> <span class="t">{c["t"]:.2f}s</span>{lines}</figcaption></figure>')
    return (f'<section class="tx"><h2>الانتقالات <small>كليب ~1.2 ث حوالين كل دخول / خروج لمشهد كامل ({len(figs)})، '
            f'الخط الأحمر تحت = لحظة الانتقال</small></h2><div class="row">{"".join(figs)}</div></section>')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--clips", action="store_true", help="patch 126: also a ~1.2 s low-res clip per full-scene boundary (opt-in)")
    ap.add_argument("--clips-only", action="store_true", help="patch 126: only the boundary clips, added to the existing board")
    a = ap.parse_args()
    P = proj_paths(a.project)
    from gate import require
    require(P, "scenes", "storyboard.py")
    hfdir = os.path.join(P["build"], "hf")
    rp = os.path.join(P["build"], "plan_resolved.json")
    if not os.path.exists(rp):
        sys.exit("run build.py first")
    plan = load(rp)
    if a.clips_only:
        hp = os.path.join(P["build"], "storyboard", "storyboard.html")
        res = boundary_clips(P, plan)
        if os.path.exists(hp):
            with open(hp, encoding="utf-8") as f:
                doc = f.read()
            doc = re.sub(r'<section class="tx">.*?</section>', "", doc, flags=re.S)
            st = os.stat(hp)
            with open(hp, "w", encoding="utf-8") as f:
                f.write(doc.replace("</html>", tx_section(P, res) + "</html>"))
            # same frames, same rows: keep the board's time, or the app takes it for a NEW board (a new review round) after Ziad sent notes
            os.utime(hp, (st.st_atime, st.st_mtime))
            print(f"-> {hp} (transition clips {'added' if res.get('clips') else 'removed: none made'})")
        else:
            print("! no storyboard.html yet: the clips are in 05_build/storyboard/tx/ (run storyboard.py for the board)")
        return
    words = load(os.path.join(P["analysis"], "words_cut.json"))
    S = Sync(words)
    beats = [b for b in plan.get("beats", []) if a.all or b.get("type") in MOTION]
    if not beats:
        sys.exit("no motion beats in reel.json (scene / custom / kinetic): nothing to storyboard")
    rows = []
    beh = behind_status(P)
    for k, b in enumerate(beats):
        t, d = float(b["t"]), float(b.get("dur", 2))
        rows.append({"n": k + 1, "b": b, "t": t, "d": d, "ts": moments(t, d), "said": S.said(t, t + d),
                     "beh": next((r for r in beh if b.get("behind") and abs(float(r["t"]) - t) < 0.002), None)})
    ts = sorted({x for r in rows for x in r["ts"]})
    snapdir = os.path.join(hfdir, "snapshots")
    if os.path.isdir(snapdir):
        for f in glob.glob(os.path.join(snapdir, "frame-*.png")):
            os.remove(f)
    def collect():
        found = {}
        for f in glob.glob(os.path.join(snapdir, "**", "frame-*-at-*.png"), recursive=True):
            m = re.search(r"-at-([\d.]+)s\.png$", f)
            if m:
                found[round(float(m.group(1)), 2)] = f
        return found

    # Each snapshot waits for a page load + seek (about 2.5 s each), so the moments are split over parallel Chrome instances.
    # REEL_SNAP_PARALLEL=1 gives the old single run; if frames go missing the single run is used as a fallback.
    n = max(1, min(int(os.environ.get("REEL_SNAP_PARALLEL", "3")), len(ts)))
    for d in glob.glob(os.path.join(snapdir, "p[0-9]*")):
        shutil.rmtree(d, ignore_errors=True)
    print("$ hyperframes snapshot --at <%d moments> in %d parallel run(s)" % (len(ts), n))
    procs = [subprocess.Popen([*hf_cmd(), "snapshot", "--at", ",".join(map(str, ts[k::n])), "--no-end", "--describe", "false", "-o", os.path.join(snapdir, f"p{k}")],
                              cwd=hfdir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for k in range(n)]
    for pr in procs:
        pr.wait()
    if n > 1 and len(collect()) < len(ts) * 0.9:
        print("! parallel snapshots lost frames: falling back to one run")
        for d in glob.glob(os.path.join(snapdir, "p[0-9]*")):
            shutil.rmtree(d, ignore_errors=True)
        subprocess.run([*hf_cmd(), "snapshot", "--at", ",".join(map(str, ts)), "--describe", "false"], cwd=hfdir, capture_output=True, text=True, encoding="utf-8", errors="replace")
    shots = {}
    for f in glob.glob(os.path.join(snapdir, "**", "frame-*-at-*.png"), recursive=True):
        m = re.search(r"-at-([\d.]+)s\.png$", f)
        if m:
            shots[round(float(m.group(1)), 2)] = f
    out = os.path.join(P["build"], "storyboard")
    os.makedirs(out, exist_ok=True)

    def pick(x):
        if not shots:
            return None
        k = min(shots, key=lambda s: abs(s - x))
        return shots[k] if abs(k - x) < 0.06 else None

    # ---- board.jpg (Latin labels only: safe on any PIL build)
    from PIL import Image, ImageDraw
    fw, fh, pad, lab = 270, 480, 14, 34
    W_ = pad + 3 * (fw + pad)
    H_ = pad + len(rows) * (fh + lab + pad)
    board = Image.new("RGB", (W_, H_), (24, 24, 24))
    dr = ImageDraw.Draw(board)
    names = ("1 setup", "2 action", "3 payoff")
    for i, r in enumerate(rows):
        y = pad + i * (fh + lab + pad)
        dr.text((pad, y + 8), f"S{r['n']}  {r['b'].get('type')}  {r['t']:.2f}-{r['t'] + r['d']:.2f}s  ({r['d']:.1f}s)",
                fill=(245, 213, 71))
        for j, x in enumerate(r["ts"]):
            p = pick(x)
            xx = pad + j * (fw + pad)
            if p:
                im = Image.open(p).convert("RGB").resize((fw, fh))
                board.paste(im, (xx, y + lab))
            else:
                dr.rectangle([xx, y + lab, xx + fw, y + lab + fh], outline=(90, 90, 90))
            dr.text((xx + 6, y + lab + 6), f"{names[j]} {x:.2f}s", fill=(255, 255, 255))
            tag = behind_tag(r, x)
            if tag:   # patch 128: how the speaker cut-out of a behind beat looks on this frame
                dr.text((xx + 6, y + lab + 22), tag[0], fill=(120, 230, 140) if tag[0] != "CUT-OUT PENDING" else (255, 90, 90))
    bp = os.path.join(out, "board.jpg")
    board.save(bp, quality=88)

    # ---- storyboard.html (Arabic, for Ziad)
    cells = []
    for r in rows:
        b = r["b"]
        story = b.get("story") or ["", "", ""]
        imgs = ""
        for j, x in enumerate(r["ts"]):
            p = pick(x)
            src = ""
            if p:
                dst = os.path.join(out, f"s{r['n']}-{j + 1}.png")
                shutil.copy(p, dst)
                src = data_uri(dst)
            note = story[j] if j < len(story) else ""
            tag = behind_tag(r, x)
            if tag:   # patch 128: plain text only (the app parses the figcaption)
                note = (note + " · " if note else "") + tag[1]
            note = html.escape(note)
            imgs += (f'<figure><img src="{src}" alt=""><figcaption><b>{("البداية", "الحدث", "الذروة")[j]}</b> '
                     f'<span class="t">{x:.2f}s</span><br>{note}</figcaption></figure>')
        cells.append(f'<section><h2>مشهد {r["n"]} <small>{r["t"]:.2f}–{r["t"] + r["d"]:.2f}s · {b.get("type")}</small></h2>'
                     f'<p class="idea">{html.escape(b.get("idea", ""))}</p>'
                     f'<p class="said">بيتقال: «{html.escape(r["said"])}»</p><div class="row">{imgs}</div></section>')
    doc = f"""<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><title>Storyboard</title>
<style>body{{background:#141414;color:#eee;font-family:system-ui,Segoe UI,Tahoma,sans-serif;margin:24px}}
h1{{color:#f5d547}}section{{margin:0 0 36px}}h2 small{{color:#999;font-weight:400;font-size:.6em}}
.idea{{font-size:1.1em;color:#fff}}.said{{color:#bbb}}.row{{display:flex;gap:14px;flex-wrap:wrap}}
figure{{margin:0;width:270px}}img{{width:270px;height:480px;object-fit:cover;border-radius:10px;background:#333}}
figcaption{{font-size:.9em;color:#ccc;margin-top:6px}}.t{{color:#888;direction:ltr;display:inline-block}}</style>
<h1>Storyboard — {html.escape(plan.get("title", ""))}</h1>{"".join(cells)}</html>"""
    if a.clips:     # patch 126 (opt-in): the transition clips after the scene rows
        doc = doc.replace("</html>", tx_section(P, boundary_clips(P, plan)) + "</html>")
    hp = os.path.join(out, "storyboard.html")
    open(hp, "w", encoding="utf-8").write(doc)
    missing = sum(1 for r in rows for x in r["ts"] if not pick(x))
    print(f"-> {bp}\n-> {hp}")
    if missing:
        print(f"! {missing} frame(s) missing (snapshot failed): run render.py --check to see the lint output")
    print("LOOK at board.jpg: does each scene read as setup -> action -> payoff? Is any frame an empty background with a line of text?")


if __name__ == "__main__":
    main()
