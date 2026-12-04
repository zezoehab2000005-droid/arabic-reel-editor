#!/usr/bin/env python3
"""EXPERIMENT (2026-11-25): samples.json (ae_project.py sample) -> sprites + build_ae.jsx = the reel as NATIVE After Effects layers.
Used by ae_project.py (`jsx` step). See ae_project.py for the idea; this file holds the geometry, the sprites and the JSX writer."""
import json
import math
import os
import re

import numpy as np

from _common import H, W

FPS = 30
DPR = 2
ASC = {"alexandria": (968, 251), "readex pro": (1000, 250)}
WEIGHT = {100: "Thin", 200: "ExtraLight", 300: "Light", 400: "Regular", 500: "Medium", 600: "SemiBold", 700: "Bold", 800: "ExtraBold",
          900: "Black"}
BLEND = {"screen": "SCREEN", "multiply": "MULTIPLY", "overlay": "OVERLAY", "soft-light": "SOFT_LIGHT", "hard-light": "HARD_LIGHT",
         "color": "COLOR", "lighten": "LIGHTEN", "darken": "DARKEN", "plus-lighter": "ADD", "color-dodge": "COLOR_DODGE",
         "color-burn": "COLOR_BURN", "difference": "DIFFERENCE", "exclusion": "EXCLUSION", "hue": "HUE", "saturation": "SATURATION",
         "luminosity": "LUMINOSITY"}


# ------------------------------------------------------------------------------------------------ colours
def rgba(css):
    m = re.search(r"rgba?\(([^)]+)\)", css or "")
    if not m:
        m2 = re.match(r"#([0-9a-f]{6})", (css or "").strip(), re.I)
        if m2:
            v = m2.group(1)
            return [int(v[i:i + 2], 16) / 255 for i in (0, 2, 4)] + [1.0]
        return None
    p = [float(x) for x in re.split(r"[ ,/]+", m.group(1).strip()) if x]
    return [p[0] / 255, p[1] / 255, p[2] / 255, p[3] if len(p) > 3 else 1.0]


def first_stop(bg):
    """First colour stop of a CSS gradient (the colour a gradient text reads as)."""
    m = re.search(r"rgba?\([^)]+\)|#[0-9a-f]{6}", bg or "", re.I)
    return rgba(m.group(0)) if m else None


def shadows(css):
    """CSS text-shadow / box-shadow list -> [(rgba, dx, dy, blur)]."""
    if not css or css == "none":
        return []
    out = []
    for part in re.split(r",(?![^(]*\))", css):
        c = re.search(r"rgba?\([^)]+\)", part)
        nums = [float(x) for x in re.findall(r"(-?[\d.]+)px", re.sub(r"rgba?\([^)]+\)", "", part))]
        if c and len(nums) >= 2:
            out.append((rgba(c.group(0)), nums[0], nums[1], nums[2] if len(nums) > 2 else 0))
    return out


# ------------------------------------------------------------------------------------------------ geometry
def homography(src, dst):
    A, b = [], []
    for (x, y), (u, v) in zip(src, dst):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.append(u)
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y]); b.append(v)
    try:
        h = np.linalg.solve(np.array(A, float), np.array(b, float))
    except np.linalg.LinAlgError:
        return None
    return np.array([[h[0], h[1], h[2]], [h[3], h[4], h[5]], [h[6], h[7], 1.0]])


def hp(M, x, y):
    v = M @ np.array([x, y, 1.0])
    return (v[0] / v[2], v[1] / v[2])


def jac(M, x, y, e=0.5):
    a, b = hp(M, x - e, y), hp(M, x + e, y)
    c, d = hp(M, x, y - e), hp(M, x, y + e)
    return np.array([[(b[0] - a[0]) / (2 * e), (d[0] - c[0]) / (2 * e)], [(b[1] - a[1]) / (2 * e), (d[1] - c[1]) / (2 * e)]])


def decompose(J):
    sx = math.hypot(J[0, 0], J[1, 0]) or 1e-6
    rot = math.degrees(math.atan2(J[1, 0], J[0, 0]))
    sy = (J[0, 0] * J[1, 1] - J[0, 1] * J[1, 0]) / sx
    return sx, sy, rot


def T(a, b):     # 3x3 translate
    return np.array([[1, 0, a], [0, 1, b], [0, 0, 1.0]])


