"""New-client setup for the app: one form -> client folder, client.json, style.json, notes.md, logo, fonts, first reel.

Fonts and the logo are copied into <client>/assets/ and referenced by ABSOLUTE path in client.json, so every reel's
03_plan/brand.json copy still finds them (build.py copies the font files into the build).
"""
import copy
import glob
import json
import os
import re
import shutil
import subprocess
import tempfile

from _common import SKILL_DIR, load, save

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TEMPLATE = os.path.join(SKILL_DIR, "brand", "_template", "brand.json")
BUNDLED = {  # name -> (arabic files, latin files) from templates/fonts
    "Alexandria": ("alexandria-arabic-{w}-normal.woff2", "alexandria-latin-{w}-normal.woff2", [400, 500, 700, 800, 900]),
    "Readex Pro": ("readex-pro-arabic-{w}-normal.woff2", None, [500, 700]),
}
WEIGHTS = {"display": [400, 700, 800, 900], "body": [400, 500, 700], "latin": [400, 700, 900]}


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb_hex(c):
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(x))) for x in c)


def mix(a, b, t):
    a, b = hex_rgb(a), hex_rgb(b)
    return rgb_hex([a[i] + (b[i] - a[i]) * t for i in range(3)])


def lum(h):
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(x) for x in hex_rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def on(bg):
    """Black or white text, whichever contrasts more with bg."""
    L = lum(bg)
    return "#0b0b0b" if (L + 0.05) / 0.05 >= 1.05 / (L + 0.05) else "#ffffff"


def colors(c):
    """4 main colours (+ optional CTA) -> the full brand.json colour set."""
    bg1 = c.get("bg1") or "#0e3b2a"
    bg2 = c.get("bg2") or mix(bg1, "#000000", 0.55)
    accent = c.get("accent") or "#f5d547"
    ink = c.get("ink") or ("#ffffff" if lum(bg1) < 0.4 else "#111111")
    r, g, b = hex_rgb(bg2)
    out = {"bg1": bg1, "bg2": bg2, "blob1": mix(bg1, accent, 0.35), "blob2": mix(bg1, ink, 0.18), "accent": accent,
           "accentInk": on(accent), "ink": ink, "muted": mix(ink, bg1, 0.3),
           "capInk": ink, "capBg": f"rgba({r},{g},{b},.62)"}
    if c.get("cta"):
        out["amber"] = c["cta"]
    return out


def bundled_face(name, role):
    ar, la, ws = BUNDLED[name]
    pat = la if role == "latin" else ar
    if not pat:
        return None
    want = [w for w in WEIGHTS[role] if w in ws] or ws
    return {"family": name + (" Latin" if role == "latin" else ""),
            "faces": [{"weight": w, "file": "@kit/fonts/" + pat.format(w=w)} for w in want
                      if os.path.exists(os.path.join(SKILL_DIR, "templates", "fonts", pat.format(w=w)))]}


def google_face(family, role, dest):
    """Fontsource (npm) -> woff2 into dest; faces with absolute paths. Arabic subset for display/body, Latin for latin."""
    slug = family.strip().lower().replace(" ", "-")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", slug):   # it went to cmd.exe (shell=True): a name like `x & del ...` would have run
        raise RuntimeError(f"اسم الفونت '{family}' مش صالح: حروف إنجليزي وأرقام ومسافات بس")
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if not npm:
        raise RuntimeError("npm مش موجود (محتاج Node.js) عشان أنزّل فونت من Google")
    sub = "latin" if role == "latin" else "arabic"
    os.makedirs(dest, exist_ok=True)
    faces = []
    with tempfile.TemporaryDirectory() as td:
        r = subprocess.run([npm, "pack", f"@fontsource/{slug}", "--silent"], cwd=td, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           creationflags=NOWIN)
        tgz = glob.glob(os.path.join(td, "*.tgz"))
        if r.returncode or not tgz:
            raise RuntimeError(f"الفونت '{family}' مش موجود على Google Fonts. اكتب الاسم بالظبط أو اختار ملفات.")
        subprocess.run(["tar", "-xzf", tgz[0]], cwd=td, check=True, creationflags=NOWIN)
        files = os.path.join(td, "package", "files")
        for w in range(100, 1000, 100):
            f = os.path.join(files, f"{slug}-{sub}-{w}-normal.woff2")
            if os.path.exists(f) and (w in WEIGHTS[role] or not faces and w >= 400):
                shutil.copy2(f, dest)
                faces.append({"weight": w, "file": os.path.join(dest, os.path.basename(f))})
    if not faces:
        raise RuntimeError(f"الفونت '{family}' مافيهوش {'عربي' if sub == 'arabic' else 'لاتيني'}")
    return {"family": family, "faces": faces}


def file_face(paths, role, dest, family=None):
    """Ziad's own font files: weight guessed from the name (Bold=700, Black=900...)."""
    os.makedirs(dest, exist_ok=True)
    names = {"thin": 100, "extralight": 200, "light": 300, "regular": 400, "book": 400, "medium": 500, "semibold": 600,
             "demibold": 600, "bold": 700, "extrabold": 800, "heavy": 900, "black": 900}
    faces, fam = [], family
    for p in paths:
        base = os.path.basename(p)
        shutil.copy2(p, dest)
        stem = re.sub(r"[^a-z0-9]", "", os.path.splitext(base)[0].lower())
        m = re.search(r"(\d00)", stem)
        w = int(m.group(1)) if m else next((v for k, v in sorted(names.items(), key=lambda kv: -len(kv[0])) if k in stem), 400)
        faces.append({"weight": w, "file": os.path.join(dest, base)})
        fam = fam or re.split(r"[-_ ]", os.path.splitext(base)[0])[0]
    return {"family": fam or role, "faces": sorted(faces, key=lambda f: f["weight"])}


