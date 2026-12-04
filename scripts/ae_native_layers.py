#!/usr/bin/env python3
"""EXPERIMENT (2026-11-25): samples.json -> one spec per After Effects layer (geometry, keys, look). Used by ae_project.py."""
import math
import os
import re

import numpy as np

from _common import H, W
from ae_native import (ASC, BLEND, DPR, WEIGHT, S, T, Geo, decompose, first_stop, geo_attr_paths, hp, is_affine, jac, map_paths,
                       rgba, shadows)  # noqa: F401


def _px(v, rel=None):
    v = (v or "").strip()
    if v.endswith("%") and rel is not None:
        return float(v[:-1]) / 100 * rel
    m = re.match(r"(-?[\d.]+)", v)
    return float(m.group(1)) if m else 0.0


def rot3(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])


def sprite_pad(st):
    pad = 2.0
    for col, dx, dy, bl in shadows(st.get("box-shadow")):
        pad = max(pad, abs(dx) + abs(dy) + 2 * bl + 8)
    for a in re.findall(r"(-?[\d.]+)px\s+(-?[\d.]+)px\s+(-?[\d.]+)px\s+(-?[\d.]+)px", st.get("box-shadow") or ""):
        pad = max(pad, abs(float(a[0])) + abs(float(a[1])) + 2 * abs(float(a[2])) + abs(float(a[3])) + 8)
    for m in re.finditer(r"drop-shadow\((.*?px[^)]*)\)", st.get("filter") or ""):
        nums = [abs(float(x)) for x in re.findall(r"(-?[\d.]+)px", m.group(1))]
        if nums:
            pad = max(pad, sum(nums[:2]) + 2 * (nums[2] if len(nums) > 2 else 0) + 8)
    return int(min(round(pad), 320))


def _tr_rows(Ms, c):
    rows, last = [], None
    for M in Ms:
        if M is None:
            rows.append(rows[-1] if rows else [0, 0, 100, 100, 0])
            continue
        px, py = hp(M, *c)
        sx, sy, rot = decompose(jac(M, *c))
        if last is not None:
            while rot - last > 180:
                rot -= 360
            while rot - last < -180:
                rot += 360
        last = rot
        rows.append([px, py, sx * 100, sy * 100, rot])
    return rows


