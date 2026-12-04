#!/usr/bin/env python3
"""Read and change the native TEXTS inside a Premiere project file (.prproj), keeping everything else Ziad did (patch 183).

    python prproj_edit.py texts <file.prproj> [--sequence NAME]           every text graphic: track, clip, time, words
    python prproj_edit.py set <file.prproj> '<json edits>' [--sequence NAME]
        edits = [{"v": 5, "index": 0, "text": "new words", "size": 90, "color": "#FFD400", "font": "Almarai-Bold"}, ...]
        (v = video track from 0 = V1; index = the clip's place on that track by time; or "param": the id from `texts`)

Why a file and not the panel: Premiere 26.3's UXP API cannot read or write a text graphic's "Source Text" (getStartValue null,
getKeyframePtr "Illegal Parameter type"). So the live bridge saves the project, closes it, this script rewrites only the Source Text
values, and the project opens again (premiere_mcp.py / premiere_live.py do the round trip). Every other object stays byte for byte.

Source Text value = 8-byte little-endian length + UTF-16LE JSON {"mTextParam": {..., "mStyleSheet": {"mText": ..., "mFontName":
{"mParamValues": [[char index, value], ...]}, ...}}} (the form prproj.py writes and Premiere 26.3 keeps on save). A text whose value
is in another (binary) form is reported as "binary" and left alone.
"""
import argparse
import base64
import gzip
import json
import os
import re
import shutil
import sys
import time
import uuid
import xml.etree.ElementTree as ET

TPS = 254016000000   # Premiere ticks per second


def _key(e):
    return e.get("ObjectID") or e.get("ObjectUID")


class Project:
    def __init__(self, path):
        self.path = path
        raw = open(path, "rb").read()
        self.gz = raw[:2] == b"\x1f\x8b"
        self.xml = gzip.decompress(raw) if self.gz else raw
        self.root = ET.fromstring(self.xml)
        self.objs = {k: e for e in self.root if (k := _key(e))}

    def ref(self, e, path):
        x = e.find(path)
        if x is None:
            return None
        k = x.get("ObjectRef") or x.get("ObjectURef")
        return self.objs.get(k)

    def sequences(self):
        return [e for e in self.objs.values() if e.tag == "Sequence"]

    def sequence(self, name=None):
        seqs = self.sequences()
        if not seqs:
            raise ValueError("no sequence in this project")
        if name:
            for s in seqs:
                if s.findtext("Name") == name:
                    return s
            raise ValueError(f"no sequence named {name!r}: {[s.findtext('Name') for s in seqs]}")
        return seqs[0]

    def video_tracks(self, seq):
        for x in seq.iter("Second"):
            g = self.objs.get(x.get("ObjectRef"))
            if g is not None and g.tag == "VideoTrackGroup":
                return [self.objs[t.get("ObjectURef")] for t in g.find("TrackGroup/Tracks")]
        return []

    def items(self, track):
        out = []
        ti = track.find("ClipTrack/ClipItems/TrackItems")
        for x in (ti if ti is not None else []):
            it = self.objs.get(x.get("ObjectRef"))
            if it is None:
                continue
            st = int(it.findtext("ClipTrackItem/TrackItem/Start") or 0)
            en = int(it.findtext("ClipTrackItem/TrackItem/End") or 0)
            sub = self.ref(it, "ClipTrackItem/SubClip")
            out.append({"el": it, "start": st / TPS, "end": en / TPS, "name": sub.findtext("Name") if sub is not None else ""})
        out.sort(key=lambda c: c["start"])
        return out

    def source_text(self, item_el):
        """The ArbVideoComponentParam "Source Text" of a clip (None when the clip is not a text graphic)."""
        chain = self.ref(item_el, "ClipTrackItem/ComponentOwner/Components")
        if chain is None:
            for x in item_el.iter("Components"):
                chain = self.objs.get(x.get("ObjectRef"))
                if chain is not None:
                    break
        if chain is None:
            return None
        for c in chain.iter("Component"):
            comp = self.objs.get(c.get("ObjectRef"))
            if comp is None:
                continue
            for p in comp.iter("Param"):
                prm = self.objs.get(p.get("ObjectRef"))
                if prm is not None and prm.tag == "ArbVideoComponentParam" and prm.findtext("Name") == "Source Text":
                    return prm
        return None

    def save(self, backup=True):
        if backup:
            shutil.copy2(self.path, self.path + time.strftime(".bak_text_%Y%m%d_%H%M%S"))
        data = ('<?xml version="1.0" encoding="UTF-8" ?>\n' + ET.tostring(self.root, encoding="unicode") + "\n").encode("utf-8")
        data = gzip.compress(data, 6) if self.gz else data
        tmp = self.path + ".tmp_edit"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, self.path)


def decode(prm):
    """(kind, json dict | None): kind = "json" | "binary" | "empty"."""
    v = (prm.findtext("StartKeyframeValue") or "").strip()
    if not v:
        return "empty", None
    d = base64.b64decode(v)
    if len(d) > 10 and d[8:10] == b"{\x00":
        try:
            return "json", json.loads(d[8:].decode("utf-16le"))
        except ValueError:
            return "binary", None
    return "binary", None


def encode(prm, js):
    data = json.dumps(js, ensure_ascii=False, separators=(",", ":")).encode("utf-16le")
    data = len(data).to_bytes(8, "little") + data
    h = uuid.uuid4().hex[:24] + f"{len(data) + 12:08x}"   # Premiere's own hash function is unknown: a unique one identifies the blob
    el = prm.find("StartKeyframeValue")
    el.text = base64.b64encode(data).decode()
    el.set("Encoding", "base64")
    el.set("BinaryHash", f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}")


