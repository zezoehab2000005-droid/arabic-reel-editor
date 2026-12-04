#!/usr/bin/env python3
"""Blender as the engine of a 3D motion-graphic scene (patch 157; the After Effects bridge of patch 155, copied for Blender).

    python blender_scene.py <project>                 render every Blender scene whose clip is missing or stale
    python blender_scene.py <project> --only S5       one beat (its "id")
    python blender_scene.py <project> --force         render again even when the clip is fresh
    python blender_scene.py <project> --status        which Blender beat has a fresh clip (exit 1 if any has not); starts nothing
    python blender_scene.py <project> --dry           only write 05_build/blender/<id>/scene.py (no Blender)
    python blender_scene.py <project> --frames 12     a look check: every 12th frame as jpg in 05_build/blender/<id>/look/ (no clip)
    python blender_scene.py <project> --blend         also save 05_build/blender/<id>/scene.blend (open it in Blender to look around)

A beat opts in with "blender": {"type": "custom", "id": "S5", "full": true, "html": ..., "js": ..., "blender": "03_plan/blender/S5.py"}.
The beat's own html / js stays: it is the FALLBACK the page shows while the clip is missing, stale or failed (same contract as "ae").
03_plan/blender/<id>.py is the scene: Python run inside Blender as the body of `def _scene(K):` with the shared kit
templates/blender/kit.py (K.setup / K.camera / K.key / K.image / K.text / K.ground / K.light / K.box / K.fade / K.pop ...).
Times are seconds from the beat start; K.DUR is the beat's length. See references/blender-scenes.md.

Order: build.py (writes plan_resolved.json) -> blender_scene.py -> build.py again (the clip goes in the beat).
Blender runs headless (blender.exe -b --factory-startup: the user's Blender settings are never read or changed), twice per scene:
pass 1 lists the K.text() calls, the texts are drawn as transparent PNGs by Chromium (Blender cannot shape Arabic), pass 2 renders
PNG frames with Eevee; ffmpeg turns them into the page clip. Blender instances never share anything, so a Blender the user has open
is not a problem (unlike After Effects).
"""
import argparse
import glob
import hashlib
import html as htmlmod
import json
import os
import re
import shutil
import subprocess
import sys
import time

from _common import FPS, H, SKILL_DIR, W, die, load, need, proj_paths, save
from _hf import resolve
import ae_scene as ae      # shared: frames_of / safe_id / covers / to_page_clip / _stat

GEN = "1"
KIT = os.path.join(SKILL_DIR, "templates", "blender", "kit.py")
TEXT_SCALE = 2
BLENDER_CANDIDATES = [r"E:\Tools\Blender\blender-5.3.0-windows-x64\blender.exe"]
MEDIA_RE = re.compile(r"""["']([^"'\r\n]+\.(?:png|jpe?g|webp|tiff?|exr|hdr|mp4|mov|webm|blend|glb|gltf|obj|fbx))["']""", re.I)
FIELD = "blender"


# ---------------------------------------------------------------- what build.py / render.py read
def scene_ref(b):
    v = b.get(FIELD)
    return (v.get("py") or v.get("scene")) if isinstance(v, dict) else v


def bl_beats(plan):
    out = []
    for i, b in enumerate(sorted(plan.get("beats", []), key=lambda x: x["t"])):
        if b.get(FIELD):
            out.append((f"b{i:02d}", b, round(float(b["t"]), 3), round(float(b.get("dur", 2.5)), 3)))
    return out


def beat_dir(P, b):
    return os.path.join(P["build"], "blender", ae.safe_id(b))


def clip_path(P, b):
    return os.path.join(beat_dir(P, b), ae.safe_id(b) + ".mp4")


def problem(P, b):
    if not b.get("id"):
        return 'a "blender" beat needs an "id" (its files are keyed by it)'
    if b.get("type") not in ("custom", "scene"):
        return '"blender" works on custom / scene beats'
    if b.get("ae"):
        return 'a beat has "ae" or "blender", not both'
    if not ae.covers(b):
        return 'the Blender clip is opaque: the beat needs "full": true and no "behind"'
    ref = scene_ref(b)
    if not ref or not os.path.exists(resolve(str(ref), P["root"])):
        return f"scene file missing: {ref}"
    return ""


def brand_path(P, plan):
    return resolve(plan.get("brand", "03_plan/brand.json"), P["root"])


