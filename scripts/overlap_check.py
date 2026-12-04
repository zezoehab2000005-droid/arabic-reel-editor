#!/usr/bin/env python3
"""Overlap check: texts on top of texts, text cut by its box, too many text blocks at once (patch 119, review 2026-11-04 finding 3).

    python overlap_check.py <project> [--step 0.2] [--pace calm|balanced|motion]

Ziad's notes it answers: «فوق بعض» (Client D board 1: captions under custom text, 7 scenes), «داخلين ف بعض» (client-a 12.9 s),
the hook text «أكبر من المستطيل ومقصوص يمين وشمال» (Client G v2), «المشهد زحمه» (client-a 25 / 55 / 64 s). Nothing compared one
element with another before: safe_check tests each box against the safe area, face_check against the face.

Samples the built page every `step` s (default 0.2) and reads the real boxes the browser paints (the same paint rules as
face_check: clip-path reveals and overflow parents cut a box, things under the speaker card are hidden). An element is LANDED when
its box moved < 60 px/s and changed size < 4 % since the previous sample and its opacity is >= 0.85.
Rows (exit 0 always; since patch 120 build_all exits 4 on open OVERLAP / CLIPPED / CROWDED rows via check_summary.py,
CROSSING stays a note; each grouped per pair / element with its first-last time):
- `! OVERLAP`  two landed things collide for >= 0.4 s: text over text (two separate elements), text over a caption line, text across
  the edge of a card (a filled box that is not its own parent) or of the speaker window, anything over the rule-5 name pill.
- `! CLIPPED`  landed text cut by its box: cut at the left / right by an overflow / clip-path parent, sliced through by a box sized
  for one line, or spilling out of its own card.
- `! CROWDED`  more message blocks on screen together than the pace allows (calm 2, balanced 3, motion 4) for >= 0.5 s. A block =
  a still text element >= 44 px high (number + unit on one line = one block). Not counted: the captions (only their words in the
  total), the name pill / persistent layers, logos, `data-pass` texture.
- `! CROSSING` (P2, lower priority) texts that collide only while one of them enters / exits (pile-ups during transitions).
- `! ON BURNED TEXT` (a note, patch 132) a landed text (caption or graphic) over text already printed in the footage at that moment
  (burned_text.py -> 02_analysis/burned.json, mapped to cut time and to the speaker layer's real place on the page; not inside a
  full scene, which covers him). Only when burned.json exists and found a changing band.
Exempt: an element and its own parent / child, `data-pass`, `data-bleed`, behind items (under the speaker cut-out),
`data-overlap-ok` (a layer made to sit on another: say why in reel.json), decoration (glows, grain, veils, particles).
Writes 05_build/overlap_report.json (ran_at, ran, reason, stats, rows). Prints `! OVERLAP CHECK DID NOT RUN: <why>`. Exit 0 always.
"""
import argparse
import json
import os
import time

from _common import H, W, load, proj_paths

