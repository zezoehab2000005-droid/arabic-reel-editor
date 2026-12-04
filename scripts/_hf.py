"""Shared helpers for the HyperFrames compiler (build.py, scene.py, sound.py, safe_check.py)."""
import html
import json
import os
import re
import shutil

from _common import H, SKILL_DIR, W

# Platform safe area (Instagram / TikTok / Reels UI): keep key content inside this box.
SAFE_LEFT, SAFE_TOP, SAFE_RIGHT, SAFE_BOTTOM = 60, 250, W - 150, H - 420
SAFE = (SAFE_LEFT, SAFE_TOP, SAFE_RIGHT, SAFE_BOTTOM)

WARN = []


def warn(m):
    WARN.append(m)


def esc(s):
    return html.escape(str(s), quote=True)


def kw(s, mask=False, idp=None):
    """*keyword* -> highlighted span. Words stay whole (never split Arabic letters).
    mask=True wraps every word in an inner span so it can slide up out of a clipping mask (reveal).
    idp="x" gives every word span an id x0, x1, ... so each word can be timed on its own."""
    out = []
    k = [0]

    def ida():
        if idp is None:
            return ""
        k[0] += 1
        return f' id="{idp}{k[0] - 1}"'

    for i, part in enumerate(re.split(r"\*([^*]+)\*", s)):
        if not part:
            continue
        if i % 2:
            inner = f'<i class="hl"></i><span>{esc(part)}</span>'
            out.append(f'<span class="w kw mask"{ida()}><span class="wi">{inner}</span></span>' if mask
                       else f'<span class="w kw"{ida()}>{inner}</span>')
        else:
            spans = []
            for tok in part.split():
                spans.append((tok, f'<span class="w mask"{ida()}><span class="wi">{esc(tok)}</span></span>' if mask
                              else f'<span class="w"{ida()}>{esc(tok)}</span>'))
            out += bidi_runs(spans)
    return " ".join(out)


_AR = re.compile(r"[ء-يٮ-ۓۺ-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")
_LTR = re.compile(r"[A-Za-z0-9À-ɏ]")


def is_ltr(tok):
    """A token that reads left to right: Latin letters / digits and no Arabic letter ("Palm", "4.4", "5%", "2026")."""
    return bool(_LTR.search(tok)) and not _AR.search(tok)


def bidi_runs(spans, base="rtl"):
    """Patch 117: every word is its own inline-block, and inline-blocks are neutral to the bidi algorithm, so in an RTL line two
    English words / a split number came out reversed ("Springs Palm", ".4 4"). Wrap each run of 2+ tokens that read against the
    base direction in one isolated span with its own direction. spans = [(token, html)] -> [html]; word ids and order unchanged."""
    out, i = [], 0
    while i < len(spans):
        j = i
        while j < len(spans) and (is_ltr(spans[j][0]) == (base == "rtl")):
            j += 1
        if j - i >= 2:
            d = "ltr" if base == "rtl" else "rtl"
            out.append(f'<span class="brun" dir="{d}">' + " ".join(h for _, h in spans[i:j]) + "</span>")
            i = j
        else:
            out.append(spans[i][1])
            i += 1
    return out


def units(s):
    """The word units kw() creates, in order: every plain word, and each *phrase* as ONE unit."""
    out = []
    for i, part in enumerate(re.split(r"\*([^*]+)\*", s)):
        if not part:
            continue
        out += [part.strip()] if i % 2 else part.split()
    return out


def db(v):
    return round(10 ** (v / 20), 4)


def resolve(path, base):
    if path.startswith("@kit/"):
        return os.path.join(SKILL_DIR, "templates", path[5:])
    if path.startswith("@ws/"):  # inside the workspace (memory/workspace.json), so it survives another drive / the laptop
        cfg = os.path.join(SKILL_DIR, "memory", "workspace.json")
        root = json.load(open(cfg, encoding="utf-8")).get("root", "") if os.path.exists(cfg) else ""
        return os.path.join(root, *path[4:].split("/"))
    return path if os.path.isabs(path) else os.path.join(base, path)


PROPS_DIR = os.path.join(SKILL_DIR, "templates", "props")
COLORS = {"accent": "var(--accent)", "ink": "var(--ink)", "muted": "var(--muted)", "pop": "var(--pop)",
          "dark": "var(--bg2)", "surface": "var(--bg1)", "amber": "var(--pop)", "accentInk": "var(--accentInk)"}


def col(c, default="var(--ink)"):
    if not c:
        return default
    return COLORS.get(c, c)


def prop_svg(name):
    f = os.path.join(PROPS_DIR, f"{name}.svg")
    if not os.path.exists(f):
        warn(f"unknown prop '{name}'. Available: {', '.join(sorted(x[:-4] for x in os.listdir(PROPS_DIR)))}")
        return ""
    return open(f, encoding="utf-8").read()


def copy_asset(src, proj, assets, prefix):
    """Copy a project asset into the build folder; returns the relative url or None if missing."""
    p = resolve(src, proj)
    if not os.path.exists(p):
        warn(f"asset missing: {p}")
        return None
    name = f"{prefix}{os.path.splitext(p)[1].lower()}"
    dst = os.path.join(assets, name)
    shutil.copy2(p, dst)
    return f"assets/{name}"


def seeded(seed):
    """Tiny deterministic random generator (HyperFrames renders must be reproducible)."""
    s = [seed & 0x7FFFFFFF or 1]

    def rnd():
        s[0] = (s[0] * 1103515245 + 12345) & 0x7FFFFFFF
        return s[0] / 0x7FFFFFFF
    return rnd