def S(a, b=None):
    return np.array([[a, 0, 0], [0, a if b is None else b, 0], [0, 0, 1.0]])


class Geo:
    """Per frame: each registry entry's local -> screen homography."""

    def __init__(self, data):
        self.R = {r["k"]: r for r in data["R"]}
        self.frames = data["frames"]
        self.fi = {i: n for n, (i, _) in enumerate(self.frames)}
        self.ref = {}          # reference local size per entry (w0, h0)
        for _, F in self.frames:
            for k, rec in F.items():
                k = int(k)
                if k not in self.ref and rec.get("w") and rec.get("h") and rec.get("o", 0) > 0:
                    self.ref[k] = (rec["w"], rec["h"])
        self.cache = {}
        self.last = {}

    def size(self, k, n):
        """(sx, sy): this frame's box size against the reference size (a box that grows in width / height)."""
        rec = self.rec(k, n) or {}
        w0, h0 = self.ref.get(k, (1, 1))
        w, h = rec.get("w"), rec.get("h")
        return ((w / w0) if w and w0 else 1.0, (h / h0) if h and h0 else 1.0)

    def rec(self, k, n):
        return self.frames[n][1].get(str(k))

    def M(self, k, n):
        """local px (reference size) -> screen, at frame index n. None when unknown."""
        key = (k, n)
        if key in self.cache:
            return self.cache[key]
        r, rec = self.R[k], self.rec(k, n)
        M = None
        if rec is not None:
            w0, h0 = rec.get("w") or 0, rec.get("h") or 0          # this frame's size: M maps LOCAL PX (size changes are the layer's job)
            src = [(0, 0), (w0, 0), (w0, h0), (0, h0)]
            if rec.get("q"):
                q = rec["q"]
                M = homography([(0, 0), (100, 0), (100, 100), (0, 100)], [(q[0], q[1]), (q[2], q[3]), (q[4], q[5]), (q[6], q[7])])
            elif rec.get("lq") is not None and r["host"] >= 0 and w0 > 0.5 and h0 > 0.5:
                Hh = self.M(r["host"], n)
                if Hh is not None:
                    q = rec["lq"]
                    M = homography(src, [hp(Hh, q[0], q[1]), hp(Hh, q[2], q[3]), hp(Hh, q[4], q[5]), hp(Hh, q[6], q[7])])
            elif rec.get("bb") and w0 > 0.5 and h0 > 0.5:
                b = rec["bb"]
                M = homography(src, [(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])])
        if M is None:
            M = self.last.get(k)
        else:
            self.last[k] = M
        self.cache[key] = M
        return M

    def linear_host(self, k, n):
        """For a text with no box of its own: the mapping of the nearest entry that has one."""
        r = self.R[k]
        if r["mode"] == "mk" or r["mode"] == "repl":
            M = self.M(k, n)
            if M is not None:
                return M
        h = r["host"]
        while h >= 0:
            M = self.M(h, n)
            if M is not None:
                return M
            h = self.R[h]["host"]
        return np.eye(3)


def is_affine(Ms, corners, tol=0.75):
    for M in Ms:
        if M is None:
            continue
        p = [hp(M, x, y) for x, y in corners]
        ex = p[2][0] - (p[1][0] + p[3][0] - p[0][0])
        ey = p[2][1] - (p[1][1] + p[3][1] - p[0][1])
        if abs(ex) + abs(ey) > tol:
            return False
    return True


# ------------------------------------------------------------------------------------------------ keyframe thinning
def thin(vals, tol):
    """Indices to keep so linear interpolation between kept samples stays within tol (per channel). vals: (n, c) array."""
    v = np.asarray(vals, float)
    if v.ndim == 1:
        v = v[:, None]
    n = len(v)
    if n <= 2:
        return list(range(n))
    tol = np.broadcast_to(np.asarray(tol, float), (v.shape[1],))

    def ok(i, j):
        seg = v[i:j + 1]
        t = np.linspace(0, 1, j - i + 1)[:, None]
        return bool(np.all(np.abs(seg[0] + (seg[-1] - seg[0]) * t - seg) <= tol))
    keep, i = [0], 0
    while i < n - 1:
        if ok(i, n - 1):
            j = n - 1
        else:
            step = 1
            while i + step * 2 <= n - 1 and ok(i, i + step * 2):
                step *= 2
            lo, hi = i + step, min(n - 1, i + step * 2)
            while hi - lo > 1:
                mid = (lo + hi) // 2
                lo, hi = (mid, hi) if ok(i, mid) else (lo, mid)
            j = lo
        keep.append(j)
        i = j
    return keep