def scene_sig(P, plan, b, d):
    sp = resolve(str(scene_ref(b)), P["root"])
    with open(sp, encoding="utf-8-sig") as f:
        src = f.read()
    with open(KIT, encoding="utf-8-sig") as f:
        kit = f.read()
    h = hashlib.sha1()
    for part in (GEN, src, kit, str(ae.frames_of(d)), f"{W}x{H}@{FPS}", str(TEXT_SCALE)):
        h.update(part.encode("utf-8"))
        h.update(b"\0")
    bp = brand_path(P, plan)
    if os.path.exists(bp):
        with open(bp, "rb") as f:
            h.update(f.read())
    for m in sorted(set(MEDIA_RE.findall(src))):
        p = m if os.path.isabs(m) else os.path.join(P["root"], m)
        h.update(f"{m}={ae._stat(p)}".encode("utf-8"))
    return h.hexdigest()


def clip_state(P, plan, b, d):
    why = problem(P, b)
    if why:
        return "blocked", why
    cp = clip_path(P, b)
    if not os.path.exists(cp):
        return "missing", "no clip yet"
    sigp = cp[:-4] + ".sig"
    if not os.path.exists(sigp):
        return "stale", "no signature"
    with open(sigp, encoding="utf-8") as f:
        ok = f.read().strip() == scene_sig(P, plan, b, d)
    return ("fresh", "") if ok else ("stale", "the scene, the kit, the brand, a picture or the beat's length changed")


def pending(P):
    """Blender beats the preview / final cannot render yet: [(bid, id, t, d, why)] (same shape as ae_scene.pending)."""
    rp = os.path.join(P["build"], "plan_resolved.json")
    idx = os.path.join(P["build"], "hf", "index.html")
    if not os.path.exists(rp):
        return []
    plan = load(rp)
    page = ""
    if os.path.exists(idx):
        with open(idx, encoding="utf-8", errors="replace") as f:
            page = f.read()
    out = []
    for bid, b, t, d in bl_beats(plan):
        st, _ = clip_state(P, plan, b, d)
        if st != "fresh":
            out.append((bid, str(b.get("id")), t, d, st))
        elif f'data-ae="{ae.safe_id(b)}"' not in page:
            out.append((bid, str(b.get("id")), t, d, "rebuild"))
    return out


def pending_text(rows):
    return ae.pending_text(rows).replace("AE clip", "Blender clip")


# ---------------------------------------------------------------- generated script
def find_blender():
    p = os.environ.get("BLENDER_PATH")
    if p and os.path.exists(p):
        return p
    for c in BLENDER_CANDIDATES:
        if os.path.exists(c):
            return c
    for c in sorted(glob.glob(r"E:\Tools\Blender\blender-*\blender.exe") + glob.glob(r"C:\Program Files\Blender Foundation\Blender*\blender.exe"),
                    reverse=True):
        return c
    return shutil.which("blender")


def write_py(P, plan, b, d, pas, step=1, save_blend=False):
    bd = beat_dir(P, b)
    os.makedirs(bd, exist_ok=True)
    bp = brand_path(P, plan)
    brand = load(bp) if os.path.exists(bp) else {}
    fr = ae.frames_of(d)
    ctx = {"id": ae.safe_id(b), "W": W, "H": H, "FPS": FPS, "frames": fr, "DUR": round(fr / FPS, 4), "kit": GEN, "pass": pas,
           "root": P["root"].replace("\\", "/"), "out": bd.replace("\\", "/"), "step": step, "save_blend": save_blend,
           "text_scale": TEXT_SCALE, "colors": {k: v for k, v in (brand.get("colors") or {}).items() if isinstance(v, str)}}
    with open(resolve(str(scene_ref(b)), P["root"]), encoding="utf-8-sig") as f:
        scene = f.read()
    with open(KIT, encoding="utf-8-sig") as f:
        kit = f.read()
    body = "\n".join(("    " + l) if l.strip() else "" for l in scene.splitlines()) or "    pass"
    text = ("# GENERATED by scripts/blender_scene.py (do not edit: edit " + str(scene_ref(b)) + " or templates/blender/kit.py)\n"
            "import json as _json\nBL_CTX = _json.loads(" + repr(json.dumps(ctx, ensure_ascii=False)) + ")\n" + kit + "\n\ndef _scene(K):\n" + body + "\n\n\nrun(_scene)\n")
    out = os.path.join(bd, f"scene_{pas}.py")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return out


def run_blender(exe, py, log, budget):
    t0 = time.time()
    try:
        r = subprocess.run([exe, "-b", "--factory-startup", "-noaudio", "--python-exit-code", "3", "--python", py],
                           capture_output=True, text=True, errors="replace", timeout=budget)
        txt, code = (r.stdout or "") + (r.stderr or ""), r.returncode
    except subprocess.TimeoutExpired:
        txt, code = f"over its {budget} s budget", -1
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"--- {os.path.basename(py)} exit {code} {time.time() - t0:.1f}s\n{txt}\n")
    return code, txt, time.time() - t0