JS = r"""
([t, PERSIST]) => {
  const tl = window.__timelines && window.__timelines.main;
  if (!tl) return {error: "no timeline on the page"};
  tl.pause(); tl.time(t, false);
  if (window.__hf && window.__hf.seek) { try { window.__hf.seek(t); } catch (e) {} }
  const KEYS = window.__ovk || (window.__ovk = {m: new WeakMap(), n: 0});
  const keyOf = (el, pre) => { let k = KEYS.m.get(el); if (!k) { k = el.id || ("e" + (KEYS.n++)); KEYS.m.set(el, k); } return pre + k; };
  const cache = new Map();
  const chain = (n) => {
    if (!n || n.nodeType !== 1) return 1;
    if (cache.has(n)) return cache.get(n);
    const cs = getComputedStyle(n);
    let o = (cs.display === "none" || cs.visibility === "hidden") ? 0 : parseFloat(cs.opacity);
    if (n.matches(".clip[data-start]")) { const a = parseFloat(n.dataset.start), d = (n.dataset.heldFrom ? parseFloat(n.dataset.heldFrom) - parseFloat(n.dataset.start) : parseFloat(n.dataset.duration || "0")); if (t < a || (d > 0 && t > a + d)) o = 0; }
    if (o > 0) o *= chain(n.parentElement);
    cache.set(n, o); return o;
  };
  // paint order against the speaker card (face_check): #whip at z 40 hides a beat painted under it
  const whip = document.getElementById("whip"), root = whip ? whip.parentElement : null;
  const zOf = (n) => { const v = parseInt(getComputedStyle(n).zIndex, 10); return isNaN(v) ? 0 : v; };
  const sctx = (n) => { const c = getComputedStyle(n); return (c.position !== "static" && c.zIndex !== "auto") || parseFloat(c.opacity) < 1 ||
    c.transform !== "none" || c.filter !== "none" || c.isolation === "isolate"; };
  const ar = document.getElementById("aroll");
  const spkOn = ar && chain(ar) >= 0.35;
  const wz = whip ? zOf(whip) : 0, kids = root ? [...root.children] : [], wi = kids.indexOf(whip);
  const under = (el) => {
    if (!spkOn || !whip || whip.contains(el)) return false;
    let n = el, top = null, z = null;
    while (n && n.parentElement && n !== root) { if (sctx(n)) z = zOf(n); top = n; n = n.parentElement; }
    if (n !== root) return false;
    z = z === null ? 0 : z;
    return wz > 0 && (z < wz || (z === wz && kids.indexOf(top) < wi));
  };
  const clips = new Map();
  const FRAME = {l: 0, t: 0, r: innerWidth, b: innerHeight, el: null};
  const clipOf = (n) => {   // the visible window of n: overflow parents and clip-path insets (face_check), with the cutting element
    if (!n || n.nodeType !== 1 || n === document.body || n.id === "root" || n.hasAttribute("data-composition-id")) return FRAME;
    if (clips.has(n)) return clips.get(n);
    let c = clipOf(n.parentElement);
    const cs = getComputedStyle(n), m = /^inset\(([^)]*)\)/.exec(cs.clipPath || "");
    const ovf = cs.overflow !== "visible" || cs.overflowX !== "visible" || cs.overflowY !== "visible";
    const b = n.getBoundingClientRect();
    if (m || (ovf && b.width > 0 && b.height > 0)) {
      const sx = b.width / (n.offsetWidth || b.width || 1), sy = b.height / (n.offsetHeight || b.height || 1);
      let ins = [0, 0, 0, 0];
      if (m) { const v = m[1].split(/\s+round\s+/)[0].trim().split(/\s+/); while (v.length < 4) v.push(v[v.length === 3 ? 1 : 0]);
        ins = v.slice(0, 4).map((x, i) => x.endsWith("%") ? parseFloat(x) / 100 * (i % 2 ? b.width : b.height) : parseFloat(x) * (i % 2 ? sx : sy) || 0); }
      const nc = {l: Math.max(c.l, b.left + ins[3]), t: Math.max(c.t, b.top + ins[0]), r: Math.min(c.r, b.right - ins[1]), b: Math.min(c.b, b.bottom - ins[2]), el: n,
                  hx: ovf && cs.overflowX !== "visible" || !!m, hy: ovf && cs.overflowY !== "visible" || !!m};
      c = nc;
    }
    clips.set(n, c); return c;
  };
  const SKIP = "#faceprobe,[data-probe],#aroll,.cutv,.sfr,.grain,.veil,.k-grain,[data-bleed],[data-overlap-ok],script,style,audio,video,title";
  const DECO = /glow|-i$|-p$|blob|pt\d|grain|veil|shine|spark|particle|confetti/i;
  // a card fill: an opaque-ish colour, an image, or a gradient that is not a soft glow (a radial fading to transparent / all alpha < 0.5)
  const filled = (cs) => {
    const bc = cs.backgroundColor.match(/[\d.]+/g) || [];
    if (bc.length >= 3 && (bc.length < 4 || parseFloat(bc[3]) > 0.25)) return true;
    const bi = cs.backgroundImage;
    if (!bi || bi === "none") return false;
    if (/url\(/.test(bi)) return true;
    const al = [...bi.matchAll(/rgba?\(([^)]*)\)/g)].map((m) => { const v = m[1].split(",").map(parseFloat); return v.length > 3 ? v[3] : 1; });
    if (/transparent/.test(bi)) al.push(0);
    if (!al.length) return true;
    if (Math.max(...al) < 0.5) return false;
    return !(Math.min(...al) < 0.05);       // a gradient that fades out to nothing is light / a glow (Client D s8 beam), not a card
  };
  // the glyphs' own height inside a line box (canvas font metrics): a 400 px number's line box is far taller than its digits
  const cv = window.__ovc || (window.__ovc = document.createElement("canvas").getContext("2d")), inkC = new Map();
  const ink = (p, s, q) => {
    const cs = getComputedStyle(p), f = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`, k = f + "|" + s;
    let m = inkC.get(k);
    if (m === undefined) { try { cv.font = f; const x = cv.measureText(s); m = (x.fontBoundingBoxAscent > 0) ? [x.fontBoundingBoxAscent, x.fontBoundingBoxDescent, x.actualBoundingBoxAscent, x.actualBoundingBoxDescent] : null; } catch (e) { m = null; } inkC.set(k, m); }
    if (!m) return [q.top + 0.15 * q.height, q.bottom - 0.15 * q.height];
    const sc = q.height / Math.max(1, m[0] + m[1]);
    const top = q.top + Math.max(0, m[0] - m[2]) * sc, bot = q.bottom - Math.max(0, m[1] - m[3]) * sc;
    return bot - top > 2 ? [top, bot] : [q.top + 0.15 * q.height, q.bottom - 0.15 * q.height];
  };
  const persist = (el) => { const s = el.closest("section.clip"); return !!(s && PERSIST.includes(s.id)); };
  const rr = (q) => [Math.round(q.left), Math.round(q.top), Math.round(q.right), Math.round(q.bottom)];
  const groups = new Map(), texts = [], cards = [];
  // --- text: one group per element that carries it (a scene item .it, else the nearest id inside the beat), like read_check
  const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let nd;
  while ((nd = tw.nextNode())) {
    const s = nd.nodeValue.replace(/\s+/g, " ").trim();
    if (!s || !/[\p{L}\p{N}]/u.test(s)) continue;
    const p = nd.parentElement;
    if (!p || p.closest(SKIP)) continue;
    const cap = p.closest(".capline");
    const sec = p.closest("section.clip");
    if (!cap && !sec) continue;
    if (sec && sec.closest("#swin")) continue;                       // behind: true (sits under the speaker cut-out)
    let host = cap || p.closest(".it") || p.closest("[id]");
    if (!host || (sec && !sec.contains(host))) host = sec || p;
    if (!cap && DECO.test(host.id || "")) continue;
    const o = chain(p);
    if (o < 0.5 || under(p)) continue;
    const rg = document.createRange(); rg.selectNodeContents(nd);
    const c = clipOf(p);
    const lines = [];
    for (const q of rg.getClientRects()) {
      if (q.width < 2 || q.height < 2) continue;
      if (q.right <= 0 || q.left >= innerWidth || q.bottom <= 0 || q.top >= innerHeight) continue;
      lines.push(q);
    }
    if (!lines.length) continue;
    const kind = cap ? "caption" : persist(p) ? "pill" : "text";
    const key = cap ? "cap" : keyOf(host, "t:");
    let g = groups.get(key);
    if (!g) { g = {key, kind, id: cap ? "caption" : (host.id || (sec ? sec.id : "")), txt: "", o: 0, h: 0, el: host, sec: sec ? sec.id : "",
                   box: null, vis: [], cut: null, pass: !!p.closest("[data-pass], .pass"),
                   logo: /logo|brand|wordmark/i.test((host.id || "") + " " + (typeof host.className === "string" ? host.className : "")),
                   sig: (typeof host.className === "string" ? host.className : "") + "|" + Math.round(parseFloat(getComputedStyle(p).fontSize)) + "|" + (host.parentElement ? keyOf(host.parentElement, "p:") : ""),
                   chip: null};
      for (let n = p; n && n !== sec && n !== cap; n = n.parentElement) {     // the text's own badge / chip (a filled parent)
        if (filled(getComputedStyle(n))) {
          const qz = n.getBoundingClientRect(); if (qz.width * qz.height < 0.15 * innerWidth * innerHeight) { g.chip = n; break; } }
      }
      groups.set(key, g); }
    g.txt += (g.txt ? " " : "") + s; g.o = Math.max(g.o, o);
    for (const q of lines) {
      g.h = Math.max(g.h, q.height);
      g.box = g.box ? [Math.min(g.box[0], q.left), Math.min(g.box[1], q.top), Math.max(g.box[2], q.right), Math.max(g.box[3], q.bottom)] : [q.left, q.top, q.right, q.bottom];
      // the glyphs fill about the middle 70 % of a line box: a tight box, so two stacked lines do not "touch" by their line-height
      const [it, ib] = ink(p, s, q);
      const v = [Math.max(q.left, c.l), Math.max(it, c.t), Math.min(q.right, c.r), Math.min(ib, c.b)];
      if (v[2] - v[0] >= 2 && v[3] - v[1] >= 2) { v.push(p); g.vis.push(v); }
      // CLIPPED: a parent cuts the line (only parents that clip on that axis; a reveal mask fully shut = not shown yet)
      if (c.el && !cap) {
        const cw = c.r - c.l, ch = c.b - c.t;
        if (cw > 4 && ch > 4) {
          const cutL = c.l - q.left, cutR = q.right - c.r, vin = Math.min(q.bottom, c.b) - Math.max(q.top, c.t);
          let px = 0, edge = "";
          if (c.hx && vin > 0.5 * q.height && Math.max(cutL, cutR) > 6) { px = Math.max(cutL, cutR); edge = (cutL > 6 && cutR > 6) ? "left+right" : cutL > cutR ? "left" : "right"; }
          const cutT = c.t - q.top, cutB = q.bottom - c.b;
          if (!edge && c.hy && ch < 2.5 * q.height && Math.max(cutT, cutB) > 0.2 * q.height && vin > 0.25 * q.height) { px = Math.max(cutT, cutB); edge = cutT > cutB ? "top" : "bottom"; }
          if (edge && (!g.cut || px > g.cut.px)) g.cut = {px: Math.round(px), edge, by: c.el.id || (typeof c.el.className === "string" ? c.el.className.split(" ")[0] : c.el.tagName)};
        }
      }
    }
  }
  // --- cards: filled boxes (a colour, a gradient or an image background) smaller than 60 % of the frame
  const FR = innerWidth * innerHeight;
  for (const el of document.querySelectorAll("section.clip *")) {
    if (el.closest(SKIP) || el.closest("svg") && el.tagName.toLowerCase() !== "svg") continue;
    if (DECO.test(el.id || "")) continue;
    const sec = el.closest("section.clip");
    if (sec && sec.closest("#swin")) continue;
    const cs = getComputedStyle(el);
    if (!filled(cs)) continue;
    const q = el.getBoundingClientRect();
    let nest = false;                       // a sheen / inner panel (>= 25 % of its card) belongs to that card; a small mark inside stays
    for (let n = el.parentElement; n && n !== sec; n = n.parentElement) if (filled(getComputedStyle(n))) {
      const pq = n.getBoundingClientRect(); nest = q.width * q.height >= 0.25 * pq.width * pq.height; break; }
    if (nest) continue;
    if (q.width < 6 || q.height < 3 || q.width * q.height > 0.6 * FR) continue;
    const o = chain(el);
    if (o < 0.5 || under(el)) continue;
    const c = clipOf(el);
    const v = [Math.max(q.left, c.l), Math.max(q.top, c.t), Math.min(q.right, c.r), Math.min(q.bottom, c.b)];
    if (v[2] - v[0] < 4 || v[3] - v[1] < 3) continue;
    cards.push({key: keyOf(el, "c:"), el, v, raw: rr(q), o, kind: persist(el) ? "pill" : "card", sec: sec ? sec.id : "",
                id: el.id || ((el.closest("[id]") || {}).id || "") + " ." + (typeof el.className === "string" ? el.className.split(" ")[0] : el.tagName.toLowerCase())});
  }
  // --- the speaker window (a card layout): its clip on screen
  let spk = null;
  const sw = document.getElementById("swin");
  if (spkOn && sw) {
    const m = /inset\(\s*([-\d.]+)px\s+([-\d.]+)px\s+([-\d.]+)px\s+([-\d.]+)px/.exec(getComputedStyle(sw).clipPath || "");
    if (m) { const sr = sw.getBoundingClientRect(), [ct, cr, cb, cl] = m.slice(1, 5).map(parseFloat);
      if (ct + cb > 20 || cl + cr > 20) spk = [sr.left + cl, sr.top + ct, sr.right - cr, sr.bottom - cb]; }
  }
  // --- pairs
  const area = (a) => Math.max(0, a[2] - a[0]) * Math.max(0, a[3] - a[1]);
  const inter = (a, b) => [Math.max(a[0], b[0]), Math.max(a[1], b[1]), Math.min(a[2], b[2]), Math.min(a[3], b[3])];
  const related = (a, b) => a === b || a.contains(b) || b.contains(a);
  const pairs = [];
  const G = [...groups.values()];
  for (let i = 0; i < G.length; i++) for (let j = i + 1; j < G.length; j++) {
    const A = G[i], B = G[j];
    if (A.pass || B.pass || related(A.el, B.el)) continue;
    if (A.kind === "caption" && B.kind === "caption") continue;
    let best = 0, bh = 0;
    for (const a of A.vis) for (const b of B.vis) {
      if (related(a[4], b[4])) continue;
      const x = inter(a, b), w = x[2] - x[0], h = x[3] - x[1];
      if (w < 6 || h < 6) continue;
      const share = (w * h) / Math.max(1, Math.min(area(a), area(b)));
      if (share > best) { best = share; bh = h; }
    }
    if (best >= 0.05) pairs.push({a: A.key, b: B.key, kind: "text", pct: Math.round(100 * best)});
  }
  for (const g of G) {
    if (g.pass) continue;
    for (const c of cards) {
      if (related(g.el, c.el)) continue;
      if (g.kind === "pill" && c.kind === "pill") continue;
      let best = 0, inside = 1, cin = 1, tot = 0;
      for (const a of g.vis) {
        if (related(a[4], c.el)) { tot = -1; break; }
        const x = inter(a, c.v), w = x[2] - x[0], h = x[3] - x[1];
        const ar_ = area(a);
        tot += ar_;
        if (w < 4 || h < 4) { inside = Math.min(inside, 0); continue; }
        best = Math.max(best, (w * h) / Math.max(1, Math.min(ar_, area(c.v))));
        inside = Math.min(inside, (w * h) / Math.max(1, ar_));
        cin = Math.min(cin, (w * h) / Math.max(1, area(c.v)));
      }
      if (tot < 0 || best < 0.08) continue;
      const pill = g.kind === "pill" || c.kind === "pill";
      // a text sitting wholly on a card that is not its parent is layering (a label placed over a panel): only a text ACROSS
      // the card's edge, or a card under part of a caption / the pill, is a collision. A bar wholly inside the text = its own underline.
      if (!pill && g.kind !== "caption" && (inside >= 0.75 || cin >= 0.9)) continue;
      // a badge on a card's edge (a tab label in its own chip) is a design idiom, not text spilling over the border
      if (!pill && g.kind === "text" && g.chip && !related(g.chip, c.el)) continue;
      if (g.kind === "caption" && inside >= 0.9 && area(c.v) > 4 * g.vis.reduce((s, a) => s + area(a), 0)) continue;   // a caption over a big panel
      pairs.push({a: g.key, b: c.key, kind: pill ? "pill" : g.kind === "caption" ? "caption-card" : "card", pct: Math.round(100 * best)});
    }
    if (spk && g.kind !== "caption") {
      let tot = 0, ins = 0;
      for (const a of g.vis) { tot += area(a); ins += area(inter(a, spk)) * (inter(a, spk)[2] > inter(a, spk)[0] && inter(a, spk)[3] > inter(a, spk)[1] ? 1 : 0); }
      const sh = tot ? ins / tot : 0;
      if (sh >= 0.08 && sh <= 0.9) pairs.push({a: g.key, b: "speaker", kind: "speaker", pct: Math.round(100 * sh)});
    }
  }
  const out = {};
  for (const g of G) out[g.key] = {kind: g.kind, id: g.id, sec: g.sec, txt: g.txt.slice(0, 40), o: Math.round(g.o * 100) / 100, h: Math.round(g.h),
    box: g.box ? g.box.map(Math.round) : null, cut: g.cut, pass: g.pass, logo: g.logo, sig: g.sig, n: g.txt.split(" ").filter(Boolean).length};
  const cs_ = {};
  for (const c of cards) cs_[c.key] = {id: c.id, box: c.raw, o: Math.round(c.o * 100) / 100, kind: c.kind, sec: c.sec};
  // patch 132: where the speaker's video frame is on the page (punch / drift / window scale), for text burned into the footage
  const sf = spkOn ? document.getElementById("sfit") : null, sfr = sf ? sf.getBoundingClientRect() : null;
  return {g: out, c: cs_, pairs, spk: spk ? spk.map(Math.round) : null,
          sfit: sfr && sfr.width > 50 ? [sfr.left, sfr.top, sfr.right, sfr.bottom].map(Math.round) : null};
}
"""

