#!/usr/bin/env python3
"""Motion and boundary check (patch 130, review 2026-11-04 finding 12 = MOT-7 / MGV-7): nothing measured smoothness or broken
transitions before; review.py only caught fully blank frames. Every case below was caught by Ziad's eye first: the whip that left
the speaker shifted 160 px and blurred for 30 s (Client C / Client G v2 / Client H / Client D, «الفيديو مزحوح»), black bars at a speaker
move (Locanda CUTS, Client D), «مش smooth / شكله AI» motion (2026-11-02), the 24 -> 30 fps B-roll judder (Client J A01).

    python motion_check.py <project>                     the built page (+ hyperframes snapshots for the speaker sharpness)
    python motion_check.py <project> --video X.mp4       black edges and speaker sharpness measured on a rendered preview / draft
    python motion_check.py <project> --no-assets        skip the duplicate-frame scan of the clips (cached anyway)
    python motion_check.py <project> --no-sharp         skip the speaker sharpness (no snapshots / frame grabs)

Page (playwright, the built 05_build/hf/index.html; the GSAP timeline is read, so the windows are the build's OWN tweens):
- `! FAST JUMP`     an element moved > 120 px between two frames (30 fps) while visible and with no motion blur on it (MB off,
                    data-nomb, motionBlur:false, a filter-authored element). Speaker layers / video are not counted (rule 6: no blur
                    on the video; a push of the speaker is meant).
- `! TEXT OVERSHOOT` a tween on text (scale or move) whose ease goes past its end by > 8 % (back.out, elastic, a playful spring):
                    motion-craft 5: overshoot is for objects, read text lands without it in calm / balanced pace (motion pace:
                    not listed). data-pass text is exempt. Caption words are one row per ease.
- `! HARD EXIT`     a beat (section.clip) vanishes in one frame: still on screen at its last frame, nothing in it moved / faded in its
                    last 0.45 s, and its end is none of: a seam, a transition, a speaker move, another beat starting, the end of the
                    footage / reel, a hold under the next scene (patch 125 data-held-from).
- `! SPEAKER OFF`   the speaker layer #whip is not at rest (x / y off by > 2 px, scale off by > 0.5 %, skew, a filter) at a moment
                    OUTSIDE every #whip tween of the page (the immediateRender bug: the from-state shows before the tween).
                    #stage / #drift / #punch move by design (seam zoom, drift, punch-ins) and are not checked for position.
- `! BLUR ON VIDEO` a blur filter on a speaker layer (#whip #swin #sfit #stage #drift #punch #aroll) outside that layer's own filter
                    tweens (ziad-rules 6). Inside an allow_blur transition it is authored and not listed.
- `! BLACK EDGE`    the speaker fills the frame (no card window) but his video leaves a gap > 3 px at an edge and nothing filled
                    (an opaque, not black fill) covers it: the black #root shows as a band (a move / scale under 1 / a shifted layer).
Frames:
- `! SPEAKER SOFT`  the face in the composite is much softer than the same frame of 05_build/hf/assets/talk.mp4 (Laplacian of
                    the face crop, both crops scaled to 96 px and contrast-normalised; ratio < 0.5). A focus-hunting source is soft
                    in both and is not flagged. Frames: hyperframes snapshots of the page, or the --video file.
- `! BLACK EDGE`    (--video) a near-black strip along an edge with a bright frame next to it (designed-dark frames are exempt).
Assets (ffmpeg mpdecimate on every clip in 05_build/hf/assets, cached in 05_build/motion_assets.json):
- `! JUDDER`        a clip repeats 8-45 % of its frames one at a time (a 24 / 25 fps source played at 30 fps: a stutter every 4-6
                    frames). Long still runs (a photo, a freeze) are not judder.
Advisory: never counted by check_summary.py (patch 120), exit 0 always. Writes 05_build/motion_report.json every run (ran_at).
Runs in build_all.py --board, render.py --check (REEL_MOTION=0 skips both) and review.py (on the reviewed video).
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

from _common import FPS, H, W, hf_cmd, load, proj_paths

JUMP_PX = 120          # px between two frames (30 fps) = 3600 px/s
JUMP_MB = 2.0          # a blur (stdDeviation px) below this counts as no motion blur
OVERSHOOT = 0.08       # 8 % past the end value
EXIT_STILL = 0.45      # s with nothing moving before a vanish
SOFT_RATIO = 0.5
EDGE_PX = 3
SPEAKER = ("whip", "swin", "sfit", "stage", "drift", "punch", "aroll")

# ---------------------------------------------------------------------------------------------------------------- page side
SETUP_JS = r"""
() => {
  const tl = window.__timelines && window.__timelines.main;
  if (!tl) return {error: "no timeline on the page"};
  tl.pause();
  const abs = (c) => { let s = c.startTime(), p = c.parent; while (p && p !== tl) { s = p.startTime() + s / (p.timeScale() || 1); p = p.parent; } return s; };
  const kids = tl.getChildren(true, true, false).filter((k) => typeof k.targets === "function");
  const MOVE = ["x", "y", "xPercent", "yPercent", "scale", "scaleX", "scaleY", "rotation"];
  const SPK = ["whip", "swin", "sfit", "stage", "drift", "punch", "aroll"];
  let n = 0;
  const key = (el) => { if (!el.dataset.mck) el.dataset.mck = el.id || ("m" + (n++)); return el.dataset.mck; };
  const isText = (el) => /[\p{L}\p{N}]/u.test(el.textContent || "") && !el.querySelector("video");
  const tw = [], whip = [], lfilt = {};
  const num = (v) => typeof v === "number" ? v : (typeof v === "string" && /^\s*-?[\d.]+(px|deg)?\s*$/.test(v) ? parseFloat(v) : null);
  for (const k of kids) {
    const v = k.vars || {}, st = v.startAt || {};
    const t0 = abs(k), d = k.totalDuration ? k.totalDuration() : k.duration();
    const els = k.targets().filter((e) => e instanceof Element);
    if (!els.length) continue;
    const props = Object.keys(v).concat(Object.keys(st));
    for (const el of els) {
      // the build's own #whip windows: tweens / sets of its position, scale, skew, rotation or filter (not zIndex / clipPath)
      if (el.id === "whip" && props.some((p) => MOVE.includes(p) || ["filter", "skewX", "skewY", "transform", "xPercent", "yPercent"].includes(p))) whip.push([t0, t0 + d]);
      if (SPK.includes(el.id) && (props.includes("filter"))) (lfilt[el.id] = lfilt[el.id] || []).push([t0, t0 + d]);
    }
    if (!(d > 0.04) || !MOVE.some((p) => p in v || p in st)) continue;
    if (v.repeat || v.yoyo) continue;      // loops (sheens, floats, grain): the wrap back is a reset, not a move
    const DECO = /glow|sheen|shine|sweep|-sw(\s|$)|spark|particle|confetti|grain|veil|blob|pt\d/i;
    const H = els.filter((e) => (e instanceof HTMLElement || e instanceof SVGGraphicsElement) && !DECO.test((e.id || "") + " " + (e.getAttribute("class") || "")) && !e.closest("[data-bleed],[data-probe]"));
    if (!H.length) continue;
    // the speaker and the two-shot stills of his frame (patch 127 trNN): rule 6, no blur on the video, so no FAST JUMP for them
    const spk = (e) => SPK.includes(e.id) || e.tagName === "VIDEO" || !!e.querySelector("video") || (!!e.closest("#whip") && !e.closest("section")) || !!e.closest("[id^=tr],.sfr");
    // ease overshoot (text only): the ease's own curve past 1 (back / elastic / springs)
    let over = 0, ename = typeof v.ease === "string" ? v.ease : (v.ease ? "custom ease" : "power1.out");
    if (typeof v.ease === "function") {   // name the build's own springs: SP("default") etc.
      try { for (const nm of Object.keys(SPP)) { const g = SP(nm); if ([0.2, 0.45, 0.7].every((p) => Math.abs(g(p) - v.ease(p)) < 1e-6)) { ename = `SP("${nm}")`; break; } } } catch (e) {}
    }
    try { const f = gsap.parseEase(v.ease || "power1.out"); for (let i = 1; i <= 200; i++) over = Math.max(over, f(i / 200) - 1); } catch (e) {}
    // the move itself: scale travel / px travel, when it can be read without seeking (fromTo / from); a "to" is measured below
    const sA = num(st.scale), sB = num(v.scale), xA = num(st.x), xB = num(v.x), yA = num(st.y), yB = num(v.y);
    // a bar / line drawn by scaleX or scaleY alone is a reveal (its edge runs, nothing travels): not a jump, unless it is text
    const draw = MOVE.filter((p) => p in v || p in st).every((p) => p === "scaleX" || p === "scaleY");
    tw.push({t0: +t0.toFixed(3), t1: +(t0 + d).toFixed(3), keys: H.filter((e) => !spk(e) && !(draw && !isText(e))).map(key),
             text: H.filter((e) => !spk(e) && isText(e) && !e.closest("[data-pass]")).map(key),
             over: +over.toFixed(3), ease: ename, mbOff: v.motionBlur === false,
             travel: {s: (sA !== null && sB !== null) ? Math.abs(sB - sA) : (v.runBackwards && sB !== null ? Math.abs(1 - sB) : null),
                      p: (xA !== null || yA !== null) ? Math.hypot((xB ?? 0) - (xA ?? 0), (yB ?? 0) - (yA ?? 0)) :
                         (v.runBackwards ? Math.hypot(num(v.x) ?? 0, num(v.y) ?? 0) : null)},
             props: MOVE.filter((p) => p in v || p in st)});
  }
  const secs = [...document.querySelectorAll("section.clip[data-start]")].filter((s) => !s.closest("#whip")).map((s) => {
    const a = parseFloat(s.dataset.start), dd = parseFloat(s.dataset.duration || "0");
    return {id: s.id, key: key(s), t0: a, t1: +(a + dd).toFixed(3), held: !!s.dataset.heldFrom};
  });
  return {tw, whip, lfilt, secs, D: parseFloat(document.getElementById("root").dataset.duration || "0")};
}
"""

# one call per batch of times: rects / opacity / blur of the asked keys, the speaker state, the section paint
SAMPLE_JS = r"""
([times, keys, secKeys, wantSpk]) => {
  const tl = window.__timelines.main;
  const out = [];
  const byKey = window.__mckMap || (window.__mckMap = new Map([...document.querySelectorAll("[data-mck]")].map((e) => [e.dataset.mck, e])));
  const blurOf = (el) => {           // the strongest blur on el or an ancestor (MB's url(#mbN) feGaussianBlur, or blur(px))
    let b = 0, n = el;
    while (n && n.nodeType === 1 && n !== document.body) {
      const f = getComputedStyle(n).filter;
      if (f && f !== "none") {
        for (const m of f.matchAll(/blur\(([\d.]+)px\)/g)) b = Math.max(b, parseFloat(m[1]));
        for (const m of f.matchAll(/url\(["']?#([^"')]+)["']?\)/g)) {
          const fe = document.getElementById(m[1]);
          if (fe) fe.querySelectorAll("feGaussianBlur").forEach((g) => (g.getAttribute("stdDeviation") || "0").split(/[\s,]+/).forEach((x) => (b = Math.max(b, parseFloat(x) || 0))));
        }
      }
      n = n.parentElement;
    }
    return b;
  };
  for (const t of times) {
    tl.time(t, false);
    const cache = new Map();
    const chain = (n) => {
      if (!n || n.nodeType !== 1) return 1;
      if (cache.has(n)) return cache.get(n);
      const cs = getComputedStyle(n);
      let o = (cs.display === "none" || cs.visibility === "hidden") ? 0 : parseFloat(cs.opacity);
      if (n.matches(".clip[data-start]")) { const a = parseFloat(n.dataset.start), d = parseFloat(n.dataset.duration || "0"); if (t < a - 1e-4 || (d > 0 && t > a + d + 1e-4)) o = 0; }
      if (o > 0) o *= chain(n.parentElement);
      cache.set(n, o); return o;
    };
    const rec = {t, k: {}};
    for (const k of keys) {
      const el = byKey.get(k);
      if (!el) continue;
      const r = el.getBoundingClientRect();
      const o = chain(el);
      rec.k[k] = [Math.round(r.left), Math.round(r.top), Math.round(r.right), Math.round(r.bottom), +o.toFixed(2), o > 0.05 ? +blurOf(el).toFixed(1) : 0];
    }
    if (secKeys.length) {
      rec.s = {};
      for (const k of secKeys) {     // the paint of a beat: its visible descendants' boxes + opacity (a signature to compare)
        const s = byKey.get(k);
        if (!s) continue;
        const o = chain(s);
        if (o < 0.05) { rec.s[k] = null; continue; }
        const sig = [];
        let area = 0;
        for (const e of s.querySelectorAll("*")) {
          if (e.matches("script,style,audio,[data-probe],.grain,.k-grain,.veil,[data-bleed]")) continue;
          const oe = chain(e);
          if (oe < 0.05) continue;
          const own = [...e.childNodes].some((c) => c.nodeType === 3 && c.nodeValue.trim());
          const cs = getComputedStyle(e);
          const fill = (cs.backgroundColor && !/rgba\(0, 0, 0, 0\)|transparent/.test(cs.backgroundColor)) || (cs.backgroundImage && cs.backgroundImage !== "none") || /^(IMG|VIDEO|svg|CANVAS)$/i.test(e.tagName);
          if (!own && !fill) continue;
          const r = e.getBoundingClientRect();
          const w = Math.max(0, Math.min(innerWidth, r.right) - Math.max(0, r.left)), h = Math.max(0, Math.min(innerHeight, r.bottom) - Math.max(0, r.top));
          if (w * h < 400) continue;
          area += w * h * oe;
          sig.push([Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height), +oe.toFixed(2)]);
          if (sig.length > 60) break;
        }
        rec.s[k] = {o: +o.toFixed(2), area: Math.round(area), sig};
      }
    }
    if (wantSpk) {
      const whip = document.getElementById("whip"), ar = document.getElementById("aroll");
      if (whip) {
        const g = (p) => +(parseFloat(gsap.getProperty(whip, p)) || 0).toFixed(3);
        const fl = {};
        for (const id of ["whip", "swin", "sfit", "stage", "drift", "punch", "aroll"]) {
          const e = document.getElementById(id);
          if (!e) continue;
          const f = getComputedStyle(e).filter;
          const m = /blur\(([\d.]+)px\)/.exec(f || "");
          let b = m ? parseFloat(m[1]) : 0;
          for (const u of (f || "").matchAll(/url\(["']?#([^"')]+)["']?\)/g)) { const fe = document.getElementById(u[1]);
            if (fe) fe.querySelectorAll("feGaussianBlur").forEach((q) => (q.getAttribute("stdDeviation") || "0").split(/[\s,]+/).forEach((x) => (b = Math.max(b, parseFloat(x) || 0)))); }
          if (b > 0.5) fl[id] = +b.toFixed(1);
        }
        rec.w = {x: g("x"), y: g("y"), s: g("scale"), sx: g("scaleX"), sy: g("scaleY"), k: g("skewX"), r: g("rotation"), fl};
        const ao = ar ? chain(ar) : 0;
        const a0 = ar ? parseFloat(ar.dataset.start || "0") : 0, d0 = ar ? parseFloat(ar.dataset.duration || "0") : 0;
        if (ar && ao >= 0.5 && t >= a0 && (!(d0 > 0) || t < a0 + d0)) {
          // the window the speaker is seen through: #swin clip-path inset (card mode) and #whip clip-path
          let L = 0, T = 0, R = innerWidth, B = innerHeight;
          for (const id of ["swin", "whip"]) {
            const e = document.getElementById(id); if (!e) continue;
            const cp = getComputedStyle(e).clipPath || "";
            if (cp && cp !== "none") {
              const m = /^inset\(([^)]*)\)/.exec(cp);
              // #whip is inset:0 (the frame); #swin is the frame-sized card layer
              const er = id === "whip" ? {left: 0, top: 0, right: innerWidth, bottom: innerHeight, width: innerWidth, height: innerHeight} : e.getBoundingClientRect();
              if (m) {
                const v = m[1].split(/\s+round\s+/)[0].trim().split(/\s+/);
                while (v.length < 4) v.push(v[v.length === 3 ? 1 : (v.length === 2 ? 0 : 0)]);
                const px = (s, dim) => s.endsWith("%") ? parseFloat(s) / 100 * dim : (parseFloat(s) || 0);
                T = Math.max(T, er.top + px(v[0], er.height)); R = Math.min(R, er.right - px(v[1], er.width));
                B = Math.min(B, er.bottom - px(v[2], er.height)); L = Math.max(L, er.left + px(v[3], er.width));
              } else { L = R; }     // a shape (circle / polygon) = a transition reveal: not a full frame
            }
          }
          const r = ar.getBoundingClientRect();
          rec.a = {o: +ao.toFixed(2), win: [Math.round(L), Math.round(T), Math.round(R), Math.round(B)], v: [Math.round(r.left), Math.round(r.top), Math.round(r.right), Math.round(r.bottom)]};
          const full = (R - L) * (B - T) >= 0.9 * innerWidth * innerHeight;
          if (full) {
            const gaps = [];
            if (r.left > L + 3) gaps.push(["left", Math.round(r.left - L), [L + (r.left - L) / 2, innerHeight / 2]]);
            if (r.right < R - 3) gaps.push(["right", Math.round(R - r.right), [r.right + (R - r.right) / 2, innerHeight / 2]]);
            if (r.top > T + 3) gaps.push(["top", Math.round(r.top - T), [innerWidth / 2, T + (r.top - T) / 2]]);
            if (r.bottom < B - 3) gaps.push(["bottom", Math.round(B - r.bottom), [innerWidth / 2, r.bottom + (B - r.bottom) / 2]]);
            // an opaque fill (overlap_check's card rule): a solid colour, an image, a gradient that never fades out (vignettes / glows do)
            const opaque = (cs) => {
              const bc = cs.backgroundColor.match(/[\d.]+/g) || [];
              // a black fill is no cover (the band is black either way: a B-roll .bwrap, a black card)
              if (bc.length >= 3 && (bc.length < 4 || parseFloat(bc[3]) > 0.8)) return 0.299 * bc[0] + 0.587 * bc[1] + 0.114 * bc[2] >= 30;
              const bi = cs.backgroundImage;
              if (!bi || bi === "none") return false;
              if (/url\(/.test(bi)) return true;
              const al = [...bi.matchAll(/rgba?\(([^)]*)\)/g)].map((m) => { const v = m[1].split(",").map(parseFloat); return v.length > 3 ? v[3] : 1; });
              if (/transparent/.test(bi)) al.push(0);
              return al.length > 0 && Math.min(...al) > 0.8;
            };
            const bare = [];
            for (const [side, px, [gx, gy]] of gaps) {
              // covered? any visible element (not the speaker's own video) with a fill over the gap's middle
              let cov = false;
              for (const e of document.querySelectorAll("#root *")) {
                if (e.id === "aroll" || e.matches("script,style,audio,[data-probe],.grain,.k-grain,.cutv")) continue;
                const cs = getComputedStyle(e);
                if (!(opaque(cs) || /^(IMG|VIDEO|CANVAS)$/i.test(e.tagName))) continue;
                const q = e.getBoundingClientRect();
                if (gx < q.left || gx > q.right || gy < q.top || gy > q.bottom) continue;
                if (chain(e) < 0.5) continue;
                cov = true; break;
              }
              if (!cov) bare.push([side, px]);
            }
            if (bare.length) {
              const bg = getComputedStyle(document.getElementById("root")).backgroundColor.match(/[\d.]+/g) || [0, 0, 0];
              rec.a.gap = bare; rec.a.bg = +(0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]).toFixed(0);
            }
          } else rec.a.card = true;
          // the face probe (patch 118) for the sharpness crop, when python sized it
          const pr = document.getElementById("faceprobe");
          if (pr && pr.style.width && parseFloat(pr.style.width) > 4) { const q = pr.getBoundingClientRect(); rec.a.face = [q.left, q.top, q.right, q.bottom].map((x) => +x.toFixed(1)); }
        }
      }
    }
    out.push(rec);
  }
  return out;
}
"""

PROBE_JS = r"""
([F]) => {
  const punch = document.getElementById("punch");
  if (!punch) return false;
  let pr = document.getElementById("faceprobe");
  if (!pr) { pr = document.createElement("div"); pr.id = "faceprobe"; pr.setAttribute("data-probe", "");
    pr.style.cssText = "position:absolute;left:0;top:0;width:0;height:0;visibility:hidden;pointer-events:none;"; punch.appendChild(pr); }
  if (!F) { pr.style.width = "0px"; return true; }
  pr.style.left = F.l + "px"; pr.style.top = F.t + "px"; pr.style.width = (F.r - F.l) + "px"; pr.style.height = (F.b - F.t) + "px";
  return true;
}
"""


def _inside(t, wins, pad):
    return any(a - pad <= t <= b + pad for a, b in wins)


def _merge(rows, key, step=1.0 / FPS, gap=0.25):
    """[(t, key-tuple, payload)] -> runs per key: {"t", "t1", "n", payload of the worst}."""
    runs = {}
    out = []
    for t, k, p in sorted(rows, key=lambda r: r[0]):
        r = runs.get(k)
        if r and t - r["t1"] <= gap:
            r["t1"], r["n"] = t, r["n"] + 1
            if p.get(key, 0) > r.get(key, 0):
                r.update(p)
        else:
            if r:
                out.append(r)
            runs[k] = {"t": t, "t1": t, "n": 1, **p}
    return out + list(runs.values())


def _face_fn(P):
    """F_at(edit second) -> the face box in the untransformed speaker layer (face_check's mapping), or None."""
    fj = os.path.join(P["analysis"], "face.json")
    if not os.path.exists(fj):
        return None
    face = load(fj)
    if face.get("no_face") or not any(len(s) > 1 and s[1] is not None for s in face.get("samples", [])):
        return None
    import cut
    import face_track
    cj = os.path.join(P["build"], "cuts.json")
    tm = cut.take_map(load(cj)) if os.path.exists(cj) else []
    fw, fh = float(face.get("w") or W), float(face.get("h") or H)
    sc = max(W / fw, H / fh)
    ox, oy = (W - fw * sc) / 2, (H - fh * sc) / 2

    def F_at(te):
        bx = face_track.box_at(face, cut.edit_to_src(tm, te) if tm else te)
        if not bx:
            return None
        top, bottom, left, right = bx
        return {"l": round(ox + left * sc, 1), "r": round(ox + right * sc, 1), "t": round(oy + top * sc, 1), "b": round(oy + bottom * sc, 1)}
    return F_at


def page_pass(P, plan, want_sharp):
    """Everything read from the live page. Returns (rows, stats, sharp_moments, err)."""
    idx = os.path.join(P["build"], "hf", "index.html")
    if not os.path.exists(idx):
        return [], {}, [], "no built page (05_build/hf/index.html): build first"
    try:
        from playwright.sync_api import sync_playwright
        import safe_check
    except Exception:
        return [], {}, [], "playwright is not installed"
    cj = os.path.join(P["build"], "cuts.json")
    cuts = load(cj) if os.path.exists(cj) else {}
    seams = [float(s) for s in cuts.get("seams", [])]
    trs = [float(x["t"]) for x in plan.get("transitions", []) if isinstance(x.get("t"), (int, float))]
    spk_ts = [float(e["t"]) for e in plan.get("speaker", []) or [] if isinstance(e, dict) and isinstance(e.get("t"), (int, float))]
    foot = float(cuts.get("duration", 0) or 0)
    F_at = _face_fn(P) if want_sharp else None
    rows, st, sharp = [], {}, []
    dt = 1.0 / FPS
    exe = safe_check.find_chrome()
    with sync_playwright() as pw:
        br = pw.chromium.launch(headless=True, args=["--no-sandbox"], **({"executable_path": exe} if exe else {}))
        try:
            pg = br.new_page(viewport={"width": W, "height": H})
            pg.add_init_script("window.__timelines = window.__timelines || {};")
            pg.goto("file://" + os.path.abspath(idx))
            pg.wait_for_timeout(1500)
            S = pg.evaluate(SETUP_JS)
            if S.get("error"):
                return [], {}, [], S["error"]
            D = float(S.get("D") or 0) or max([float(cuts.get("duration", 0))] + [s["t1"] for s in S["secs"]])
            tw = S["tw"]
            st.update({"tweens_moving": len(tw), "whip_tweens": len(S["whip"]), "beats": len(S["secs"]), "duration": round(D, 2)})

            def sample(times, keys=(), secs=(), spk=False):
                res = []
                times = sorted(set(round(min(max(0.0, x), max(0.0, D - 0.001)), 4) for x in times))
                for i in range(0, len(times), 40):
                    res += pg.evaluate(SAMPLE_JS, [times[i:i + 40], list(keys), list(secs), spk])
                return res

            # 1. FAST JUMP: every frame inside every moving tween's window, only its own targets
            frames = {}
            for k in tw:
                if not k["keys"]:
                    continue
                f0, f1 = int(k["t0"] * FPS), int(k["t1"] * FPS) + 1
                for f in range(f0, f1 + 1):
                    frames.setdefault(f, set()).update(k["keys"])
            fl = sorted(frames)
            st["frames_sampled"] = len(fl)
            prev = {}
            jumps = []
            # consecutive frame pairs only (f-1, f), batched by runs
            want = sorted(set(fl) | {f - 1 for f in fl if f > 0})
            keys_at = {f: frames.get(f, set()) | frames.get(f + 1, set()) for f in want}
            allkeys = sorted(set().union(*frames.values())) if frames else []
            label = {}
            for i in range(0, len(want), 120):
                chunk = want[i:i + 120]
                ks = sorted(set().union(*(keys_at[f] for f in chunk)))
                for rec in sample([f * dt for f in chunk], ks):
                    f = int(round(rec["t"] * FPS))
                    for key, v in rec["k"].items():
                        p = prev.get(key)
                        if p and p[0] == f - 1:
                            a, b = p[1], v
                            if min(a[4], b[4]) >= 0.5 and key in frames.get(f, ()):
                                mv = max(abs(b[0] - a[0]), abs(b[1] - a[1]), abs(b[2] - a[2]), abs(b[3] - a[3]))
                                onf = b[2] > 0 and b[0] < W and b[3] > 0 and b[1] < H
                                if mv > JUMP_PX and onf and max(a[5], b[5]) < JUMP_MB:
                                    jumps.append((round(f * dt, 3), (key,), {"px": int(mv), "blur": max(a[5], b[5])}))
                        prev[key] = (f, v)
            # the element names for the rows
            jk = sorted({j[1][0] for j in jumps})
            if jk:
                names = pg.evaluate("(ks) => ks.map((k) => { const e = document.querySelector('[data-mck=\"' + k + '\"]'); if (!e) return [k, '', ''];"
                                    " const s = e.closest('section'); return [k, (s ? s.id + ':' : '') + (e.id || e.className.toString().split(' ')[0] || e.tagName.toLowerCase()),"
                                    " (e.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 24)]; })", jk)
                label = {k: (n, tx) for k, n, tx in names}
            merged = {}
            for t, k, p in jumps:
                merged.setdefault(k[0], []).append((t, k, p))
            for key, js in merged.items():
                for r in _merge(js, "px"):
                    n, tx = label.get(key, (key, ""))
                    rows.append({"kind": "FAST JUMP", "t": r["t"], "t1": r["t1"], "el": n, "txt": tx, "px": r["px"], "frames": r["n"],
                                 "blur": r.get("blur", 0)})
            # 2. TEXT OVERSHOOT (the ease curve, per tween on text with a real travel)
            ovs = {}
            pace = plan.get("pace")
            if not pace and os.path.exists(os.path.join(P["plan"], "style.json")):
                pace = load(os.path.join(P["plan"], "style.json")).get("pace")
            st["pace"] = pace or "balanced"
            for k in tw:
                if pace == "motion":
                    break     # motion pace: springs on text are allowed (motion-craft 5)
                if not k["text"] or k["over"] <= OVERSHOOT:
                    continue
                tr = k["travel"]
                if tr["s"] is not None and tr["s"] < 0.05 and (tr["p"] is None or tr["p"] < 20):
                    continue
                if tr["s"] is None and tr["p"] is not None and tr["p"] < 20 and not ({"scale", "scaleX", "scaleY"} & set(k["props"])):
                    continue
                ovs.setdefault(k["text"][0], []).append(k)
            if ovs:
                # one row per beat (or the captions) and ease: the caption words of a reel are one row, not 80
                names = pg.evaluate("(ks) => ks.map((k) => { const e = document.querySelector('[data-mck=\"' + k + '\"]'); if (!e) return [k, k, ''];"
                                    " const s = e.closest('section'); const c = e.closest('.capline');"
                                    " return [k, c ? 'captions' : (s ? s.id + ':' : '') + (e.id || e.className.toString().split(' ')[0] || e.tagName.toLowerCase()),"
                                    " (e.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 24)]; })", sorted(ovs))
                grp = {}
                for key, n, tx in names:
                    for k in ovs[key]:
                        gk = (n.split(":")[0] if n != "captions" else n, k["ease"])
                        g = grp.setdefault(gk, {"t": k["t0"], "t1": k["t0"], "n": 0, "over": 0, "els": [], "txts": []})
                        g["n"] += 1
                        g["t"], g["t1"], g["over"] = min(g["t"], k["t0"]), max(g["t1"], k["t0"]), max(g["over"], k["over"])
                        if n not in g["els"]:
                            g["els"].append(n)
                        if tx and tx not in g["txts"]:
                            g["txts"].append(tx)
                for (who, ease), g in grp.items():
                    rows.append({"kind": "TEXT OVERSHOOT", "t": round(g["t"], 2), "t1": round(g["t1"], 2),
                                 "el": who if who == "captions" or len(g["els"]) > 1 else g["els"][0],
                                 "txt": " | ".join(x[:14] for x in g["txts"][:3]) + (" ..." if len(g["txts"]) > 3 else ""),
                                 "pct": round(g["over"] * 100), "ease": ease, "tweens": g["n"]})
            # 3. HARD EXIT: each beat's last frame vs EXIT_STILL before it, and a frame after
            cands = []
            starts = [s["t0"] for s in S["secs"]]
            for s in S["secs"]:
                T = s["t1"]
                if T <= s["t0"] + 0.2 or T >= D - 0.05:
                    continue
                near = lambda lst, tol: any(abs(T - y) <= tol for y in lst)   # noqa: E731
                if near(seams, 0.05) or near([foot], 0.1) or near(trs, 0.12) or near(spk_ts, 0.12) or any(abs(T - y) <= 0.05 for y in starts if y != s["t0"]):
                    continue
                if (s["id"] or "").startswith(("grow", "tr")) or s["held"]:
                    continue    # a held beat ends under the next scene's entrance (patch 125): its end is covered
                cands.append(s)
            st["exits_checked"] = len(cands)
            for s in cands:
                T = s["t1"]
                a, b, c = round(T - EXIT_STILL, 3), round(T - dt * 1.1, 3), round(T + dt * 0.6, 3)
                rec = sample([a, b, c], secs=[s["key"]])
                if len(rec) < 2:
                    continue
                ra, rb = rec[0], rec[1]
                pa, pb = (ra.get("s") or {}).get(s["key"]), (rb.get("s") or {}).get(s["key"])
                if not pb or pb["area"] < 0.01 * W * H or pb["o"] < 0.5:
                    continue
                if not pa or pa["o"] < 0.5 or len(pa["sig"]) != len(pb["sig"]):
                    continue
                same = all(abs(x[0] - y[0]) <= 4 and abs(x[1] - y[1]) <= 4 and abs(x[2] - y[2]) <= 4 and abs(x[3] - y[3]) <= 4 and abs(x[4] - y[4]) < 0.1
                           for x, y in zip(pa["sig"], pb["sig"])) and abs(pa["o"] - pb["o"]) < 0.1
                if same:
                    rows.append({"kind": "HARD EXIT", "t": round(T, 2), "t1": round(T, 2), "el": s["id"],
                                 "area": min(100, round(pb["area"] / (W * H) * 100))})
            # 4. speaker layer: grid + just outside every #whip window; black edges; the face for the sharpness frames
            grid = [i * 0.25 for i in range(int(D / 0.25) + 1)]
            extra = []
            for a, b in S["whip"]:
                extra += [a - 2 * dt, b + 2 * dt, b + 0.2]
            spk_res = sample(grid + extra, spk=True)
            offs, blurs, edges = [], [], []
            wwin = S["whip"]
            for r in spk_res:
                w_ = r.get("w")
                if not w_:
                    continue
                t = r["t"]
                if not _inside(t, wwin, dt * 1.5):
                    bad = []
                    if abs(w_["x"]) > 2 or abs(w_["y"]) > 2:
                        bad.append(f"x {w_['x']:.0f} y {w_['y']:.0f}")
                    if abs(w_["s"] - 1) > 0.005 or abs(w_["sx"] - 1) > 0.005 or abs(w_["sy"] - 1) > 0.005:
                        bad.append(f"scale {w_['s']:.3f}")
                    if abs(w_["k"]) > 0.5 or abs(w_["r"]) > 0.5:
                        bad.append(f"skew {w_['k']:.1f} rot {w_['r']:.1f}")
                    if w_["fl"].get("whip"):
                        bad.append(f"blur {w_['fl']['whip']}px")
                    if bad:
                        offs.append((round(t, 3), ("whip",), {"what": ", ".join(bad), "sev": 1}))
                for lid, bpx in w_["fl"].items():
                    if lid == "whip" and not _inside(t, wwin, dt * 1.5):
                        continue   # listed as SPEAKER OFF above
                    if not _inside(t, S["lfilt"].get(lid, []), dt * 1.5):
                        blurs.append((round(t, 3), (lid,), {"px": bpx}))
                a_ = r.get("a")
                if a_ and a_.get("gap") and a_.get("bg", 0) < 40:
                    side = ", ".join(f"{s_} {p_}px" for s_, p_ in a_["gap"])
                    edges.append((round(t, 3), (a_["gap"][0][0],), {"px": max(p_ for _, p_ in a_["gap"]), "what": side}))
            for r in _merge(offs, "sev", gap=0.6):
                rows.append({"kind": "SPEAKER OFF", "t": r["t"], "t1": r["t1"], "el": "#whip", "what": r["what"]})
            for lid in sorted({b[1][0] for b in blurs}):
                for r in _merge([b for b in blurs if b[1][0] == lid], "px", gap=0.6):
                    rows.append({"kind": "BLUR ON VIDEO", "t": r["t"], "t1": r["t1"], "el": "#" + lid, "px": r["px"]})
            for side in sorted({e[1][0] for e in edges}):
                for r in _merge([e for e in edges if e[1][0] == side], "px", gap=0.6):
                    rows.append({"kind": "BLACK EDGE", "t": r["t"], "t1": r["t1"], "el": "speaker", "px": r["px"], "what": r["what"], "src": "page"})
            st["speaker_samples"] = sum(1 for r in spk_res if r.get("a"))
            # moments for the sharpness: speaker full + visible, #whip at rest, spread over the reel (+ the deepest punch-ins)
            if F_at:
                full = [r for r in spk_res if r.get("a") and not r["a"].get("card") and r["a"]["o"] >= 0.95 and not _inside(r["t"], wwin, 0.1)
                        and r["t"] < D - 0.1]
                if full:
                    n = min(8, len(full))
                    pick = [full[int(i * (len(full) - 1) / max(1, n - 1))] for i in range(n)]
                    zoom = sorted(full, key=lambda r: -((r["a"]["v"][2] - r["a"]["v"][0]) / W))[:2]
                    tset = sorted({round(r["t"], 3) for r in pick + zoom})
                    for t in tset:
                        F = F_at(t)
                        if not F:
                            continue
                        pg.evaluate(PROBE_JS, [F])
                        rr = sample([t], spk=True)[0].get("a") or {}
                        if rr.get("face"):
                            sharp.append({"t": t, "src": F, "dst": rr["face"]})
                    pg.evaluate(PROBE_JS, [None])
        finally:
            br.close()
    return rows, st, sharp, None


# ---------------------------------------------------------------------------------------------------------------- frames side
def _gray(img):
    import numpy as np
    from PIL import Image
    return np.asarray(img.convert("L"), dtype=np.float32) if isinstance(img, Image.Image) else img


def _sharp(crop):
    """Contrast-normalised Laplacian variance of a 96 px wide crop."""
    import numpy as np
    from PIL import Image
    w = 96
    h = max(8, int(round(crop.height * w / max(1, crop.width))))
    g = np.asarray(crop.convert("L").resize((w, h), Image.LANCZOS), dtype=np.float32)
    sd = g.std()
    if sd < 3:
        return None
    g = (g - g.mean()) / sd
    lap = g[1:-1, 2:] + g[1:-1, :-2] + g[2:, 1:-1] + g[:-2, 1:-1] - 4 * g[1:-1, 1:-1]
    return float(lap.var())


def _ff_frame(video, t, size=None):
    from PIL import Image
    import io
    vf = ["-vf", f"scale={size[0]}:{size[1]}"] if size else []
    r = subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", video, "-frames:v", "1", *vf, "-f", "image2pipe",
                        "-vcodec", "png", "-"], capture_output=True, timeout=120)
    if not r.stdout:
        return None
    return Image.open(io.BytesIO(r.stdout)).convert("RGB")