# ------------------------------------------------------------------------------------------------ svg path parsing
def _arc(x1, y1, rx, ry, phi, fa, fs, x2, y2):
    """SVG arc -> list of cubic segments [(c1, c2, p)]."""
    if rx == 0 or ry == 0:
        return [((x1, y1), (x2, y2), (x2, y2))]
    cp, sp = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p, y1p = cp * dx + sp * dy, -sp * dx + cp * dy
    rx, ry = abs(rx), abs(ry)
    lam = x1p ** 2 / rx ** 2 + y1p ** 2 / ry ** 2
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx ** 2 * ry ** 2 - rx ** 2 * y1p ** 2 - ry ** 2 * x1p ** 2
    den = rx ** 2 * y1p ** 2 + ry ** 2 * x1p ** 2
    co = math.sqrt(max(0, num / den)) if den else 0
    if fa == fs:
        co = -co
    cxp, cyp = co * rx * y1p / ry, -co * ry * x1p / rx
    cx, cy = cp * cxp - sp * cyp + (x1 + x2) / 2, sp * cxp + cp * cyp + (y1 + y2) / 2
    ang = lambda ux, uy, vx, vy: math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)  # noqa: E731
    t1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not fs and dt > 0:
        dt -= 2 * math.pi
    elif fs and dt < 0:
        dt += 2 * math.pi
    nseg = max(1, int(math.ceil(abs(dt) / (math.pi / 2))))
    d = dt / nseg
    k = 4 / 3 * math.tan(d / 4)
    out = []
    for i in range(nseg):
        a1, a2 = t1 + i * d, t1 + (i + 1) * d
        e1 = (math.cos(a1), math.sin(a1))
        e2 = (math.cos(a2), math.sin(a2))
        pts = [(e1[0] - k * e1[1], e1[1] + k * e1[0]), (e2[0] + k * e2[1], e2[1] - k * e2[0]), e2]
        conv = [(cx + cp * rx * px - sp * ry * py, cy + sp * rx * px + cp * ry * py) for px, py in pts]
        out.append(tuple(conv))
    return out


def parse_d(d):
    """SVG path data -> [(nodes, closed)], node = [x, y, inx, iny, outx, outy] (tangents absolute points)."""
    toks = re.findall(r"[MmLlHhVvCcSsQqTtAaZz]|-?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?", d or "")
    subs, cur, i = [], None, 0
    x = y = sx = sy = 0.0
    cmd = None
    lc = None     # last control point (for S/T)
    lq = None

    def node(px, py):
        cur.append([px, py, px, py, px, py])

    def num():
        nonlocal i
        v = float(toks[i]); i += 1
        return v
    while i < len(toks):
        if re.match(r"[A-Za-z]", toks[i]):
            cmd = toks[i]; i += 1
        rel = cmd.islower()
        C = cmd.upper()
        if C == "Z":
            if cur:
                subs.append((cur, True)); cur = None
            x, y = sx, sy
            lc = lq = None
            continue
        if C == "M":
            if cur:
                subs.append((cur, False))
            nx, ny = num(), num()
            x, y = (x + nx, y + ny) if rel else (nx, ny)
            sx, sy = x, y
            cur = []
            node(x, y)
            cmd = "l" if rel else "L"
            lc = lq = None
            continue
        if cur is None:
            cur = [[x, y, x, y, x, y]]
        if C in "LHV":
            if C == "L":
                nx, ny = num(), num()
                x, y = (x + nx, y + ny) if rel else (nx, ny)
            elif C == "H":
                nx = num(); x = x + nx if rel else nx
            else:
                ny = num(); y = y + ny if rel else ny
            node(x, y); lc = lq = None
        elif C in "CS":
            if C == "C":
                c1 = (num(), num())
                if rel:
                    c1 = (x + c1[0], y + c1[1])
            else:
                c1 = (2 * x - lc[0], 2 * y - lc[1]) if lc else (x, y)
            c2, p = (num(), num()), (num(), num())
            if rel:
                c2, p = (x + c2[0], y + c2[1]), (x + p[0], y + p[1])
            cur[-1][4:6] = list(c1)
            cur.append([p[0], p[1], c2[0], c2[1], p[0], p[1]])
            x, y = p; lc = c2; lq = None
        elif C in "QT":
            if C == "Q":
                q = (num(), num())
                if rel:
                    q = (x + q[0], y + q[1])
            else:
                q = (2 * x - lq[0], 2 * y - lq[1]) if lq else (x, y)
            p = (num(), num())
            if rel:
                p = (x + p[0], y + p[1])
            c1 = (x + 2 / 3 * (q[0] - x), y + 2 / 3 * (q[1] - y))
            c2 = (p[0] + 2 / 3 * (q[0] - p[0]), p[1] + 2 / 3 * (q[1] - p[1]))
            cur[-1][4:6] = list(c1)
            cur.append([p[0], p[1], c2[0], c2[1], p[0], p[1]])
            x, y = p; lq = q; lc = None
        elif C == "A":
            rx, ry, phi, fa, fs_, nx, ny = num(), num(), num(), num(), num(), num(), num()
            p = (x + nx, y + ny) if rel else (nx, ny)
            for c1, c2, pp in _arc(x, y, rx, ry, phi, int(fa), int(fs_), p[0], p[1]):
                cur[-1][4:6] = list(c1)
                cur.append([pp[0], pp[1], c2[0], c2[1], pp[0], pp[1]])
            x, y = p; lc = lq = None
        else:
            i += 1
    if cur:
        subs.append((cur, False))
    out = []
    for nodes, closed in subs:
        if closed and len(nodes) > 1 and abs(nodes[-1][0] - nodes[0][0]) < 1e-6 and abs(nodes[-1][1] - nodes[0][1]) < 1e-6:
            nodes[0][2:4] = nodes[-1][2:4]
            nodes = nodes[:-1]
        out.append((nodes, closed))
    return out


