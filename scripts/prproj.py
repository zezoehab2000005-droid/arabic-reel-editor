#!/usr/bin/env python3
"""A real Premiere Pro project (.prproj), written directly: open it and everything is already on the timeline, editable.

    python prproj.py <reel>            -> 06_render/premiere/<name>.prproj   (needs premiere.py's outputs: the XML, the layers, blocks.json)
    python prproj.py <reel> --check    re-read an existing .prproj and print what is in it (self-check only)

Ziad (2026-10-07): "the project should open complete and as editable as possible, as if a person made it; every text of a motion scene
editable from Properties like a graphic, even if the scene's shapes stay video; no After Effects, no scripts, no dragging".

How: a .prproj is gzip XML (PremiereData). scripts/prproj_template.xml.gz is a project SAVED BY PREMIERE PRO 2026 ITSELF (Ziad imported
our FCP7 XML, typed one text with the Type tool and saved). Every object this file needs is CLONED from the matching object Premiere
wrote there (clip project item + master clip + media, video / audio track items, a Type-tool text graphic, tracks, the sequence), with
fresh ObjectIDs / UIDs and the values of this reel. Nothing is invented from scratch, so the object graph has the shape Premiere expects.

The timeline (same as the XML, plus native text):
  V1   the takes (talk.mp4) with the snap-zoom scale in Motion
  V2   the scenes WITHOUT their text (graphics_notext.mov, one clip per scene)    V3  the same scenes WITH text, switched off (backup)
  V4   the speaker inside its window (circle / card) for the scenes that frame him (speaker.mov, rendered: see premiere.py)
  V5   transitions / leaks / flashes (fx.mov)                                        V6  captions.mov switched off (backup)
  V7.. every text of the scenes as a native Premiere text graphic (Properties > Text: words, font, size, colour, position, rotation),
       entrance / exit as eased Position / Scale / Opacity keyframes
  top  every caption line as a native text graphic (each word keeps its own size / colour)
  A1/A2 voice, then every SFX clip at its level, music (L/R) with the ducking as Level keyframes

Text data: the "Source Text" param is written in the JSON form Premiere's own Essential Graphics templates use (8-byte length +
UTF-16 JSON, param Version 2): Premiere 2026 reads it (it ships those templates); a save in Premiere rewrites it in its newer binary form.
"""
import argparse
import base64
import copy
import gzip
import json
import os
import re
import subprocess
import sys
import urllib.parse
import uuid
import xml.etree.ElementTree as ET

from _common import FPS, H, SKILL_DIR, W, die, load, probe, proj_paths
from prproj_edit import bidi_fix  # patch 183

TPS = 254016000000                      # Premiere ticks per second
TPF = TPS // FPS
GFX_IN = 914457600000000                # a synthetic graphic's media starts at 01:00:00:00 (3600 s)
NO_TIME = "-91445760000000000"          # the "no keyframe" time Premiere writes in StartKeyframe
TPL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prproj_template.xml.gz")

# prototypes inside the template (Premiere 2026 save of the CUTS1 XML import + one Type-tool text)
PR_ROOT = "9c9ddf41-cf29-46e9-bbd9-c997aa0a62ce"
PR_MEDIA = {"av": "c30f216a-a925-40f7-8943-1b784c1e0e53",     # talk.mp4 (video + stereo audio)
            "v": "9a3a9525-7982-4f60-8725-adfab5e49254",      # graphics.mov (ProRes 4444 alpha)
            "a": "c36cfa7c-f797-4c43-8f6a-bdae26f6dc90"}      # a stereo wav
PR_SEQ = "58d564e5-8df4-4f17-b714-a9f78d77c41a"                # the sequence's clip project item
PR_VTRACK = "2d025af8-faa7-4a19-964c-7c094872d3cc"
PR_ATRACK = "30201b34-d9fe-464d-8a71-d6720c702e7e"
PR_ITEM = {"v": "833", "vm": "827", "text": "867", "a": "887"}  # plain video / video with Motion / text graphic / mono audio item
ITEM_TAGS = ("VideoClipTrackItem", "AudioClipTrackItem")
LEVEL0 = 0.17782794100389228            # Premiere's clip Level param: 0 dB = 10^(-15/20), the param tops out at +15 dB


# ------------------------------------------------------------------------------------------------ object graph
def _own_refs(e):
    """(element, attr, key) of every reference of a top-level object, skipping nested objects with their own ID scope."""
    out = []

    def walk(x, top):
        if not top and (x.get("ObjectID") or x.get("ObjectUID")):
            return
        for a in ("ObjectRef", "ObjectURef"):
            if x.get(a):
                out.append((x, a, x.get(a)))
        for c in x:
            walk(c, False)
    walk(e, True)
    return out


def _key(e):
    return e.get("ObjectID") or e.get("ObjectUID")


class Tpl:
    def __init__(self, path=TPL):
        self.root = ET.fromstring(gzip.decompress(open(path, "rb").read()))
        self.objs = {}
        self.order = []
        for e in self.root:
            k = _key(e)
            if k:
                self.objs[k] = e
                self.order.append(k)
        self.static = self.closure("1", stop=lambda k: self.objs[k].tag == "RootProjectItem")

    def closure(self, root, stop=lambda k: False):
        seen, st, order = set(), [root], []
        while st:
            k = st.pop()
            if k in seen or k not in self.objs or stop(k):
                continue
            seen.add(k)
            order.append(k)
            st.extend(v for _, _, v in reversed(_own_refs(self.objs[k])))
        return order


class Builder:
    def __init__(self, T):
        self.T = T
        self.out = []                                  # new top-level elements in write order
        self.nid = 100                                 # ObjectIDs above the template's static ones (1..39)
        self.node = 1000001                            # Node <ID> numbers (master clips); the root bin is 1000000

    def new_key(self, old):
        if old.isdigit():
            self.nid += 1
            return str(self.nid)
        return str(uuid.uuid4())

    def clone(self, root, stop=lambda k: False, ext=None):
        """Copy the objects reachable from `root` (not the template's static ones, not `stop`), give them new keys, point their references
        at the copies (or through `ext` for shared objects). Returns (old->new map, new key -> element)."""
        T, ext = self.T, ext or {}
        keys = T.closure(root, stop=lambda k: k in T.static or stop(k))
        m = {k: self.new_key(k) for k in keys}
        els = {}
        for k in keys:
            e = copy.deepcopy(T.objs[k])
            e.set("ObjectID" if "ObjectID" in e.attrib else "ObjectUID", m[k])
            for x, a, v in _own_refs(e):
                x.set(a, m.get(v) or ext.get(v) or v)
            for c in e.iter("ClipID"):
                c.text = str(uuid.uuid4())
            els[m[k]] = e
            self.out.append(e)
        return m, els


def _set(e, path, value):
    x = e.find(path)
    if x is None:
        parent_path, _, tag = path.rpartition("/")
        parent = e.find(parent_path) if parent_path else e
        x = ET.SubElement(parent, tag)
    x.text = str(value)
    return x


def _drop(e, path):
    for parent in e.iter():
        for c in list(parent):
            if c.tag == path:
                parent.remove(c)


def _blob(data):
    """base64 + a BinaryHash attribute (Premiere's: 12 bytes of content hash + the length + 12; the hash function is Adobe's own, so a
    unique random one is used: it only has to identify this blob)."""
    h = uuid.uuid4().hex[:24] + f"{len(data) + 12:08x}"
    return base64.b64encode(data).decode(), f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"


