// Locanda cover kit (references/cover-photo.md): the shared machinery every client's cover style uses. A style is the client's
// own idea (<client>/cover_styles/<name>.html, or 03_plan/cover_styles/ for one reel): a fragment with its <style> and
// function build() { ... } drawing with these helpers. Never one look for every client: Ziad 2026-11-02 «عايز يكون فكرة لكل عميل و ستايل».
const C = window.COVER || {}, b = document.body, R = document.documentElement.style;
for (const [k, v] of Object.entries(C.colors || {})) R.setProperty("--" + k, v);
const EN = C.lang === "en", L = EN ? "en" : "ar", side = EN ? "left" : "right", other = EN ? "right" : "left", sgn = EN ? -1 : 1;
const esc = s => String(s == null ? "" : s).replace(/[&<>]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;"}[c]));
const strip = w => w.replace(/[.,،؟?!:«»"]/g, "");
const keys = (C.key || []).map(strip);
const marked = s => {                            // key words in the accent; a key of several words ("لا من جد!") as one phrase
  let h = esc(s);
  for (const k of (C.key || []).filter(k => k.includes(" "))) h = h.split(esc(k)).join(`<span class="k">${esc(k)}</span>`);
  return h.split(/( |<[^>]+>)/).map(w => w && !w.startsWith("<") && w !== " " && keys.includes(strip(w)) ? `<span class="k">${w}</span>` : w).join("");
};
const add = (html, css, cls) => { const e = document.createElement("div"); e.className = "abs " + (cls || ""); e.innerHTML = html || "";
  Object.assign(e.style, css || {}); b.appendChild(e); return e; };
const img = (src, css) => { const i = document.createElement("img"); i.className = "abs"; i.src = src; Object.assign(i.style, css || {}); b.appendChild(i); return i; };
// the limits every style lives in (Ziad on Client C 2026-11-02: «وشها قريب جدا و مش السيف زون»). Key text inside x 80-1000,
// y 300-1500 (the grid crop + the feed's UI); the mark / handle may go to 1680; the face at most LIM.face px wide (shoulders show)
// and the head top (hair / scarf) not above LIM.headTop. A client's cover.json "limits" may change them (Client E: a big face).
const LIM = Object.assign({face: 330, headTop: 300, x0: 80, x1: 1000, y0: 300, y1: 1500, soft: 1680}, C.limits || {});
// the speaker image with its face box {x, y, w, h} in its own pixels and its size (cw x ch): face fw px wide, centred on cx, face
// top at fy. fw is capped at LIM.face and fy pushed down so the head top stays in; window.FACE = where the face really is.
const HAIR = .42;                                // head top above the detected face box, in face heights (hair, a scarf)
const place = (p, fw, cx, fy) => { fw = Math.min(fw, LIM.face); const s = fw / p.w, fh = p.h * s;
  fy = Math.max(fy, LIM.headTop + HAIR * fh);
  window.FACE = {x: cx - fw / 2, y: fy, w: fw, h: fh, head: fy - HAIR * fh, chin: fy + fh};
  return {left: cx - (p.x + p.w / 2) * s + "px", top: fy - p.y * s + "px", width: p.cw * s + "px"}; };
const px = v => v + "px";
const bottom = el => el.offsetTop + el.offsetHeight;
// a text block kept inside the safe zone: lines no wider than maxW, the whole block shrunk until its bottom is above maxB
const fitBox = (el, maxW = LIM.x1 - LIM.x0, maxB = LIM.y1 - 24) => {   // 24 px: big digits overhang their line box fit(el, maxW);
  for (let i = 0; i < 30 && bottom(el) > maxB; i++) el.querySelectorAll(".line,.tag").forEach(ln => ln.style.fontSize = parseFloat(getComputedStyle(ln).fontSize) * .95 + "px");
  if (bottom(el) > maxB) {                    // anything else (a price tag, a flex row): scale the block from its top centre
    el.style.transformOrigin = "top center"; el.style.transform = `scale(${Math.max(.6, (maxB - el.offsetTop) / el.offsetHeight)})`; }
  return el; };
// every line no wider than max px: shrink the font until it fits (Arabic headlines vary a lot in length)
const fit = (el, max) => { for (const ln of el.querySelectorAll(".line")) { let f = parseFloat(getComputedStyle(ln).fontSize);
  while (ln.scrollWidth > max && f > 30) { f *= .96; ln.style.fontSize = f + "px"; } } };
const lines = (...xs) => xs.filter(Boolean).map(x => `<span class="line">${marked(x)}</span>`).join("");
const stage = () => {                            // the dark stage behind a cut-out: the client's bg, one soft accent light, real material
  add("", {inset: 0, background: "radial-gradient(70% 42% at 50% 36%,var(--bg1) 0%,var(--bg) 85%)"});
  if (C.bg) img(C.bg.src, {inset: 0, width: "1080px", height: "1920px", objectFit: "cover", opacity: C.bg.opacity || .45,
                           filter: C.bg.filter || "blur(6px) brightness(.55) saturate(.85)"});
  add("", {inset: 0, background: "radial-gradient(52% 30% at 50% 38%,color-mix(in srgb,var(--accent) 16%,transparent),transparent 72%)"});
};
// a real frame of the reel / the brand as the whole background (Ziad 2026-11-02: «الخلفية ممكن يكون فيها لعب اكتر»): graded into the
// client's stage so the face and the title still win. m = C.media[name]; o: dim (0-1 darkness), blur px, sat, pos, tint (0-1 of
// the client's bg colour over it), glow (0-1 accent light from below), vig (vignette strength)
const scene = (m, o = {}) => { if (!m) return stage();
  const {dim = .45, blur = 0, sat = .9, pos = m.pos || "50% 50%", tint = .35, glow = 0, vig = .7, top = 0, height = 1920} = o;
  img(m.src, {left: 0, top: px(top), width: "1080px", height: px(height), objectFit: "cover", objectPosition: pos,
    filter: `brightness(${1 - dim}) saturate(${sat}) blur(${blur}px)`, transform: blur ? "scale(1.04)" : ""});
  if (tint) add("", {left: 0, right: 0, top: px(top), height: px(height), background: "var(--bg)", opacity: tint, mixBlendMode: "multiply"});
  if (glow) add("", {left: 0, right: 0, top: px(top), height: px(height), background: `radial-gradient(60% 35% at 50% 85%,color-mix(in srgb,var(--accent) ${glow * 40}%,transparent),transparent 70%)`});
  if (vig) add("", {left: 0, right: 0, top: px(top), height: px(height), background: `radial-gradient(90% 60% at 50% 45%,transparent 40%,rgba(0,0,0,${vig}) 100%)`});
};
// a word drawn as an outline (a ghost behind the solid one, an echo of a slam): css text-stroke in the colour c
const ghost = (t, css, c = "var(--accent)", w = 3) => add(`<span class="line deco">${esc(t)}</span>`, {color: "transparent",
  WebkitTextStroke: `${w}px ${c}`, ...css}, L + " deco");
// a number with its unit stacked small beside it, like a price tag («399» + «ألف / ريال»): html for a flex row
const stackNum = (num, unit, size = 200, color = "var(--accent)") => {
  const u = String(unit || "").trim().split(/\s+/).filter(Boolean);
  return `<div style="display:flex;align-items:center;justify-content:center;gap:${size * .08}px;white-space:nowrap">`
    + `<span style="font-weight:900;font-size:${size}px;line-height:.95;color:${color};direction:ltr">${esc(num)}</span>`
    + (u.length ? `<span style="display:flex;flex-direction:column;font-weight:800;font-size:${size * .3}px;line-height:1.05">${u.map(w => `<span>${esc(w)}</span>`).join("")}</span>` : "")
    + `</div>`; };
// the speaker image fades out between y0 and y1 (page px) by its own mask, so a real background below her still shows
const fadeOut = (el, y0, y1) => { const t = parseFloat(el.style.top), m = `linear-gradient(#000 ${y0 - t}px,transparent ${y1 - t}px)`;
  el.style.webkitMaskImage = m; el.style.maskImage = m; return el; };
// a flag / emblem with a soft fade (Ziad on Client C 2026-11-02: «علم سعودية بتدريج خفيف»). Call right after the speaker's img: it
// slips in behind her. A national flag is never flipped, rotated, cut through its writing, put under a car / feet, or under text:
// its writing band (m.band = [top, bottom] as shares of the flag's height; Saudi flag: the Shahada .19-.40) sits whole ABOVE her
// head, so the style leaves room: the head top at flagRoom() px at least (the band then starts inside y 300).
const flagBand = m => m.band && m.band.length ? m.band : [.19, .40];
const flagRoom = (m = (C.media || {}).flag, w = 1080) => { if (!m) return LIM.headTop; const h = w * m.h / m.w, [b0, b1] = flagBand(m);
  return LIM.y0 + (b1 - b0) * h + 24; };
const flagWash = (m = (C.media || {}).flag, w = 1080) => { if (!m || !window.FACE) return;
  const h = w * m.h / m.w, [b0, b1] = flagBand(m), top = FACE.head - 14 - b1 * h;
  const mask = `radial-gradient(75% 52% at 50% ${(b0 + b1) / 2 * 100 + 6}%,#000 40%,rgba(0,0,0,.5) 66%,transparent 88%)`;
  const f = img(m.src, {left: px(540 - w / 2), top: px(top), width: px(w), opacity: m.opacity || .55, WebkitMaskImage: mask, maskImage: mask});
  const sp = [...b.querySelectorAll("img")].find(i => i.getAttribute("src") === (C.frame && C.frame.dark ? C.frame.src : C.cut.src));
  if (sp) b.insertBefore(f, sp);
  window.FLAG = {top: top + b0 * h, bottom: top + b1 * h}; };
const speaker = (fw, cx, fy, filter) => {        // the real frame when its room is already dark (Client E), else the cut-out on the stage
  if (C.frame && C.frame.dark) return img(C.frame.src, {...place(C.frame, fw, cx, fy), filter: filter || "contrast(1.08)"});
  stage();
  return img(C.cut.src, {...place(C.cut, fw, cx, fy), filter: (filter || "contrast(1.06)") + " drop-shadow(0 16px 26px rgba(0,0,0,.4))"});
};
const fade = (from, a = .9) => add("", {left: 0, right: 0, top: px(from), bottom: 0,
  background: `linear-gradient(rgba(0,0,0,0),color-mix(in srgb,var(--bg) ${a * 100}%,transparent) 26%,var(--bg) 42%)`});
const topfade = () => add("", {left: 0, right: 0, top: 0, height: "380px", background: "linear-gradient(var(--bg) 10%,rgba(0,0,0,0))"});
const mark = y => { if (C.mark) add(C.mark, {top: px(y)}, "mark"); };
const product = (y, w) => { if (!C.product) return 0; const h = w * C.product.h / C.product.w;
  img(C.product.src, {left: px(540 - w / 2), top: px(y), width: px(w), filter: "drop-shadow(0 26px 34px rgba(0,0,0,.6))"}); return h; };
const head = (top, size, lh, css) => { const e = add(lines(C.line1, C.line2), {[side]: "90px", [other]: "80px", top: px(top),
  textAlign: side, fontWeight: 900, fontSize: px(size), lineHeight: lh, ...(css || {})}, L); fit(e, 910); return e; };

const P = !!C.product;
// what cover.py prints and marks on the board: text outside the safe zone, text over the eyes / mouth, a head cut by the top
function audit() {
  const out = [], f = window.FACE, r = e => e.getBoundingClientRect();
  const texts = [...b.querySelectorAll("*")].filter(e => !["SCRIPT", "STYLE", "IMG"].includes(e.tagName) && getComputedStyle(e).display !== "none"
    && [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()));
  for (const e of texts) {
    // the ink, not the box: a full-width div holds a short word; a filled tag (its own background) counts as a whole
    const bgd = getComputedStyle(e).backgroundColor, filled = bgd && !/rgba\(0, 0, 0, 0\)|transparent/.test(bgd);
    let q = r(e);
    if (!filled) { const rs = [...e.childNodes].filter(n => n.nodeType === 3 && n.textContent.trim()).map(n => { const g = document.createRange(); g.selectNodeContents(n); return g.getBoundingClientRect(); });
      q = {left: Math.min(...rs.map(x => x.left)), right: Math.max(...rs.map(x => x.right)), top: Math.min(...rs.map(x => x.top)), bottom: Math.max(...rs.map(x => x.bottom)), width: 9}; }
    if (!filled) {                             // the font's content box is ~1.9 em tall (Cairo, Almarai): the letters sit in its middle ~1.2 em
      const fs = parseFloat(getComputedStyle(e).fontSize), h = q.bottom - q.top, trim = Math.max(0, (h - 1.2 * fs) / 2);
      q = {...q, top: q.top + trim, bottom: q.bottom - trim}; }
    if (e.closest(".deco")) continue;           // a decorative glyph (a quote mark in its square) is not text to read
    const t = e.textContent.trim().slice(0, 24), soft = !!e.closest(".mark");
    if (q.width < 2) continue;
    if (q.left < LIM.x0 - 4 || q.right > LIM.x1 + 4) out.push(`«${t}» outside x ${LIM.x0}-${LIM.x1} (${Math.round(q.left)}-${Math.round(q.right)})`);
    if (q.top < LIM.y0 - 4 || q.bottom > (soft ? LIM.soft : LIM.y1) + 4) out.push(`«${t}» outside y ${LIM.y0}-${soft ? LIM.soft : LIM.y1} (${Math.round(q.top)}-${Math.round(q.bottom)})`);
    if (f && q.right > f.x + .12 * f.w && q.left < f.x + .88 * f.w && q.bottom > f.y + .28 * f.h && q.top < f.y + .9 * f.h) out.push(`«${t}» over the eyes / mouth`);
  }
  if (f && f.head < LIM.headTop - 4) out.push(`head top at y ${Math.round(f.head)} (above ${LIM.headTop})`);
  const g = window.FLAG;
  if (g) { if (g.top < LIM.y0 - 4) out.push(`flag writing starts at y ${Math.round(g.top)} (above ${LIM.y0}): give it room with flagRoom()`);
    for (const e of texts) { const q = r(e); if (q.width > 2 && !e.closest(".deco") && q.bottom > g.top + 8 && q.top < g.bottom - 8) out.push(`«${e.textContent.trim().slice(0, 20)}» over the flag's writing`); } }
  return out;
}
// fit() measures text: build only once the client's fonts are in (cover.py waits for window.DONE)
Promise.all(["900 100px CA", "800 100px CL"].map(f => document.fonts.load(f).catch(() => 0))).then(() => {
  try { build(); } catch (e) { add(`<pre style="color:#f55;font:28px monospace;white-space:pre-wrap">${esc(e.stack || e)}</pre>`, {left: "40px", right: "40px", top: "200px"}); }
  if (C.grain !== false) add("", {inset: 0}, "grain");
  window.REPORT = audit();
  window.DONE = true;
});