def geom_paths(g, tag):
    f = lambda k, d=0.0: float(g.get(k) or d)  # noqa: E731
    if tag == "path":
        return parse_d(g.get("path"))
    if tag == "circle" or tag == "ellipse":
        cx, cy = f("cx"), f("cy")
        rx = f("r") if tag == "circle" else f("rx")
        ry = f("r") if tag == "circle" else f("ry")
        k = 0.5523
        n = [[cx + rx, cy, cx + rx, cy - k * ry, cx + rx, cy + k * ry], [cx, cy + ry, cx + k * rx, cy + ry, cx - k * rx, cy + ry],
             [cx - rx, cy, cx - rx, cy + k * ry, cx - rx, cy - k * ry], [cx, cy - ry, cx - k * rx, cy - ry, cx + k * rx, cy - ry]]
        return [(n, True)]
    if tag == "line":
        return [([[f("x1"), f("y1")] * 3, [f("x2"), f("y2")] * 3], False)]
    if tag == "rect":
        x, y, w, h = f("x"), f("y"), f("width"), f("height")
        return [([[x, y] * 3, [x + w, y] * 3, [x + w, y + h] * 3, [x, y + h] * 3], True)]
    if tag in ("polyline", "polygon"):
        nums = [float(v) for v in re.findall(r"-?[\d.]+(?:e-?\d+)?", g.get("points") or "")]
        pts = [[nums[i], nums[i + 1]] * 3 for i in range(0, len(nums) - 1, 2)]
        return [(pts, tag == "polygon")]
    return []


def map_paths(paths, fn):
    out = []
    for nodes, closed in paths:
        nn = []
        for n in nodes:
            p, a, b = fn(n[0], n[1]), fn(n[2], n[3]), fn(n[4], n[5])
            nn.append([p[0], p[1], a[0] - p[0], a[1] - p[1], b[0] - p[0], b[1] - p[1]])
        out.append((nn, closed))
    return out


def geo_attr_paths(rk, tag, gstr, base):
    """The shape's geometry string of one frame (sampled 'g') -> paths."""
    if tag == "path":
        return parse_d(gstr)
    v = (gstr or "").split(",")
    names = ["cx", "cy", "r", "x1", "y1", "x2", "y2", "points", "x", "y", "width", "height"]
    g = dict(base)
    if len(v) >= len(names):
        pts = ",".join(v[7:len(v) - 4])
        vals = v[:7] + [pts] + v[-4:]
        for k_, x in zip(names, vals):
            if x not in ("", "null"):
                g[k_] = x
    return geom_paths(g, tag)
