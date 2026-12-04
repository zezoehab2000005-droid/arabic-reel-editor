/* Locanda Reels panel for Premiere Pro (UXP).
   The engine (Python: analysis, Claude, render) runs outside Premiere on http://127.0.0.1:8765; this panel is its window inside
   Premiere plus the Premiere side of three things: send the selected clip, import a finished reel (FCP XML + captions), read the
   open sequence back so the engine learns the edits (premiere_sync.py). It also runs requests the reel page queues
   (/api/premiere/next). No Claude calls happen here.
   Patch 156, the live bridge: a job with action "op" names ONE of the commands in OPS below with JSON arguments (read the timeline,
   import, place a clip, set Motion / volume, insert a MOGRT ...). scripts/premiere_live.py sends them: Claude's hands inside the open
   Premiere. Only named commands run, never code from outside, and the engine only queues one with the token file of this PC. */
const ppro = require("premierepro");
const uxp = require("uxp");
// patch 183: the engine is NOT always on 8765 (the "Claude Accounts" switcher holds it; the app then serves on the next free port,
// patch 159). The panel finds it: the first port whose /api/ping answers {"app": "locanda-reels"}; 8791 = the test server.
const PORTS = [8765, 8766, 8767, 8768, 8769, 8770, 8771, 8772, 8773, 8774, 8775, 8776, 8778, 8779, 8780, 8791];
let API = "http://127.0.0.1:8765";
let apiFound = false;
const VERSION = "1.2.0";
const $ = (id) => document.getElementById(id);
let online = false, lastDiff = null, busy = false, lastErr = "";

async function findEngine() {
  for (const port of PORTS) {
    try {
      const r = await fetch("http://127.0.0.1:" + port + "/api/ping");
      const j = await r.json();
      if (j && j.app === "locanda-reels") { API = "http://127.0.0.1:" + port; apiFound = true; return true; }
    } catch (e) { /* nothing there */ }
  }
  apiFound = false;
  return false;
}

function log(msg) {
  const el = $("log");
  el.textContent = new Date().toLocaleTimeString() + "  " + msg + "\n" + el.textContent;
}

async function api(path, body) {
  const opt = body === undefined ? {} : {
    method: "POST", body: JSON.stringify(body),
    headers: { "Content-Type": "application/json", "X-Locanda-Panel": "1" },
  };
  const r = await fetch(API + path, opt);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || ("HTTP " + r.status));
  return j;
}

/* ---------- Premiere helpers (every call awaited: some are async in the API, await on a value is harmless) ---------- */
async function project() {
  const p = await ppro.Project.getActiveProject();
  if (!p) throw new Error("افتح بروجكت بريمير الأول");
  return p;
}
async function secs(t) { const v = await t; return v ? Number(v.seconds) : 0; }

async function readItem(it) {
  let disabled = false;
  try { disabled = !!(await it.isDisabled()); } catch (e) { /* older API: no isDisabled */ }
  return {
    name: String(await it.getName()),
    start: await secs(it.getStartTime()), end: await secs(it.getEndTime()),
    in: await secs(it.getInPoint()), out: await secs(it.getOutPoint()), disabled,
  };
}

async function readTracks(seq, video) {
  const n = await (video ? seq.getVideoTrackCount() : seq.getAudioTrackCount());
  const out = [];
  for (let i = 0; i < n; i++) {
    const tr = await (video ? seq.getVideoTrack(i) : seq.getAudioTrack(i));
    const items = await tr.getTrackItems(ppro.Constants.TrackItemType.CLIP, false);
    const list = [];
    for (const it of items || []) list.push(await readItem(it));
    out.push(list);
  }
  return out;
}

async function readTimeline() {
  const p = await project();
  const seq = await p.getActiveSequence();
  if (!seq) throw new Error("افتح سيكوانس الريل الأول");
  return { sequence: String(seq.name), video: await readTracks(seq, true), audio: await readTracks(seq, false) };
}

async function selectedPaths() {
  const p = await project();
  const seq = await p.getActiveSequence();
  if (!seq) throw new Error("افتح سيكوانس واختار كليب");
  const sel = await seq.getSelection();
  const items = await sel.getTrackItems();
  const paths = [];
  for (const it of items || []) {
    try {
      const pi = await it.getProjectItem();
      const clip = ppro.ClipProjectItem.cast(pi);
      const path = clip && await clip.getMediaFilePath();
      if (path && !paths.includes(path)) paths.push(path);
    } catch (e) { /* titles / adjustment layers have no media */ }
  }
  return paths;
}

async function importReel(job) {
  const p = await project();
  const root = await p.getRootItem();
  const ok = await p.importFiles([job.xml], true, root, false);
  if (!ok) throw new Error("بريمير رفض ملف الـ XML");
  if (job.srt) {
    try { await p.importFiles([job.srt], true, root, false); } catch (e) { log("الكابشن SRT ماتعملوش import: " + e.message); }
  }
  try {   // open the new sequence
    const seqs = await p.getSequences();
    const s = (seqs || []).filter((x) => String(x.name) === job.sequence).pop();
    if (s) await p.setActiveSequence(s);
  } catch (e) { /* the sequence is in the project panel anyway */ }
  let msg = "اتعمل import للريل: " + job.sequence;
  if (job.mogrts && job.mogrts.length) msg += `\nفيه ${job.mogrts.length} MOGRT في فولدر mogrt: اسحبهم من Essential Graphics لو عايز نص قابل للتعديل`;
  return msg;
}

/* ---------- actions ---------- */
async function run(label, fn) {
  if (busy) return;
  busy = true;
  try { const m = await fn(); if (m) log(m); } catch (e) { log("✗ " + label + ": " + (e.message || e)); }
  busy = false;
}