# ---------------------------------------------------------------- texts (Chromium)
def _font_faces(P, brand):
    css, fams = [], []
    for role, fam in (("display", "BL_A"), ("latin", "BL_L")):
        f = (brand.get("fonts") or {}).get(role)
        if not isinstance(f, dict):
            continue
        for face in f.get("faces", []):
            fp = resolve(str(face.get("file", "")), P["root"]) if face.get("file") else ""
            if fp and os.path.exists(fp):
                url = "file:///" + fp.replace("\\", "/")
                css.append(f"@font-face{{font-family:'{fam}';src:url('{url}');font-weight:{int(face.get('weight', 400))};}}")
        fams.append(f"'{fam}'")
        if f.get("family"):
            fams.append(f"'{f['family']}'")
    return "".join(css), ", ".join(fams + ["'Noto Sans Arabic'", "sans-serif"])


def draw_texts(P, plan, b, reqs):
    bd = beat_dir(P, b)
    td = os.path.join(bd, "texts")
    os.makedirs(td, exist_ok=True)
    bp = brand_path(P, plan)
    brand = load(bp) if os.path.exists(bp) else {}
    css, fam = _font_faces(P, brand)
    from playwright.sync_api import sync_playwright
    from safe_check import find_chrome
    kw = {}
    ch = find_chrome()
    if ch:
        kw["executable_path"] = ch
    with sync_playwright() as pw:
        br = pw.chromium.launch(headless=True, args=["--no-sandbox"], **kw)
        pg = br.new_page(viewport={"width": 4000, "height": 1200}, device_scale_factor=TEXT_SCALE)
        for r in reqs:
            st = (f"font-family:{fam};font-size:{r['size']}px;font-weight:{r['weight']};color:{r['color']};line-height:1.25;"
                  f"padding:{r['pad']}px {int(r['pad'] * 1.4)}px;border-radius:{r['radius']}px;display:inline-block;"
                  f"text-align:{r['align']};white-space:{'normal' if r['max_w'] else 'nowrap'};"
                  + (f"max-width:{r['max_w']}px;" if r["max_w"] else "") + (f"background:{r['bg']};" if r["bg"] else ""))
            dr = "ltr" if r.get("latin") else "rtl"
            pg.set_content(f"<html><head><style>{css}html,body{{margin:0;background:transparent}}</style></head>"
                           f"<body><div id='t' dir='{dr}' style=\"{st}\">{htmlmod.escape(r['text'])}</div></body></html>")
            pg.evaluate("document.fonts.ready.then(()=>1)")
            pg.wait_for_timeout(60)
            pg.locator("#t").screenshot(path=os.path.join(td, r["key"] + ".png"), omit_background=True)
        br.close()
    return len(reqs)


