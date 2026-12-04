"""Object mask over a video with SAM 2.1 (patch 176, 2026-11-19).

Ziad 2026-11-19: «ركّبه في السكيل» after SAM 2 matched the After Effects Object Matte car mask (IoU 0.96, 53 s, no hand work).
Use it for any per-frame mask of a THING in the real footage (a car, a TV, a sign, a wall, a product, the speaker when the
cut-out needs a hand-picked object): silhouettes, text behind an object, tracked replacements. The speaker cut-out for
`behind` beats stays cutout.py.

SAM 2 lives in its own Python (torch CUDA, ~5 GB) so the skill's Python never changes:
  D:\\locanda-cache\\sam2\\venv  (or env LOCANDA_SAM2_PY = that python.exe, LOCANDA_SAM2_CKPT = the .pt).
This file runs in the skill's Python, cuts the frames with ffmpeg, then runs itself inside that venv (--worker).

  python sam2_mask.py $P --src <video> --peek 2.0
      -> <out>/peek_2.00.jpg: that frame with a 100 px grid + numbers (source pixels): LOOK at it, pick points.
  python sam2_mask.py $P --src <video> --from 0 --to 5.5 --at 2.0 --pos "420,900;300,1150" --neg "760,600" --name car
      -> <out>/m%04d.png (soft 0-255, one per frame of the window, frame 0 = --from), sheet.jpg (6 frames, red outline),
         info.json (frames, fps, size, prompts, seconds, VRAM). Default <out> = $P/04_assets/masks/<name>/.
  --box x0,y0,x1,y1      a box instead of / with points.
  --mask file.png        a starting mask (white = object) on frame --at (e.g. an AE / BiRefNet frame), best for hard shapes.
  --fix "t:x,y,+|-;..."  extra clicks on other frames (t = seconds in the source), for a frame where it slipped.
  --scale 0.5            work at half size (long shots; the masks are written back at full size).
--pos / --neg / --box / --fix are in SOURCE pixels (the peek grid). Run through bg.py (it takes ~0.3 s per frame + ~15 s load).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
VENV_PY = os.environ.get("LOCANDA_SAM2_PY", r"D:\locanda-cache\sam2\venv\Scripts\python.exe")
CKPT = os.environ.get("LOCANDA_SAM2_CKPT", r"D:\locanda-cache\sam2\ckpt\sam2.1_hiera_large.pt")
CFG = "configs/sam2.1/sam2.1_hiera_l.yaml"


def pts(s):
    out = []
    for part in (s or "").split(";"):
        part = part.strip()
        if part:
            x, y = part.split(",")[:2]
            out.append((float(x), float(y)))
    return out


def args_():
    a = argparse.ArgumentParser(description="SAM 2.1 object mask over a video window")
    a.add_argument("project", nargs="?", default="")
    a.add_argument("--src", required=True, help="video file (or a folder of frames for --worker)")
    a.add_argument("--from", dest="t0", type=float, default=0.0)
    a.add_argument("--to", dest="t1", type=float, default=None)
    a.add_argument("--at", type=float, default=None, help="seconds in the source where the prompts are")
    a.add_argument("--pos", default="")
    a.add_argument("--neg", default="")
    a.add_argument("--box", default="")
    a.add_argument("--mask", default="")
    a.add_argument("--fix", default="")
    a.add_argument("--scale", type=float, default=1.0)
    a.add_argument("--name", default="obj")
    a.add_argument("--out", default="")
    a.add_argument("--peek", type=float, default=None)
    a.add_argument("--worker", action="store_true")
    a.add_argument("--fps", type=float, default=0)
    return a.parse_args()


def out_dir(a):
    if a.out:
        return a.out
    if a.project:
        return os.path.join(a.project, "04_assets", "masks", a.name)
    return os.path.join(os.path.dirname(os.path.abspath(a.src)), "masks_" + a.name)


def peek(a):
    import cv2
    import numpy as np
    cap = cv2.VideoCapture(a.src)
    cap.set(cv2.CAP_PROP_POS_MSEC, a.peek * 1000)
    ok, im = cap.read()
    if not ok:
        sys.exit("cannot read %s at %.2f s" % (a.src, a.peek))
    h, w = im.shape[:2]
    for x in range(0, w, 100):
        cv2.line(im, (x, 0), (x, h), (0, 255, 255) if x % 500 == 0 else (0, 160, 160), 2 if x % 500 == 0 else 1)
        cv2.putText(im, str(x), (x + 3, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)
    for y in range(0, h, 100):
        cv2.line(im, (0, y), (w, y), (0, 255, 255) if y % 500 == 0 else (0, 160, 160), 2 if y % 500 == 0 else 1)
        cv2.putText(im, str(y), (3, y - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)
    for (x, y), col in [(p, (0, 255, 0)) for p in pts(a.pos)] + [(p, (0, 0, 255)) for p in pts(a.neg)]:
        cv2.circle(im, (int(x), int(y)), 14, col, -1)
    d = out_dir(a)
    os.makedirs(d, exist_ok=True)
    f = os.path.join(d, "peek_%.2f.jpg" % a.peek)
    cv2.imencode(".jpg", im)[1].tofile(f)
    print("PEEK", f, "size %dx%d" % (w, h))


def main_launcher(a):
    if a.peek is not None:
        return peek(a)
    if not (a.pos or a.box or a.mask):
        sys.exit("give --pos (and --neg), --box or --mask on frame --at")
    if not os.path.exists(VENV_PY):
        sys.exit("SAM 2 venv missing: %s (see references/tools-setup.md 'SAM 2')" % VENV_PY)
    if not os.path.exists(CKPT):
        sys.exit("SAM 2 model missing: %s" % CKPT)
    sys.path.insert(0, HERE)
    import _common as C
    d = out_dir(a)
    os.makedirs(d, exist_ok=True)
    fr = os.path.join(d, "_frames")
    shutil.rmtree(fr, ignore_errors=True)
    os.makedirs(fr)
    fps = C.video_fps(a.src) or 30
    t1 = a.t1 if a.t1 is not None else C.duration(a.src)
    at = a.at if a.at is not None else a.t0
    if not (a.t0 <= at <= t1):
        sys.exit("--at %.2f is outside --from %.2f --to %.2f" % (at, a.t0, t1))
    vf = "scale=iw*%g:ih*%g" % (a.scale, a.scale) if a.scale != 1 else "null"
    C.run([C.need("ffmpeg"), "-v", "error", "-y", "-ss", "%.3f" % a.t0, "-to", "%.3f" % t1, "-i", a.src, "-vf", vf,
           "-q:v", "2", "-start_number", "0", os.path.join(fr, "%05d.jpg")])
    n = len(os.listdir(fr))
    print("frames %d (%.2f-%.2f s at %.3f fps)" % (n, a.t0, t1, fps))
    cmd = [VENV_PY, os.path.abspath(__file__), a.project or "-", "--worker", "--src", fr, "--from", str(a.t0), "--to", str(t1),
           "--at", str(at), "--pos", a.pos, "--neg", a.neg, "--box", a.box, "--mask", a.mask, "--fix", a.fix,
           "--scale", str(a.scale), "--name", a.name, "--out", d, "--fps", str(fps)]
    r = subprocess.run(cmd)
    shutil.rmtree(fr, ignore_errors=True)
    if r.returncode:
        sys.exit("SAM 2 worker failed (%d)" % r.returncode)


def main_worker(a):
    import cv2
    import numpy as np
    import torch
    from sam2.build_sam import build_sam2_video_predictor
    fr, d, sc, fps = a.src, a.out, a.scale, a.fps
    files = sorted(os.listdir(fr))
    n = len(files)
    h0, w0 = cv2.imread(os.path.join(fr, files[0])).shape[:2]
    W, H = int(round(w0 / sc)), int(round(h0 / sc))

    def idx(t):
        return int(min(max(round((t - a.t0) * fps), 0), n - 1))

    k = idx(a.at)
    t0 = time.time()
    pred = build_sam2_video_predictor(CFG, CKPT, device="cuda")
    with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
        st = pred.init_state(video_path=fr, offload_video_to_cpu=True)
        if a.mask:
            m = cv2.imdecode(np.fromfile(a.mask, np.uint8), cv2.IMREAD_GRAYSCALE)
            m = cv2.resize(m, (w0, h0)) > 127
            pred.add_new_mask(st, frame_idx=k, obj_id=1, mask=m)
        P = [(x * sc, y * sc, 1) for x, y in pts(a.pos)] + [(x * sc, y * sc, 0) for x, y in pts(a.neg)]
        if P or a.box:
            kw = {}
            if P:
                kw["points"] = np.array([p[:2] for p in P], np.float32)
                kw["labels"] = np.array([p[2] for p in P], np.int32)
            if a.box:
                kw["box"] = np.array([float(v) * sc for v in a.box.split(",")], np.float32)
            pred.add_new_points_or_box(st, frame_idx=k, obj_id=1, **kw)
        for part in (a.fix or "").split(";"):
            part = part.strip()
            if not part:
                continue
            t, rest = part.split(":")
            x, y, s = rest.split(",")
            pred.add_new_points_or_box(st, frame_idx=idx(float(t)), obj_id=1, points=np.array([[float(x) * sc, float(y) * sc]],
                                       np.float32), labels=np.array([1 if s.strip() == "+" else 0], np.int32), clear_old_points=False)
        logits = {}
        for rev in (False, True):
            for f, _, lg in pred.propagate_in_video(st, start_frame_idx=k, reverse=rev):
                logits[f] = torch.sigmoid(lg[0, 0].float()).cpu().numpy()
    secs = time.time() - t0
    for f in os.listdir(d):
        if f.startswith("m") and f.endswith(".png"):
            os.remove(os.path.join(d, f))
    area = []
    for i in range(n):
        p = logits.get(i, np.zeros((h0, w0), np.float32))
        p = cv2.resize(p, (W, H), interpolation=cv2.INTER_LINEAR) if sc != 1 else p
        cv2.imwrite(os.path.join(d, "m%04d.png" % i), (np.clip(p, 0, 1) * 255).astype(np.uint8))
        area.append(float((p > 0.5).mean()))
    jumps = [i for i in range(1, n) if area[i - 1] > 0.002 and abs(area[i] - area[i - 1]) / area[i - 1] > 0.25]
    tiles = []
    for i in sorted(set(int(round(j)) for j in np.linspace(0, n - 1, 6))):
        im = cv2.resize(cv2.imread(os.path.join(fr, files[i])), (W, H))
        m = cv2.imread(os.path.join(d, "m%04d.png" % i), 0) > 127
        cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        tint = im.copy()
        tint[m] = (0.6 * tint[m] + 0.4 * np.array([0, 0, 255])).astype(np.uint8)
        cv2.drawContours(tint, cs, -1, (0, 0, 255), max(2, W // 270))
        cv2.putText(tint, "%.2fs" % (a.t0 + i / fps), (20, 70), cv2.FONT_HERSHEY_SIMPLEX, 2, (255, 255, 255), 5)
        tiles.append(cv2.resize(tint, (360, int(360 * H / W))))
    cv2.imwrite(os.path.join(d, "sheet.jpg"), np.hstack(tiles))
    info = {"frames": n, "fps": fps, "from": a.t0, "to": a.t1, "size": [W, H], "prompt_frame": k,
            "pos": a.pos, "neg": a.neg, "box": a.box, "mask": a.mask, "fix": a.fix, "scale": sc, "seconds": round(secs, 1),
            "vram_gb": round(torch.cuda.max_memory_allocated() / 1e9, 2), "empty_frames": [i for i in range(n) if area[i] < 1e-4],
            "jumps": jumps}
    json.dump(info, open(os.path.join(d, "info.json"), "w"), indent=1)
    print("SAM2 MASK %d frames -> %s (%.1f s, %.1f GB VRAM)" % (n, d, secs, info["vram_gb"]))
    print("  sheet: %s" % os.path.join(d, "sheet.jpg"))
    if info["empty_frames"]:
        print("  !! empty on %d frame(s), first %s: add a --fix click there" % (len(info["empty_frames"]), info["empty_frames"][:5]))
    if jumps:
        print("  !! area jumps >25%% at frame(s) %s: LOOK there, add --fix clicks if it slipped" % jumps[:8])


if __name__ == "__main__":
    A = args_()
    if A.project == "-":
        A.project = ""
    main_worker(A) if A.worker else main_launcher(A)
