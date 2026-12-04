#!/usr/bin/env python3
"""The REAL motion of every text of a reel, frame by frame, for After Effects (patch 186, Ziad 2026-11-24: the AE / MOGRT texts
must sit and move exactly like the reel, not an approximation).

The reel's page is played in Chrome frame by frame by ae_project.py's sampler (06_render/after_effects/_work/samples.json: every
element's on-screen quad, opacity and text runs per frame). For each text block of mogrt.sample() the element(s) showing its lines
are found (by id, else by line text in the same scene); per frame: the ink centre of its lines, their height, the opacity, the
words. Returned relative to the frame it lands on, so in AE the text layer keeps a plain, editable Position and the motion rides on
top (a Point Control «حركة» + a Slider «حجم الحركة» added by expression; Opacity keys; Source Text keys for a counting number).
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FPS = 30


def samples(P, force=False):
    """samples.json of the main page; made again when older than the page (ae_project.py sample: Chrome, ~1-3 min)."""
    f = os.path.join(P["out"], "after_effects", "_work", "samples.json")
    page = os.path.join(P["build"], "hf", "index.html")
    if force or not os.path.exists(f) or (os.path.exists(page) and os.path.getmtime(f) < os.path.getmtime(page)):
        print("text motion: sampling the reel frame by frame (Chrome)", flush=True)
        r = subprocess.run([sys.executable, os.path.join(HERE, "ae_project.py"), P["root"], "sample"])
        if r.returncode or not os.path.exists(f):
            return None
    with open(f, encoding="utf-8") as fh:
        return json.load(fh)


def _norm(t):
    return re.sub(r"\s+", " ", t or "").strip()


def tracks(P, blocks):
    """{block id: {"land": (cx, cy, h), "keys": [(t, dx, dy, scale %, opacity %, text)]}}; blocks with no match are left out."""
    S = samples(P)
    if not S:
        return {}
    R = S["R"]
    byid = {r.get("id"): r for r in R if r.get("id")}
    sec_of = {str(r["k"]): r.get("sec") for r in R}
    texts = {}                     # element key -> set of run texts seen
    for _f, els in S["frames"]:
        for k, e in els.items():
            for run in e.get("tx") or []:
                texts.setdefault(k, set()).add(_norm(run[0]))
    out = {}
    for b in blocks:
        bid = b["id"].lstrip("#")
        sec = (re.match(r"(b\d+)-", bid) or [None, None])[1]
        lines = [_norm(x) for x in re.split(r"\n+", b["text"]) if _norm(x)]
        fl = min(S["frames"], key=lambda fe: abs(fe[0] / FPS - b["land"]))[1]   # the frame the text lands on

        def near(k):
            """the element's runs sit inside this block's sampled box at its landing frame (two cards both say «وصالة»)"""
            for run in (fl.get(k) or {}).get("tx") or []:
                if abs(float(run[1]) - b["x"]) <= b["w"] / 2 + 24 and abs(float(run[2]) - b["y"]) <= b["h"] / 2 + 24:
                    return True
            return False
        direct = str(byid[bid]["k"]) if bid in byid else None
        # the words can sit in child spans with their own colour / size (596: «متاح» white + «من استوديو...» gold)
        kids = [str(r["k"]) for r in R if (r.get("path") or "").startswith(f"#{bid}")]
        if direct and direct not in texts and not any(k in texts for k in kids):
            direct = None
        flat = _norm(" ".join(lines))
        keys = ([direct] + [k for k in kids if k in texts and any(t and t in flat for t in texts[k])]) if direct else [k for k, ts in texts.items() if (not sec or sec_of.get(k) == sec)
                                        and any(t in lines or t in " ".join(lines).split(" ") for t in ts) and near(k)]
        if not keys:
            continue
        # the line's START edge moves only when the text moves; its centre also shifts while words are revealed one by one
        rtl = bool(re.search(r"[؀-ۿ]", b["text"]))
        rows = []
        for f, els in S["frames"]:
            t = f / FPS
            if t < b["t0"] - 1e-3 or t > b["t1"] + 1e-3:
                continue
            xs, ys, op, words = [], [], 0.0, []
            for k in keys:
                e = els.get(k)
                if not e:
                    continue
                for run in e.get("tx") or []:
                    rt = _norm(run[0])
                    if not direct and not any(rt == ln or rt in ln for ln in lines):
                        continue
                    cx, cy, w, h = float(run[1]), float(run[2]), float(run[3]), float(run[4])
                    xs += [cx - w / 2, cx + w / 2]
                    ys += [cy - h / 2, cy + h / 2]
                    words.append(run[0])
                op = max(op, float(e.get("o") or 0))
            if not xs:
                rows.append((t, None, None, None, 0.0, "", 0.0))
                continue
            rows.append((t, max(xs) if rtl else min(xs), (min(ys) + max(ys)) / 2, max(ys) - min(ys), op, " ".join(words), max(xs) - min(xs)))
        live = [r for r in rows if r[1] is not None]
        if not live:
            continue
        wmax = max(r[6] for r in live)
        full = [r for r in live if r[6] >= wmax * 0.97] or live          # the text fully shown
        land = min(full, key=lambda r: abs(r[0] - b["land"]))
        lx, ly, lh = land[1], land[2], max(land[3], 1.0)
        ks = []
        for t, x, y, h, o, w, _wd in rows:
            if x is None:
                ks.append((t, 0.0, 0.0, 100.0, 0.0, ""))
            else:
                ks.append((t, x - lx, y - ly, 100.0 * h / lh, 100.0 * o, w))
        out[b["id"]] = {"land": (lx, ly, lh), "keys": ks, "els": keys, **layout(S, keys, land[0], rtl, b)}
    return out


def _rgb(c):
    m = re.match(r"rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)", c or "")
    return [round(float(m.group(i)) / 255, 4) for i in (1, 2, 3)] if m else None


def layout(S, keys, t, rtl, b):
    """The words as the reel shows them at the fully shown frame: lines by height on screen, each run with its own colour, size and
    weight (the element's computed style). -> {"text": with \r between lines, "runs": [(start, end, rgb, size px, weight)]}"""
    f = int(round(t * FPS))
    els = next((e for fr, e in S["frames"] if fr == f), {})
    runs = []
    for k in keys:
        st = (S["styles"].get(k) or {}).get("st") or {}
        for run in (els.get(k) or {}).get("tx") or []:
            txt = _norm(run[0])
            if not txt:
                continue
            fs = float(re.sub(r"[^\d.]", "", st.get("font-size") or "") or 0) or None
            runs.append({"t": txt, "x": float(run[1]), "y": float(run[2]), "w": float(run[3]), "h": float(run[4]), "c": _rgb(st.get("color")),
                         "fs": fs, "fw": int(float(st.get("font-weight") or 400))})
    if not runs:
        return {}
    runs.sort(key=lambda r: r["y"])
    lines = []
    for r in runs:
        if lines and abs(r["y"] - lines[-1][0]["y"]) < 0.5 * min(r["h"], lines[-1][0]["h"]):
            lines[-1].append(r)
        else:
            lines.append([r])
    text, spans, rboxes = "", [], []
    for li, ln in enumerate(lines):
        ln.sort(key=lambda r: -r["x"] if rtl else r["x"])
        for ri, r in enumerate(ln):
            a = len(text)
            text += r["t"]
            spans.append((a, len(text), r["c"], r["fs"], r["fw"]))
            rboxes.append([r["x"], r["y"], r["w"], r["h"]])
            if ri < len(ln) - 1:
                text += " "
        if li < len(lines) - 1:
            text += chr(13)   # a line break in an AE text
    base = float((b.get("font") or {}).get("fs") or 0) or max(s[3] or 0 for s in spans) or 1
    x0 = min(r["x"] - r["w"] / 2 for r in runs)
    x1 = max(r["x"] + r["w"] / 2 for r in runs)
    y0 = min(r["y"] - r["h"] / 2 for r in runs)
    y1 = max(r["y"] + r["h"] / 2 for r in runs)
    return {"text": text, "runs": spans, "rboxes": rboxes, "css_fs": base, "box": [(x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0]}


def thin(keys, eps=(0.15, 0.15, 0.2, 0.5)):
    """Keep a key where something changes (and the first / last): fewer keys, the same motion."""
    if len(keys) <= 2:
        return keys
    out = [keys[0]]
    for i in range(1, len(keys) - 1):
        p, c, n = out[-1], keys[i], keys[i + 1]
        moving = any(abs(c[j + 1] - p[j + 1]) > eps[j] or abs(n[j + 1] - c[j + 1]) > eps[j] for j in range(4))
        if moving or c[5] != p[5]:
            out.append(c)
    out.append(keys[-1])
    return out


def jsx_keys(trk, t_off, js, counter=True):
    """AE lines for layer `l` (already placed at its landed Position): the motion as keys on effect controls + Opacity keys
    (+ Source Text keys when the words change: a counting number). Times are comp times (seconds - t_off)."""
    ks = thin(trk["keys"])
    T = [round(k[0] - t_off, 4) for k in ks]
    P = [[round(k[1], 2), round(k[2], 2)] for k in ks]
    S = [round(k[3], 2) for k in ks]
    O = [round(k[4], 1) for k in ks]
    lines = [
        "var pc=l.property('ADBE Effect Parade').addProperty('ADBE Point Control');pc.name='حركة';",
        f"pc.property(1).setValuesAtTimes({js(T)},{js(P)});",
        "var sc=l.property('ADBE Effect Parade').addProperty('ADBE Slider Control');sc.name='حجم الحركة';",
        f"sc.property(1).setValuesAtTimes({js(T)},{js(S)});",
        "l.property('ADBE Transform Group').property('ADBE Position').expression=\"value+effect('حركة')(1)\";",
        "l.property('ADBE Transform Group').property('ADBE Scale').expression=\"[value[0]*effect('حجم الحركة')(1)/100,value[1]*effect('حجم الحركة')(1)/100]\";",
        "l.property('ADBE Transform Group').property('ADBE Opacity').expression='';",
        f"l.property('ADBE Transform Group').property('ADBE Opacity').setValuesAtTimes({js(T)},{js(O)});",
    ]
    words = [(round(k[0] - t_off, 4), k[5]) for k in trk["keys"] if k[5]]
    changes = []
    for t, w in words:
        if not changes or changes[-1][1] != w:
            changes.append((t, w))
    if counter and len(changes) > 1 and all(re.fullmatch(r"[\d.,+%\s]+", w) for _, w in changes):   # a counting number
        lines.append("var std=l.property('ADBE Text Properties').property('ADBE Text Document');")
        for t, w in changes:
            lines.append(f"var dd=std.valueAtTime({t},false);dd.text={js(w)};std.setValueAtTime({t},dd);")
    return lines