def plan_layers(data, src_dir):
    """-> (layers, report). One spec per AE layer, in paint order (bottom first)."""
    geo = Geo(data)
    R, frames, styles = geo.R, data["frames"], {int(k): v for k, v in data["styles"].items()}
    tframe = [i for i, _ in frames]
    rep = {"text": 0, "rect": 0, "sprite": 0, "svg": 0, "video": 0, "H": 0, "masks": 0, "blur": 0, "blend": 0, "notes": []}
    out = []
    for k in sorted(R):
        r = R[k]
        if not r["layer"]:
            continue
        vis = [n for n, (_, F) in enumerate(frames) if F.get(str(k), {}).get("o", 0) > 0.001]
        if not vis:
            continue
        a, b = vis[0], vis[-1]
        span = list(range(a, b + 1))
        st = (styles.get(k) or {}).get("st", {})
        f = r["f"]
        base = {"k": k, "sec": r["sec"], "a": tframe[a], "b": tframe[b] + 1, "blend": BLEND.get(r.get("blend") or "normal"),
                "name": (r["id"] or (r["cls"].split(" ")[0] if r["cls"] else r["tag"])), "z": r.get("z", 0)}
        if base["blend"]:
            rep["blend"] += 1
        if r.get("bdf"):
            rep["notes"].append(f"{base['name']}: backdrop-filter {r['bdf']} not rebuilt")
        ops = [frames[n][1].get(str(k), {}).get("o", 0) for n in span]
        bls = [frames[n][1].get(str(k), {}).get("bl", 0) for n in span]
        kinds = []
        if r["tag"] == "video":
            kinds.append("video")
        elif r["mode"] == "svg":
            kinds.append("svg")
        elif f.get("bg") or f.get("bgi") or f.get("bd") or f.get("sh") or f.get("media"):
            flt = st.get("filter") or "none"
            simple = not (f.get("bgi") or f.get("sh") or f.get("media") or (st.get("mask-image") or "none") != "none"
                          or (flt != "none" and re.sub(r"blur\([^)]*\)", "", flt).strip())
                          or (st.get("clip-path") or "none") != "none")
            kinds.append("rect" if simple else "sprite")
        for kind in kinds:
            spec = dict(base, type=kind)
            w0, h0 = geo.ref.get(k, (1, 1))
            if kind == "svg":
                sv = svg_spec(geo, r, span, frames, rep)
                if not sv.get("ok"):
                    continue
                spec.update(sv)
            else:
                if kind == "sprite":
                    pad = sprite_pad(st)
                    spec.update(pad=pad, w0=w0, h0=h0, file=f"s{k:03d}.png", st=st, tag=r["tag"], src=r.get("src"))
                    L2 = T(-pad, -pad) @ S(1 / DPR)
                    lw, lh = (w0 + 2 * pad) * DPR, (h0 + 2 * pad) * DPR
                elif kind == "video":
                    spec.update(file=os.path.join(src_dir, r.get("src") or "assets/talk.mp4"))
                    L2 = S(w0 / W, h0 / H)
                    lw, lh = W, H
                else:
                    L2 = np.eye(3)
                    lw, lh = w0, h0
                    spec.update(w0=w0, h0=h0, fill=rgba(st.get("background-color")), bw=_px(st.get("border-top-width")),
                                bcol=rgba(st.get("border-top-color")),
                                rad=min(_px(st.get("border-top-left-radius"), min(w0, h0)), min(w0, h0) / 2))
                    cols = [frames[n][1].get(str(k), {}).get("st", "").split("|")[0] for n in span]
                    if len(set(c for c in cols if c)) > 1:
                        spec["fill_keys"] = [(tframe[n], rgba(c)) for n, c in zip(span, cols) if c]
                Ms = [geo.M(k, n) for n in span]
                Ms = [M @ S(*geo.size(k, n)) @ L2 if M is not None else None for M, n in zip(Ms, span)]
                corners = [(0, 0), (lw, 0), (lw, lh), (0, lh)]
                aff = is_affine(Ms, corners)
                spec["mode"] = "A" if aff else "H"
                rep["H"] += 0 if aff else 1
                if aff:
                    c = (lw / 2, lh / 2)
                    spec["anchor"] = c
                    spec["tr"] = _tr_rows(Ms, c)
                elif kind == "rect":     # in perspective: the (rounded) box outline as a path, every frame
                    loc = rrect(w0, h0, spec["rad"])
                    first = next(M for M in Ms if M is not None)
                    spec["paths"] = [map_paths(loc, lambda x, y, F=(M if M is not None else first): hp(F, x, y)) for M in Ms]
                else:
                    spec["pin"] = [[hp(M, x, y) for x, y in ((0, 0), (lw, 0), (0, lh), (lw, lh))] if M is not None else None for M in Ms]
                spec["lw"], spec["lh"] = lw, lh
                if r.get("clip", -1) >= 0 and aff:
                    mk = clip_mask(geo, r["clip"], span, Ms, corners)
                    if mk:
                        spec["mask"] = mk
                        rep["masks"] += 1
            spec["t"] = [tframe[n] for n in span]
            spec["op"] = [o * 100 for o in ops]
            if any(bls):
                spec["blur"] = bls
                rep["blur"] += 1
            rep[kind] += 1
            out.append(spec)
        if f.get("text") and r["tag"] not in ("img", "video"):
            out += text_specs(geo, r, span, frames, tframe, styles.get(k) or {}, base, rep)
    return out, rep


def rrect(w, h, r):
    """A rounded rectangle as path nodes [x, y, inx, iny, outx, outy] (absolute tangent points)."""
    r = max(0.0, min(r, w / 2, h / 2))
    if r < 0.5:
        return [([[0, 0] * 3, [w, 0] * 3, [w, h] * 3, [0, h] * 3], True)]
    k = 0.5523 * r
    n = [[r, 0, r - k, 0, r, 0], [w - r, 0, w - r, 0, w - r + k, 0], [w, r, w, r - k, w, r], [w, h - r, w, h - r, w, h - r + k],
         [w - r, h, w - r + k, h, w - r, h], [r, h, r, h, r - k, h], [0, h - r, 0, h - r + k, 0, h - r], [0, r, 0, r, 0, r - k]]
    return [(n, True)]


def clip_mask(geo, ck, span, Ms, corners):
    """The clipping box of an overflow:hidden parent in the layer's own space, per frame; None when it never cuts the layer."""
    w0, h0 = geo.ref.get(ck, (0, 0))
    if w0 < 1 or h0 < 1:
        return None
    rows, cuts = [], False
    for n, M in zip(span, Ms):
        Mc = geo.M(ck, n)
        if Mc is None or M is None:
            rows.append(rows[-1] if rows else None)
            continue
        cr = geo.rec(ck, n) or {}
        cw, ch = cr.get("w") or w0, cr.get("h") or h0
        q = [hp(Mc, x, y) for x, y in ((0, 0), (cw, 0), (cw, ch), (0, ch))]
        lay = [hp(M, x, y) for x, y in corners]
        xs, ys = [p[0] for p in q], [p[1] for p in q]
        if any(p[0] < min(xs) - 0.5 or p[0] > max(xs) + 0.5 or p[1] < min(ys) - 0.5 or p[1] > max(ys) + 0.5 for p in lay):
            cuts = True
        Mi = np.linalg.inv(M)
        rows.append([hp(Mi, *p) for p in q])
    if not cuts or all(x is None for x in rows):
        return None
    first = next(x for x in rows if x is not None)
    return [x if x is not None else first for x in rows]