LIMITS = {"calm": 2, "balanced": 3, "motion": 4}   # CROWDED: message blocks on screen at once, per pace (counted since patch 120)
MIN_BLOCK_H = 44          # px line height: smaller text is decoration (read_check MIN_H)
MOVE_PX_S = 60            # px/s: slower drifts count as still (read_check)
HOLD = {"overlap": 0.4, "crowded": 0.5, "clipped": 0.3}


def persistent_beats(plan, D):
    """The rule-5 name pill and other layers that stay to the end: beats of type lowerthird, or long (>= 40 % of the reel and
    >= 15 s) beats that run to the end. Their texts are 'pill': not counted as blocks, anything over them is an OVERLAP."""
    out = []
    for b in plan.get("beats", []):
        try:
            t, d = float(b["t"]), float(b.get("dur", 0))
        except (KeyError, TypeError, ValueError):
            continue
        if b.get("type") == "lowerthird" or b.get("persist") or (d >= 15 and d >= 0.4 * D and t + d >= D - 1.0):
            out.append(b.get("_bid") or b.get("bid"))
    return [x for x in out if x]


def _moved(prev, cur, step):
    if not prev or not cur:
        return True
    cx = ((cur[0] + cur[2]) - (prev[0] + prev[2])) / 2
    cy = ((cur[1] + cur[3]) - (prev[1] + prev[3])) / 2
    a0 = max(1, (prev[2] - prev[0]) * (prev[3] - prev[1]))
    a1 = (cur[2] - cur[0]) * (cur[3] - cur[1])
    return (cx * cx + cy * cy) ** 0.5 / step > MOVE_PX_S or abs(a1 - a0) / a0 > 0.04


