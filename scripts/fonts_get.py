#!/usr/bin/env python3
"""A reel's missing fonts: downloaded from Google Fonts and installed for this Windows user (patch 186, Ziad 2026-11-24:
«أي reel الفونت بتاعه ناقص، تنزله»).

    python fonts_get.py <reel>            the families of the reel's page (05_build/hf*/assets/fonts) that are not installed
    python fonts_get.py --family "Alexandria" [--family ...]

Why: After Effects and Premiere only use INSTALLED fonts; the page has its own web subsets (woff2, split Arabic / Latin), so an AE /
Premiere project of the reel showed a fallback font. Google Fonts ships most families as ONE variable font; AE / Premiere find a
weight by family + style, so a static .ttf is cut for every weight the reel uses (fontTools instancer, names updated):
Alexandria-Bold.ttf = family "Alexandria", style "Bold". Installed per user (%LOCALAPPDATA%\\Microsoft\\Windows\\Fonts + HKCU
registry, the way Windows' own "Install" does it); no admin. An app that is already open sees the new font after a restart.
Source: github.com/google/fonts (ofl / apache / ufl folders, open licences).
"""
import argparse
import ctypes
import glob
import json
import os
import re
import sys
import tempfile
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

USER_FONTS = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts")
STYLE = {100: "Thin", 200: "ExtraLight", 300: "Light", 400: "Regular", 500: "Medium", 600: "SemiBold", 700: "Bold", 800: "ExtraBold",
         900: "Black"}
UA = {"User-Agent": "locanda-fonts"}


def installed():
    """{(family lower, weight)} of the fonts Windows has (system + this user)."""
    import prproj
    prproj._FONTS = None
    return {((e.get("fam") or "").lower(), int(e.get("wt") or 400)) for e in prproj._font_index()}


def reel_needs(root):
    """{family: {weights}} from the page's own font files (alexandria-arabic-700-normal.woff2 -> Alexandria 700)."""
    need = {}
    for f in glob.glob(os.path.join(root, "05_build", "hf*", "assets", "fonts", "*.woff2")):
        m = re.match(r"(.+?)-(?:arabic|latin|latin-ext|cyrillic|greek|vietnamese)-(\d{3})-(?:normal|italic)\.woff2$", os.path.basename(f))
        if not m:
            continue
        fam = " ".join(w.capitalize() for w in m.group(1).split("-"))
        need.setdefault(fam, set()).add(int(m.group(2)))
    return need


def gh_files(family):
    slug = re.sub(r"[^a-z0-9]", "", family.lower())
    for lic in ("ofl", "apache", "ufl"):
        try:
            req = urllib.request.Request(f"https://api.github.com/repos/google/fonts/contents/{lic}/{slug}", headers=UA)
            items = json.load(urllib.request.urlopen(req, timeout=30))
            return [(x["name"], x["download_url"]) for x in items if x["name"].lower().endswith((".ttf", ".otf"))]
        except Exception:  # noqa: BLE001
            continue
    return []


def register(path, title):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows NT\CurrentVersion\Fonts", 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, f"{title} (TrueType)", 0, winreg.REG_SZ, path)
    try:
        ctypes.windll.gdi32.AddFontResourceW(path)
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001D, 0, 0, 0x0002, 1000, None)   # WM_FONTCHANGE to every window
    except Exception:  # noqa: BLE001
        pass


def get(family, weights, have):
    """Download + install the missing weights of one family. Returns the installed file names."""
    miss = sorted(w for w in weights if (family.lower(), w) not in have)
    if not miss:
        return []
    files = gh_files(family)
    if not files:
        print(f"  {family}: not on Google Fonts, install it by hand ({', '.join(STYLE.get(w, str(w)) for w in miss)})")
        return []
    from fontTools.ttLib import TTFont
    tmp = tempfile.mkdtemp(prefix="locanda_font_")
    os.makedirs(USER_FONTS, exist_ok=True)
    done = []
    for name, url in files:
        if "italic" in name.lower():
            continue
        src = os.path.join(tmp, urllib.parse.unquote(name).replace("[", "_").replace("]", "_").replace(",", "_"))
        urllib.request.urlretrieve(url, src)
        ft = TTFont(src)
        axes = {a.axisTag: (a.minValue, a.maxValue) for a in ft["fvar"].axes} if "fvar" in ft else {}
        dflt = {a.axisTag: a.defaultValue for a in ft["fvar"].axes} if "fvar" in ft else {}
        for w in miss:
            if axes:
                lo, hi = axes.get("wght", (400, 400))
                if not lo <= w <= hi:
                    continue
                from fontTools.varLib import instancer
                loc = {t: (w if t == "wght" else dflt[t]) for t in axes}   # every other axis (HEXP...) pinned at its default: a static font
                one = instancer.instantiateVariableFont(TTFont(src), loc, updateFontNames=True)
            else:
                one = ft
                if int(getattr(one["OS/2"], "usWeightClass", 400)) != w:
                    continue
            out = os.path.join(USER_FONTS, f"{family.replace(' ', '')}-{STYLE.get(w, str(w))}.ttf")
            one.save(out)
            register(out, f"{family} {STYLE.get(w, str(w))}")
            done.append(os.path.basename(out))
        if done:
            break
    import prproj
    prproj._FONTS = None
    return done


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("reel", nargs="?")
    ap.add_argument("--family", action="append", default=[])
    a = ap.parse_args()
    need = {}
    if a.reel:
        from _common import proj_paths
        need = reel_needs(proj_paths(a.reel)["root"])
    for f in a.family:
        need.setdefault(f, set()).update({400, 700})
    if not need:
        print("fonts: nothing to check")
        return
    have = installed()
    total = []
    for fam, ws in sorted(need.items()):
        got = get(fam, ws, have)
        total += got
        print(f"  {fam}: " + (f"installed {', '.join(got)}" if got else "already installed"))
    if total:
        print(f"fonts: {len(total)} installed for this user. After Effects / Premiere that are open now see them after a restart.")


if __name__ == "__main__":
    main()
