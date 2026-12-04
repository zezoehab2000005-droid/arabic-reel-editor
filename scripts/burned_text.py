#!/usr/bin/env python3
"""Burned-in text detector: captions / titles already printed in the footage (patch 132, review 2026-11-04 CRIT-4).

    python burned_text.py <project>                     # 02_analysis/talk.mp4 -> 02_analysis/burned.json
    python burned_text.py <project> --video clip.mp4    # any clip (a B-roll file): prints the bands, writes <clip>.burned.json
    python burned_text.py <project> --step 0.25

Why: a downloaded reel (Client G 2026-10-14 v2: yellow subtitles; Client C: 21 Instagram B-roll clips with burned subtitles)
was accepted with only a question (intake_check.py), and each reel hand-built its own detector (Client G 03_plan/tools/
burned_caps.py, a yellow-only key at y 1000-1400) to keep new text off the old one.

How (any colour, no OCR): frames every `step` s at 540 x 960. Text-like pixels = strong, dense edges (Canny 100 / 220) closed
along the line; a component 120+ px wide and 28-180 px high (1080 px frame), wider than tall, with 12 %+ edge density, a light-
dark range of 150+ levels, that holds still (edge overlap >= 0.45 with the sample before or after: a caption stays 0.5 s+, a
hand / a mouth / glasses move) is a line. Burned captions CHANGE while the background stays: an edge pixel present in more than
90 % of the frames is the set / the room (or a fixed logo: reported apart as "static"). Lines are clustered into horizontal bands
(centre within 6 % of the height); a band seen in >= 8 % of the frames (and >= 1.5 s) is kept. A band whose text stays the SAME
(edge overlap >= 0.5 between samples 2 s apart, +-6 px of hand-held shake allowed) is text in the scene (Client D's calligraphy
frame and window): kind "scene", printed but not used.

02_analysis/burned.json = {"src", "step", "fps", "bands": [{y0, y1, x0, x1, share, seconds, kind}], "rows": [{t, boxes}]}
in 1080 x 1920 pixels of the RAW talk (raw time). Bands: kind "changing" (captions / titles: used by the checks), "scene" (text
that stays the same: a sign in the room) or "static" (a logo / watermark / a fixed sign); the last two are printed only. overlap_check.py reads it (cut time via 05_build/cuts.json, the speaker layer's
real position on the page) and reports `! ON BURNED TEXT` (a note) when a landed text sits on burned text that is on screen.
Exit 0 always; a clean video writes "bands": [].
"""
import argparse
import json
import os
import subprocess
import sys

from _common import load, need, proj_paths

SW, SH = 540, 960          # analysis size (the 1080 x 1920 frame / 2)