def collapse(rows, info, names, step):
    """Word-by-word custom text (one id per word) gives one row per word: rows of the same kind against the same other thing,
    from the same beat and touching in time, become one row with the words joined."""
    out = []
    for r in sorted(rows, key=lambda r: (r["kind"], r.get("what", ""), r.get("b", ""), r["t"])):
        if "a" not in r:
            out.append({**r, "_sec": None})
            continue
        sec = r["a"].split(":")[0]
        for o in out[-6:]:
            if (o["kind"] == r["kind"] and o.get("what") == r.get("what") and o.get("b") == r.get("b") and o["_sec"] == sec
                    and r["kind"] in ("OVERLAP", "CROSSING", "CLIPPED", "BURNED") and r["t"] <= o["t1"] + 2 * step):
                o["t1"] = max(o["t1"], r["t1"])
                o["pct"] = max(o.get("pct", 0), r.get("pct", 0))
                if r.get("px", 0) > o.get("px", 0):
                    o["px"] = r["px"]
                if r.get("edge") and r.get("edge") != o.get("edge"):
                    o["edge"] = "left+right" if {"left", "right"} <= set((o.get("edge", "") + "+" + r["edge"]).split("+")) else r["edge"]
                if r.get("ta") and r["ta"] not in o.get("ta", ""):
                    o["ta"] = (o.get("ta", "") + " " + r["ta"]).strip()
                o["words"] = o.get("words", 1) + 1
                break
        else:
            out.append({**r, "_sec": sec})
    for o in out:
        o.pop("_sec", None)
        if o.get("words", 1) > 1 and o["kind"] != "CROWDED" and ":" in o["a"]:
            o["a"] = o["a"].split(":")[0] + ":" + o["a"].split(":")[-1].rsplit("-", 1)[0] + "-*"
        o.pop("words", None) if o["kind"] != "CROWDED" else None
    return out