def list_texts(pr, seq_name=None):
    seq = pr.sequence(seq_name)
    out = []
    for v, tr in enumerate(pr.video_tracks(seq)):
        for i, c in enumerate(pr.items(tr)):
            prm = pr.source_text(c["el"])
            if prm is None:
                continue
            kind, js = decode(prm)
            ss = (js or {}).get("mTextParam", {}).get("mStyleSheet", {})
            first = lambda k: ((ss.get(k) or {}).get("mParamValues") or [[0, None]])[0][1]   # noqa: E731
            col = first("mFillColor")
            out.append({"v": v, "index": i, "start": round(c["start"], 3), "end": round(c["end"], 3), "name": c["name"],
                        "param": _key(prm), "kind": kind, "text": (ss.get("mText") or "").replace(chr(0x2066), "").replace(chr(0x2069), ""),
                        "font": first("mFontName"), "size": first("mFontSize"),
                        "color": f"#{col:06X}" if isinstance(col, int) else None})
    return {"sequence": seq.findtext("Name"), "texts": out}


def _color(c):
    if isinstance(c, int):
        return c
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", str(c).strip())
    if not m:
        raise ValueError(f"colour must be #RRGGBB, not {c!r}")
    return int(m.group(1), 16)


ALIGN = {"left": 0, "right": 1, "center": 2}
ARABIC = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")
PCT = re.compile(r"(?<!⁦)([\d٠-٩][\d٠-٩.,]*\s?%|%\s?[\d٠-٩][\d٠-٩.,]*)(?!⁩)")


def bidi_fix(s, rtl=None):
    """patch 183: inside an Arabic line Premiere's text engine shows "خصم 5%" as "%5" (the browser shows "5%"). A left-to-right isolate
    (LRI ... PDI, invisible) around every number-with-% keeps it as written (checked in Premiere 26.3 on the Client G pill)."""
    if not s or "%" not in s or not (ARABIC.search(s) if rtl is None else rtl):
        return s
    return PCT.sub(lambda m: "⁦" + m.group(1) + "⁩", s)


def apply(js, e):
    ss = js["mTextParam"]["mStyleSheet"]
    if "text" in e and e["text"] is not None:
        new = bidi_fix(str(e["text"]))
        ss["mText"] = new
        n = len(new)
        for k, v in ss.items():   # per-character runs [[index, value]]: the ones past the new end go, the first always stays
            pv = v.get("mParamValues") if isinstance(v, dict) else None
            if isinstance(pv, list) and pv:
                v["mParamValues"] = [r for j, r in enumerate(pv) if j == 0 or r[0] < n]
    if e.get("align") is not None:   # raw mAlignment (experiments / fixes); words: see ALIGN
        al = e["align"]
        js["mTextParam"]["mAlignment"] = int(ALIGN.get(al, al))
    for field, k, conv in (("size", "mFontSize", float), ("font", "mFontName", str), ("color", "mFillColor", _color)):
        if e.get(field) is not None:
            ss[k] = {"mParamValues": [[0, conv(e[field])]]}
            if k == "mFillColor":
                ss["mFillVisible"] = {"mParamValues": [[0, True]]}


def set_texts(path, edits, seq_name=None, backup=True):
    """Apply edits to the file; returns [{v, index, before, after}]. Raises before writing anything if one edit cannot be applied."""
    pr = Project(path)
    seq = pr.sequence(seq_name)
    tracks = pr.video_tracks(seq)
    done = []
    for e in edits:
        if e.get("param"):
            prm = pr.objs.get(str(e["param"]))
            if prm is None or prm.tag != "ArbVideoComponentParam":
                raise ValueError(f"no text param {e['param']}")
        else:
            v, i = int(e["v"]), int(e["index"])
            if v >= len(tracks):
                raise ValueError(f"V{v + 1} does not exist")
            its = pr.items(tracks[v])
            if i >= len(its):
                raise ValueError(f"V{v + 1} has no clip number {i}")
            prm = pr.source_text(its[i]["el"])
            if prm is None:
                raise ValueError(f"V{v + 1} clip {i} ({its[i]['name']}) is not a text")
        kind, js = decode(prm)
        if kind != "json":
            raise ValueError(f"text {e} is stored in Premiere's binary form (edited by hand in Premiere): change it there")
        before = js["mTextParam"]["mStyleSheet"].get("mText")
        apply(js, e)
        encode(prm, js)
        done.append({"v": e.get("v"), "index": e.get("index"), "before": before, "after": js["mTextParam"]["mStyleSheet"]["mText"]})
    pr.save(backup=backup)
    return done


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(description="native texts inside a .prproj")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("texts")
    t.add_argument("prproj")
    t.add_argument("--sequence")
    s = sub.add_parser("set")
    s.add_argument("prproj")
    s.add_argument("edits", help="JSON list, or @file.json")
    s.add_argument("--sequence")
    a = ap.parse_args()
    if a.cmd == "texts":
        print(json.dumps(list_texts(Project(a.prproj), a.sequence), ensure_ascii=False, indent=1))
    else:
        raw = open(a.edits[1:], encoding="utf-8").read() if a.edits.startswith("@") else a.edits
        print(json.dumps(set_texts(a.prproj, json.loads(raw), a.sequence), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
