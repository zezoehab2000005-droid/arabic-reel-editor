#!/usr/bin/env python3
"""Step 3 - Find the speaker's face so captions and cards never cover it.

    python face_track.py <project> [--fps 2]

Reads 02_analysis/talk.mp4, writes 02_analysis/face.json:
  {"w":1080,"h":1920,"samples":[[t,top,bottom,left,right] | [t,null]],
   "median":{"top","bottom","left","right","cx","cy"}, "caption_zone":"below"|"above", "caption_y": px}

The samples are in SOURCE seconds of talk.mp4; `box_at(face, ts)` gives the box at any source second (face_check.py maps edit
time to source time with cut.take_map / cut.edit_to_src). caption_y comes from the median (one zone for the reel);
`caption_zone(top, bottom, floor=...)` is that rule as a function. The constants below (CAP_H, the rule-5 pill band, the caption
floors 1240 / 1220) are shared with build.py, which moves the line per take (reel.json captions "zone": "take", patch 123).

Detector: OpenCV YuNet (downloaded once to library/models, MIT licence);
falls back to the Haar cascade that ships with OpenCV when offline.
Face box is grown to include hair (top) and chin (bottom).
Idea adapted from kurbaitaev/ghost-editor (MIT).
"""
import argparse
import os
import statistics
import urllib.request

from _common import SKILL_DIR, die, proj_paths, save

MODEL = os.path.join(SKILL_DIR, "library", "models", "face_detection_yunet_2023mar.onnx")
URL = "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
SAFE_TOP, SAFE_BOTTOM = 250, 1920 - 420   # Instagram/TikTok UI bands (see references/qa-checklist.md)
CAP_H = 150                               # the height a caption block may take (qa.py checks top + 150 against SAFE_BOTTOM)
PILL_TOP, PILL_BOTTOM = 1380, 1500        # ziad-rules 5: the name pill / lower third band, kept free by every scene
CAP_FLOOR = SAFE_BOTTOM - 260             # the lowest caption TOP of the reel-wide zone (1240, the rule since the first face_track)
CAP_FLOOR_PILL = PILL_TOP - 10 - CAP_H    # 1220: with the pill band reserved the caption block ends at y1370 (patch 123)


def caption_zone(top, bottom, H=1920, floor=CAP_FLOOR):
    """(zone, caption_y) for a face box from `top` to `bottom` (px): below the chin when it fits above `floor` (the lowest caption
    top), else above the head, else low-backed at `floor`. With the default floor this is the reel-wide rule of main() (values
    rounded down to whole px)."""
    below_y = bottom + 40
    if below_y <= floor:
        return "below", int(min(max(below_y, int(H * 0.62)), floor))
    if top - 300 >= SAFE_TOP:
        return "above", int(top - 300)
    return "low-backed", int(floor)


def detector(cv2, w, h):
    try:
        if not os.path.exists(MODEL):
            os.makedirs(os.path.dirname(MODEL), exist_ok=True)
            urllib.request.urlretrieve(URL, MODEL)
        d = cv2.FaceDetectorYN.create(MODEL, "", (w, h), 0.6)

        def yunet(img):
            faces = d.detect(img)[1]
            return [] if faces is None else [tuple(f[:4]) for f in faces]
        return "yunet", yunet
    except Exception as e:  # offline or old opencv
        print(f"YuNet unavailable ({e.__class__.__name__}); using Haar cascade")
        c = cv2.CascadeClassifier(os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml"))
        return "haar", lambda img: [tuple(r) for r in c.detectMultiScale(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), 1.1, 5, minSize=(40, 40))]