def frames_to_clip(bd, frames, dst):
    seq = os.path.join(bd, "frames", "f_%04d.png")
    raw = os.path.join(bd, "raw.mp4")
    r = subprocess.run([need("ffmpeg"), "-v", "error", "-y", "-framerate", str(FPS), "-start_number", "1", "-i", seq,
                        "-c:v", "libx264", "-crf", "12", "-preset", "medium", "-pix_fmt", "yuv420p", raw], capture_output=True, text=True)
    if r.returncode != 0:
        return f"ffmpeg: {(r.stderr or '').strip()[:200]}"
    err = ae.to_page_clip(raw, dst, frames)
    if not err:
        os.remove(raw)
    return err


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("project")
    ap.add_argument("--only", default=None)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--frames", type=int, default=0, metavar="N")
    ap.add_argument("--blend", action="store_true")
    a = ap.parse_args()
    P = proj_paths(a.project)
    rp = os.path.join(P["build"], "plan_resolved.json")
    if not os.path.exists(rp):
        die("run build.py first (blender_scene.py reads the beat's real length from 05_build/plan_resolved.json)")
    plan = load(rp)
    beats = [x for x in bl_beats(plan) if not a.only or str(x[1].get("id")) == a.only]
    if not beats:
        print('no beat with "blender"' + (f' and "id": "{a.only}"' if a.only else "") + " in the plan")
        return 0
    rows, todo = [], []
    for bid, b, t, d in beats:
        st, why = clip_state(P, plan, b, d)
        row = {"bid": bid, "id": str(b.get("id")), "t": t, "dur": d, "frames": ae.frames_of(d), "state": st, "why": why}
        rows.append(row)
        if st != "blocked" and (st != "fresh" or a.force or a.frames):
            todo.append((row, b, d))

    def report():
        print("\n# BLENDER SCENES (patch 157)")
        for r in rows:
            print(f"{r['t']:6.2f} +{r['dur']:4.2f}s  {r['bid']} {r['id']:8s} {r['frames']:4d} fr  {r['state']:8s} {r.get('why', '')}"
                  + (f"  render {r['render_s']:.0f} s" if r.get("render_s") else ""))
        if not a.status and not a.dry and not a.frames:
            save({"rows": rows, "at": time.strftime("%Y-%m-%d %H:%M:%S")}, os.path.join(P["build"], "blender_status.json"))
        bad = [r for r in rows if r["state"] != "fresh"]
        if bad and not (a.dry or a.frames):
            print("! " + str(len(bad)) + " Blender beat(s) without a fresh clip: the page shows their fallback html, the preview / final refuse")
        return 1 if bad else 0

    if a.status or not todo:
        return report()
    if a.dry:
        for row, b, d in todo:
            print(f"  {row['id']}: {write_py(P, plan, b, d, 'texts')}  {write_py(P, plan, b, d, 'render')}")
        return report()
    exe = find_blender()
    if not exe:
        for row, _, _ in todo:
            row.update(state="no_blender", why="blender.exe not found (set BLENDER_PATH)")
        return report()
    for row, b, d in todo:
        bd = beat_dir(P, b)
        log = os.path.join(bd, "blender.log")
        os.makedirs(bd, exist_ok=True)
        if os.path.exists(log):
            os.remove(log)
        fr = ae.frames_of(d)
        # pass 1: texts
        code, txt, _ = run_blender(exe, write_py(P, plan, b, d, "texts"), log, 180)
        tj = os.path.join(bd, "texts.json")
        info = load(tj) if os.path.exists(tj) else {}
        if code != 0 or info.get("ok") is False or "texts" not in info:
            row.update(state="script_error", why=(info.get("error") or _last_err(txt) or f"blender exit {code}")[:220])
            continue
        try:
            n = draw_texts(P, plan, b, info["texts"])
        except Exception as e:      # noqa: BLE001
            row.update(state="text_error", why=f"{type(e).__name__}: {e}"[:220])
            continue
        # pass 2: frames
        fdir = os.path.join(bd, "frames")
        if os.path.isdir(fdir):
            shutil.rmtree(fdir)       # our own frames from the last run
        step = max(1, a.frames) if a.frames else 1
        code, txt, secs = run_blender(exe, write_py(P, plan, b, d, "render", step, a.blend), log, max(600, fr * 20))
        row["render_s"] = round(secs, 1)
        rl = os.path.join(bd, "render_log.json")
        rinfo = load(rl) if os.path.exists(rl) else {}
        for l in rinfo.get("log", []):
            if str(l).startswith(("WARN", "ERROR")):
                print(f"  {row['id']}: {l}")
        if code != 0 or not rinfo.get("ok"):
            row.update(state="script_error", why=(rinfo.get("error") or _last_err(txt) or f"blender exit {code}")[:220])
            continue
        if a.frames:
            look = os.path.join(bd, "look")
            os.makedirs(look, exist_ok=True)
            pngs = sorted(glob.glob(os.path.join(fdir, "f_*.png")))
            for p in pngs:
                k = int(re.findall(r"(\d+)", os.path.basename(p))[-1]) - 1
                subprocess.run([need("ffmpeg"), "-v", "error", "-y", "-i", p, "-q:v", "3", os.path.join(look, f"f{k:04d}.jpg")],
                               capture_output=True)
            row.update(state="look", why=f"{len(pngs)} frames in {look} ({secs:.0f} s, {n} texts)")
            continue
        cp = clip_path(P, b)
        err = frames_to_clip(bd, fr, cp)
        if err:
            row.update(state="render_failed", why=err)
            continue
        with open(cp[:-4] + ".sig", "w", encoding="utf-8") as f:
            f.write(scene_sig(P, plan, b, d))
        row.update(state="fresh", why=f"rendered ({n} texts)")
    rc = report()
    if any(r["state"] == "fresh" for r in rows):
        print("next: python build.py <project> again (the fresh clips go into their beats)")
    return rc


def _last_err(txt):
    lines = [l.strip() for l in (txt or "").splitlines() if re.search(r"Error|Traceback|BL_ERROR", l)]
    return lines[-1] if lines else ""


if __name__ == "__main__":
    sys.exit(main())