async function refresh() {
  try {
    const d = await api("/api/premiere/reels");
    const sel = $("client"), keep = sel.value;
    sel.innerHTML = (d.clients || []).map((c) => `<option>${esc(c)}</option>`).join("");
    if (keep) sel.value = keep;
    $("reels").innerHTML = (d.reels || []).length ? d.reels.map((r, k) =>
      `<div class="reel"><div style="min-width:0"><b>${esc(r.r)}</b><div class="sub">${esc(r.c)}</div></div>` +
      `<button data-k="${k}">افتحه هنا</button></div>`).join("") : "لسه مفيش ريل متصدّر لبريمير (من البرنامج: «بروجكت بريمير بس»).";
    $("reels").querySelectorAll("button").forEach((b) => b.onclick = () =>
      run("import", () => importReel(d.reels[+b.dataset.k])));
  } catch (e) { /* offline: the status line says so */ }
}

function esc(s) { return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }

$("send").onclick = () => run("send", async () => {
  const paths = await selectedPaths();
  if (!paths.length) throw new Error("مفيش كليب فيديو مختار على التايملاين");
  const j = await api("/api/premiere/send", { client: $("client").value, title: $("title").value, paths });
  $("title").value = "";
  return `اتبعت: ريل «${j.reel}» اتعمل وبيتحلل. كمّل من الواجهة الكاملة أو من البرنامج.`;
});

$("check").onclick = () => run("check", async () => {
  const tl = await readTimeline();
  const j = await api("/api/premiere/sync", { timeline: tl, apply: false });
  lastDiff = { tl, reel: j.reel };
  $("diff").innerHTML = `<b>${esc(j.reel)}</b><ul>${j.lines.map((l) => `<li>• ${esc(l)}</li>`).join("")}</ul>`;
  $("apply").disabled = !(j.report && (j.report.takes || (j.report.scenes || []).length));
  return "اتقرت التعديلات";
});

$("apply").onclick = () => run("apply", async () => {
  if (!lastDiff) throw new Error("دوس «شوف التعديلات» الأول");
  const tl = await readTimeline();
  const j = await api("/api/premiere/sync", { timeline: tl, apply: true });
  $("apply").disabled = true;
  return "اتطبّق على الريل: " + (j.applied || []).join("، ") + "\nاعمل بيلد من البرنامج علشان المشاهد تتعمل من جديد.";
});

$("start").onclick = async () => {
  try { await uxp.shell.openExternal("locanda://start"); log("بيشغّل المحرك..."); } catch (e) { log("✗ مقدرتش أشغّل المحرك: افتح Locanda Reels من الديسكتوب"); }
};

let fullOn = false;
$("toggle").onclick = () => {
  fullOn = !fullOn;
  $("full").style.display = fullOn ? "block" : "none";
  $("native").style.display = fullOn ? "none" : "block";
  $("toggle").textContent = fullOn ? "الأدوات" : "الواجهة الكاملة";
  const wv = $("wv");
  if (fullOn && wv.getAttribute("src") === "about:blank") {
    wv.setAttribute("src", API + "/");
    setTimeout(async () => {   // a Premiere build without webview support: open the full UI outside instead
      if (!wv.offsetHeight) { try { await uxp.shell.openExternal(API + "/"); } catch (e) { /* ignore */ } }
    }, 3000);
  }
};

/* ---------- the live bridge (patch 156): NAMED commands from scripts/premiere_live.py, never free code ----------
   Times are seconds, tracks count from 0 (v: 0 = V1). Every change is an undo step named "Locanda: ...", so Ctrl+Z takes it back. */