def svg_spec(geo, r, span, frames, rep):
    k, host, tag = r["k"], r["host"], r["tag"]
    cache = {}
    recs = [frames[n][1].get(str(k), {}) for n in span]
    Ms = [geo.M(host, n) for n in span]
    if all(M is None for M in Ms):
        return {"ok": False}
    w0, h0 = geo.ref.get(host, (1, 1))
    aff = is_affine(Ms, [(0, 0), (w0, 0), (w0, h0), (0, h0)])
    base = r.get("geom") or {}
    paths, ws, fills, strokes, fop, sop, dashes = [], [], [], [], [], [], []
    L = r.get("len") or 0
    fac = (L / r["plen"]) if r.get("plen") else 1.0
    for rec, M in zip(recs, Ms):
        g = rec.get("g")
        if g not in cache:
            cache[g] = geo_attr_paths(k, tag, g, base)
        ctm = rec.get("ctm") or [1, 0, 0, 1, 0, 0]
        C3 = np.array([[ctm[0], ctm[2], ctm[4]], [ctm[1], ctm[3], ctm[5]], [0, 0, 1.0]])
        full = C3 if aff else ((M if M is not None else np.eye(3)) @ C3)
        paths.append(map_paths(cache[g], lambda x, y, F=full: hp(F, x, y)))
        sc = math.sqrt(abs(np.linalg.det(full[:2, :2]))) if aff else math.sqrt(abs(np.linalg.det(jac(full, 0, 0))))
        d = (rec.get("dsh") or "").split("|")
        while len(d) < 7:
            d.append("")
        ws.append(_px(d[6]) * sc)
        fills.append(d[4])
        strokes.append(d[5])
        fop.append(float(d[2] or 1) * 100)
        sop.append(float(d[3] or 1) * 100)
        arr = [float(x) for x in re.findall(r"[\d.]+", d[0])] if d[0] and d[0] != "none" else []
        dashes.append((arr, _px(d[1]) if d[1] else 0.0, sc))
    out = {"ok": True, "mode": "A" if aff else "H", "svg": True}
    if not aff:
        rep["H"] += 1
    else:
        c = (w0 / 2, h0 / 2)
        out["anchor"] = c
        out["tr"] = _tr_rows(Ms, c)
    out["paths"], out["sw"] = paths, ws

    def col(v, grad):
        if v and "url" not in v and v != "none":
            return rgba(v)
        return rgba(grad[0][1]) if grad else None
    out["fill"] = col(fills[0], r.get("fillGrad"))
    out["stroke"] = col(strokes[0], r.get("strokeGrad"))
    out["fop"], out["sop"] = fop, sop
    out["cap"] = {"round": 2, "square": 3}.get(r.get("cap") or "butt", 1)
    trim, dsh = [], []
    for arr, off, sc in dashes:
        if not arr or L <= 0:
            trim.append(None)
            dsh.append(None)
            continue
        dl = arr[0] * fac
        gl = (arr[1] if len(arr) > 1 else arr[0]) * fac
        o = off * fac
        if dl >= 0.98 * L:
            s0, s1 = max(0.0, min(L, -o)), max(0.0, min(L, dl - o))
            if s1 <= s0:
                s0 = s1 = 0.0
            trim.append([s0 / L * 100, s1 / L * 100])
            dsh.append(None)
        else:
            trim.append(None)
            dsh.append([dl * sc, gl * sc, o * sc])
    if any(x is not None for x in trim):
        out["trim"] = [x if x is not None else [0, 100] for x in trim]
    if any(x is not None for x in dsh):
        first = next(x for x in dsh if x is not None)
        out["dash"] = [x if x is not None else first for x in dsh]
    out["name"] = r["id"] or tag
    return out