def _setblob(el, data):
    b, h = _blob(data)
    el.text = b
    el.set("Encoding", "base64")
    el.set("BinaryHash", h)


# ------------------------------------------------------------------------------------------------ fonts
FONT_DIRS = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
             os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts")]
_FONTS = None


def _font_index(extra_dirs=()):
    """Installed fonts (and the reel's fonts_to_install): family, weight, italic, PostScript name, file. Cached in the temp dir."""
    global _FONTS
    if _FONTS is not None:
        return _FONTS
    import tempfile
    from fontTools.ttLib import TTFont
    files = []
    for d in [*FONT_DIRS, *extra_dirs]:
        if os.path.isdir(d):
            files += [os.path.join(d, f) for f in os.listdir(d) if f.lower().endswith((".ttf", ".otf", ".ttc"))]
    cache_p = os.path.join(tempfile.gettempdir(), "locanda_font_index.json")
    try:
        cache = json.load(open(cache_p, encoding="utf-8"))
    except Exception:  # noqa: BLE001
        cache = {}
    out, dirty = [], False
    for f in files:
        sig = f"{f}|{os.path.getsize(f)}|{int(os.path.getmtime(f))}"
        if sig not in cache:
            ents = []
            try:
                n = 0
                while True:
                    ft = TTFont(f, fontNumber=n, lazy=True) if f.lower().endswith(".ttc") else TTFont(f, lazy=True)
                    nm = ft["name"]

                    def g(i):
                        r = nm.getName(i, 3, 1, 0x409) or nm.getName(i, 1, 0, 0) or nm.getDebugName(i)
                        return str(r) if r else ""
                    os2 = ft["OS/2"] if "OS/2" in ft else None
                    ents.append({"fam": g(16) or g(1), "fam1": g(1), "sub": g(17) or g(2), "ps": g(6), "file": f, "n": n,
                                 "wt": getattr(os2, "usWeightClass", 400) if os2 else 400,
                                 "it": bool(os2 and (os2.fsSelection & 1)) or "italic" in (g(17) or g(2)).lower()})
                    n += 1
                    if not f.lower().endswith(".ttc") or n > 16:
                        break
            except Exception:  # noqa: BLE001
                pass
            cache[sig] = ents
            dirty = True
        out += cache[sig]
    if dirty:
        try:
            json.dump(cache, open(cache_p, "w", encoding="utf-8"))
        except OSError:
            pass
    _FONTS = out
    return out


_CMAPS = {}


def _covers(ent, text):
    try:
        key = (ent["file"], ent.get("n", 0))
        if key not in _CMAPS:
            from fontTools.ttLib import TTFont
            _CMAPS[key] = set(TTFont(ent["file"], fontNumber=key[1], lazy=True).getBestCmap() or {})
        return all(ord(c) in _CMAPS[key] for c in text if not c.isspace())
    except Exception:  # noqa: BLE001
        return True


_WEIGHT_WORDS = r"(thin|hairline|extra ?light|ultra ?light|light|regular|normal|book|medium|semi ?bold|demi ?bold|bold|extra ?bold" \
                r"|ultra ?bold|heavy|black)"


def _base_fam(name):
    return re.sub(r"(\s+" + _WEIGHT_WORDS + r")+$", "", (name or "").lower().strip())


def resolve_font(css_ff, weight, text, extra_dirs=(), missing=None):
    """The PostScript name Premiere needs for a CSS font-family list + weight, the first family that is installed AND has the glyphs of
    the text (the browser falls back the same way). A family that is only in fonts_to_install is used and reported as missing."""
    idx = _font_index(extra_dirs)
    fams = [f.strip().strip("\"'") for f in (css_ff or "").split(",") if f.strip()]
    wt = int(re.sub(r"\D", "", str(weight or 400)) or 400)
    first = None
    for fam in fams:
        fl = re.sub(r"\s+(latin|arabic|latin ext|cyrillic)$", "", fam.lower())   # web kits name subsets "X Latin" / "X Arabic"
        # web-kit fonts carry the weight in the family name ("Almarai ExtraBold", no typographic family): "X <weight>" is family X
        cands = [e for e in idx if fl in (_base_fam(e["fam"]), _base_fam(e["fam1"]))]
        cands = [e for e in cands if not e["it"]] or cands
        if not cands:
            continue
        # nearest weight; between files of that weight, the one that has the glyphs (Arabic and Latin subsets share a name)
        best = min(cands, key=lambda e: (abs(e["wt"] - wt), not _covers(e, text)))
        first = first or best
        if _covers(best, text):
            inst = any(best["file"].lower().startswith(d.lower()) for d in FONT_DIRS if d)
            if not inst and missing is not None:
                missing.add(f'{best["fam"]} {best["sub"]} ({os.path.basename(best["file"])})')
            return best["ps"] or best["fam"].replace(" ", "")
    if first:
        return first["ps"]
    if missing is not None and fams:
        missing.add(fams[0] + " (not on this PC)")
    return (fams[0] if fams else "Arial").replace(" ", "")


# ------------------------------------------------------------------------------------------------ text
def _rgb(css):
    m = re.search(r"rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?", css or "")
    if not m:
        return None
    return int(float(m.group(1))), int(float(m.group(2))), int(float(m.group(3))), float(m.group(4) if m.group(4) else 1)


def _int(c):
    return (c[0] << 16) | (c[1] << 8) | c[2]


def style_of(st):
    """CSS computed style -> Premiere text style: fill, stroke, shadow."""
    st = st or {}
    fill = None
    if "text" in (st.get("clip") or "") and "gradient" in (st.get("bg") or ""):
        fill = _rgb(st["bg"])                       # gradient text: its first colour stop
    if not fill:
        for k in ("fill", "col"):
            c = _rgb(st.get(k))
            if c and c[3] > 0.05:
                fill = c
                break
    sw = float(re.sub(r"[^\d.]", "", st.get("stroke") or "0") or 0)
    sc = _rgb(st.get("strokeCol"))
    out = {"fill": _int(fill) if fill else 0xFFFFFF, "fill_on": bool(fill),
           "stroke": _int(sc) if sc else 0, "stroke_w": sw, "stroke_on": sw > 0.4 and bool(sc)}
    if not fill and not out["stroke_on"]:
        out["fill_on"] = True
    sh = st.get("sh") or "none"
    if sh != "none":
        m = re.match(r"\s*(rgba?\([^)]*\))\s+(-?[\d.]+)px\s+(-?[\d.]+)px\s+([\d.]+)px", sh)
        if m:
            c = _rgb(m.group(1))
            dx, dy, bl = float(m.group(2)), float(m.group(3)), float(m.group(4))
            import math
            out.update(sh_on=True, sh_col=_int(c), sh_op=round(c[3] * 100), sh_blur=bl, sh_dist=round(math.hypot(dx, dy), 1),
                       sh_ang=round((math.degrees(math.atan2(dy, dx)) + 360) % 360 if (dx or dy) else 135, 1))
    return out