const LEVEL0 = 0.17782794100389228;   // Premiere's clip Level param at 0 dB (same constant as scripts/prproj.py)
const tick = (s) => ppro.TickTime.createWithSeconds(Number(s) || 0);
const has = (v) => v !== undefined && v !== null;
const norm = (p) => String(p || "").replace(/\//g, "\\").toLowerCase();

function tx(proj, label, make) {   // ONE undo step. make() returns the action(s); they are built inside the lock, as Adobe's samples do
  let ok = false, err = null;
  proj.lockedAccess(() => {
    try {
      const list = [].concat(make() || []).filter(Boolean);
      if (!list.length) { ok = true; return; }
      ok = proj.executeTransaction((ca) => { for (const a of list) ca.addAction(a); }, label || "Locanda");
    } catch (e) { err = e; }
  });
  if (err) throw err;
  return ok;
}

function locked(proj, fn) {
  let r, err = null;
  proj.lockedAccess(() => { try { r = fn(); } catch (e) { err = e; } });
  if (err) throw err;
  return r;
}

async function seqOf(proj, a) {
  if (a && (a.sequence || a.guid)) {
    for (const s of (await proj.getSequences()) || []) {
      if ((a.sequence && String(s.name) === a.sequence) || (a.guid && String(s.guid) === String(a.guid))) return s;
    }
    throw new Error("السيكوانس مش موجود: " + (a.sequence || a.guid));
  }
  const s = await proj.getActiveSequence();
  if (!s) throw new Error("افتح سيكوانس الأول");
  return s;
}

async function walk(folder, bin, out, refs) {
  for (const it of (await folder.getItems()) || []) {
    const name = String(it.name);
    const clip = ppro.ClipProjectItem.cast(it);
    if (clip) {
      let path = "", kind = "clip";
      try { kind = (await clip.getContentType()) === ppro.Constants.ContentType.MEDIA ? "clip" : "sequence"; } catch (e) { /* older API */ }
      try { path = String((await clip.getMediaFilePath()) || ""); } catch (e) { /* a sequence has no file */ }
      out.push({ name, bin, kind, path });
      refs.push({ item: it, clip });
      continue;
    }
    const f = ppro.FolderItem.cast(it);
    if (f) {
      out.push({ name, bin, kind: "bin", path: "" });
      refs.push({ item: it, folder: f });
      await walk(f, bin ? bin + "/" + name : name, out, refs);
    }
  }
}

async function allItems(proj) {
  const out = [], refs = [];
  await walk(await proj.getRootItem(), "", out, refs);
  return { out, refs };
}

async function findClip(proj, a) {   // by media path, else by name -> {item: ProjectItem, clip: ClipProjectItem}
  const { out, refs } = await allItems(proj);
  for (let i = 0; i < out.length; i++) {
    if (out[i].kind === "bin") continue;
    if (a.path ? norm(out[i].path) === norm(a.path) : out[i].name === a.name) return refs[i];
  }
  return null;
}

async function ensureBin(proj, binPath) {
  let folder = await proj.getRootItem();
  for (const part of String(binPath || "").split("/").filter(Boolean)) {
    const cur = folder;
    const find = async () => {
      for (const it of (await cur.getItems()) || []) {
        if (String(it.name) !== part) continue;
        const f = ppro.FolderItem.cast(it);
        if (f) return f;
      }
      return null;
    };
    let next = await find();
    if (!next) { tx(proj, "Locanda: bin " + part, () => cur.createBinAction(part, true)); next = await find(); }
    if (!next) throw new Error("مقدرتش أعمل البِن: " + part);
    folder = next;
  }
  return folder;
}

async function trackItems(seq, video, i) {
  const tr = await (video ? seq.getVideoTrack(i) : seq.getAudioTrack(i));
  if (!tr) throw new Error((video ? "V" : "A") + (i + 1) + " مش موجود");
  return (await tr.getTrackItems(ppro.Constants.TrackItemType.CLIP, false)) || [];
}

async function itemAt(seq, a) {   // {v | a: track, at: seconds on the timeline} or {v | a, index}
  const video = has(a.v), ti = video ? a.v : a.a;
  if (!has(ti)) throw new Error("حدد التراك: v أو a");
  const items = await trackItems(seq, video, ti);
  const lab = (video ? "V" : "A") + (ti + 1);
  if (has(a.index)) {
    if (!items[a.index]) throw new Error(lab + " مفيهوش كليب رقم " + a.index);
    return items[a.index];
  }
  for (const it of items) {
    const s = await secs(it.getStartTime()), e = await secs(it.getEndTime());
    if (a.at >= s - 0.001 && a.at < e - 0.001) return it;
  }
  throw new Error("مفيش كليب على " + lab + " عند الثانية " + a.at);
}

async function chainOf(proj, item) {   // [{c, ps: [param], match, name}]: the effects of a clip (Motion, Opacity, Volume, a MOGRT...)
  const chain = await item.getComponentChain();
  const comps = locked(proj, () => {
    const out = [];
    const n = chain.getComponentCount();
    for (let i = 0; i < n; i++) {
      const c = chain.getComponentAtIndex(i);
      const ps = [];
      const pc = c.getParamCount();
      for (let k = 0; k < pc; k++) ps.push(c.getParam(k));
      out.push({ c, ps, match: "", name: "" });
    }
    return out;
  });
  for (const x of comps) {
    try { x.match = String(await x.c.getMatchName()); } catch (e) { /* keep "" */ }
    try { x.name = String(await x.c.getDisplayName()); } catch (e) { /* keep "" */ }
  }
  comps.chain = chain;
  return comps;
}

function pick(comps, compNames, param) {
  const cw = [].concat(compNames).map((s) => String(s).toLowerCase()), pw = String(param).toLowerCase();
  for (const x of comps) {
    if (!cw.includes(x.match.toLowerCase()) && !cw.includes(x.name.toLowerCase())) continue;
    for (const p of x.ps) if (String(p.displayName || "").toLowerCase() === pw) return p;
  }
  return null;
}

function pointF(x, y) { try { return new ppro.PointF(x, y); } catch (e) { return ppro.PointF(x, y); } }
const val = (v) => (Array.isArray(v) ? pointF(Number(v[0]), Number(v[1])) : v);

function setConst(proj, p, v, label) {   // one value, no keyframes
  let tv = false;
  try { tv = !!p.isTimeVarying(); } catch (e) { /* treat as constant */ }
  if (tv) tx(proj, label, () => p.createSetTimeVaryingAction(false));
  const kf = p.createKeyframe(val(v));
  return tx(proj, label, () => p.createSetValueAction(kf, true));
}

function setKeys(proj, p, keys, base, label, ease) {   // keys [[t, value], ...]: t = seconds from the clip's first frame
  tx(proj, label, () => p.createSetTimeVaryingAction(true));
  tx(proj, label, () => keys.map(([t, v]) => {
    const kf = p.createKeyframe(val(v));
    kf.position = tick(base + Number(t));
    return p.createAddKeyframeAction(kf);
  }));
  if (ease) {
    try {
      tx(proj, label, () => keys.map(([t]) => p.createSetInterpolationAtKeyframeAction(tick(base + Number(t)), (ppro.Constants.InterpolationMode && ppro.Constants.InterpolationMode.BEZIER) !== undefined ? ppro.Constants.InterpolationMode.BEZIER : ppro.Keyframe.INTERPOLATION_MODE_BEZIER)));
    } catch (e) { /* linear keys are still right */ }
  }
}

async function itemInfo(it, media) {
  const o = await readItem(it);
  if (media) {
    try {
      const clip = ppro.ClipProjectItem.cast(await it.getProjectItem());
      o.path = clip ? String((await clip.getMediaFilePath()) || "") : "";
    } catch (e) { o.path = ""; }
  }
  return o;
}

async function readText(p, item, quiet) {   // {text, json} of a text graphic, null when the clip has no Source Text
  let prm = null;
  try { prm = pick(await chainOf(p, item), ["AE.ADBE Text", "Text"], "Source Text"); } catch (e) { prm = null; }
  if (!prm) return null;
  let v = null;
  try { v = await prm.getStartValue(); } catch (e) { v = null; }
  if (v && v.value !== undefined) v = v.value;
  if (!v) {
    try { const base = await secs(item.getInPoint()); v = await prm.getValueAtTime(tick(base + 0.05)); } catch (e) { v = null; }
    if (v && v.value !== undefined) v = v.value;
  }
  let json = null;
  try { json = ppro.TextSegments.exportToJSON(v); } catch (e) { if (!quiet) throw e; }
  if (json && typeof json !== "string") json = JSON.stringify(json);
  let text = null;
  if (json) {
    try { const m = JSON.parse(json); text = findText(m); } catch (e) { text = null; }
  }
  return { text, json };
}

function findText(o) {   // the words inside Premiere's text JSON, wherever this build keeps them (mText / text)
  if (!o || typeof o !== "object") return null;
  for (const k of ["mText", "text", "Text"]) if (typeof o[k] === "string") return o[k];
  for (const k of Object.keys(o)) { const r = findText(o[k]); if (r !== null) return r; }
  return null;
}

function withText(json, text) {   // the same JSON with new words; per-run styles stretched to the new length (first run kept)
  const o = typeof json === "string" ? JSON.parse(json) : json;
  const walk = (x) => {
    if (!x || typeof x !== "object") return false;
    for (const k of ["mText", "text", "Text"]) {
      if (typeof x[k] === "string") {
        x[k] = text;
        for (const kk of Object.keys(x)) {   // runs [[charIndex, value], ...]: drop the ones past the new end
          const pv = x[kk] && x[kk].mParamValues;
          if (Array.isArray(pv)) x[kk].mParamValues = pv.filter((r, i) => i === 0 || r[0] < text.length);
        }
        return true;
      }
    }
    for (const k of Object.keys(x)) if (walk(x[k])) return true;
    return false;
  };
  if (!walk(o)) throw new Error("مش لاقي مكان الكلام في الـ JSON");
  return JSON.stringify(o);
}

function plain(v, depth) {   // what comes back must survive JSON: host objects become their names
  depth = depth || 0;
  if (v === null || v === undefined) return null;
  const t = typeof v;
  if (t === "string" || t === "number" || t === "boolean") return v;
  if (t === "function") return "[function]";
  if (depth > 8) return "[deep]";
  if (Array.isArray(v)) return v.map((x) => plain(x, depth + 1));
  if (t === "object") {
    const o = {};
    let n = 0;
    for (const k of Object.keys(v)) { o[k] = plain(v[k], depth + 1); n++; }
    if (!n && v.constructor && v.constructor.name && v.constructor.name !== "Object") return "[" + v.constructor.name + "]";
    return o;
  }
  return String(v);
}

function names(o) {   // every property name of an object and its prototypes (for "describe")
  const s = new Set();
  for (let x = o; x && x !== Object.prototype && x !== Function.prototype; x = Object.getPrototypeOf(x)) {
    for (const k of Object.getOwnPropertyNames(x)) s.add(k);
  }
  return [...s].sort();
}

const OPS = {
  /* ---- read ---- */
  async ping() {
    const p = await ppro.Project.getActiveProject();
    if (!p) return { version: VERSION, project: null, sequence: null };
    const s = await p.getActiveSequence();
    return { version: VERSION, project: { name: String(p.name), path: String(p.path || "") },
             sequence: s ? { name: String(s.name), guid: String(s.guid), end: await secs(s.getEndTime()) } : null };
  },
  async sequences() {
    const p = await project();
    const out = [];
    for (const s of (await p.getSequences()) || []) out.push({ name: String(s.name), guid: String(s.guid), end: await secs(s.getEndTime()) });
    return out;
  },
  async timeline(a) {   // {sequence?, media?: true adds each clip's file path}
    const p = await project(), seq = await seqOf(p, a);
    const read = async (video) => {
      const n = await (video ? seq.getVideoTrackCount() : seq.getAudioTrackCount());
      const out = [];
      for (let i = 0; i < n; i++) {
        const list = [];
        for (const it of await trackItems(seq, video, i)) list.push(await itemInfo(it, a && a.media));
        out.push(list);
      }
      return out;
    };
    let playhead = null;
    try { playhead = await secs(seq.getPlayerPosition()); } catch (e) { /* not in every build */ }
    return { sequence: String(seq.name), guid: String(seq.guid), end: await secs(seq.getEndTime()), playhead, video: await read(true), audio: await read(false) };
  },
  async selection(a) {   // what Ziad selected on the timeline
    const p = await project(), seq = await seqOf(p, a);
    const out = [];
    for (const it of (await (await seq.getSelection()).getTrackItems()) || []) {
      const o = await itemInfo(it, true);
      o.video = it instanceof ppro.VideoClipTrackItem;
      try { o.track = await it.getTrackIndex(); } catch (e) { /* older API */ }
      out.push(o);
    }
    return out;
  },
  async items() { return (await allItems(await project())).out; },
  async params(a) {   // {v | a, at | index}: the clip's effects and their values (Motion, Opacity, Volume, a MOGRT's fields)
    const p = await project(), seq = await seqOf(p, a), item = await itemAt(seq, a);
    const out = [];
    for (const x of await chainOf(p, item)) {
      const ps = [];
      for (const prm of x.ps) {
        let v = null, kind = "";
        try {
          const sv = await prm.getStartValue();
          if (ppro.MogrtText && sv instanceof ppro.MogrtText) { kind = "text"; v = sv.getText(); }
          else {
            let x = sv && sv.value !== undefined ? sv.value : sv;
            if (x && typeof x === "object" && x.value !== undefined) x = x.value;
            v = x && typeof x === "object" && typeof x.x === "number" && typeof x.y === "number" ? [x.x, x.y] : plain(x);
          }
        } catch (e) { v = null; }
        let keyed = false;
        try { keyed = !!prm.isTimeVarying(); } catch (e) { /* unknown */ }
        ps.push({ name: String(prm.displayName || ""), value: v, keyed, kind });
      }
      out.push({ match: x.match, name: x.name, params: ps });
    }
    return out;
  },
  async describe(a) {   // API names only (no values): what this Premiere build really offers
    if (!a || (!a.cls && !a.inst)) return { ppro: names(ppro) };
    if (a.cls) {
      const C = ppro[a.cls];
      return { cls: a.cls, static: C ? names(C) : null, proto: C && C.prototype ? names(C.prototype) : null };
    }
    const p = await project();
    const seq = a.inst === "project" || a.inst === "root" ? null : await seqOf(p, a);
    const pickInst = async () => {
      if (a.inst === "project") return p;
      if (a.inst === "root") return await p.getRootItem();
      if (a.inst === "sequence") return seq;
      if (a.inst === "editor") return ppro.SequenceEditor.getEditor(seq);
      if (a.inst === "selection") return await seq.getSelection();
      if (a.inst === "vtrack") return await seq.getVideoTrack(a.v || 0);
      if (a.inst === "atrack") return await seq.getAudioTrack(a.a || 0);
      if (a.inst === "settings") return await seq.getSettings();
      const item = await itemAt(seq, a);
      if (a.inst === "item") return item;
      const comps = await chainOf(p, item);
      if (a.inst === "chain") return comps.chain;
      if (a.inst === "component") return comps[a.k || 0].c;
      if (a.inst === "param") return comps[a.k || 0].ps[a.n || 0];
      throw new Error("unknown inst");
    };
    return { inst: a.inst, names: names(await pickInst()) };
  },

  /* ---- project ---- */
  async open_project(a) {   // {path}: open a .prproj (it becomes the active project; an already open one just comes to the front)
    const p = await ppro.Project.open(String(a.path));
    if (!p) throw new Error("بريمير مافتحش البروجكت: " + a.path);
    return { name: String(p.name), path: String(p.path || "") };
  },
  async import_files(a) {   // {paths, bin: "Locanda/<reel>"}: files already in the project are skipped
    const p = await project();
    const bin = await ensureBin(p, a.bin || "");
    const have = (await allItems(p)).out.filter((x) => x.path).map((x) => norm(x.path));
    const need = (a.paths || []).filter((x) => !have.includes(norm(x)));
    let ok = true;
    if (need.length) ok = await p.importFiles(need, true, bin, false);
    if (!ok) throw new Error("بريمير رفض الـ import");
    return { imported: need.length, skipped: (a.paths || []).length - need.length };
  },
  async import_sequences(a) {   // {prproj, guids, open: sequence name}: sequences of another project file come into THIS project
    const p = await project();
    const ids = (a.guids || []).map((g) => ppro.Guid.fromString(String(g)));
    const before = ((await p.getSequences()) || []).map((s) => String(s.guid));
    const ok = await p.importSequences(a.prproj, ids);
    if (!ok) throw new Error("بريمير رفض يستورد السيكوانس");
    const added = [];
    for (const s of (await p.getSequences()) || []) {
      if (before.includes(String(s.guid))) continue;
      added.push({ name: String(s.name), guid: String(s.guid) });
      if (a.open !== false && (!a.open || a.open === true || String(s.name) === a.open)) {
        try { await p.setActiveSequence(s); } catch (e) { /* it is in the project panel anyway */ }
      }
    }
    return { added };
  },
  async import_ae_comps(a) {   // {aep, comps?: [names], bin}: After Effects comps as live Dynamic Link clips
    const p = await project();
    const bin = await ensureBin(p, a.bin || "");
    const ok = a.comps && a.comps.length ? await p.importAEComps(a.aep, a.comps, bin) : await p.importAllAEComps(a.aep, bin);
    if (!ok) throw new Error("بريمير رفض يستورد كومب After Effects");
    return { ok: true };
  },
  async new_sequence(a) {   // {name, media: path of an imported file}: the sequence takes that file's size and frame rate
    const p = await project();
    const found = await findClip(p, { path: a.media });
    if (!found) throw new Error("الملف مش في البروجكت: " + a.media);
    const seq = await p.createSequenceFromMedia(a.name, [found.clip]);
    if (!seq) throw new Error("بريمير ماعملش السيكوانس");
    try { await p.setActiveSequence(seq); } catch (e) { /* open it by hand */ }
    return { name: String(seq.name), guid: String(seq.guid) };
  },
  async open_sequence(a) {
    const p = await project(), seq = await seqOf(p, a);
    await p.setActiveSequence(seq);
    return { name: String(seq.name) };
  },
  async save() { const p = await project(); await p.save(); return { saved: String(p.path || "") }; },
  async save_as(a) { const p = await project(); await p.saveAs(String(a.path)); return { saved: String(a.path) }; },   // patch 183
  async close_project(a) {   // patch 183: {save: true} saves first; Premiere then shows its home screen (or another open project)
    const p = await project();
    const path = String(p.path || "");
    if (a && a.save) await p.save();
    await p.close();
    return { closed: path };
  },
  async frame(a) {   // patch 183: {at, dir, name, w, h}: one frame of the sequence as a picture (Claude looks at its own edits)
    const p = await project(), seq = await seqOf(p, a);
    const ok = await ppro.Exporter.exportSequenceFrame(seq, tick(a.at || 0), String(a.name || "frame.png"), String(a.dir), Number(a.w || 540), Number(a.h || 960));
    if (!ok) throw new Error("بريمير ماطلّعش الفريم");
    return { ok: true };
  },
  async export(a) {   // patch 183: {path, preset (.epr), queue: true = to Media Encoder, else Premiere renders now}: the open sequence
    const p = await project(), seq = await seqOf(p, a);
    const em = ppro.EncoderManager.getManager();
    const mode = a.queue ? ppro.EncoderManager.EXPORT_QUEUE_TO_AME : ppro.EncoderManager.EXPORT_IMMEDIATELY;
    const ok = await em.exportSequence(seq, mode, String(a.path), String(a.preset || ""), true);
    if (!ok) throw new Error("بريمير رفض الـ export");
    return { ok: true, path: String(a.path), queued: !!a.queue };
  },

  /* ---- timeline ---- */
  async place(a) {   // {clips: [{path | name, in, out, at, v, a, insert}]}: a file's part [in, out) lands at `at` on V(v+1) / A(a+1)
    const p = await project(), seq = await seqOf(p, a);
    const ed = ppro.SequenceEditor.getEditor(seq);
    const cache = {};
    let n = 0;
    const step = (what, key, make) => {
      try { return tx(p, "Locanda: " + what, make); } catch (e) { throw new Error(what + " (" + key + ", بعد " + n + " كليب): " + ((e && e.message) || e)); }
    };
    for (const c of a.clips || []) {
      const key = c.path || c.name;
      if (!(key in cache)) cache[key] = await findClip(p, c);
      const f = cache[key];
      if (!f) throw new Error("مش في البروجكت: " + key);
      if (has(c.in) && has(c.out)) step("in / out", key, () => f.clip.createSetInOutPointsAction(tick(c.in), tick(c.out)));
      else step("clear in / out", key, () => f.clip.createClearInOutPointsAction());
      const v = has(c.v) ? c.v : 0, au = has(c.a) ? c.a : 0;
      const ok = step("clip", key, () => (c.insert ? ed.createInsertProjectItemAction(f.item, tick(c.at), v, au, true)
                                                    : ed.createOverwriteItemAction(f.item, tick(c.at), v, au)));
      if (!ok) throw new Error("بريمير رفض يحط الكليب: " + key + " (بعد " + n + ")");
      n++;
    }
    for (const k of Object.keys(cache)) {
      try { if (cache[k]) tx(p, "Locanda: clear in / out", () => cache[k].clip.createClearInOutPointsAction()); } catch (e) { /* cosmetic */ }
    }
    return { placed: n };
  },
  async clear(a) {   // {v: [tracks], a: [tracks], from, to}: remove the clips there (all video + audio tracks when none are named)
    const p = await project(), seq = await seqOf(p, a);
    const vt = has(a.v) ? [].concat(a.v) : null, at = has(a.a) ? [].concat(a.a) : null;
    const all = !vt && !at;
    try { await seq.clearSelection(); } catch (e) { /* older API: the selection is replaced below */ }
    const sel = await seq.getSelection();
    let n = 0;
    for (const video of [true, false]) {
      const cnt = await (video ? seq.getVideoTrackCount() : seq.getAudioTrackCount());
      for (let i = 0; i < cnt; i++) {
        if (!all && !((video ? vt : at) || []).includes(i)) continue;
        for (const it of await trackItems(seq, video, i)) {
          const s = await secs(it.getStartTime()), e = await secs(it.getEndTime());
          if (has(a.from) && e <= a.from) continue;
          if (has(a.to) && s >= a.to) continue;
          sel.addItem(it);
          n++;
        }
      }
    }
    if (!n) return { removed: 0 };
    const ed = ppro.SequenceEditor.getEditor(seq);
    const ok = tx(p, "Locanda: remove clips", () => ed.createRemoveItemsAction(sel, !!a.ripple, ppro.Constants.MediaType.VIDEO, false));
    if (!ok) throw new Error("بريمير رفض يشيل الكليبات");
    return { removed: n };
  },
  async motion(a) {   // {v, at | index, scale, position [x, y] 0..1, rotation, opacity, keys: {scale: [[t, v]], position: [[t, [x, y]]]}, ease}
    const p = await project(), seq = await seqOf(p, a), item = await itemAt(seq, a);
    const comps = await chainOf(p, item);
    const base = await secs(item.getInPoint());
    const map = { scale: [["AE.ADBE Motion", "Motion"], "Scale"], position: [["AE.ADBE Motion", "Motion"], "Position"],
                  rotation: [["AE.ADBE Motion", "Motion"], "Rotation"], opacity: [["AE.ADBE Opacity", "Opacity"], "Opacity"] };
    const done = [];
    for (const k of Object.keys(map)) {
      const keys = a.keys && a.keys[k];
      if (!has(a[k]) && !keys) continue;
      const prm = pick(comps, map[k][0], map[k][1]);
      if (!prm) throw new Error("مش لاقي " + map[k][1] + " على الكليب");
      if (keys) setKeys(p, prm, keys, base, "Locanda: " + k, a.ease !== false);
      else setConst(p, prm, a[k], "Locanda: " + k);
      done.push(k);
    }
    return { set: done };
  },
  async level(a) {   // {a, at | index, gain (1 = 0 dB) | keys [[t, gain]]}: the clip's volume
    const p = await project(), seq = await seqOf(p, a), item = await itemAt(seq, { a: a.a, at: a.at, index: a.index });
    const comps = await chainOf(p, item);
    const prm = pick(comps, ["Volume", "Internal Volume Stereo", "Internal Volume Mono"], "Level") || comps.map((x) => x.ps.find((q) => String(q.displayName) === "Level")).find(Boolean);
    if (!prm) throw new Error("مش لاقي Level على الكليب");
    if (a.keys) setKeys(p, prm, a.keys.map(([t, g]) => [t, Number(g) * LEVEL0]), await secs(item.getInPoint()), "Locanda: volume", true);
    else setConst(p, prm, Number(a.gain) * LEVEL0, "Locanda: volume");
    return { ok: true };
  },
  async param_set(a) {   // {v | a, at | index, component, param, value | keys}: any effect field by its names (see "params")
    const p = await project(), seq = await seqOf(p, a), item = await itemAt(seq, a);
    const prm = pick(await chainOf(p, item), a.component, a.param);
    if (!prm) throw new Error("مش لاقي " + a.component + " > " + a.param);
    if (a.keys) setKeys(p, prm, a.keys, await secs(item.getInPoint()), "Locanda: " + a.param, a.ease !== false);
    else setConst(p, prm, a.value, "Locanda: " + a.param);
    return { ok: true };
  },
  async edit(a) {   // {v | a, at | index, name, disabled, start, end, in, out, move}: rename / switch off / trim / slide one clip
    const p = await project(), seq = await seqOf(p, a), item = await itemAt(seq, a);
    const did = [];
    const step = (k, make) => { if (tx(p, "Locanda: " + k, make)) did.push(k); };
    if (has(a.name)) step("name", () => item.createSetNameAction(String(a.name)));
    if (has(a.disabled)) step("disabled", () => item.createSetDisabledAction(!!a.disabled));
    if (has(a.in)) step("in", () => item.createSetInPointAction(tick(a.in)));
    if (has(a.out)) step("out", () => item.createSetOutPointAction(tick(a.out)));
    if (has(a.start)) step("start", () => item.createSetStartAction(tick(a.start)));
    if (has(a.end)) step("end", () => item.createSetEndAction(tick(a.end)));
    if (has(a.move)) step("move", () => item.createMoveAction(tick(a.move)));
    return { did };
  },
  async mogrt(a) {   // {path, at, v, a, text, font, size, end}: a Motion Graphics template as an editable graphic, its text filled in
    const p = await project(), seq = await seqOf(p, a);
    const ed = ppro.SequenceEditor.getEditor(seq);
    const items = locked(p, () => ed.insertMogrtFromPath(a.path, tick(a.at), has(a.v) ? a.v : 1, has(a.a) ? a.a : 1)) || [];
    if (!items.length) throw new Error("بريمير ماحطش الـ MOGRT");
    const vid = items.find((it) => it instanceof ppro.VideoClipTrackItem) || items[0];
    let filled = false;
    if (has(a.text)) {
      for (const x of await chainOf(p, vid)) {
        if (x.match !== "AE.ADBE Capsule" || filled) continue;
        for (const prm of x.ps) {
          const sv = await prm.getStartValue();
          if (!ppro.MogrtText || !(sv instanceof ppro.MogrtText)) continue;   // filling a template's text needs Premiere 27+
          sv.setText(String(a.text));
          if (has(a.font) && sv.isFontNameEditable()) sv.setFontName(String(a.font));
          if (has(a.size) && sv.isFontSizeEditable()) sv.setFontSize(Number(a.size));
          const kf = prm.createKeyframe(sv);
          filled = tx(p, "Locanda: text", () => prm.createSetValueAction(kf));
          break;
        }
      }
    }
    if (has(a.end)) { try { tx(p, "Locanda: end", () => vid.createSetEndAction(tick(a.end))); } catch (e) { /* keeps the template's length */ } }
    return { items: items.length, filled };
  },
  async marker(a) {   // {at, name, comment, dur}
    const p = await project(), seq = await seqOf(p, a);
    const m = await ppro.Markers.getMarkers(seq);
    const ok = tx(p, "Locanda: marker", () => m.createAddMarkerAction(String(a.name || ""), ppro.Marker.MARKER_TYPE_COMMENT, tick(a.at), tick(a.dur || 0), String(a.comment || "")));
    return { ok };
  },
  async transition_names() { return await ppro.TransitionFactory.getVideoTransitionMatchNames(); },
  async transition(a) {   // {v, at | index, match, start: true = at the clip's start, dur}
    const p = await project(), seq = await seqOf(p, a), item = await itemAt(seq, a);
    const tr = await ppro.TransitionFactory.createVideoTransition(a.match || "AE.ADBE Cross Dissolve New");
    const opt = ppro.AddTransitionOptions();
    opt.setApplyToStart(a.start !== false);
    if (has(a.dur)) { try { opt.setDuration(tick(a.dur)); } catch (e) { /* default length */ } }
    return { ok: tx(p, "Locanda: transition", () => item.createAddVideoTransitionAction(tr, opt)) };
  },
  async effect_names() { return await ppro.VideoFilterFactory.getMatchNames(); },
  async effect_add(a) {   // {v, at | index, match, order}
    const p = await project(), seq = await seqOf(p, a), item = await itemAt(seq, a);
    const comp = await ppro.VideoFilterFactory.createComponent(a.match);
    const chain = await item.getComponentChain();
    const n = locked(p, () => chain.getComponentCount());
    return { ok: tx(p, "Locanda: effect", () => chain.createInsertComponentAction(comp, has(a.order) ? a.order : n)) };
  },
  /* ---- native text (patch 183): the "Source Text" of a Premiere text graphic (Type tool / the reel's Text n, Captions n) ---- */
  async text_probe(a) {   // what this Premiere build gives for a Source Text param (types and raw values), to learn the API
    const p = await project(), seq = await seqOf(p, a), item = await itemAt(seq, a);
    const prm = pick(await chainOf(p, item), ["AE.ADBE Text", "Text"], "Source Text");
    if (!prm) throw new Error("الكليب ده مش تكست");
    const out = {};
    const typeOf = (v) => (v === null || v === undefined ? String(v) : (v.constructor && v.constructor.name) || typeof v);
    const tryit = async (k, f) => { try { const v = await f(); out[k] = { type: typeOf(v), names: v && typeof v === "object" ? names(v).slice(0, 40) : null, value: plain(v) }; } catch (e) { out[k] = { error: String((e && e.message) || e) }; } };
    await tryit("start", () => prm.getStartValue());
    const base = await secs(item.getInPoint());
    await tryit("at", () => prm.getValueAtTime(tick(base + 0.05)));
    await tryit("times", () => prm.getKeyframeListAsTickTimes());
    await tryit("export_start", async () => ppro.TextSegments.exportToJSON(await prm.getStartValue()));
    await tryit("export_at", async () => ppro.TextSegments.exportToJSON(await prm.getValueAtTime(tick(base + 0.05))));
    const st = await secs(item.getStartTime());
    for (const [k, t] of [["kf0", 0], ["kfin", base], ["kfstart", st], ["kfmid", base + 0.05]]) {
      await tryit(k, async () => await prm.getKeyframePtr(tick(t)));
      await tryit(k + "_value", async () => { const kf = await prm.getKeyframePtr(tick(t)); return kf && kf.value; });
      await tryit(k + "_export", async () => { const kf = await prm.getKeyframePtr(tick(t)); const v = kf && kf.value !== undefined ? kf.value : kf; return ppro.TextSegments.exportToJSON(v && v.value !== undefined ? v.value : v); });
    }
    return out;
  },
  async text_get(a) {   // {v, at | index} -> {text, json}: the text graphic's words and its full style JSON
    const p = await project(), seq = await seqOf(p, a), item = await itemAt(seq, a);
    return await readText(p, item);
  },
  async texts(a) {   // every text graphic of the sequence: [{v, index, start, end, name, text}]
    const p = await project(), seq = await seqOf(p, a);
    const out = [];
    const n = await seq.getVideoTrackCount();
    for (let v = 0; v < n; v++) {
      const items = await trackItems(seq, true, v);
      for (let i = 0; i < items.length; i++) {
        const t = await readText(p, items[i], true);
        if (!t) continue;
        const o = await readItem(items[i]);
        out.push({ v, index: i, start: o.start, end: o.end, name: o.name, disabled: o.disabled, text: t.text });
      }
    }
    return out;
  },
  async text_set(a) {   // {v, at | index, text | json}: new words (keeps font, size, colour of the first run) or a full style JSON
    const p = await project(), seq = await seqOf(p, a), item = await itemAt(seq, a);
    const prm = pick(await chainOf(p, item), ["AE.ADBE Text", "Text"], "Source Text");
    if (!prm) throw new Error("الكليب ده مش تكست");
    let js = a.json;
    if (!js) {
      const cur = await readText(p, item);
      if (!cur || !cur.json) throw new Error("مقدرتش أقرا التكست الحالي");
      js = withText(cur.json, String(a.text));
    }
    const seg = ppro.TextSegments.importFromJSON(typeof js === "string" ? js : JSON.stringify(js));
    let keyed = false;
    try { keyed = !!prm.isTimeVarying(); } catch (e) { /* treat as constant */ }
    if (keyed) {   // a text with hold keys: give every key the new words
      const times = (await prm.getKeyframeListAsTickTimes()) || [];
      tx(p, "Locanda: text", () => times.map((t) => { const kf = prm.createKeyframe(seg); kf.position = t; return prm.createAddKeyframeAction(kf); }));
    } else {
      const kf = prm.createKeyframe(seg);
      tx(p, "Locanda: text", () => prm.createSetValueAction(kf, true));
    }
    const after = await readText(p, item);
    return { text: after ? after.text : null };
  },
  async playhead(a) {   // {at}: move it; without `at` just read it
    const p = await project(), seq = await seqOf(p, a);
    if (has(a && a.at)) await seq.setPlayerPosition(tick(a.at));
    return { at: await secs(seq.getPlayerPosition()) };
  },
};

async function runOp(name, args) {
  const fn = Object.prototype.hasOwnProperty.call(OPS, name) ? OPS[name] : null;
  if (!fn) throw new Error("أمر مش معروف للبانل ده: " + name);
  return plain(await fn(args || {}));
}

/* ---------- requests from the reel page + engine status ---------- */
async function poll() {
  let wait = 1500;
  try {
    if (!apiFound && !(await findEngine())) throw new Error("المحرك مش شغال (افتح Locanda Reels)");
    const j = await api("/api/premiere/next?v=" + VERSION);
    if (!online) { online = true; refresh(); }
    $("dot").className = "dot on"; $("state").textContent = "متوصل بالمحرك · " + VERSION; $("start").classList.add("hide");
    if (j.job) {
      const job = j.job;
      let ok = true, msg = "", data;
      try {
        if (job.action === "import") msg = await importReel(job);
        else if (job.action === "sync") {
          const r = await api("/api/premiere/sync", { timeline: await readTimeline(), c: job.c, r: job.r, apply: false });
          msg = r.lines.join("\n");
        } else if (job.action === "op") {
          data = await runOp(job.op, job.args);
          if (job.say) msg = String(job.say);
        } else { ok = false; msg = "البانل ده قديم ومايعرفش الطلب: " + job.action; }
      } catch (e) { ok = false; msg = (e && e.message) || String(e); }
      if (msg || !ok) log((ok ? "" : "✗ ") + msg);
      const res = { id: job.id, ok, msg };
      if (job.action === "op") res.data = data === undefined ? null : data;
      await api("/api/premiere/result", res);
      wait = 60;   // more jobs usually follow (a build is a chain of small runs)
    }
  } catch (e) {
    const why = String((e && e.message) || e);
    if (online || why !== lastErr) log("✗ الاتصال بالمحرك: " + why);
    lastErr = why;
    online = false;
    apiFound = false;   // the app may have restarted on another port: look again next time
    wait = 4000;
    $("dot").className = "dot"; $("state").textContent = "مش متوصل بالمحرك"; $("start").classList.remove("hide");
  }
  setTimeout(poll, wait);
}

uxp.entrypoints.setup({ panels: { locandaReels: { show() { refresh(); } } } });
poll();
setInterval(() => { if (online) refresh(); }, 30000);