def _snapshots(hfdir, ts, outdir):
    """{t: png path} from hyperframes snapshot (parallel, like dip_check)."""
    shutil.rmtree(outdir, ignore_errors=True)
    n = max(1, min(int(os.environ.get("REEL_SNAP_PARALLEL", "3")), len(ts)))
    procs = [subprocess.Popen([*hf_cmd(), "snapshot", "--at", ",".join(f"{x:.3f}" for x in ts[k::n]), "--no-end", "--describe", "false",
                               "-o", os.path.join(outdir, f"p{k}")], cwd=hfdir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
             for k in range(n)]
    for pr in procs:
        try:
            pr.wait(timeout=600)
        except subprocess.TimeoutExpired:
            pr.kill()
    res = {}
    for f in glob.glob(os.path.join(outdir, "**", "frame-*-at-*.png"), recursive=True):
        m = re.search(r"-at-([\d.]+)s\.png$", f)
        if m:
            k = min(ts, key=lambda x: abs(x - float(m.group(1))))
            if abs(k - float(m.group(1))) < 0.01:
                res[k] = f
    return res


def sharp_pass(P, sharp, video=None):
    """[{t, src face box, dst face box}] -> rows + per-moment ratios."""
    from PIL import Image
    talk = os.path.join(P["build"], "hf", "assets", "talk.mp4")
    if not sharp:
        return [], {"note": "no moment with the speaker full on screen and a face"}, None
    if not os.path.exists(talk):
        return [], {}, "05_build/hf/assets/talk.mp4 missing"
    ts = [m["t"] for m in sharp]
    if video:
        vw, vh = _probe_size(video)
        comp = {}
        for t in ts:
            im = _ff_frame(video, t)
            if im:
                comp[t] = im
        scale = (vw / W, vh / H) if vw else (1, 1)
    else:
        paths = _snapshots(os.path.join(P["build"], "hf"), ts, os.path.join(P["build"], "hf", "snapshots", "motion"))
        comp = {t: Image.open(p).convert("RGB") for t, p in paths.items()}
        scale = None
    tw_, th_ = _probe_size(talk)
    out = []
    for m in sharp:
        im = comp.get(m["t"])
        src = _ff_frame(talk, m["t"])
        if im is None or src is None:
            continue
        sx, sy = scale if scale else (im.width / W, im.height / H)
        d = m["dst"]
        box_d = (max(0, d[0] * sx), max(0, d[1] * sy), min(im.width, d[2] * sx), min(im.height, d[3] * sy))
        f = m["src"]
        kx, ky = src.width / W, src.height / H
        box_s = (max(0, f["l"] * kx), max(0, f["t"] * ky), min(src.width, f["r"] * kx), min(src.height, f["b"] * ky))
        if box_d[2] - box_d[0] < 24 or box_s[2] - box_s[0] < 24:
            continue
        a = _sharp(im.crop(tuple(int(round(x)) for x in box_d)))
        b = _sharp(src.crop(tuple(int(round(x)) for x in box_s)))
        if a is None or b is None or b <= 1e-6:
            continue
        out.append({"t": m["t"], "ratio": round(a / b, 2), "comp": round(a, 3), "src": round(b, 3), "zoom": round((d[2] - d[0]) / max(1, f["r"] - f["l"]), 2)})
    rows = [{"kind": "SPEAKER SOFT", "t": o["t"], "t1": o["t"], "el": "speaker face", "ratio": o["ratio"], "zoom": o["zoom"]}
            for o in out if o["ratio"] < SOFT_RATIO]
    import statistics
    st = {"moments": len(out), "median_ratio": round(statistics.median([o["ratio"] for o in out]), 2) if out else None,
          "frames": "video" if video else "hyperframes snapshot", "ratios": out}
    return rows, st, None


def _probe_size(p):
    try:
        r = subprocess.run([shutil.which("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                            "-of", "csv=p=0", p], capture_output=True, text=True, timeout=60)
        w, h = r.stdout.strip().split("\n")[0].split(",")[:2]
        return int(w), int(h)
    except Exception:  # noqa: BLE001
        return None, None


def edge_video(video, D):
    """Near-black strips along an edge of a rendered video (2 frames a second, 108x192 gray)."""
    import numpy as np
    w, h = 108, 192
    raw = subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-i", video, "-vf", f"fps=2,scale={w}:{h}:flags=area,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True, timeout=900).stdout
    a = np.frombuffer(raw, np.uint8)
    if len(a) < w * h:
        return [], 0
    fr = a[: len(a) // (w * h) * w * h].reshape(-1, h, w).astype(np.float32)
    hits = []
    for i, g in enumerate(fr):
        if g.mean() < 25:          # a designed dark frame (or a dark scene): not a band
            continue
        sides = {"left": (g[:, :2], g[:, 3:9]), "right": (g[:, -2:], g[:, -9:-3]), "top": (g[:2, :], g[3:9, :]), "bottom": (g[-2:, :], g[-9:-3, :])}
        for s, (outer, inner) in sides.items():
            if outer.mean() <= 12 and (outer <= 20).mean() >= 0.9 and inner.mean() >= 35:
                # the band width at full size: how many outer columns / rows stay black
                axis = 0 if s in ("left", "right") else 1
                line = g.mean(axis=axis) if axis == 0 else g.mean(axis=1)
                seq = line if s in ("left", "top") else line[::-1]
                k = 0
                while k < len(seq) and seq[k] <= 14:
                    k += 1
                px = int(round(k * (W / w if axis == 0 else H / h)))
                hits.append((round(i / 2.0, 2), (s,), {"px": px, "what": f"{s} {px}px"}))
    return hits, len(fr)


# ---------------------------------------------------------------------------------------------------------------- assets side
def _dups(path):
    """mpdecimate on a clip: (frames, kept, single-frame repeats, longest repeat run, fps)."""
    ff, fp = shutil.which("ffmpeg"), shutil.which("ffprobe")
    r = subprocess.run([fp, "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries", "stream=nb_read_packets,r_frame_rate",
                        "-of", "json", path], capture_output=True, text=True, timeout=300)
    s = json.loads(r.stdout or "{}").get("streams", [{}])[0]
    n = int(s.get("nb_read_packets") or 0)
    num, den = (s.get("r_frame_rate") or "30/1").split("/")
    fps = float(num) / float(den or 1)
    if n < 6:
        return {"frames": n, "kept": n, "single": 0, "longest": 0, "fps": round(fps, 2)}
    r = subprocess.run([ff, "-v", "info", "-i", path, "-an", "-vf", "scale=540:-2,mpdecimate,showinfo", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=900)
    pts = [float(m.group(1)) for m in re.finditer(r"pts_time:([\d.]+)", r.stderr or "")]
    idx = sorted({int(round(p * fps)) for p in pts})
    runs = [b - a - 1 for a, b in zip(idx, idx[1:]) if b - a > 1]
    if idx and n - 1 - idx[-1] > 0:
        runs.append(n - 1 - idx[-1])
    return {"frames": n, "kept": len(idx), "single": sum(1 for x in runs if x == 1), "longest": max(runs or [0]), "runs": len(runs), "fps": round(fps, 2)}


def assets_pass(P):
    adir = os.path.join(P["build"], "hf", "assets")
    if not os.path.isdir(adir):
        return [], {}, "05_build/hf/assets missing"
    cp = os.path.join(P["build"], "motion_assets.json")
    cache = {}
    try:
        cache = load(cp) if os.path.exists(cp) else {}
    except Exception:  # noqa: BLE001
        cache = {}
    idx = os.path.join(P["build"], "hf", "index.html")
    page = open(idx, encoding="utf-8").read() if os.path.exists(idx) else ""
    rows, res = [], {}
    for f in sorted(glob.glob(os.path.join(adir, "*.mp4"))):
        name = os.path.basename(f)
        if not re.search(r'src="assets/' + re.escape(name) + '"', page):
            continue    # a file the page does not play
        sig = f"{os.path.getsize(f)}:{int(os.path.getmtime(f))}"
        c = cache.get(name)
        if not c or c.get("sig") != sig:
            try:
                c = {"sig": sig, **_dups(f)}
            except Exception as e:  # noqa: BLE001
                c = {"sig": sig, "error": str(e)[:120]}
        res[name] = c
        if c.get("error") or not c.get("frames"):
            continue
        dup = 1 - c["kept"] / c["frames"]
        c["dup_pct"] = round(dup * 100, 1)
        if 0.08 <= dup <= 0.45 and c.get("runs") and c["single"] >= 0.7 * c["runs"] and c["frames"] >= 15:
            m = re.search(r'<[^>]*src="assets/' + re.escape(name) + r'"[^>]*data-start="([\d.]+)"', page) or \
                re.search(r'data-start="([\d.]+)"[^>]*src="assets/' + re.escape(name) + '"', page)
            t = float(m.group(1)) if m else -1
            rows.append({"kind": "JUDDER", "t": round(t, 2), "t1": round(t, 2), "el": name, "pct": c["dup_pct"], "frames": c["frames"],
                         "kept": c["kept"], "every": round(c["frames"] / max(1, c["frames"] - c["kept"]), 1)})
    try:
        with open(cp, "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=1)
    except OSError:
        pass
    return rows, {"clips": len(res), "judder": len(rows)}, None


# ---------------------------------------------------------------------------------------------------------------- run / report
def run(project, video=None, assets=True, sharp=True):
    P = proj_paths(project)
    rp = os.path.join(P["build"], "plan_resolved.json")
    plan = load(rp) if os.path.exists(rp) else (load(os.path.join(P["plan"], "reel.json")) if os.path.exists(os.path.join(P["plan"], "reel.json")) else {})
    res = {"rows": [], "stats": {}, "errors": {}}
    t0 = time.time()
    try:
        rows, st, moms, err = page_pass(P, plan, sharp)
    except Exception as e:  # noqa: BLE001  (a check never stops the pipeline)
        rows, st, moms, err = [], {}, [], f"{str(e).splitlines()[0][:160] if str(e) else type(e).__name__}"
    res["rows"] += rows
    res["stats"]["page"] = st
    if err:
        res["errors"]["page"] = err
    res["stats"]["page_s"] = round(time.time() - t0, 1)
    if sharp and not err:
        t1 = time.time()
        try:
            r2, s2, e2 = sharp_pass(P, moms, video)
        except Exception as e:  # noqa: BLE001
            r2, s2, e2 = [], {}, f"{str(e).splitlines()[0][:160] if str(e) else type(e).__name__}"
        res["rows"] += r2
        res["stats"]["sharp"] = s2
        if e2:
            res["errors"]["sharp"] = e2
        res["stats"]["sharp_s"] = round(time.time() - t1, 1)
    if video:
        try:
            hits, n = edge_video(video, 0)
            for side in sorted({h[1][0] for h in hits}):
                for r in _merge([h for h in hits if h[1][0] == side], "px", gap=0.6):
                    res["rows"].append({"kind": "BLACK EDGE", "t": r["t"], "t1": r["t1"], "el": "frame", "px": r["px"], "what": r["what"], "src": "video"})
            res["stats"]["video_frames"] = n
        except Exception as e:  # noqa: BLE001
            res["errors"]["video"] = str(e)[:160]
    if assets:
        t2 = time.time()
        try:
            r3, s3, e3 = assets_pass(P)
        except Exception as e:  # noqa: BLE001
            r3, s3, e3 = [], {}, str(e)[:160]
        res["rows"] += r3
        res["stats"]["assets"] = s3
        if e3:
            res["errors"]["assets"] = e3
        res["stats"]["assets_s"] = round(time.time() - t2, 1)
    res["rows"].sort(key=lambda r: (ORDER.index(r["kind"]), r["t"]))
    res["source"] = video or "built page"
    save(P, res)
    return res


ORDER = ["SPEAKER OFF", "BLUR ON VIDEO", "BLACK EDGE", "SPEAKER SOFT", "HARD EXIT", "FAST JUMP", "TEXT OVERSHOOT", "JUDDER"]
HEAD = {
    "SPEAKER OFF": "! SPEAKER OFF: the speaker layer #whip is shifted / scaled / blurred outside every #whip tween (the from-state of a "
                   "fromTo without immediateRender:false, «الفيديو مزحوح»): add immediateRender:false or move the tween",
    "BLUR ON VIDEO": "! BLUR ON VIDEO: a blur on the speaker's layers outside their own filter tweens (ziad-rules 6: no blur on the video)",
    "BLACK EDGE": "! BLACK EDGE: the black #root shows as a band at the frame edge while the speaker fills the frame: keep the layer at "
                  "x / y 0 and scale >= 1 there, or put a brand stage under it",
    "SPEAKER SOFT": "! SPEAKER SOFT: his face is much softer than the same frame of talk.mp4 (a blur, a deep zoom of a small source, a "
                    "low-quality copy): check this frame",
    "HARD EXIT": "! HARD EXIT: a beat vanishes in one frame (still on screen at its last frame, nothing moved in its last 0.45 s, not on a "
                 "cut): give it an \"out\" (slide / fade / zoom, no filter) or end it on a seam",
    "FAST JUMP": "! FAST JUMP: moved > 120 px between two frames with no motion blur (a strobe step, «مش smooth»): a longer / softer ease, "
                 "or let MB() blur it (no data-nomb / motionBlur:false / filter tween on it)",
    "TEXT OVERSHOOT": "! TEXT OVERSHOOT: text whose ease goes past its end by > 8 % (motion-craft: overshoot is for objects, read text "
                      "lands without it): power3.out / SP(\"snappy\") / rise",
    "JUDDER": "! JUDDER: a clip repeats one frame in every few (a 24 / 25 fps source at 30 fps: a stutter on every move): the build "
              "snaps a free speed to 1.25x (24 fps) when the clip fills the slot (patch 131): a longer clip / shorter slot, \"interp\": true "
              "on face-free B-roll, or a 30 fps source",
}


def _fmt(r):
    r = {**r, "t": max(0.0, r["t"]) + 0.0}
    s = f"{r['t']:6.2f}s" + (f"-{r['t1']:.2f}s" if r.get("t1", r["t"]) > r["t"] + 0.01 else "")
    s = f"  {s:16s}"
    k = r["kind"]
    q = f" «{r['txt']}»" if r.get("txt") else ""
    if k == "SPEAKER OFF":
        return s + f"#whip at rest should be x 0 / scale 1: {r['what']}"
    if k == "BLUR ON VIDEO":
        return s + f"{r['el']} blur {r['px']}px"
    if k == "BLACK EDGE":
        return s + f"band {r['what']} ({r['src']})"
    if k == "SPEAKER SOFT":
        return s + f"face sharpness {r['ratio']:.2f}x the source (zoom {r['zoom']}x)"
    if k == "HARD EXIT":
        return s + f"[{r['el']}] ends with {r['area']} % of the frame painted"
    if k == "FAST JUMP":
        return s + f"[{r['el']}]{q} {r['px']}px in one frame, {r['frames']} frame(s), blur {r.get('blur', 0)}px"
    if k == "TEXT OVERSHOOT":
        return s + f"[{r['el']}]{q} {r['ease']} overshoots {r['pct']} % ({r['tweens']} tween(s))"
    if k == "JUDDER":
        return s + f"{r['el']}: {r['pct']} % repeated frames ({r['kept']} of {r['frames']} unique, one in every {r['every']})"
    return s + json.dumps(r, ensure_ascii=False)


def report(res):
    out = []
    for k, e in (res.get("errors") or {}).items():
        out.append(f"! MOTION CHECK ({k}) DID NOT RUN: {e}")
    st = res.get("stats", {})
    pg = st.get("page") or {}
    sh = st.get("sharp") or {}
    head = (f"{pg.get('frames_sampled', 0)} frames of {pg.get('tweens_moving', 0)} moves, {pg.get('exits_checked', 0)} beat ends, "
            f"{pg.get('speaker_samples', 0)} speaker moments" + (f", face sharpness median {sh['median_ratio']}x the source ({sh['moments']} frames)"
                                                                  if sh.get("median_ratio") is not None else "")
            + (f", {st['assets']['clips']} clips scanned" if st.get("assets") else ""))
    rows = res.get("rows", [])
    if not rows:
        out.append(f"motion: OK ({head}; advisory)")
        return out
    out.append(f"# motion (advisory, not in the checks verdict): {head}")
    for k in ORDER:
        rs = [r for r in rows if r["kind"] == k]
        if not rs:
            continue
        out.append(HEAD[k] + f" [{len(rs)}]")
        out += [_fmt(r) for r in rs[:12]]
        if len(rs) > 12:
            out.append(f"  ... {len(rs) - 12} more in 05_build/motion_report.json")
    return out


def save(P, res):
    if not os.path.isdir(P["build"]):
        return
    try:
        with open(os.path.join(P["build"], "motion_report.json"), "w", encoding="utf-8") as f:
            json.dump({"ran_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "ran": not res.get("errors", {}).get("page"), **res}, f, ensure_ascii=False, indent=1)
    except OSError:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--video", default=None, help="a rendered mp4 (preview / draft): black edges + the speaker sharpness from it")
    ap.add_argument("--no-assets", action="store_true")
    ap.add_argument("--no-sharp", action="store_true")
    a = ap.parse_args()
    t0 = time.time()
    res = run(a.project, a.video, assets=not a.no_assets, sharp=not a.no_sharp)
    print("\n".join(report(res)))
    print(f"(motion check {time.time() - t0:.0f}s; advisory, not counted in the checks verdict; 05_build/motion_report.json)")
    sys.exit(0)


if __name__ == "__main__":
    main()