def box_at(face, ts, tol=0.6):
    """The face box [top, bottom, left, right] at source second ts of talk.mp4 (patch 118: the face check follows the real face,
    not the reel-wide median). Linear between the two nearest detected samples; the nearest one alone when only one is within
    `tol` s; None when no face was detected that close (turned away / out of frame / a no-face placeholder)."""
    hits = [s for s in (face or {}).get("samples", []) if len(s) > 1 and s[1] is not None]
    if not hits or (face or {}).get("no_face"):
        return None
    lo = hi = None
    for s in hits:
        if s[0] <= ts:
            lo = s
        else:
            hi = s
            break
    near = [s for s in (lo, hi) if s is not None and abs(s[0] - ts) <= tol]
    if not near:
        return None
    if len(near) == 1 or hi[0] == lo[0]:
        return list(near[0][1:5])
    # the two samples disagree (another person became the biggest face, a fast move, a false hit): a box in between would be
    # a face that is nowhere (Client H 2026-11-02: two people, boxes jumping 400 px between samples). Use a sample only when the
    # moment is within 0.15 s of it, else: no reliable face at this moment.
    ix = max(0, min(lo[4], hi[4]) - max(lo[3], hi[3])) * max(0, min(lo[2], hi[2]) - max(lo[1], hi[1]))
    small = min((lo[4] - lo[3]) * (lo[2] - lo[1]), (hi[4] - hi[3]) * (hi[2] - hi[1])) or 1
    if ix < 0.5 * small:
        s = min((lo, hi), key=lambda x: abs(x[0] - ts))
        return list(s[1:5]) if abs(s[0] - ts) <= 0.15 else None
    k = (ts - lo[0]) / (hi[0] - lo[0])
    return [lo[i] + k * (hi[i] - lo[i]) for i in range(1, 5)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--fps", type=float, default=2)
    a = ap.parse_args()
    try:
        import cv2
    except ImportError:
        die("pip install opencv-python")
    P = proj_paths(a.project)
    src = os.path.join(P["analysis"], "talk.mp4")
    cap = cv2.VideoCapture(src)
    fps, n = cap.get(cv2.CAP_PROP_FPS), int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    q = 4
    kind, det = detector(cv2, W // q, H // q)
    step = max(1, round(fps / a.fps))
    samples = []
    for f in range(0, n, step):
        cap.set(cv2.CAP_PROP_POS_FRAMES, f)
        ok, fr = cap.read()
        if not ok:
            break
        faces = det(cv2.resize(fr, (W // q, H // q)))
        t = round(f / fps, 2)
        if not faces:
            samples.append([t, None])
            continue
        x, y, w, h = [v * q for v in max(faces, key=lambda r: r[2] * r[3])]
        top, bottom = max(0, y - 0.35 * h), min(H, y + 1.18 * h)   # hair / chin
        left, right = max(0, x - 0.12 * w), min(W, x + 1.12 * w)
        samples.append([t, int(top), int(bottom), int(left), int(right)])
    hits = [s for s in samples if s[1] is not None]
    if not hits:
        # not a talking head (or the face is too small): keep going with a default caption zone instead of failing the analysis
        # (analyze.py then skipped the cut suggestion and re-ran face_track on every run because face.json never appeared)
        out = {"detector": kind, "w": W, "h": H, "samples": samples, "median": {"top": 380, "bottom": 1050, "left": 340, "right": 740, "cx": 540, "cy": 700},
               "caption_zone": "low-backed", "caption_y": SAFE_BOTTOM - 260, "coverage": 0.0, "no_face": True}
        save(out, os.path.join(P["analysis"], "face.json"))
        print("WARNING: no face found (not a talking head, or a very small face): captions default to the lower third. Check sheet_raw.jpg.")
        return
    med = {k: int(statistics.median(s[i] for s in hits)) for i, k in enumerate(["top", "bottom", "left", "right"], 1)}
    med["cx"], med["cy"] = (med["left"] + med["right"]) // 2, (med["top"] + med["bottom"]) // 2
    # caption zone: below the chin if it fits above the platform UI band, else above the head (caption_zone(), patch 123: same rule)
    zone, cap_y = caption_zone(med["top"], med["bottom"], H)
    out = {"detector": kind, "w": W, "h": H, "samples": samples, "median": med,
           "caption_zone": zone, "caption_y": int(min(cap_y, SAFE_BOTTOM - 260)),
           "coverage": round(len(hits) / max(1, len(samples)), 2)}
    save(out, os.path.join(P["analysis"], "face.json"))
    print(f"{kind}: face in {out['coverage']*100:.0f}% of samples, median box {med}")
    print(f"captions -> {zone} at y={out['caption_y']}px")


if __name__ == "__main__":
    main()