def font(spec, role, dest):
    """spec = {"kind": "bundled"|"google"|"files", "name": ..., "files": [...]}"""
    k = (spec or {}).get("kind", "bundled")
    if k == "google" and spec.get("name"):
        return google_face(spec["name"], role, dest)
    if k == "files" and spec.get("files"):
        return file_face(spec["files"], role, dest, spec.get("name"))
    name = (spec or {}).get("name") or ("Readex Pro" if role == "body" else "Alexandria")
    return bundled_face(name if name in BUNDLED else "Alexandria", role) or bundled_face("Alexandria", role)


def logo_colors(path, n=6):
    """Main colours of a logo (png/jpg via Pillow, svg by its fill colours)."""
    if path.lower().endswith(".svg"):
        with open(path, encoding="utf-8", errors="ignore") as f:
            found = re.findall(r"#[0-9a-fA-F]{6}\b", f.read())
        seen = []
        for c in found:
            if c.lower() not in seen:
                seen.append(c.lower())
        return seen[:n]
    from PIL import Image
    im = Image.open(path).convert("RGBA")
    im.thumbnail((160, 160))
    px = [p[:3] for p in im.getdata() if p[3] > 200]
    if not px:
        return []
    q = Image.new("RGB", (len(px), 1))
    q.putdata(px)
    q = q.quantize(colors=n + 2)
    pal = q.getpalette()[: (n + 2) * 3]
    out = []
    for _, i in sorted(q.getcolors(), reverse=True):
        c = pal[i * 3:i * 3 + 3]
        if all(sum((c[k] - hex_rgb(o)[k]) ** 2 for k in range(3)) > 30 ** 2 for o in out):  # skip near-duplicates
            out.append(rgb_hex(c))
    return out[:n]


def ws(path):
    """Absolute path inside the workspace -> "@ws/<client>/assets/..." (portable across drives and machines)."""
    from locanda import root
    r = os.path.abspath(root())
    a = os.path.abspath(path)
    return "@ws/" + os.path.relpath(a, r).replace(os.sep, "/") if a.lower().startswith(r.lower() + os.sep) else path


def portable(b):
    if b.get("logo"):
        b["logo"] = ws(b["logo"])
    for f in (b.get("fonts") or {}).values():
        for face in f.get("faces", []):
            if os.path.isabs(face.get("file", "")):
                face["file"] = ws(face["file"])
    return b


def create(form, new_client, new_reel):
    """form from the app. new_client/new_reel = locanda.cmd_new_client / cmd_new_reel. Returns (client, reel path|None)."""
    import argparse
    name = form["name"].strip()
    if not name:
        raise ValueError("اكتب اسم العميل")
    from locanda import root, safe
    if not safe(name):
        raise ValueError("اسم العميل مش صالح")
    existed = os.path.exists(os.path.join(root(), safe(name)))  # never delete a folder that was there before
    cdir = new_client(argparse.Namespace(name=name))
    assets = os.path.join(cdir, "assets")
    try:
        b = copy.deepcopy(load(TEMPLATE))
        b.pop("_about", None)
        b.update({"name": name, "handle": form.get("handle", "").strip(), "tone": form.get("tone", "").strip(),
                  "english_subline": bool(form.get("english_subline")), "colors": colors(form.get("colors", {})),
                  "do": [x.strip() for x in form.get("likes", "").split("\n") if x.strip()],
                  "dont": [x.strip() for x in form.get("rejects", "").split("\n") if x.strip()]})
        if form.get("corners"):
            b["corners"] = form["corners"]
        if form.get("signature"):
            b["signature"] = form["signature"].strip()
        if form.get("logo"):
            dst = os.path.join(assets, "logo" + os.path.splitext(form["logo"])[1].lower())
            shutil.copy2(form["logo"], dst)
            b["logo"] = dst
        fdir = os.path.join(assets, "fonts")
        fonts = form.get("fonts", {})
        b["fonts"] = {role: font(fonts.get(role), role, fdir) for role in ("display", "body", "latin")}
        save(portable(b), os.path.join(cdir, "client.json"))

        st = load(os.path.join(cdir, "style.json"))
        s = form.get("style", {})
        st.update({"preset": s.get("preset") or "auto", "mode": s.get("mode") or "auto", "workflow": s.get("workflow") or "ask", "music_mood": s.get("music_mood", "")})
        cap = {k: (int(float(v)) if k in ("size", "maxWords") else v) for k, v in (s.get("captions") or {}).items() if v not in ("", None)}
        if cap:
            st["captions"] = cap
        if s.get("density"):
            st["sound"] = {"density": s["density"]}
        save(st, os.path.join(cdir, "style.json"))

        notes = [f"# {name}", ""]
        if form.get("about"):
            notes += [form["about"].strip(), ""]
        notes += ["## Likes"] + [f"- {x}" for x in b["do"]] + ["", "## Rejects"] + [f"- {x}" for x in b["dont"]]
        notes += ["", "## Client rules (from Ziad's edits)", "", "Refs use: spirit", "", "## Locked from old work (Ziad picked these; kept in every reel)", "", "## Signature (what keeps this client's reels one series)", "", "## Reels so far", ""]
        with open(os.path.join(cdir, "notes.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(notes))
    except Exception:
        if not existed:
            shutil.rmtree(cdir, ignore_errors=True)  # no half-made client (only a folder this call made)
        raise

    reel = None
    r = form.get("reel") or {}
    if r.get("video"):
        title = (r.get("title") or os.path.splitext(os.path.basename(r["video"]))[0]).strip()
        reel = new_reel(argparse.Namespace(client=os.path.basename(cdir), title=title, video=[r["video"]], move=bool(r.get("move"))))
    return os.path.basename(cdir), reel