def blocks(blk):
    """Still text elements -> message blocks as the eye groups them: a series of >= 3 alike labels (same class, size and parent:
    chart values, tracker steps) is one block; a number and its unit on one line, or the lines of one title stacked tight
    (gap < 0.45 line), are one block."""
    from collections import defaultdict
    ser = defaultdict(list)
    for g in blk:
        ser[g.get("sig") or id(g)].append(g)
    items = []
    for gs in ser.values():
        if len(gs) >= 3 and gs[0].get("sig"):
            bx = [min(g["box"][0] for g in gs), min(g["box"][1] for g in gs), max(g["box"][2] for g in gs), max(g["box"][3] for g in gs)]
            items.append({"box": bx, "txt": " / ".join(g["txt"] for g in gs), "h": max(g["h"] for g in gs), "n": sum(g["n"] for g in gs)})
        else:
            items += [{"box": list(g["box"]), "txt": g["txt"], "h": g["h"], "n": g["n"]} for g in gs]
    merged = []
    for g in sorted(items, key=lambda x: (x["box"][1], x["box"][0])):
        for m in merged:
            b0, b1 = m["box"], g["box"]
            vo = min(b0[3], b1[3]) - max(b0[1], b1[1])
            ho = min(b0[2], b1[2]) - max(b0[0], b1[0])
            gap_x = max(b1[0] - b0[2], b0[0] - b1[2])
            gap_y = max(b1[1] - b0[3], b0[1] - b1[3])
            hh = max(g["h"], m["h"])
            same_line = vo >= 0.5 * min(b0[3] - b0[1], b1[3] - b1[1]) and gap_x <= 0.6 * hh
            stacked = ho >= 0.5 * min(b0[2] - b0[0], b1[2] - b1[0]) and gap_y <= 0.45 * hh
            if same_line or stacked:
                m["box"] = [min(b0[0], b1[0]), min(b0[1], b1[1]), max(b0[2], b1[2]), max(b0[3], b1[3])]
                m["txt"] += " " + g["txt"]
                m["n"] += g["n"]
                m["h"] = hh
                break
        else:
            merged.append(dict(g))
    return merged