def text_json(text, runs, align=2, rtl=False):
    """Premiere's TextParam JSON (the form of its own Essential Graphics templates). runs = [(char index, font ps, size, style dict)]."""
    def pv(vals):
        out, last = [], object()
        for i, v in vals:
            if v != last:
                out.append([i, v])
                last = v
        return {"mParamValues": out}
    s0 = runs[0][3]
    ss = {"mBaselineOption": pv([(0, 0)]), "mBaselineShift": pv([(0, 0)]), "mCapsOption": pv([(0, 0)]),
          "mFauxBold": pv([(0, False)]), "mFauxItalic": pv([(0, False)]),
          "mFillColor": pv([(i, s["fill"]) for i, _, _, s in runs]),
          "mFillOverStroke": pv([(0, False)]),
          "mFillVisible": pv([(i, s["fill_on"]) for i, _, _, s in runs]),
          "mFontName": pv([(i, f) for i, f, _, _ in runs]),
          "mFontSize": pv([(i, round(z, 1)) for i, _, z, _ in runs]),
          "mKerning": pv([(0, 0)]),
          "mStrokeColor": pv([(i, s["stroke"]) for i, _, _, s in runs]),
          "mStrokeVisible": pv([(i, s["stroke_on"]) for i, _, _, s in runs]),
          "mStrokeWidth": pv([(i, round(max(1.0, s["stroke_w"]), 1)) for i, _, _, s in runs]),
          "mText": text, "mTracking": pv([(0, 0)]), "mTsumi": pv([(0, 0)])}
    tp = {"mAlignment": align, "mDefaultRun": [], "mHeight": 0, "mHindiDigits": False, "mIndic": False, "mIsVerticalText": False,
          "mLeading": 0, "mLigatures": bool(rtl), "mRTL": bool(rtl),
          "mShadowAngle": s0.get("sh_ang", 135), "mShadowBlur": s0.get("sh_blur", 0), "mShadowColor": s0.get("sh_col", 0),
          "mShadowOffset": s0.get("sh_dist", 10), "mShadowOpacity": s0.get("sh_op", 100), "mShadowSize": 0,
          "mShadowVisible": bool(s0.get("sh_on")), "mStyleSheet": ss, "mTabWidth": 400, "mWidth": 0}
    js = json.dumps({"mTextParam": tp, "mVersion": 1}, ensure_ascii=False, separators=(",", ":"))
    data = js.encode("utf-16le")
    return len(data).to_bytes(8, "little") + data


ARABIC = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")


def _ascent(ps, extra_dirs):
    """Ascender share of the font's line (where the baseline sits under the top of a line box)."""
    for e in _font_index(extra_dirs):
        if e["ps"] == ps:
            try:
                from fontTools.ttLib import TTFont
                hh = TTFont(e["file"], fontNumber=e.get("n", 0), lazy=True)["hhea"]
                return hh.ascent / max(1, hh.ascent - hh.descent), (hh.ascent - hh.descent) / TTFont(e["file"], fontNumber=e.get("n", 0), lazy=True)["head"].unitsPerEm
            except Exception:  # noqa: BLE001
                break
    return 0.8, 1.2


def ink_mid(ps, text, extra_dirs):
    """Middle of the glyphs' ink height above the baseline, in em (Arabic body sits low, Latin caps high). Fallback 0.35."""
    for e in _font_index(extra_dirs):
        if e["ps"] == ps:
            try:
                from fontTools.ttLib import TTFont
                from fontTools.pens.boundsPen import BoundsPen
                f = TTFont(e["file"], fontNumber=e.get("n", 0))
                gs, cm, u = f.getGlyphSet(), f.getBestCmap(), f["head"].unitsPerEm
                lo, hi = [], []
                for ch in text:
                    g = cm.get(ord(ch))
                    if g and not ch.isspace():
                        pen = BoundsPen(gs)
                        gs[g].draw(pen)
                        if pen.bounds:
                            lo.append(pen.bounds[1])
                            hi.append(pen.bounds[3])
                if lo:
                    return (min(lo) + max(hi)) / 2 / u
            except Exception:  # noqa: BLE001
                pass
            break
    return 0.35


# ------------------------------------------------------------------------------------------------ keyframes
def _kt(sec):
    return GFX_IN + int(round(sec * FPS)) * TPF


def kf_point(keys):
    return "".join(f"{_kt(t)},{x:.6f},{y:.6f},5,0,0,0.33333333333333331,0,0.33333333333333331,5,4,0,0,0,0;" for t, x, y in keys)


def _num(v):
    return f"{int(v)}." if float(v).is_integer() else f"{v:.6g}"


def anim(b, dur, px, py):
    """Entrance / exit of a text block as keyframes: (scale keys, opacity keys, position keys) in seconds from the clip start."""
    land = float(b.get("land", b["t0"])) - float(b["t0"])
    tin = max(1.0 / FPS, min(land if land > 0.02 else float(b.get("in_dur", 0.25)), dur * 0.5))
    tout = min(float(b.get("out_dur", 0.2)), dur * 0.35)
    fr = b.get("in_from") or {}
    kind, ok = b.get("in", "fade"), b.get("out", "fade")
    sc, op, pos = [], [], []
    a0 = min(tin, 0.1)
    if kind in ("slam", "pop"):
        s0 = max(5.0, min(400.0, 100.0 * float(fr.get("scale", 1.6 if kind == "slam" else 0.5))))
        sc += [(0, s0), (tin, 100)]
        op += [(0, 0), (a0, 100)]
    elif kind in ("rise", "drop", "slide"):
        dx, dy = float(fr.get("dx", 0)), float(fr.get("dy", 0))
        pos += [(0, px + dx / W, py + dy / H), (tin, px, py)]
        op += [(0, 0), (min(tin, 0.15), 100)]
    else:   # fade, type (a typewriter is not a Premiere text property: it fades in)
        op += [(0, 0), (tin, 100)]
    e0 = max(dur - tout, (sc[-1][0] if sc else 0) + 1.0 / FPS, (op[-1][0] if op else 0) + 1.0 / FPS)
    if e0 < dur - 0.5 / FPS:
        if ok == "zoom":
            sc += [(e0, 100), (dur, 130)]
        elif ok == "shrink":
            sc += [(e0, 100), (dur, 60)]
        op += [(e0, 100), (dur, 0)]
    return sc, op, pos


# ------------------------------------------------------------------------------------------------ timeline inputs
def _path(url):
    p = urllib.parse.unquote(url.replace("file://localhost/", "").replace("file:///", ""))
    return os.path.normpath(p)


def read_xml(xml_path):
    seq = ET.parse(xml_path).getroot().find("sequence")
    files, vt, at = {}, [], []

    def clips(tr, audio):
        out = []
        for ci in tr.findall("clipitem"):
            f = ci.find("file")
            fid = f.get("id")
            if f.findtext("pathurl"):
                files[fid] = _path(f.findtext("pathurl"))
            c = {"name": ci.findtext("name"), "start": int(ci.findtext("start")), "end": int(ci.findtext("end")),
                 "in": int(ci.findtext("in")), "out": int(ci.findtext("out")), "file": fid, "enabled": ci.findtext("enabled") != "FALSE"}
            for p in ci.iter("parameter"):
                pid = p.findtext("parameterid")
                if pid == "scale":
                    c["scale"] = float(p.findtext("value"))
                if pid == "level":
                    c["level"] = float(p.findtext("value"))
                    c["keys"] = [(int(k.findtext("when")), float(k.findtext("value"))) for k in p.findall("keyframe")]
            if audio:
                c["ch"] = int(ci.findtext("sourcetrack/trackindex") or 1) - 1
            out.append(c)
        return out
    for tr in seq.find("media/video").findall("track"):
        vt.append(clips(tr, False))
    for tr in seq.find("media/audio").findall("track"):
        at.append(clips(tr, True))
    return seq.findtext("name"), int(seq.findtext("duration")), files, vt, at