def frames(path, step):
    """(t, gray uint8 SH x SW) every `step` seconds."""
    import numpy as np
    vf = f"fps={1.0 / step:.4f},scale={SW}:{SH}:flags=area"
    p = subprocess.run([need("ffmpeg"), "-v", "error", "-i", path, "-vf", vf, "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                       capture_output=True)
    a = np.frombuffer(p.stdout, np.uint8)
    n = a.size // (SW * SH)
    a = a[:n * SW * SH].reshape(n, SH, SW)
    return [(round((i + 0.5) * step, 3), a[i]) for i in range(n)]


def edges(g):
    import cv2
    return cv2.Canny(g, 100, 220) > 0


def lines_of(e, keep=None):
    """Candidate text lines [(x0, y0, x1, y1)] (analysis px) of one edge map; `keep` = mask of edges to use."""
    import cv2
    import numpy as np
    m = (e & keep) if keep is not None else e
    m8 = m.astype(np.uint8) * 255
    closed = cv2.morphologyEx(m8, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (15, 5)))
    closed = cv2.morphologyEx(closed, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 3)))
    n, lab, st, _ = cv2.connectedComponentsWithStats(closed, 8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = st[i]
        if w < 40 or h < 8 or h > 90 or w < 1.6 * h:
            continue
        dens = float(m[y:y + h, x:x + w].mean())
        if dens < 0.12:
            continue
        out.append((int(x), int(y), int(x + w), int(y + h)))
    return out


def _sameness(E, frames_in, box, step):
    """Median edge overlap of the band between samples >= 2 s apart, allowing a hand-held shake of +-6 px: printed captions change
    their words (low), text that is part of the scene (a sign, a calligraphy frame, a book spine) stays the same text (high)."""
    import numpy as np
    from scipy import ndimage as ndi
    y0, y1, x0, x1 = box["y0"] // 2, max(box["y0"] // 2 + 2, box["y1"] // 2), box["x0"] // 2, max(box["x0"] // 2 + 2, box["x1"] // 2)
    gap = max(1, int(round(2.0 / step)))
    picks = frames_in[::max(1, len(frames_in) // 24)]
    vals = []
    for i, a in enumerate(picks):
        b = next((x for x in picks[i + 1:] if x - a >= gap), None)
        if b is None:
            break
        A = ndi.binary_dilation(E[a, y0:y1, x0:x1], iterations=1)
        B = ndi.binary_dilation(E[b, y0:y1, x0:x1], iterations=1)
        best = 0.0
        for dy in (-6, -3, 0, 3, 6):
            for dx in (-6, -3, 0, 3, 6):
                Bs = np.roll(np.roll(B, dy, axis=0), dx, axis=1)
                u = (A | Bs).sum()
                best = max(best, float((A & Bs).sum()) / u if u else 0.0)
        vals.append(best)
    return float(np.median(vals)) if vals else 0.0


def detect(path, step=0.25):
    import numpy as np
    fr = frames(path, step)
    if len(fr) < 4:
        return {"src": os.path.basename(path), "step": step, "bands": [], "rows": [], "frames": len(fr),
                "note": "too short to judge"}
    E = np.stack([edges(g) for _, g in fr])
    pres = E.mean(axis=0)                       # how often each pixel is an edge
    changing = pres < 0.9                       # the set / room / a fixed logo is an edge in (almost) every frame
    rows, cands = [], []
    n = len(fr)

    def stable(k, x0, y0, x1, y1):
        """Edge overlap (IoU) of the box with the sample before / after: a caption holds still for 0.5 s+, a moving hand, mouth or
        glasses frame does not (Client G v2: captions median 0.71, everything else 0.11)."""
        a = E[k, y0:y1, x0:x1]
        best = 0.0
        for j in (k - 1, k + 1):
            if 0 <= j < n:
                b = E[j, y0:y1, x0:x1]
                u = (a | b).sum()
                best = max(best, float((a & b).sum()) / u if u else 0.0)
        return best
    for k, (t, g) in enumerate(fr):
        bx = []
        for x0, y0, x1, y1 in lines_of(E[k], changing):
            if x1 - x0 < 60 or y1 - y0 < 14:
                continue                 # glyph-sized bits of a face / a hand / glasses
            p2, p98 = np.percentile(g[y0:y1, x0:x1], [2, 98])
            if p98 - p2 < 150 or stable(k, x0, y0, x1, y1) < 0.45:
                continue                 # low-contrast texture, or something that moves (not printed text)
            bx.append((x0, y0, x1, y1))
        rows.append({"t": t, "boxes": [[x0 * 2, y0 * 2, x1 * 2, y1 * 2] for x0, y0, x1, y1 in bx]})
        cands += [(k, b) for b in bx]
    st_boxes = lines_of(pres >= 0.9)            # static text-like blocks (a logo, a watermark, a sign, shelves)
    # bands: cluster the candidate lines by their vertical centre
    bands = []
    for k, (x0, y0, x1, y1) in sorted(cands, key=lambda c: (c[1][1] + c[1][3]) / 2):
        cy = (y0 + y1) / 2
        b = next((b for b in bands if abs(b["cy"] - cy) <= 0.06 * SH), None)
        if b is None:
            b = {"cy": cy, "frames": set(), "x0": x0, "y0": y0, "x1": x1, "y1": y1, "n": 0}
            bands.append(b)
        b["frames"].add(k)
        b["n"] += 1
        b["cy"] = (b["cy"] * (b["n"] - 1) + cy) / b["n"]
        b["x0"], b["y0"], b["x1"], b["y1"] = min(b["x0"], x0), min(b["y0"], y0), max(b["x1"], x1), max(b["y1"], y1)
    out = []
    nf = len(fr)
    for b in bands:
        share = len(b["frames"]) / nf
        secs = len(b["frames"]) * step
        if share >= 0.08 and secs >= 1.5:
            # the band's box from the frames it is in (5th-95th percentile edges, not one stray detection)
            ys0 = [bx[1] for k in b["frames"] for bx in rows[k]["boxes"] if abs((bx[1] + bx[3]) / 4 - b["cy"]) <= 0.06 * SH]
            ys1 = [bx[3] for k in b["frames"] for bx in rows[k]["boxes"] if abs((bx[1] + bx[3]) / 4 - b["cy"]) <= 0.06 * SH]
            xs0 = [bx[0] for k in b["frames"] for bx in rows[k]["boxes"] if abs((bx[1] + bx[3]) / 4 - b["cy"]) <= 0.06 * SH]
            xs1 = [bx[2] for k in b["frames"] for bx in rows[k]["boxes"] if abs((bx[1] + bx[3]) / 4 - b["cy"]) <= 0.06 * SH]
            q = lambda a, p: int(np.percentile(a, p)) if a else 0  # noqa: E731
            box = {"y0": q(ys0, 5), "y1": q(ys1, 95), "x0": q(xs0, 5), "x1": q(xs1, 95)}
            same = _sameness(E, sorted(b["frames"]), box, step)
            out.append({"kind": "changing" if same < 0.5 else "scene", **box, "share": round(share, 3), "seconds": round(secs, 1),
                        "sameness": round(same, 2)})
    for x0, y0, x1, y1 in st_boxes:
        out.append({"kind": "static", "y0": y0 * 2, "y1": y1 * 2, "x0": x0 * 2, "x1": x1 * 2, "share": 1.0,
                    "seconds": round(nf * step, 1)})
    # rows keep only the boxes inside a kept changing band (a stray edge cluster elsewhere is not burned text)
    keep = [b for b in out if b["kind"] == "changing"]
    for r in rows:
        r["boxes"] = [bx for bx in r["boxes"] if any(bx[1] < b["y1"] + 8 and bx[3] > b["y0"] - 8 for b in keep)]
    rows = [r for r in rows if r["boxes"]]
    return {"src": os.path.basename(path), "step": step, "frames": nf, "bands": out, "rows": rows}


def run(project, video=None, step=0.25, write=True):
    P = proj_paths(project)
    src = video or os.path.join(P["analysis"], "talk.mp4")
    if not os.path.exists(src):
        return None, f"no video ({src})"
    try:
        d = detect(src, step)
    except Exception as e:  # noqa: BLE001
        return None, f"failed ({str(e)[:160]})"
    if write:
        dst = os.path.join(P["analysis"], "burned.json") if not video else os.path.splitext(src)[0] + ".burned.json"
        try:
            with open(dst, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=0)
            d["_file"] = dst
        except OSError:
            pass
    return d, None


def load_cut(P):
    """burned.json mapped to CUT time (05_build/cuts.json takes): [(t_cut, boxes)] + the changing bands; None when there is none."""
    f = os.path.join(P["analysis"], "burned.json")
    if not os.path.exists(f):
        return None
    try:
        d = load(f)
        cj = load(os.path.join(P["build"], "cuts.json"))
    except Exception:  # noqa: BLE001
        return None
    bands = [b for b in d.get("bands", []) if b.get("kind") == "changing"]
    if not bands:
        return None
    takes, acc, segs = cj.get("takes") or [], 0.0, []
    for tk in takes:
        a, b = float(tk.get("a", 0)), float(tk.get("b", 0))
        if b > a:
            segs.append((a, b, acc))
            acc += b - a
    rows = []
    for r in d.get("rows", []):
        t = float(r["t"])
        for a, b, off in segs:
            if a <= t < b:
                rows.append((off + t - a, r["boxes"]))
                break
    return {"step": float(d.get("step", 0.25)), "rows": rows, "bands": bands}


def report(d, err):
    if err:
        return [f"! BURNED TEXT CHECK DID NOT RUN: {err}"]
    ch = [b for b in d["bands"] if b["kind"] == "changing"]
    st = [b for b in d["bands"] if b["kind"] in ("static", "scene")]
    out = [f"burned text: {d['src']}: {d.get('frames', 0)} frames every {d['step']} s: "
           + (f"{len(ch)} band(s) of text burned into the footage" if ch else "no burned captions found")]
    for b in ch:
        out.append(f"  ! BURNED TEXT  y {b['y0']}-{b['y1']}  x {b['x0']}-{b['x1']}  on screen {b['seconds']} s ({b['share'] * 100:.0f}% of the "
                   "video): keep new text off this band (captions move, or a plate covers it); overlap_check reports text on it")
    if st:
        out.append(f"  text that is part of the scene or fixed (a logo / a sign / shelves; not used by the checks): "
                   + ", ".join(f"y {b['y0']}-{b['y1']} x {b['x0']}-{b['x1']}" for b in st[:6]))
    if d.get("_file"):
        out.append(f"  -> {d['_file']}")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--video")
    ap.add_argument("--step", type=float, default=0.25)
    a = ap.parse_args()
    print("\n".join(report(*run(a.project, a.video, a.step))))


if __name__ == "__main__":
    sys.exit(main())