class Result(list):
    stats = {}


def _save(P, res, err):
    try:
        rep = {"ran_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "ran": err is None, "reason": err,
               "stats": getattr(res, "stats", {}), "rows": list(res or [])}
        with open(os.path.join(P["build"], "overlap_report.json"), "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=1)
    except OSError:
        pass


def run(project, step=0.2, pace=None):
    P = proj_paths(project)
    res, err = _run(P, step, pace)
    if os.path.isdir(P["build"]):
        _save(P, res, err)
    return res, err


def _bid_map(html):
    """Section ids in the page are b00, b01 ... in plan order: map them back to the plan's beat ids for the report."""
    import re
    return re.findall(r'<section id="(b\d+)" class="clip', html)


def _run(P, step, pace):
    idx = os.path.join(P["build"], "hf", "index.html")
    if not os.path.exists(idx):
        return None, "no built page (05_build/hf/index.html): build first"
    rp = os.path.join(P["build"], "plan_resolved.json")
    plan = load(rp) if os.path.exists(rp) else {}
    beats = plan.get("beats", [])
    cj = os.path.join(P["build"], "cuts.json")
    cdur = float((load(cj) if os.path.exists(cj) else {}).get("duration", 0))
    D = max([float(b["t"]) + float(b.get("dur", 0)) for b in beats if "t" in b] + [cdur + float(plan.get("outro_hold", 0) or 0), 0])
    if D <= 0:
        return None, "no duration (cuts.json / plan_resolved.json)"
    if not pace:
        pace = plan.get("pace")
        if not pace:
            sj = os.path.join(P["plan"], "style.json")
            pace = (load(sj).get("pace") if os.path.exists(sj) else None)
    pace = pace if pace in LIMITS else "balanced"
    limit = LIMITS[pace]
    with open(idx, encoding="utf-8") as f:
        sids = set(_bid_map(f.read()))
    names = {}
    for k, b in enumerate(beats):           # section bNN = beat NN of the plan -> the plan's own id ("S6", "s12") for the report
        sid = f"b{k:02d}"
        if sid in sids:
            b["_bid"] = sid
            if b.get("id"):
                names[sid] = str(b["id"])
    persist = persistent_beats(beats and {"beats": beats} or plan, D)
    try:
        from playwright.sync_api import sync_playwright
        import safe_check
    except Exception:
        return None, "playwright is not installed"
    st = {"moments": 0, "pace": pace, "crowded_limit": limit, "persistent": [names.get(x, x) for x in persist], "max_blocks": 0}
    burned = None
    try:      # patch 132: text burned into the footage (burned_text.py -> 02_analysis/burned.json), mapped to cut time
        import burned_text
        burned = burned_text.load_cut(P)
    except Exception:  # noqa: BLE001
        burned = None
    covered = []
    if burned:
        st["burned_bands"] = len(burned["bands"])
        try:      # full scenes cover the speaker (05_build/boundaries.json, patch 125): his burned text is not on screen there
            bj = load(os.path.join(P["build"], "boundaries.json"))
            covered = list(zip([float(x) for x in bj.get("starts") or []], [float(x) for x in bj.get("ends") or []]))
        except Exception:  # noqa: BLE001
            covered = []
    prev_box = {}      # key -> box at the previous sample
    info = {}          # key -> last seen info (id, txt, kind)
    runs = {}          # row key -> {"kind", "t", "t1", "n", ...}
    done = []

    def bump(rk, t, row):
        r = runs.get(rk)
        if r and t - r["t1"] <= step * 1.6:
            r["t1"], r["n"] = t, r["n"] + 1
            if row.get("pct", 0) > r.get("pct", 0):
                r["pct"] = row["pct"]
            for k in ("px", "count", "blocks", "words"):
                if k in row and row[k] > r.get(k, -1):
                    r[k] = row[k]
                    if k == "count":
                        r["blocks"] = row["blocks"]
        else:
            if r:
                done.append(r)
            runs[rk] = {"t": t, "t1": t, "n": 1, **row}

    def label(k, g=None):
        g = g or info.get(k) or {}
        sid = g.get("sec") or ""
        who = names.get(sid, sid)
        i = g.get("id") or ""
        return f"{who}:{i}" if who and i and i != sid else (i or who or k)

    try:
        exe = safe_check.find_chrome()
        with sync_playwright() as pw:
            br = pw.chromium.launch(headless=True, args=["--no-sandbox"], **({"executable_path": exe} if exe else {}))
            pg = br.new_page(viewport={"width": W, "height": H})
            pg.add_init_script("window.__timelines = window.__timelines || {};")
            pg.goto("file://" + os.path.abspath(idx))
            pg.wait_for_timeout(1500)
            t = 0.0
            while t < D - 0.05:
                st["moments"] += 1
                res = pg.evaluate(JS, [t, persist])
                if res.get("error"):
                    br.close()
                    return None, res["error"]
                G, C = res["g"], res["c"]
                still = {}
                for k, g in list(G.items()) + list(C.items()):
                    still[k] = (not _moved(prev_box.get(k), g.get("box"), step)) and g.get("o", 0) >= 0.85
                still["speaker"] = True
                if "cap" in G:      # a caption line is read as long as it shows (kinetic words keep changing its box)
                    still["cap"] = G["cap"].get("o", 0) >= 0.85
                for k, g in G.items():
                    info[k] = {**g}
                for k, c in C.items():
                    info[k] = {"id": c["id"], "kind": c["kind"], "txt": "", "sec": c.get("sec", "")}
                # OVERLAP / CROSSING
                for p in res["pairs"]:
                    a, b = p["a"], p["b"]
                    A = G.get(a) or {}
                    tag = p["kind"]
                    landed = still.get(a) and still.get(b)
                    if not landed:
                        if tag in ("text", "caption-card") or (tag == "text" and A.get("kind") == "caption"):
                            if G.get(a, {}).get("o", 0) >= 0.6 and (b not in G or G[b].get("o", 0) >= 0.6):
                                bump(("CROSSING", a, b), t, {"kind": "CROSSING", "what": tag, "a": label(a), "b": label(b),
                                                             "ta": A.get("txt", ""), "tb": (G.get(b) or {}).get("txt", ""), "pct": p["pct"]})
                        continue
                    if tag == "text" and "pill" in (A.get("kind"), (G.get(b) or {}).get("kind")):
                        tag = "pill"
                        if A.get("kind") == "pill":
                            a, b = b, a
                    elif tag == "pill" and A.get("kind") == "pill":
                        a, b = b, a
                    if tag == "text" and "caption" in (A.get("kind"), (G.get(b) or {}).get("kind")):
                        tag = "caption"
                        if A.get("kind") == "caption":
                            a, b = b, a
                    tb = (G.get(b) or {}).get("txt", "") if b in G else ""
                    bump(("OVERLAP", a, b), t, {"kind": "OVERLAP", "what": tag, "a": label(a), "b": "speaker window" if b == "speaker" else label(b),
                                                "ta": (G.get(a) or {}).get("txt", ""), "tb": tb, "pct": p["pct"]})
                # CLIPPED
                for k, g in G.items():
                    if g.get("cut") and still.get(k) and g["kind"] != "caption":
                        c = g["cut"]
                        bump(("CLIPPED", k), t, {"kind": "CLIPPED", "a": label(k, g), "ta": g["txt"], "edge": c["edge"], "px": c["px"], "by": c["by"]})
                # ON BURNED TEXT (patch 132, a note): a landed text over text already printed in the footage at this moment
                if burned and res.get("sfit") and not any(a_ <= t < b_ for a_, b_ in covered):
                    near = [bx for tt, bxs in burned["rows"] if abs(tt - t) <= burned["step"] / 2 + 0.01 for bx in bxs]
                    if near:
                        fx0, fy0, fx1, fy1 = res["sfit"]
                        sx, sy = (fx1 - fx0) / W, (fy1 - fy0) / H
                        boxes = [[fx0 + b_[0] * sx, fy0 + b_[1] * sy, fx0 + b_[2] * sx, fy0 + b_[3] * sy] for b_ in near]
                        if res.get("spk"):
                            w_ = res["spk"]
                            boxes = [[max(b_[0], w_[0]), max(b_[1], w_[1]), min(b_[2], w_[2]), min(b_[3], w_[3])] for b_ in boxes]
                        for k, g in G.items():
                            bx = g.get("box")
                            if not bx or not still.get(k) or g.get("pass"):
                                continue
                            ar_ = max(1, (bx[2] - bx[0]) * (bx[3] - bx[1]))
                            ov = 0
                            for b_ in boxes:
                                ix = [max(bx[0], b_[0]), max(bx[1], b_[1]), min(bx[2], b_[2]), min(bx[3], b_[3])]
                                ia = max(0, ix[2] - ix[0]) * max(0, ix[3] - ix[1])
                                if not ia:
                                    continue
                                # a plate / card over the old text (Client G v2: a fixed plate over the burned line) hides it
                                if any(c.get("o", 0) >= 0.85 and c.get("box") and max(0, min(ix[2], c["box"][2]) - max(ix[0], c["box"][0]))
                                       * max(0, min(ix[3], c["box"][3]) - max(ix[1], c["box"][1])) >= 0.8 * ia for c in C.values()):
                                    continue
                                ov = max(ov, ia)
                            if ov / ar_ >= 0.15:
                                bump(("BURNED", k), t, {"kind": "BURNED", "a": label(k, g), "ta": g.get("txt", ""), "pct": int(100 * ov / ar_)})
                # CROWDED: message blocks (still, readable size, not caption / pill / logo / pass); one line = one block
                blk = [g for k, g in G.items() if still.get(k) and g["kind"] == "text" and not g["pass"] and not g["logo"]
                       and g["h"] >= MIN_BLOCK_H and g.get("box")]
                merged = blocks(blk)
                st["max_blocks"] = max(st["max_blocks"], len(merged))
                if len(merged) > limit:
                    capw = sum(g["n"] for g in G.values() if g["kind"] == "caption" and g["o"] >= 0.85)
                    bump(("CROWDED",), t, {"kind": "CROWDED", "count": len(merged), "limit": limit,
                                           "words": sum(m["n"] for m in merged) + capw,
                                           "blocks": [m["txt"][:24] for m in sorted(merged, key=lambda m: (m["box"][1], -m["box"][2]))]})
                prev_box = {k: g.get("box") for k, g in list(G.items()) + list(C.items())}
                t = round(t + step, 4)
            br.close()
    except Exception as e:  # noqa: BLE001  never block the pipeline
        return None, f"{str(e).splitlines()[0][:160] if str(e) else type(e).__name__}"
    done += list(runs.values())
    keep = []
    for r in done:
        r["t"], r["t1"] = round(r["t"], 2), round(r["t1"], 2)
        dur = r["n"] * step
        if r["kind"] == "OVERLAP" and dur < HOLD["overlap"]:
            continue
        if r["kind"] == "CROWDED" and dur < HOLD["crowded"]:
            continue
        if r["kind"] == "CLIPPED" and dur < HOLD["clipped"]:
            continue
        if r["kind"] == "BURNED" and dur < HOLD["overlap"]:
            continue
        keep.append(r)
    keep = collapse(keep, info, names, step)
    # a pair that is a real OVERLAP somewhere is not repeated as CROSSING
    over = {(r["a"], r["b"]) for r in keep if r["kind"] == "OVERLAP"}
    keep = [r for r in keep if not (r["kind"] == "CROSSING" and ((r["a"], r["b"]) in over or (r["b"], r["a"]) in over))]
    out = Result(sorted(keep, key=lambda r: (r["t"], r["kind"])))
    st["rows"] = {k: sum(1 for r in keep if r["kind"] == k) for k in ("OVERLAP", "CLIPPED", "CROWDED", "CROSSING", "BURNED")}
    out.stats = st
    return out, None


WHAT = {"text": "text over text", "caption": "text over the caption", "card": "text across a card edge",
        "caption-card": "caption over a card", "speaker": "text across the speaker window edge", "pill": "over the name pill"}


def report(rows, err):
    if err:
        return [f"! OVERLAP CHECK DID NOT RUN: {err}"]
    st = getattr(rows, "stats", {}) or {}
    head = (f"{st.get('moments', 0)} moments checked, pace {st.get('pace')} (CROWDED above {st.get('crowded_limit')} blocks; "
            f"most at once {st.get('max_blocks', 0)})" + (f"; persistent layers {', '.join(st['persistent'])}" if st.get("persistent") else ""))
    if not rows:
        return [f"overlap: OK (no collisions, nothing clipped, never crowded: {head})"]
    out = [f"# overlap (OVERLAP / CLIPPED / CROWDED count since patch 120, CROSSING is a note): {head}"]

    def span(r):
        s = f"{r['t']:6.2f}s" + (f"-{r['t1']:.2f}s" if r["t1"] > r["t"] else "")
        return f"{s:16s}"

    def q(s):
        return f"«{s[:24]}»" if s else ""
    groups = [
        ("OVERLAP", "! OVERLAP: {n} collision(s) between landed things (Ziad: «فوق بعض»): move one, hide the captions under a beat "
                    "that writes its own words (\"captions\": false), keep the pill band free, or data-overlap-ok if it is meant to sit there",
         lambda r: f"  {span(r)} {WHAT.get(r['what'], r['what'])} {r['pct']}%  [{r['a']}] {q(r['ta'])}  x  [{r['b']}] {q(r['tb'])}"),
        ("CLIPPED", "! CLIPPED: {n} text(s) cut by their box (Client G v2 hook «مقصوص يمين وشمال»): split the line, make the box fit "
                    "the text, or a smaller size",
         lambda r: f"  {span(r)} cut {r['edge']} {r['px']}px by [{r['by']}]  [{r['a']}] {q(r['ta'])}"),
        ("CROWDED", "! CROWDED: {n} moment(s) with more message blocks than the pace allows (Ziad: «المشهد زحمه»): fewer blocks at "
                    "once, let one leave before the next lands",
         lambda r: f"  {span(r)} {r['count']} blocks (limit {r['limit']}), {r['words']} words: " + " | ".join(r["blocks"][:7])),
        ("CROSSING", "! CROSSING (P2): {n} pile-up(s) while texts enter / exit: let the old text leave its slot before the new one lands",
         lambda r: f"  {span(r)} {WHAT.get(r['what'], r['what'])} {r['pct']}%  [{r['a']}] {q(r['ta'])}  x  [{r['b']}] {q(r['tb'])}"),
        ("BURNED", "! ON BURNED TEXT (note, patch 132): {n} text(s) landed on text printed in the footage (02_analysis/burned.json): move "
                   "it off the band, or put a plate over the old text",
         lambda r: f"  {span(r)} {r['pct']}% of [{r['a']}] {q(r['ta'])} on burned text"),
    ]
    for kind, h, fmt in groups:
        rs = [r for r in rows if r["kind"] == kind]
        if not rs:
            continue
        out.append(h.format(n=len(rs)))
        lim = 8 if kind == "CROSSING" else 20
        out += [fmt(r) for r in rs[:lim]]
        if len(rs) > lim:
            out.append(f"  ... {len(rs) - lim} more in 05_build/overlap_report.json")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--step", type=float, default=0.2)
    ap.add_argument("--pace", choices=sorted(LIMITS))
    a = ap.parse_args()
    print("\n".join(report(*run(a.project, a.step, a.pace))))


if __name__ == "__main__":
    main()
