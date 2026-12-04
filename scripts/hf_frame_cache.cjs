// Patch 165: frame cache for HyperFrames renders (loaded by the vendored engine through LOCANDA_FRAME_CACHE_JS, see hf_patch.py).
//
// Every captured frame gets a key = sha1 of what the page shows at that moment: the visible DOM (tags, attributes incl. the
// inline styles GSAP writes, text), the stylesheets (by hash), every asset file (by content hash, from the map render.py writes)
// and, for the speaker video, the ORIGINAL source frame (talk_cut frame -> take -> source frame), so a trim that shifts the rest
// of the reel still finds the same frames. A key seen before = the stored JPEG is used and Chrome takes no screenshot.
// The key is made right after the seek, before the video frames are injected (injecting = reading + decoding a JPEG per video,
// ~100 ms): a hit skips the injection and the screenshot, and the injector re-injects at the next captured frame.
// Anything the key cannot describe (a visible <canvas> / <iframe>) = no cache for that frame (captured as usual). Same capture size / format / JPEG quality only (part of the key).
"use strict";
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");

const DIR = process.env.LOCANDA_FRAME_CACHE;
let MAP = {};
try {
  if (process.env.LOCANDA_FC_MAP) MAP = JSON.parse(fs.readFileSync(process.env.LOCANDA_FC_MAP, "utf8"));
} catch (e) {
  console.log("[locanda-cache] map unreadable, cache off: " + e.message);
}
const OFF = !DIR || !MAP.page;
const SALT = "lfc9|" + (MAP.salt || "") + "|";
const stats = { hit: 0, miss: 0, skip: 0, keyMs: 0, readMs: 0 };
let reported = false;
function report() {
  if (reported) return;
  reported = true;
  const n = stats.hit + stats.miss + stats.skip;
  if (!n) return;
  console.log(`[locanda-cache] frames reused ${stats.hit} / captured ${stats.miss} / not cacheable ${stats.skip} (of ${n}); ` +
    `key ${Math.round(stats.keyMs / Math.max(1, n))} ms/frame`);
  try {
    if (process.env.LOCANDA_FC_STATS) fs.writeFileSync(process.env.LOCANDA_FC_STATS, JSON.stringify({ ...stats, frames: n }));
  } catch { /* stats are a convenience */ }
}
process.on("exit", report);