def speaker_windows(plan, dur):
    """Intervals where the speaker is framed in a window (circle / card / half) inside a scene: from the window's start to the end of
    the move back to full (or hidden)."""
    spk = sorted(plan.get("speaker", []) or [], key=lambda e: float(e["t"]) if not isinstance(e["t"], str) else 1e9)
    out = []
    for k, e in enumerate(spk):
        if isinstance(e.get("t"), str) or e.get("mode") != "window":
            continue
        a = float(e["t"])
        nx = next((n for n in spk[k + 1:] if not isinstance(n.get("t"), str) and n.get("mode") != "window"), None)
        b = float(nx["t"]) + float(nx.get("dur", 0.35)) if nx else dur
        if out and a <= out[-1][1] + 0.01:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, min(b, dur)))
    return out


def media_info(path):
    pr = probe(path)
    d = float(pr["format"].get("duration", 0) or 0)
    v = next((s for s in pr["streams"] if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")), None)
    a = next((s for s in pr["streams"] if s.get("codec_type") == "audio"), None)
    return {"dur": d, "video": v is not None, "audio": a is not None, "ch": int(a.get("channels", 2)) if a else 0,
            "vticks": int(round(d * FPS)) * TPF, "aticks": int(round(d * 48000)) * (TPS // 48000)}


def stereo_copy(path):
    """Premiere clones here are stereo masters: a mono / multichannel audio file gets a stereo wav twin next to it."""
    dst = os.path.splitext(path)[0] + "_st.wav"
    if not os.path.exists(dst) or os.path.getmtime(dst) < os.path.getmtime(path):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", path, "-ac", "2", "-ar", "48000", dst], check=True)
    return dst


# ------------------------------------------------------------------------------------------------ the project
class Project:
    def __init__(self, out_path, seq_name):
        self.T = Tpl()
        self.B = Builder(self.T)
        self.out_path = out_path
        self.seq_name = seq_name
        self.items = []          # clip project items (root bin), in order
        self.media = {}          # path -> {kind, m (proto->new map), els, info, cpi}
        self.vtracks = []        # [ (name, [item keys]) ]
        self.atracks = []
        self.order = 0

    # media in the bin
    def add_media(self, path, name=None):
        path = os.path.normpath(path)
        if path in self.media:
            return self.media[path]
        info = media_info(path)
        kind = "av" if info["video"] and info["audio"] else "v" if info["video"] else "a"
        if kind == "a" and info["ch"] != 2:
            return self.add_media(stereo_copy(path), name)
        m, els = self.B.clone(PR_MEDIA[kind])
        ticks = info["vticks"] if info["video"] else info["aticks"]
        cs = f"{uuid.uuid4().hex[:8]}-{uuid.uuid4().hex[:4]}-{uuid.uuid4().hex[:4]}-{uuid.uuid4().hex[:4]}-{uuid.uuid4().hex[:4]}00000024"
        title = os.path.basename(path)
        for k, e in els.items():
            t = e.tag
            if t == "ClipProjectItem":
                _set(e, "ProjectItem/Name", name or title)
                _set(e, "ProjectItem/Node/Properties/project.icon.view.grid.order", self.order)
                self.order += 1
                cpi = k
            elif t == "MasterClip":
                _set(e, "Name", name or title)
                if e.find("Node/ID") is not None:
                    _set(e, "Node/ID", self.B.node)
                    self.B.node += 1
            elif t == "ClipLoggingInfo":
                _set(e, "ClipName", title)
                _set(e, "MediaOutPoint", ticks)
            elif t in ("VideoMediaSource", "AudioMediaSource"):
                _set(e, "OriginalDuration", ticks)
            elif t == "Markers":
                _set(e, "LastContentState", cs)
            elif t == "Media":
                _drop(e, "RelativePath")
                for tag in ("FilePath", "ActualMediaFilePath"):
                    _set(e, tag, path)
                _set(e, "Title", title)
                _set(e, "FileKey", uuid.uuid4())
                _set(e, "ContentAndMetadataState", cs)
                _setblob(e.find("ModificationState"), cs.encode("utf-16le"))
            elif t == "VideoStream":
                _set(e, "Duration", info["vticks"])
            elif t == "AudioStream":
                _set(e, "Duration", info["aticks"])
                _drop(e, "ConformedAudioPath")
                _drop(e, "PeakFilePath")
        rec = {"kind": kind, "m": m, "els": els, "info": info, "cpi": cpi, "path": path}
        self.items.append(cpi)
        self.media[path] = rec
        return rec

    def add_ae_comp(self, aep, comp, seconds, comp_id=2, name=None):
        """patch 186: an After Effects comp as a live Dynamic Link clip (what Premiere writes for File > Import of an .aep, read from
        a project Ziad saved 2026-11-24): the media is the .aep with the AE importer (ImplementationID ec341e53...) and the comp's
        item id as ImporterPrefs ("0000000N-0000-...", UTF-16). Double-click in Premiere = Edit Original in After Effects."""
        aep = os.path.normpath(aep)
        key = (aep, int(comp_id))       # several comps of ONE .aep (one clip per scene) are several media
        if key in self.media:
            return self.media[key]
        m, els = self.B.clone(PR_MEDIA["v"])
        ticks = int(round(seconds * FPS)) * TPF
        cs = f"{uuid.uuid4().hex[:8]}-{uuid.uuid4().hex[:4]}-{uuid.uuid4().hex[:4]}-{uuid.uuid4().hex[:4]}-{uuid.uuid4().hex[:4]}00000024"
        title = f"{comp}/{os.path.basename(aep)}"
        cpi = None
        for k, e in els.items():
            t = e.tag
            if t == "ClipProjectItem":
                _set(e, "ProjectItem/Name", name or title)
                _set(e, "ProjectItem/Node/Properties/project.icon.view.grid.order", self.order)
                self.order += 1
                cpi = k
            elif t == "MasterClip":
                _set(e, "Name", name or title)
                if e.find("Node/ID") is not None:
                    _set(e, "Node/ID", self.B.node)
                    self.B.node += 1
            elif t == "ClipLoggingInfo":
                _set(e, "ClipName", title)
                _set(e, "MediaOutPoint", ticks)
            elif t == "VideoMediaSource":
                _set(e, "OriginalDuration", ticks)
            elif t == "Markers":
                _set(e, "LastContentState", cs)
            elif t == "Media":
                _drop(e, "RelativePath")
                for tag in ("FilePath", "ActualMediaFilePath"):
                    _set(e, tag, aep)
                _set(e, "Title", title)
                _set(e, "ImplementationID", "ec341e53-60c2-4d89-abfc-bdb5c0ff2e0b")
                _set(e, "FileKey", uuid.uuid4())
                _set(e, "ContentAndMetadataState", cs)
                _setblob(e.find("ModificationState"), cs.encode("utf-16le"))
                _drop(e, "ImporterPrefs")
                ip = ET.Element("ImporterPrefs", {"Encoding": "base64"})
                e.insert(1, ip)
                _setblob(ip, f"{int(comp_id):08d}-0000-0000-0000-000000000000".encode("utf-16le"))
            elif t == "VideoStream":
                _set(e, "Duration", ticks)
                _set(e, "CodecType", 1145854285)
                _set(e, "OriginalColorSpace", '{"baseColorProfile":{"colorProfileName":"BT.709 RGB Full"},"baseProfileType":1}')
                _set(e, "AlphaType", 1)
                _drop(e, "OriginalImageOrientationType")
                _set(e, "OriginalFieldType", 4)
        rec = {"kind": "v", "m": m, "els": els, "info": {"video": True, "audio": False, "vticks": ticks}, "cpi": cpi, "path": aep}
        self.items.append(cpi)
        self.media[key] = rec
        return rec

    def _ext(self, item_proto, media):
        """Map the master-clip objects a prototype track item points at onto this media's copies (by role)."""
        T = self.T
        pm = T.objs[item_proto]
        sub = T.objs[pm.find("ClipTrackItem/SubClip").get("ObjectRef")]
        master_old = sub.find("MasterClip").get("ObjectURef")
        clip_old = T.objs[sub.find("Clip").get("ObjectRef")]
        roles_old = {"master": master_old}
        mk = clip_old.find("Clip/MarkerOwner/Markers")
        if mk is not None:
            roles_old["markers"] = mk.get("ObjectRef")
        roles_old["source"] = clip_old.find("Clip/Source").get("ObjectRef")
        new = {"master": None, "markers": None, "vsrc": None, "asrc": None}
        for k, e in media["els"].items():
            if e.tag == "MasterClip":
                new["master"] = k
            elif e.tag == "Markers" and not new["markers"]:
                new["markers"] = k
            elif e.tag == "VideoMediaSource":
                new["vsrc"] = k
            elif e.tag == "AudioMediaSource":
                new["asrc"] = k
        ext = {roles_old["master"]: new["master"]}
        if "markers" in roles_old and new["markers"]:
            ext[roles_old["markers"]] = new["markers"]
        ext[roles_old["source"]] = new["vsrc"] if clip_old.tag == "VideoClip" else new["asrc"]
        return ext, set(ext)

    def item(self, proto, media, start, end, src_in, name=None, muted=False):
        """A track item of `media` from timeline frame `start` to `end`, reading the media from frame `src_in`."""
        ext, stop = self._ext(proto, media)
        m, els = self.B.clone(proto, stop=lambda k: k in stop or self.T.objs[k].tag in ("MasterClip", "Media"), ext=ext)
        top = m[proto]
        audio = media["kind"] == "a" or self.T.objs[proto].tag == "AudioClipTrackItem"
        tpu = TPF
        for k, e in els.items():
            if e.tag in ITEM_TAGS:
                ti = e.find("ClipTrackItem/TrackItem")
                for c in list(ti):
                    ti.remove(c)
                if start:
                    ET.SubElement(ti, "Start").text = str(start * tpu)
                ET.SubElement(ti, "End").text = str(end * tpu)
                _drop(e, "IsMuted")
                if muted:
                    ET.SubElement(e.find("ClipTrackItem"), "IsMuted").text = "true"
                if e.tag == "AudioClipTrackItem":
                    _set(e, "ID", uuid.uuid4())
            elif e.tag == "SubClip" and name:
                _set(e, "Name", name)
            elif e.tag in ("VideoClip", "AudioClip"):
                _set(e, "Clip/InPoint", src_in * tpu)
                _set(e, "Clip/OutPoint", (src_in + end - start) * tpu)
        return top, els

    def text_item(self, start, end, name, data, pos, rot=0.0, scale_keys=(), op_keys=(), pos_keys=()):
        m, els = self.B.clone(PR_ITEM["text"])
        top = m[PR_ITEM["text"]]
        for k, e in els.items():
            t = e.tag
            if t == "VideoClipTrackItem":
                ti = e.find("ClipTrackItem/TrackItem")
                for c in list(ti):
                    ti.remove(c)
                if start:
                    ET.SubElement(ti, "Start").text = str(start * TPF)
                ET.SubElement(ti, "End").text = str(end * TPF)
            elif t == "SubClip" or t == "MasterClip":
                _set(e, "Name", name)
            elif t == "ClipLoggingInfo":
                _set(e, "ClipName", name)
            elif t == "VideoClip" and e.find("Clip/InPoint") is not None and e.find("Clip/InPoint").text != "0":
                _set(e, "Clip/InPoint", GFX_IN)
                _set(e, "Clip/OutPoint", GFX_IN + (end - start) * TPF)
            elif t == "VideoFilterComponent":
                _set(e, "Component/InstanceName", name)
            elif t == "ArbVideoComponentParam":
                e.set("Version", "2")
                _setblob(e.find("StartKeyframeValue"), data)
            elif t == "PointComponentParam" and e.findtext("Name") == "Position":
                e.set("Version", "3")
                _set(e, "StartKeyframe", f"{NO_TIME},{pos[0]:.6f},{pos[1]:.6f},0,0,0,0,0,0,5,4,0,0,0,0")
                if pos_keys:
                    _set(e, "Keyframes", kf_point(pos_keys))
            elif t == "PointComponentParam" and e.findtext("Name") == "Anchor Point":
                e.set("Version", "3")
                _set(e, "StartKeyframe", f"{NO_TIME},0,0,0,0,0,0,0,0,5,4,0,0,0,0")
            elif t == "VideoComponentParam" and e.findtext("Name") == "Scale" and scale_keys:
                _set(e, "Keyframes", "".join(f"{_kt(s)},{_num(v)},5,0,0,0.33333333333333331,0,0.33333333333333331;" for s, v in scale_keys))
            elif t == "VideoComponentParam" and e.findtext("Name") == "Opacity" and op_keys:
                _set(e, "Keyframes", "".join(f"{_kt(s)},{_num(v)},5,0,0,0.33333333333333331,0,0.33333333333333331;" for s, v in op_keys))
            elif t == "VideoComponentParam" and e.findtext("Name") == "Rotation" and rot:
                _set(e, "StartKeyframe", f"{NO_TIME},{_num(round(rot, 3))},0,0,0,0,0,0")
        return top

    # tracks + sequence
    def track(self, video, keys, name=None):
        (self.vtracks if video else self.atracks).append((name, keys))

    def build(self, total_frames):
        T, B = self.T, self.B
        m, els = B.clone(PR_SEQ, stop=lambda k: T.objs[k].tag in ("VideoClipTrack", "AudioClipTrack"))
        seq_cpi = m[PR_SEQ]
        dur = total_frames * TPF
        seq_uid = None
        vg = ag = inlet = None
        for k, e in els.items():
            t = e.tag
            if t == "ClipProjectItem":
                _set(e, "ProjectItem/Name", self.seq_name)
            elif t == "MasterClip":
                _set(e, "Name", self.seq_name)
            elif t == "ClipLoggingInfo":
                _set(e, "MediaOutPoint", dur)
            elif t in ("VideoSequenceSource", "AudioSequenceSource"):
                _set(e, "OriginalDuration", dur)
            elif t == "Sequence":
                seq_uid = k
                _set(e, "Name", self.seq_name)
                props = e.find("Node/Properties")
                for c in list(props):
                    if c.tag.startswith("HSL.TimelinePatching") or c.tag in ("MZ.EditLine",):
                        props.remove(c)
                ET.SubElement(props, "MZ.EditLine").text = "0"
                _set(props, "Monitor.ProgramZoomOut", dur)
            elif t == "VideoTrackGroup":
                vg = e
            elif t == "AudioTrackGroup":
                ag = e
            elif t == "AudioTrackInlet":
                inlet = e
        for grp, lst, proto in ((vg, self.vtracks, PR_VTRACK), (ag, self.atracks, PR_ATRACK)):
            tracks = grp.find("TrackGroup/Tracks")
            for c in list(tracks):
                tracks.remove(c)
            for i, (nm, keys) in enumerate(lst):
                tm, tels = B.clone(proto, stop=lambda k: T.objs[k].tag in ITEM_TAGS)
                tk = tm[proto]
                te = tels[tk]
                _set(te, "ClipTrack/Track/ID", i + (1 if grp is vg else 2))
                for p in ("ClipTrack/Track/Index", "ClipTrack/ClipItems/Index", "ClipTrack/TransitionItems/Index"):
                    _set(te, p, i)
                if nm:
                    _set(te, "ClipTrack/Track/Node/Properties/TL.SQTrackName", nm)
                its = te.find("ClipTrack/ClipItems/TrackItems")
                for c in list(its):
                    its.remove(c)
                for j, ik in enumerate(keys):
                    x = ET.SubElement(its, "TrackItem")
                    x.set("Index", str(j))
                    x.set("ObjectRef", ik)
                if grp is ag:
                    _set(te, "AudioTrack/ID", uuid.uuid4())
                x = ET.SubElement(tracks, "Track")
                x.set("Index", str(i))
                x.set("ObjectURef", tk)
            _set(grp, "TrackGroup/NextTrackID", len(lst) + (1 if grp is vg else 2))
            if grp is ag and inlet is not None:     # the mixer's inlet lists every audio track as a source
                srcs = inlet.find("Sources")
                for c in list(srcs):
                    srcs.remove(c)
                for i, tr in enumerate(tracks):
                    x = ET.SubElement(srcs, "Source")
                    x.set("Index", str(i))
                    x.set("ObjectURef", tr.get("ObjectURef"))
        self.items.append(seq_cpi)

        # project + root bin from the template
        proj = copy.deepcopy(T.objs["1"])
        props = proj.find("Node/Properties")
        _set(props, "MZ.PrefixKey.OpenSequenceGuidList.1", seq_uid)
        _set(props, "project.settings.lastknowngoodprojectpath", "\\\\?\\" + self.out_path)
        _set(props, "project.settings.lastknownparentdirectorypathaboveprojectpath", os.path.dirname(os.path.dirname(self.out_path)))
        _set(props, "MZ.Project.GUID", uuid.uuid4())
        _set(proj, "NextID", B.node + 10)
        root = copy.deepcopy(T.objs[PR_ROOT])
        lst = root.find("ProjectItemContainer/Items")
        for c in list(lst):
            lst.remove(c)
        for i, k in enumerate(self.items):
            x = ET.SubElement(lst, "Item")
            x.set("Index", str(i))
            x.set("ObjectURef", k)
        top = ET.Element("PremiereData", {"Version": "3"})
        ET.SubElement(top, "Project", {"ObjectRef": "1"})
        top.append(proj)
        top.append(root)
        for k in T.order:
            if k in T.static and k != "1":
                top.append(copy.deepcopy(T.objs[k]))
        for e in B.out:
            top.append(e)
        ET.indent(top, "\t")
        xml = '<?xml version="1.0" encoding="UTF-8" ?>\n' + ET.tostring(top, encoding="unicode") + "\n"
        with open(self.out_path, "wb") as f:
            f.write(gzip.compress(xml.encode("utf-8"), 6))
        return xml


# ------------------------------------------------------------------------------------------------ check
def check(path):
    """Self-check of a written .prproj: gzip, XML, unique keys, every reference resolves, the timeline it holds."""
    raw = open(path, "rb").read()
    xml = gzip.decompress(raw)
    root = ET.fromstring(xml)
    objs, dup = {}, []
    for e in root:
        k = _key(e)
        if k:
            if k in objs:
                dup.append(k)
            objs[k] = e
    bad = sorted({v for e in objs.values() for _, _, v in _own_refs(e) if v not in objs})
    seq = next(e for e in objs.values() if e.tag == "Sequence")
    rep = {"sequence": seq.findtext("Name"), "objects": len(objs), "duplicate_ids": dup, "dangling_refs": bad, "video": [], "audio": []}
    for gtag, key in (("VideoTrackGroup", "video"), ("AudioTrackGroup", "audio")):
        g = next(objs[x.get("ObjectRef")] for x in seq.iter("Second") if objs[x.get("ObjectRef")].tag == gtag)
        for tr in g.find("TrackGroup/Tracks"):
            t = objs[tr.get("ObjectURef")]
            its = [objs[x.get("ObjectRef")] for x in t.find("ClipTrack/ClipItems/TrackItems")]
            names = []
            for it in its:
                sub = objs[it.find("ClipTrackItem/SubClip").get("ObjectRef")]
                nm = sub.findtext("Name")
                if it.find("ClipTrackItem/IsMuted") is not None:
                    nm += " (off)"
                names.append(nm)
            rep[key].append({"name": t.findtext("ClipTrack/Track/Node/Properties/TL.SQTrackName"), "clips": len(its), "first": names[:3]})
    texts = []
    for e in objs.values():
        if e.tag == "ArbVideoComponentParam" and e.findtext("Name") == "Source Text":
            d = base64.b64decode(e.findtext("StartKeyframeValue").strip())
            if d[8:10] == b"{\x00":
                texts.append(json.loads(d[8:].decode("utf-16le"))["mTextParam"]["mStyleSheet"]["mText"])
    rep["texts"] = texts
    rep["ok"] = not dup and not bad
    return rep


# ------------------------------------------------------------------------------------------------ main
def build(P, verbose=True, fast=False, ae=None, mogrt_lanes=0, ae_scenes=None):
    """fast (patch 185): the scenes layer is the version's own video (premiere.py --fast): no speaker window layer, no native texts.
    ae (patch 186): {"aep", "comp", "id"}: V2 = that After Effects comp by Dynamic Link (the scenes + their live texts, made by
    ae_text.py --layers) instead of the scene clips and the native scene texts; captions stay native text."""
    import premiere
    name = os.path.basename(P["root"].rstrip("/\\"))
    out_dir = os.path.join(P["out"], "premiere")
    xml_p = os.path.join(out_dir, f"{name}_premiere.xml")
    if not os.path.exists(xml_p):
        die("run premiere.py first (it renders the layers and writes the XML this project is built from)")
    seq_name, total, files, vt, at = read_xml(xml_p)
    mdir = os.path.join(out_dir, "mogrt")
    blocks = load(os.path.join(mdir, "blocks.json")) if os.path.exists(os.path.join(mdir, "blocks.json")) else []
    caps_p = os.path.join(mdir, "captions.json")
    if not os.path.exists(caps_p) and any(os.path.basename(files.get(c[0]["file"], "")) == "captions.mov" for c in vt if c):
        import mogrt
        os.makedirs(mdir, exist_ok=True)
        with open(caps_p, "w", encoding="utf-8") as f:
            json.dump(mogrt.sample_captions(P), f, ensure_ascii=False, indent=1)
    caps = load(caps_p) if os.path.exists(caps_p) else []
    rp = os.path.join(P["build"], "plan_resolved.json")
    plan = load(rp) if os.path.exists(rp) else {}
    wins = [] if fast else speaker_windows(plan, total / FPS)
    if fast or ae or mogrt_lanes or ae_scenes:
        blocks = []
    spk_p = os.path.join(out_dir, "speaker.mov")
    if wins and not os.path.exists(spk_p):
        premiere.render_speaker(P, out_dir, wins)
    font_dirs = [os.path.join(mdir, "fonts_to_install")]
    missing = set()

    out_path = os.path.join(out_dir, f"{name}.prproj")
    kept = keep_edited(out_path)
    if kept and verbose:
        print(f"   the old project was changed in Premiere after it was made: kept as {os.path.basename(kept)}")
    PJ = Project(out_path, seq_name)
    kind_of = {}
    for fid, p in files.items():
        b = os.path.basename(p).lower()
        kind_of[fid] = ("graphics_notext" if b.startswith("graphics_notext") else "graphics" if b.startswith("graphics") else
                        "fx" if b.startswith("fx") else "captions" if b.startswith("captions") else "talk" if b.startswith("talk") else
                        "speaker" if b.startswith("speaker") else
                        "music" if b.startswith("music") else "sfx")
    for fid, p in files.items():   # bin order: takes, scenes, layers, sounds
        if not os.path.exists(p):
            die(f"missing media for the project: {p}")

    def track_kind(clips):
        return kind_of.get(clips[0]["file"]) if clips else None

    # ---- video
    by = {track_kind(c): c for c in vt if c}
    has_text = bool(blocks)
    order = [("talk", "Takes"), ("graphics_notext" if has_text and "graphics_notext" in by else "graphics", "Scenes"),
             ("graphics" if has_text and "graphics_notext" in by else None, "Scenes with text (off)"),
             ("speaker", "Speaker in window"), ("fx", "Transitions FX"), ("captions", "Captions video (off)")]
    if ae:   # the AE comp replaces both scene layers (and their native texts)
        order = [("talk", "Takes"), ("ae", "Graphics (After Effects)")] + [o for o in order if o[0] in ("speaker", "fx", "captions")]
    elif ae_scenes:   # Ziad 2026-11-25: every scene its own After Effects comp by Dynamic Link, one after another on V2
        order = [("talk", "Takes"), ("aescenes", "Scenes (After Effects)")] + [o for o in order if o[0] in ("speaker", "fx", "captions")]
    elif mogrt_lanes:   # patch 186: empty tracks the scene MOGRTs are put on (premiere_mogrt.py, through the panel)
        order = [("talk", "Takes")] + [("mogrt", f"Scenes {i + 1} (MOGRT)") for i in range(mogrt_lanes)] +                 [o for o in order if o[0] in ("speaker", "fx", "captions")]
    for kind, label in order:
        if kind == "mogrt":
            PJ.track(True, [], label)
            continue
        if kind == "aescenes":
            keys = []
            for c in ae_scenes["comps"]:
                fa, fb = int(round(c["t0"] * FPS)), min(total, int(round(c["t1"] * FPS)))
                if fb <= fa:
                    continue
                med = PJ.add_ae_comp(ae_scenes["aep"], c["name"], (fb - fa) / FPS, c["id"], name=c["label"])
                keys.append(PJ.item(PR_ITEM["v"], med, fa, fb, 0, name=c["label"])[0])
            PJ.track(True, keys, label)
            continue
        if kind == "ae":
            med = PJ.add_ae_comp(ae["aep"], ae.get("comp", "GRAPHICS"), total / FPS, ae.get("id", 2), name="Graphics (After Effects)")
            PJ.track(True, [PJ.item(PR_ITEM["v"], med, 0, total, 0, name="Graphics (After Effects)")[0]], label)
            continue
        if kind == "speaker":
            if wins and os.path.exists(spk_p):
                med = PJ.add_media(spk_p, "speaker windows")
                keys = []
                for a, b in wins:
                    fa, fb = int(round(a * FPS)), min(total, int(round(b * FPS)))
                    if fb > fa:
                        keys.append(PJ.item(PR_ITEM["v"], med, fa, fb, fa, name="speaker window")[0])
                PJ.track(True, keys, label)
            continue
        if not kind or kind not in by:
            continue
        keys = []
        for c in by[kind]:
            med = PJ.add_media(files[c["file"]], {"talk": "talk (takes)", "graphics": "scenes (with text)", "graphics_notext": "scenes (no text)",
                                                  "fx": "fx", "captions": "captions"}.get(kind))
            muted = (kind == "graphics" and label.endswith("(off)")) or (kind == "captions" and bool(caps)) or (not c["enabled"] and kind not in ("graphics_notext",))
            if kind == "talk":
                top, els = PJ.item(PR_ITEM["vm"], med, c["start"], c["end"], c["in"], name=c["name"])
                s = float(c.get("scale", 100))
                for e in els.values():
                    if e.tag == "VideoComponentParam" and e.findtext("Name") in ("Scale", "Scale Width"):
                        _set(e, "StartKeyframe", f"{NO_TIME},{_num(s)},0,0,0,0,0,0")
                        _set(e, "CurrentValue", _num(s).rstrip("."))
            else:
                top, _ = PJ.item(PR_ITEM["v"], med, c["start"], c["end"], c["in"], name=c["name"].replace(" (no text)", ""), muted=muted)
            keys.append(top)
        PJ.track(True, keys, label)

    # ---- native text: scene texts, then captions
    n_txt = 0
    lanes = []
    for b in sorted(blocks, key=lambda b: b["t0"]):
        fa, fb = int(round(b["t0"] * FPS)), min(total, int(round(b["t1"] * FPS)))
        if fb - fa < 2:
            continue
        text = (b.get("shown") or b["text"]).strip()
        lines = [ln.strip() for ln in re.split(r"\n+", text) if ln.strip()]
        if not lines:
            continue
        txt = "\r".join(bidi_fix(ln) for ln in lines)   # patch 183: "5%" in an Arabic line stays "5%" in Premiere
        st = b.get("font") or {}
        ps = resolve_font(st.get("ff"), st.get("fw"), txt.replace("\r", ""), font_dirs, missing)
        size = float(b.get("size") or st.get("fs") or 60)
        sty = style_of(st)
        rtl = bool(ARABIC.search(txt))
        al = {"left": 0, "start": 1 if rtl else 0, "right": 1, "end": 0 if rtl else 1}.get((st.get("al") or "center").lower(), 2)
        data = text_json(txt, [(0, ps, size, sty)], align=2 if al == 2 else al, rtl=rtl)
        asc, lh = _ascent(ps, font_dirs)
        n = len(lines)
        line_h = (float(b["h"]) / n) if n else size * lh
        top_y = float(b["y"]) - float(b["h"]) / 2
        bx = float(b["x"]) + (0 if al == 2 else (-float(b["w"]) / 2 if al == 0 else float(b["w"]) / 2))
        # Premiere's Position = the first line's baseline (mAlignment point). Put the INK centre of the words on the sampled box centre:
        # baseline = centre + ink-middle of these glyphs; lines below at the font's line height (Premiere's auto leading)
        py = (float(b["y"]) - (n - 1) * size * lh / 2 + ink_mid(ps, txt, font_dirs) * size) / H
        px = bx / W
        dur = (fb - fa) / FPS
        sk, ok_, pk = anim(b, dur, px, py)
        if b.get("path"):   # patch 183: the text moves after it lands (a word-by-word line re-centring): follow it with Position keys
            keys = list(pk) if pk else [(0.0, px, py)]
            for t, xk, yk in b["path"]:
                t = min(float(t), dur - 0.5 / FPS)
                if t > keys[-1][0] + 0.5 / FPS:
                    keys.append((t, px + (float(xk) - float(b["x"])) / W, py + (float(yk) - float(b["y"])) / H))
            pk = keys if len(keys) > 1 else pk
        lane = next((i for i, e in enumerate(lanes) if e <= fa), len(lanes))
        if lane == len(lanes):
            lanes.append(fb)
            PJ.track(True, [], f"Text {lane + 1}")
        else:
            lanes[lane] = fb
        nm = b.get("name") or txt
        if b.get("shown"):
            nm = f'{nm.split("_")[0]}_{b["shown"]}'
        nm = nm.replace("\r", " ")[:60]
        key = PJ.text_item(fa, fb, nm, data, (px, py), rot=float(b.get("rot") or 0), scale_keys=sk, op_keys=ok_, pos_keys=pk)
        PJ.vtracks[len(PJ.vtracks) - len(lanes) + lane][1].append(key)
        n_txt += 1
    n_cap = 0
    if caps:
        clanes = []
        for c in sorted(caps, key=lambda c: c["t0"]):
            fa, fb = int(round(c["t0"] * FPS)), min(total, int(round(c["t1"] * FPS)))
            if fb - fa < 2:
                continue
            parts, runs, pos_ = [], [], 0
            rtl_cap = bool(ARABIC.search(" ".join(w["text"] for row in c["lines"] for w in row)))
            for li, row in enumerate(c["lines"]):
                for wi, w in enumerate(row):
                    seg = bidi_fix(w["text"], rtl_cap) + (" " if wi < len(row) - 1 else "")
                    st = w.get("font") or {}
                    runs.append((pos_, resolve_font(st.get("ff"), st.get("fw"), w["text"], font_dirs, missing), float(w.get("size") or 60), style_of(st)))
                    parts.append(seg)
                    pos_ += len(seg)
                if li < len(c["lines"]) - 1:
                    parts.append("\r")
                    pos_ += 1
            txt = "".join(parts)
            data = text_json(txt, runs, align=2, rtl=bool(ARABIC.search(txt)))
            sizes = [max(float(w.get("size") or 60) for w in row) for row in c["lines"]]
            asc, lh = _ascent(runs[0][1], font_dirs)
            tot_h = sum(s * lh for s in sizes)
            px = float(c["x"]) / W
            py = (float(c["y"]) - tot_h / 2 + sizes[0] * lh / 2 + ink_mid(runs[0][1], txt, font_dirs) * sizes[0]) / H
            dur = (fb - fa) / FPS
            lane = next((i for i, e in enumerate(clanes) if e <= fa), len(clanes))
            if lane == len(clanes):
                clanes.append(fb)
                PJ.track(True, [], f"Captions {lane + 1}")
            else:
                clanes[lane] = fb
            key = PJ.text_item(fa, fb, "cap " + txt.replace("\r", " ")[:50], data, (px, py), rot=float(c.get("rot") or 0),
                               scale_keys=[(0, 85), (min(0.12, dur / 3), 100)], op_keys=[(0, 0), (min(0.08, dur / 4), 100)])
            PJ.vtracks[len(PJ.vtracks) - len(clanes) + lane][1].append(key)
            n_cap += 1

    # ---- audio
    n_sfx = 0
    for clips in at:
        if not clips:
            continue
        kinds = {kind_of.get(c["file"]) for c in clips}
        if "music" in kinds:
            for ch, lab in ((0, "Music L"), (1, "Music R")):
                keys = []
                for c in clips:
                    med = PJ.add_media(files[c["file"]], "music")
                    top, els = PJ.item(PR_ITEM["a"], med, c["start"], c["end"], c["in"], name="music")
                    _audio_fix(els, ch, c)
                    keys.append(top)
                PJ.track(False, keys, lab)
            continue
        keys = []
        for c in clips:
            k = kind_of.get(c["file"])
            med = PJ.add_media(files[c["file"]], "talk (takes)" if k == "talk" else None)
            top, els = PJ.item(PR_ITEM["a"], med, c["start"], c["end"], c["in"], name=c["name"])
            _audio_fix(els, c.get("ch", 0), c)
            keys.append(top)
            n_sfx += k == "sfx"
        PJ.track(False, keys, "Voice" if "talk" in kinds else "SFX")
    PJ.build(total)
    rep = check(out_path)
    if verbose:
        print(f"-> {out_path}")
        print(f"   {len(PJ.vtracks)} video tracks, {len(PJ.atracks)} audio tracks | {n_txt} scene texts + {n_cap} caption lines as native "
              f"Premiere text | {n_sfx} SFX clips | speaker windows: {len(wins) if os.path.exists(spk_p) else 0}")
        print(f"   self-check: {rep['objects']} objects, duplicate ids {len(rep['duplicate_ids'])}, unresolved references {len(rep['dangling_refs'])}"
              f" -> {'OK' if rep['ok'] else 'BROKEN'}")
        if missing:
            print("   fonts not installed on this PC (install them, then Premiere uses them; until then it substitutes): " + ", ".join(sorted(missing)))
    stamp_written(out_path)
    return out_path, rep, sorted(missing)


def _stamp(path):
    return path + ".locanda.json"


def stamp_written(path):
    """patch 183: remember the file as WE wrote it (time + size): a later save in Premiere changes both."""
    try:
        with open(_stamp(path), "w", encoding="utf-8") as f:
            json.dump({"mtime": os.path.getmtime(path), "size": os.path.getsize(path)}, f)
    except OSError:
        pass


def keep_edited(path):
    """patch 183: a project Ziad (or Claude through the bridge) changed in Premiere is never overwritten by a new version of the reel:
    it moves aside as "<name> (تعديلاتك <date time>).prproj" and the new one takes the usual name. Returns the kept path or None."""
    if not os.path.exists(path):
        return None
    try:
        st = load(_stamp(path))
        if abs(os.path.getmtime(path) - float(st["mtime"])) < 2 and os.path.getsize(path) == int(st["size"]):
            return None                      # still exactly what we wrote: replace it
    except Exception:  # noqa: BLE001  (no stamp: a project from before patch 183, keep it to be safe)
        pass
    import time as _t
    aside = path[:-len(".prproj")] + _t.strftime(" (تعديلاتك %Y-%m-%d %H%M).prproj")
    os.replace(path, aside)
    return aside


def _audio_fix(els, ch, c):
    for e in els.values():
        if e.tag == "SecondaryContent":
            _set(e, "ChannelIndex", ch)
        elif e.tag == "AudioComponentParam" and e.findtext("Name") == "Level":
            g = float(c.get("level", 1.0))
            _set(e, "StartKeyframe", f"{NO_TIME},{g * LEVEL0:.12f},0,0,0,0,0,0")
            _set(e, "CurrentValue", repr(g * LEVEL0))
            if c.get("keys"):
                base = c["in"]
                _set(e, "Keyframes", "".join(f"{(base + w) * TPF},{v * LEVEL0:.12f},0,0,0,0.16666666666666666,0,0.16666666666666666;"
                                             for w, v in c["keys"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--check", action="store_true", help="only re-read the existing .prproj and report")
    a = ap.parse_args()
    P = proj_paths(a.project)
    if a.check:
        name = os.path.basename(P["root"].rstrip("/\\"))
        rep = check(os.path.join(P["out"], "premiere", f"{name}.prproj"))
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        sys.exit(0 if rep["ok"] else 1)
    build(P)


if __name__ == "__main__":
    main()