def text_specs(geo, r, span, frames, tframe, sty, base, rep):
    st = sty.get("st") or {}
    lines_all = sty.get("lines") or []
    k = r["k"]
    fam = (st.get("font-family") or "Alexandria").split(",")[0].strip().strip('"').strip("'")
    famkey = "readex pro" if "readex" in fam.lower() else "alexandria"
    if "alexandria" in fam.lower():
        fam = "Alexandria"
    asc, desc = ASC[famkey]
    fs = _px(st.get("font-size")) or 40
    wt = int(round(float(st.get("font-weight") or 400) / 100.0)) * 100
    lh = st.get("line-height") or "normal"
    pitch = _px(lh) if lh.endswith("px") else (asc + desc) / 1000 * fs
    clip_text = "text" in (st.get("background-clip") or st.get("-webkit-background-clip") or "")
    fill = rgba(st.get("-webkit-text-fill-color"))
    if not fill or fill[3] < 0.01:
        fill = (first_stop(st.get("background-image")) if clip_text else None) or rgba(st.get("color")) or [1, 1, 1, 1]
    sw = _px(st.get("-webkit-text-stroke-width"))
    stroke = rgba(st.get("-webkit-text-stroke-color")) if sw > 0 else None
    if stroke and stroke[3] < 0.01:
        stroke = None
    ls = st.get("letter-spacing") or "normal"
    track = (_px(ls) / fs * 1000) if ls.endswith("px") else 0
    sh = shadows(st.get("text-shadow"))
    al = st.get("text-align") or "center"
    out = []
    njs = max((len(frames[n][1].get(str(k), {}).get("tx") or []) for n in span), default=0)
    for j in range(njs):
        rows_line = lines_all[j] if j < len(lines_all) else []
        nl = max(1, len(rows_line))
        txt0 = "\r".join(" ".join(row["words"]) for row in rows_line) if rows_line else None
        pos, states, ops, bws = [], [], [], []
        last_rot = None
        for n in span:
            rec = frames[n][1].get(str(k), {})
            tx = rec.get("tx") or []
            if j >= len(tx):
                pos.append(pos[-1] if pos else None)
                states.append(states[-1] if states else None)
                ops.append(0)
                bws.append(0)
                continue
            content, cx, cy, bw, bh, nr = tx[j]
            M = geo.linear_host(k, n)
            Mi = np.linalg.inv(M)
            lx, ly = hp(Mi, cx, cy)
            sx0 = max(1e-6, decompose(jac(M, lx, ly))[0])
            off = (asc - desc) / 2000 * fs - (nl - 1) / 2 * pitch
            lx_ = lx
            if nl > 1 and al in ("right", "end"):
                lx_ = lx + bw / 2 / sx0
            elif nl > 1 and al in ("left", "start"):
                lx_ = lx - bw / 2 / sx0
            px, py = hp(M, lx_, ly + off)
            sx, sy, rot = decompose(jac(M, lx, ly))
            if last_rot is not None:
                while rot - last_rot > 180:
                    rot -= 360
                while rot - last_rot < -180:
                    rot += 360
            last_rot = rot
            pos.append([px, py, sx * 100, sy * 100, rot])
            parts = (rec.get("st") or "|||").split("|")
            colr = rgba(parts[2]) if len(parts) > 2 else None
            if not colr or colr[3] < 0.01:
                colr = rgba(parts[1]) if len(parts) > 1 else None
            if clip_text or not colr:
                colr = fill
            states.append((content, tuple(round(c, 3) for c in colr[:3]), nr))
            ops.append(rec.get("o", 0) * 100 * colr[3])
            bws.append(bw / sx0)
        first = next((p for p in pos if p is not None), None)
        if first is None:
            continue
        pos = [p if p is not None else first for p in pos]
        s0 = next(s for s in states if s is not None)
        states = [s if s is not None else s0 for s in states]
        keys, prev = [], None
        for n, s in zip(span, states):
            if s != prev:
                words = s[0]
                if txt0 and re.sub(r"\s+", " ", txt0.replace("\r", " ")).strip() == words:
                    words = txt0
                keys.append((tframe[n], words, list(s[1])))
                prev = s
        spec = dict(base, type="text", mode="A", name=(s0[0][:28] or base["name"]), t=[tframe[n] for n in span], tr=pos, op=ops,
                    keys=keys, font=fam, weight=WEIGHT.get(wt, "Regular"), size=fs, track=track, lead=pitch, stroke=stroke, sw=sw,
                    shadows=sh, just="CENTER" if (nl == 1 or al == "center") else ("RIGHT" if al in ("right", "end") else "LEFT"),
                    rtl=(st.get("direction") == "rtl" or bool(re.search(r"[؀-ۿ]", s0[0]))), anchor=(0, 0),
                    fam_css=st.get("font-family"))
        bls = [frames[n][1].get(str(k), {}).get("bl", 0) for n in span]
        if any(bls):
            spec["blur"] = bls
            rep["blur"] += 1
        if r.get("clip", -1) >= 0:
            Ms = [T(p[0], p[1]) @ rot3(p[4]) @ S(p[2] / 100, p[3] / 100) for p in pos]
            bw_ = max(bws) or fs * 2
            top = -(asc / 1000 * fs) - (nl - 1) * pitch * 0
            corners = [(-bw_ / 2, top), (bw_ / 2, top), (bw_ / 2, desc / 1000 * fs + (nl - 1) * pitch), (-bw_ / 2, desc / 1000 * fs + (nl - 1) * pitch)]
            mk = clip_mask(geo, r["clip"], span, Ms, corners)
            if mk:
                spec["mask"] = mk
                rep["masks"] += 1
        rep["text"] += 1
        out.append(spec)
    return out