// Runs in the page (puppeteer serializes it), right after the seek and BEFORE the video frames are injected.
// `active` = {video element id: extracted frame index} for this moment (from the engine's frame lookup).
// Returns null when the frame cannot be described safely.
function serializeFrame(active) {
  active = active || {};
  const M = window.__lcMap || { assets: {}, videos: {}, jitter: [], fps: 30 };
  const A = M.assets || {};
  const V = M.videos || {};
  const hash = (t) => {
    let h1 = 0x811c9dc5, h2 = 0x01000193;
    for (let i = 0; i < t.length; i++) {
      const c = t.charCodeAt(i);
      h1 = Math.imul(h1 ^ c, 16777619);
      h2 = Math.imul(h2 + c, 2246822519) ^ (h2 >>> 13);
    }
    return t.length.toString(36) + ":" + (h1 >>> 0).toString(36) + ":" + (h2 >>> 0).toString(36);
  };
  // The style sheets, split once per page: rules whose selector names an #id belong to that id (emitted where the element is,
  // so a per-beat rule only touches that beat's frames); all other rules make one hash for the whole page. Rebuilt when the
  // sheets change (count or total text length).
  let sig = 0;
  for (const st of document.querySelectorAll("style")) sig = sig * 31 + (st.textContent || "").length + 1;
  sig = document.styleSheets.length + ":" + sig;
  if (!window.__lcCss || window.__lcCss.sig !== sig) {
    const idRules = {};
    const generic = [];
    let siblingAll = false;
    const structural = [];
    const take = (rules) => {
      for (const r of rules) {
        if (r.cssRules && !r.selectorText) {   // @media / @supports: their own rules, under their condition
          generic.push("@" + (r.conditionText || r.name || r.type) + "{");
          take(r.cssRules);
          generic.push("}");
          continue;
        }
        const sel = r.selectorText;
        // a selector that depends on sibling order (:nth-child, + , ~ ...): hidden siblings then keep a placeholder in the key
        // + / ~ combinators: everywhere; :first-child / :nth-child ...: only among the children of a parent that has an element
        // the selector (without the position part) matches
        if (sel && /[+~]/.test(sel.replace(/\[[^\]]*\]|\([^)]*\)/g, ""))) siblingAll = true;
        else if (sel && /:nth-|:first-child|:last-child|:only-child|-of-type/.test(sel)) {
          for (const part of sel.split(",")) {
            if (!/:nth-|:first-child|:last-child|:only-child|-of-type/.test(part)) continue;
            const st = part.replace(/:(nth-[\w-]+\([^)]*\)|first-child|last-child|only-child|first-of-type|last-of-type|only-of-type)/g, "").trim();
            structural.push(st || "*");
          }
        }
        const ids = sel ? sel.match(/#[A-Za-z_][\w-]*/g) : null;
        if (ids) {
          for (const id of new Set(ids)) (idRules[id.slice(1)] = idRules[id.slice(1)] || []).push(r.cssText);
        } else generic.push(r.cssText);
      }
    };
    let ok = true;
    for (const sh of document.styleSheets) {
      try {
        take(sh.cssRules);
      } catch (e) {
        ok = false;   // a sheet we cannot read: fall back to its text
        generic.push(String(sh.href));
      }
    }
    const idSig = {};
    // the element's own id inside its rules is a name too (#b03 -> #b02 when a beat before it goes): hashed as "#@"
    for (const k of Object.keys(idRules)) {
      const own = new RegExp("#" + k.replace(/[-\\^$*+?.()|[\]{}]/g, "\\$&") + "(?![\\w-])", "g");
      idSig[k] = hash(idRules[k].map((t) => t.replace(own, "#@")).join("\n"));
    }
    const g = generic.join("\n");
    const allCss = g + "\n" + Object.values(idRules).map((x) => x.join("\n")).join("\n");
    const refs = [...new Set([...allCss.matchAll(/url\(\s*['"]?#([\w-]+)/g)].map((m) => m[1]))];
    window.__lcCss = { sig, idSig, refs, generic: hash(g) + (ok ? "" : ":x"), siblingAll, structural: [...new Set(structural)] };
  }
  const css = window.__lcCss;
  for (const id of Object.keys(active)) {
    if (!document.getElementById(id)) return null;   // an active video we cannot find in the page: no key
  }
  const out = ["CSS " + css.generic];
  let unsafe = null;
  const asset = (u) => {
    const k = u.replace(/^\.\//, "");
    return A[k] ? "@" + A[k] : u;   // the file by its content: its name carries the beat number (b12.mp4 -> b11.mp4)
  };
  const vfTok = (vid, idx) => {
    const src = (vid.getAttribute("src") || "").replace(/^\.\//, "");
    const m = V[src];
    if (m && Number.isFinite(idx)) {
      const ms = parseFloat(vid.getAttribute("data-media-start") || "0") || 0;
      const e = idx + Math.round(ms * (M.fps || 30));
      for (const s of m.segs) {
        if (e >= s[0] && e < s[1]) return "S:" + m.id + ":" + (s[2] + (e - s[0]));
      }
    }
    return asset(src) + "#" + idx;
  };
  const jitterSel = (M.jitter || []).join(",");
  const stripMove = (v) => v.replace(/(^|;)\s*(transform|translate)\s*:[^;]*/g, "$1");
  // what the injector itself writes on a <video> it replaced (hidden, no pointer): not part of the picture's description
  const stripInj = (v) => v.replace(/(^|;)\s*(visibility\s*:\s*hidden|pointer-events\s*:\s*none)\s*!important\s*/g, "$1");
  // walk(el, buf) appends el's description to buf; returns true when something of it can show.
  // An out-of-flow element (absolute / fixed) that is visibility:hidden with nothing visible inside, or opacity 0, paints
  // nothing and moves nothing: it is left out (so a caption line added or removed elsewhere does not change this frame).
  // SVG definitions (filters, gradients, masks, clip paths, patterns, symbols, markers) are not drawn where they sit: each one
  // goes into the key only when this frame uses it (url(#id) / href="#id" in what is drawn or in the CSS). The page keeps all
  // the motion-blur filters of the reel in one <defs>: a filter added for a moved scene no longer changes every frame.
  const REF = new Set(["filter", "linearGradient", "radialGradient", "mask", "clipPath", "pattern", "symbol", "marker"]);
  const defs = {};
  const hrefTargets = new Set();
  for (const u of document.querySelectorAll("[href^='#']")) hrefTargets.add(u.getAttribute("href").slice(1));
  for (const u of document.getElementsByTagName("use")) {
    const h = u.getAttribute("href") || u.getAttributeNS("http://www.w3.org/1999/xlink", "href") || "";
    if (h.startsWith("#")) hrefTargets.add(h.slice(1));
  }
  // does leaving a hidden element out change how its visible siblings are styled? (sibling-position CSS)
  const sens = new Map();
  const placeholder = (el) => {
    if (css.siblingAll) return true;
    if (!css.structural.length) return false;
    const p = el.parentElement;
    if (!p) return false;
    if (!sens.has(p)) {
      let v = false;
      for (const c of p.children) {
        for (const st of css.structural) {
          try {
            if (c.matches(st)) { v = true; break; }
          } catch (e) { v = true; break; }
        }
        if (v) break;
      }
      sens.set(p, v);
    }
    return sens.get(p);
  };
  const walk = (el, buf, inSvg, inDef) => {
    if (unsafe) return false;
    if (el.nodeType === 3) {
      buf.push("#" + el.data);
      return el.data.trim() !== "";
    }
    if (el.nodeType !== 1) return false;
    const tag = el.tagName;
    if (tag === "SCRIPT" || tag === "NOSCRIPT" || tag === "TEMPLATE" || tag === "STYLE" || tag === "LINK" ||
        tag === "AUDIO" || tag === "TITLE" || tag === "META") return false;   // no picture (styles: hashed above)
    if (tag === "HEAD") {
      for (let c = el.firstChild; c; c = c.nextSibling) walk(c, buf, false);
      return false;
    }
    if (tag === "IMG" && el.classList.contains("__render_frame__")) return false;   // the injector's picture: its <video> says it
    const svg = inSvg || tag === "svg" || tag === "SVG";
    if (svg && !inDef && REF.has(tag) && el.id) {
      const d = [];
      walk(el, d, true, true);
      defs[el.id] = d;
      return false;
    }
    const cs = getComputedStyle(el);
    if (cs.display === "none") {
      if (placeholder(el)) buf.push("<" + tag + " none>");
      return false;
    }
    if ((tag === "CANVAS" || tag === "IFRAME") && cs.visibility !== "hidden") {
      unsafe = tag;
      return false;
    }
    const outOfFlow = cs.position === "absolute" || cs.position === "fixed";
    if (outOfFlow && !svg && parseFloat(cs.opacity) === 0) {
      if (placeholder(el)) buf.push("<" + tag + " o0>");
      return false;
    }
    const jit = jitterSel && el.matches(jitterSel);
    let s = "<" + tag;
    for (const a of el.attributes) {
      const n = a.name;
      let v = a.value;
      if (n === "data-start" || n === "data-duration" || n === "data-end" || n.startsWith("data-hf-authored")) continue;
      if (n === "id" && !hrefTargets.has(v)) {   // SVG too, unless a <use href="#id"> points at it by name
        s += " #" + (css.idSig[v] || "-");   // the id itself is a name (renumbered when beats move); its CSS rules are the look
        continue;
      }
      if (n === "src" && tag === "VIDEO" && V[v.replace(/^\.\//, "")]) { /* the speaker: its frames are named by vf= below */ }
      else if (n === "src" || n === "href" || n === "xlink:href" || n === "poster") v = asset(v);
      else if (n === "style") {
        if (tag === "VIDEO") v = stripInj(v);
        if (jit) v = stripMove(v);
        if (v.indexOf("url(") >= 0) v = v.replace(/url\((['"]?)([^'")]+)\1\)/g, (m, q, u) => "url(" + asset(u) + ")");
      }
      if (n === "style") v = v.replace(/;(\s*;)+/g, ";").replace(/^\s*;\s*|\s+$/g, "");   // "a;;" == "a;"
      s += " " + n + "=" + v;
    }
    if (tag === "VIDEO") {
      s += Object.prototype.hasOwnProperty.call(active, el.id) ? " vf=" + vfTok(el, active[el.id]) : " vf=-";
    }
    const own = cs.visibility !== "hidden";
    const sub = [s + ">"];
    // an active video can show even under a hidden parent (the injector makes its picture visible): it always counts
    let shows = tag === "VIDEO" ? own || Object.prototype.hasOwnProperty.call(active, el.id) : own;
    // whitespace-only text between children: leading / trailing dropped, a run (around left-out hidden siblings) = one space,
    // as CSS collapses it; so a hidden caption line added or removed does not change this frame
    let pendWS = false, any = false;
    for (let c = el.firstChild; c; c = c.nextSibling) {
      if (c.nodeType === 3) {
        if (c.data.trim() === "") {
          if (any) pendWS = true;
          continue;
        }
        if (pendWS) sub.push("#_");
        pendWS = false;
        sub.push("#" + c.data);
        any = true;
        if (own) shows = true;
      } else {
        const n0 = sub.length;
        if (walk(c, sub, svg, inDef)) shows = true;
        if (sub.length > n0) {
          if (pendWS) sub.splice(n0, 0, "#_");
          pendWS = false;
          any = true;
        }
      }
    }
    sub.push("</>");
    if (!shows && outOfFlow && !svg) {
      if (placeholder(el)) buf.push("<" + tag + " h>");
      return false;
    }
    for (const x of sub) buf.push(x);
    return shows;
  };
  walk(document.documentElement, out, false, false);
  if (unsafe) return null;
  // A definition is named by its CONTENT, not its id: the page numbers its motion-blur filters in creation order (mb9 -> mb14
  // when a scene moves), so a reference url(#mb9) becomes url(#~<hash of that filter>) (nested references inside a
  // definition likewise). Definitions the CSS points at are added by id + content.
  const refRe = /url\(\s*(['"]?)#([\w-]+)\1\s*\)|href=#([\w-]+)/g;
  const dh = {};
  const defHash = (id, depth) => {
    if (dh[id] !== undefined) return dh[id];
    if (!defs[id] || depth > 8) return null;
    dh[id] = "loop";
    dh[id] = hash(defs[id].map((x) => (x.indexOf("#") >= 0 ? rep(x, depth + 1) : x)).join("\n"));
    return dh[id];
  };
  const rep = (line, depth) => line.replace(refRe, (m, q, id1, id2) => {
    const h = defHash(id1 || id2, depth);
    if (!h) return m;
    return id1 ? "url(#~" + h + ")" : "href=#~" + h;
  });
  for (let k = 0; k < out.length; k++) {
    if (out[k].indexOf("#") >= 0 && (out[k].indexOf("url(") >= 0 || out[k].indexOf("href=#") >= 0)) out[k] = rep(out[k], 0);
  }
  for (const id of [...css.refs].sort()) {
    if (defs[id]) out.push("CDEF " + id + "=" + defHash(id, 0));
  }
  const anims = document.getAnimations ? document.getAnimations() : [];
  for (const a of anims) {
    const t = a.effect && a.effect.target;
    out.push("~" + (a.animationName || a.id || "") + "@" + (t && t.id || "") + "=" + a.currentTime);
  }
  return out.join(String.fromCharCode(1));
}

// patch 185 (2026-11-24): PNG frames too (the Premiere layers are transparent ProRes: PNG with alpha). The format is part of the
// key already, so a JPEG and a PNG of the same moment never mix; the file extension follows it.
function fileFor(key, format) {
  return path.join(DIR, key.slice(0, 2), key + (format === "png" ? ".png" : ".jpg"));
}

async function lookup(session, page, options, time) {
  if (OFF) return null;
  const inj = session.onBeforeCapture;
  if (session.captureMode !== "screenshot" || (options.format && options.format !== "jpeg" && options.format !== "png") ||
      (inj && typeof inj.__lcActive !== "function")) {
    stats.skip++;   // another capture route, or a before-capture hook that is not the video injector: no cache
    return null;
  }
  const active = {};
  if (inj) {
    try {
      for (const [id, p] of inj.__lcActive(time)) active[id] = p.frameIndex;
    } catch (e) {
      stats.skip++;
      return null;
    }
  }
  const t0 = Date.now();
  let s;
  try {
    if (session.__lcPage !== page) {
      await page.evaluate((m) => { window.__lcMap = m; }, MAP.page);
      session.__lcPage = page;
    }
    s = await page.evaluate(serializeFrame, active);
  } catch (e) {
    stats.skip++;
    return null;
  }
  stats.keyMs += Date.now() - t0;
  if (process.env.LOCANDA_FC_DUMP && s != null && Math.round(time * 30) % (Number(process.env.LOCANDA_FC_DUMP_EVERY) || 150) === 0) {
    try {
      fs.mkdirSync(process.env.LOCANDA_FC_DUMP, { recursive: true });
      fs.writeFileSync(path.join(process.env.LOCANDA_FC_DUMP, "f" + String(Math.round(time * 30)).padStart(5, "0") + ".txt"),
        s.split(String.fromCharCode(1)).join(String.fromCharCode(10)));
    } catch { /* debug only */ }
  }
  if (s == null) {
    stats.skip++;
    return null;
  }
  const key = crypto.createHash("sha1")
    .update(SALT + JSON.stringify([options.width, options.height, options.format || "jpeg", options.quality, options.deviceScaleFactor || 1]) + "|")
    .update(s)
    .digest("hex");
  const f = fileFor(key, options.format);
  const t1 = Date.now();
  try {
    const b = fs.readFileSync(f);
    if (b.length > 1024) {
      stats.hit++;
      stats.readMs += Date.now() - t1;
      try { const now = new Date(); fs.utimesSync(f, now, now); } catch { /* LRU stamp only */ }
      return { buffer: b };
    }
  } catch { /* not cached */ }
  stats.miss++;
  if (options.format === "png") PNG_KEYS.add(key);   // the hook calls store(key, buffer) without the format
  return { key };
}

const PNG_KEYS = new Set();

function store(key, buffer) {
  if (OFF || !key || !buffer || buffer.length <= 1024) return;
  const png = PNG_KEYS.delete(key);
  const f = fileFor(key, png ? "png" : "jpeg");
  try {
    fs.mkdirSync(path.dirname(f), { recursive: true });
    const tmp = f + "." + process.pid + "." + Math.random().toString(36).slice(2) + ".tmp";
    fs.writeFileSync(tmp, buffer);
    fs.renameSync(tmp, f);
  } catch { /* a full disk only costs the cache */ }
}

module.exports = { lookup, store, report, serializeFrame };
