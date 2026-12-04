#!/usr/bin/env python3
"""EXPERIMENT (2026-11-25): layer specs -> sprites (Chrome) + the After Effects build script. Used by ae_project.py."""
import json
import math
import os
import re

import numpy as np

from ae_native import DPR, thin

FPS = 30

SPRITE_JS = r"""
async ({st, tag, src, pad, w, h}) => {
  document.documentElement.style.background = 'transparent';
  document.body.style.cssText = 'margin:0;background:transparent;';
  document.body.innerHTML = '';
  const e = document.createElement(tag === 'img' ? 'img' : 'div');
  for (const [k, v] of Object.entries(st)) { if (k === 'inset' || k.startsWith('inset-')) continue; try { e.style.setProperty(k, v); } catch (er) {} }
  const flt = (st['filter'] || 'none').replace(/blur\([^)]*\)/g, '').trim();
  // (no 'inset' here: set after left/top it reset them to auto and every sprite lost its top / left padding)
  const O = {position: 'absolute', right: 'auto', bottom: 'auto', left: pad + 'px', top: pad + 'px', margin: '0',
             transform: 'none', translate: 'none', rotate: 'none', scale: 'none', opacity: '1', 'mix-blend-mode': 'normal',
             filter: flt || 'none', color: 'transparent', '-webkit-text-fill-color': 'transparent', 'text-shadow': 'none',
             'backdrop-filter': 'none', transition: 'none', animation: 'none', visibility: 'visible', 'box-sizing': 'border-box',
             width: w + 'px', height: h + 'px', 'max-width': 'none', 'max-height': 'none', 'min-width': '0', 'min-height': '0',
             display: 'block', 'transform-style': 'flat', perspective: 'none', 'will-change': 'auto', 'z-index': 'auto'};
  if (tag !== 'img' && (st['background-clip'] || '').includes('text')) { O['background-image'] = 'none'; }
  for (const [k, v] of Object.entries(O)) e.style.setProperty(k, v, 'important');
  if (tag === 'img') { await new Promise((res) => { e.onload = res; e.onerror = res; e.src = src; setTimeout(res, 4000); }); }
  document.body.appendChild(e);
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  return true;
}
"""


def render_sprites(specs, src_dir, out_dir):
    from playwright.sync_api import sync_playwright
    import safe_check
    os.makedirs(out_dir, exist_ok=True)
    exe = safe_check.find_chrome()
    todo = [s for s in specs if s["type"] == "sprite"]
    with sync_playwright() as pw:
        br = pw.chromium.launch(headless=True, args=["--no-sandbox"], **({"executable_path": exe} if exe else {}))
        ctx = br.new_context(viewport={"width": 400, "height": 400}, device_scale_factor=DPR)
        pg = ctx.new_page()
        pg.goto("file:///" + os.path.join(src_dir, "index.html").replace(os.sep, "/"))   # same base url: relative urls work
        pg.evaluate("() => { document.querySelectorAll('script').forEach((s) => s.remove()); }")
        for s in todo:
            st = dict(s["st"])
            w, h, pad = s["w0"], s["h0"], s["pad"]
            src = None
            if s["tag"] == "img" and s.get("src"):
                src = "file:///" + os.path.abspath(os.path.join(src_dir, s["src"])).replace(os.sep, "/")
            # box-sizing:border-box + the measured border box keeps the size whatever the original box-sizing was
            vw, vh = int(math.ceil(w + 2 * pad)), int(math.ceil(h + 2 * pad))
            pg.set_viewport_size({"width": max(1, vw), "height": max(1, vh)})
            pg.evaluate(SPRITE_JS, {"st": st, "tag": s["tag"], "src": src, "pad": pad, "w": w, "h": h})
            pg.screenshot(path=os.path.join(out_dir, s["file"]), omit_background=True, clip={"x": 0, "y": 0, "width": vw, "height": vh})
            s["lw"], s["lh"] = vw * DPR, vh * DPR
        br.close()
    return len(todo)


# ------------------------------------------------------------------------------------------------ JSX
PRELUDE = r"""
var LOG = new File(__LOG__);
function L(s){LOG.open('a');LOG.encoding='UTF-8';LOG.writeln(s);LOG.close();}
var T0 = new Date().getTime();
function el(){return ((new Date().getTime()-T0)/1000).toFixed(1)+'s';}
function ps(fam, sty){
  var tries=[sty]; if(sty=='Medium'||sty=='SemiBold'){tries.push('Regular');tries.push('Bold');} if(sty=='ExtraBold'){tries.push('Bold');} tries.push('Regular');
  for(var t=0;t<tries.length;t++){try{var r=app.fonts.getFontsByFamilyNameAndStyleName(fam, tries[t]);if(r.length)return r[0].postScriptName;}catch(e){}}
  try{var a=app.fonts.allFonts;for(var i=0;i<a.length;i++){for(var j=0;j<a[i].length;j++){if(a[i][j].familyName.toLowerCase()==fam.toLowerCase())return a[i][j].postScriptName;}}}catch(e){}
  return null;}
function KS(p,T,V){ if(!T.length)return; if(T.length==1){p.setValue(V[0]);return;} p.setValuesAtTimes(T,V); }
function tr(l){return l.property('ADBE Transform Group');}
function fx(l,m){return l.property('ADBE Effect Parade').addProperty(m);}
function XF(l,a,T,P,S,R){ var g=tr(l); g.property('ADBE Anchor Point').setValue(a);
  var p=g.property('ADBE Position'); p.dimensionsSeparated=true;
  var X=[],Y=[]; for(var i=0;i<P.length;i++){X.push(P[i][0]);Y.push(P[i][1]);}
  KS(g.property('ADBE Position_0'),T[0],X); KS(g.property('ADBE Position_1'),T[0],Y);
  KS(g.property('ADBE Scale'),T[1],S); KS(g.property('ADBE Rotate Z'),T[2],R); }
function OP(l,T,V){ KS(tr(l).property('ADBE Opacity'),T,V); }
function BL(l,T,V){ var b=fx(l,'ADBE Gaussian Blur 2'); b.property('ADBE Gaussian Blur 2-0003').setValue(1); KS(b.property('ADBE Gaussian Blur 2-0001'),T,V); }
function SH(l,V){ // [r,g,b,a, dx, dy, blur]
  for(var i=0;i<V.length;i++){ var d=fx(l,'ADBE Drop Shadow'); var s=V[i];
    d.property('ADBE Drop Shadow-0001').setValue([s[0],s[1],s[2],1]);
    var op=d.property('ADBE Drop Shadow-0002'); op.setValue(op.hasMax&&op.maxValue>100? s[3]*255 : s[3]*100);
    d.property('ADBE Drop Shadow-0003').setValue(Math.atan2(s[4],-s[5])*180/Math.PI);
    d.property('ADBE Drop Shadow-0004').setValue(Math.sqrt(s[4]*s[4]+s[5]*s[5]));
    d.property('ADBE Drop Shadow-0005').setValue(s[6]); } }
function SHP(V){ var s=new Shape(); var v=[],a=[],b=[]; for(var i=0;i<V[0].length;i++){var n=V[0][i]; v.push([n[0],n[1]]); a.push([n[2],n[3]]); b.push([n[4],n[5]]);} s.vertices=v; s.inTangents=a; s.outTangents=b; s.closed=V[1]; return s; }
function MASK(l,T,Q){ var m=l.property('ADBE Mask Parade').addProperty('ADBE Mask Atom'); var S=[];
  for(var i=0;i<Q.length;i++){var s=new Shape(); s.vertices=Q[i]; s.closed=true; S.push(s);} KS(m.property('ADBE Mask Shape'),T,S); }
function MB(l){ try{l.motionBlur=true;}catch(e){} }
"""


def r2(v, n=2):
    if isinstance(v, (list, tuple)):
        return [r2(x, n) for x in v]
    if isinstance(v, (float, np.floating)):
        return round(float(v), n)
    return v


def js(v):
    return json.dumps(r2(v), ensure_ascii=False, separators=(",", ":"))


def keys(times, vals, tol):
    """thinned (times, values)."""
    if not times:
        return [], []
    idx = thin(np.asarray(vals, float).reshape(len(vals), -1), tol)
    return [times[i] for i in idx], [vals[i] for i in idx]


def path_js(P, tt):
    """Path groups with (thinned) path keys; P = per frame [(nodes, closed)]."""
    out = []
    flat = lambda ps: [c for nodes, _ in ps for n in nodes for c in n]  # noqa: E731
    same = all(len(flat(p)) == len(flat(P[0])) for p in P)
    if same:
        T_, _ = keys(tt, [flat(p) for p in P], 0.3)
        pos = {t: i for i, t in enumerate(tt)}
        idx = [pos[x] for x in T_]
    else:
        T_, idx = tt, list(range(len(tt)))
    for si in range(len(P[0])):
        sh = [[P[i][si][0], P[i][si][1]] if si < len(P[i]) else [P[0][si][0], P[0][si][1]] for i in idx]
        out.append(f"var r=g.addProperty('ADBE Vector Shape - Group');var SS={js(sh)};var SV=[];for(var i=0;i<SS.length;i++)SV.push(SHP(SS[i]));"
                   f"KS(r.property('ADBE Vector Shape'),{js(T_)},SV);")
    return out


def layer_js(s, t0):
    """JS lines that add layer spec `s` to comp C (times relative to t0)."""
    tt = [round(f / FPS - t0, 4) for f in s["t"]]
    L = []
    name = s["name"].replace("\n", " ")[:60]
    typ = s["type"]
    if typ == "text":
        k0 = s["keys"][0]
        L.append(f"var l=C.layers.addText({js(k0[1])});l.name={js(name)};")
        L.append("var sp=l.property('ADBE Text Properties').property('ADBE Text Document');var td=sp.value;")
        L.append(f"var f=ps({js(s['font'])},{js(s['weight'])});if(f){{td.font=f;}}else{{L('font missing '+{js(s['font'])});}}")
        L.append(f"td.fontSize={s['size']:.2f};td.applyFill=true;td.fillColor={js(k0[2])};td.tracking={round(s['track'])};")
        L.append(f"try{{td.autoLeading=false;td.leading={s['lead']:.2f};}}catch(e){{}}")
        if s.get("stroke"):
            L.append(f"td.applyStroke=true;td.strokeColor={js(s['stroke'][:3])};td.strokeWidth={s['sw'] * 2:.2f};td.strokeOverFill=false;")
        else:
            L.append("td.applyStroke=false;")
        L.append(f"td.justification=ParagraphJustification.{s['just']}_JUSTIFY;")
        if s["rtl"]:
            L.append("try{td.direction=ParagraphDirection.DIRECTION_RIGHT_TO_LEFT;}catch(e){}")
        L.append("sp.setValue(td);")
        if len(s["keys"]) > 1:
            for (f, words, col) in s["keys"]:
                L.append(f"td.text={js(words)};td.fillColor={js(col)};sp.setValueAtTime({round(f / FPS - t0, 4)},td);")
        if s.get("shadows"):
            L.append(f"SH(l,{js([list(c[:3]) + [c[3], dx, dy, bl] for c, dx, dy, bl in s['shadows'][:3]])});")
    elif typ in ("sprite", "video"):
        L.append(f"var l=C.layers.add(FT[{js(s['file'])}]);l.name={js(name)};")
        if typ == "video":
            L.append("try{l.audioEnabled=false;}catch(e){}")
    elif typ == "rect":
        L.append(f"var l=C.layers.addShape();l.name={js(name)};var g=l.property('ADBE Root Vectors Group');")
        if s["mode"] == "A":
            L.append(f"var r=g.addProperty('ADBE Vector Shape - Rect');r.property('ADBE Vector Rect Size').setValue({js([s['w0'] - s['bw'], s['h0'] - s['bw']])});"
                     f"r.property('ADBE Vector Rect Position').setValue({js([s['w0'] / 2, s['h0'] / 2])});"
                     f"r.property('ADBE Vector Rect Roundness').setValue({max(0, s['rad'] - s['bw'] / 2):.2f});")
        else:
            L += path_js(s["paths"], tt)
        if s.get("bw", 0) > 0 and s.get("bcol") and s["bcol"][3] > 0:
            L.append(f"var st=g.addProperty('ADBE Vector Graphic - Stroke');st.property('ADBE Vector Stroke Color').setValue({js(s['bcol'][:3] + [1])});"
                     f"st.property('ADBE Vector Stroke Width').setValue({s['bw']:.2f});st.property('ADBE Vector Stroke Opacity').setValue({s['bcol'][3] * 100:.1f});")
        if s.get("fill") and s["fill"][3] > 0:
            L.append(f"var fl=g.addProperty('ADBE Vector Graphic - Fill');fl.property('ADBE Vector Fill Color').setValue({js(s['fill'][:3] + [1])});"
                     f"fl.property('ADBE Vector Fill Opacity').setValue({s['fill'][3] * 100:.1f});")
            if s.get("fill_keys"):
                fk = [(round(f / FPS - t0, 4), c) for f, c in s["fill_keys"] if c]
                L.append(f"KS(fl.property('ADBE Vector Fill Color'),{js([a for a, _ in fk])},{js([c[:3] + [1] for _, c in fk])});")
    elif typ == "svg":
        L.append(f"var l=C.layers.addShape();l.name={js(name)};var g=l.property('ADBE Root Vectors Group');")
        L += path_js(s["paths"], tt)
        if s.get("trim"):
            Tt, Vt = keys(tt, s["trim"], 0.15)
            L.append(f"var tp=g.addProperty('ADBE Vector Filter - Trim');KS(tp.property('ADBE Vector Trim Start'),{js(Tt)},{js([v[0] for v in Vt])});"
                     f"KS(tp.property('ADBE Vector Trim End'),{js(Tt)},{js([v[1] for v in Vt])});")
        if s.get("stroke") and max(s["sw"]) > 0:
            Tw, Vw = keys(tt, s["sw"], 0.05)
            To, Vo = keys(tt, s["sop"], 0.5)
            L.append(f"var st=g.addProperty('ADBE Vector Graphic - Stroke');st.property('ADBE Vector Stroke Color').setValue({js(s['stroke'][:3] + [1])});"
                     f"KS(st.property('ADBE Vector Stroke Width'),{js(Tw)},{js(Vw)});KS(st.property('ADBE Vector Stroke Opacity'),{js(To)},{js([v * s['stroke'][3] for v in Vo])});"
                     f"st.property('ADBE Vector Stroke Line Cap').setValue({s['cap']});")
            if s.get("dash"):
                Td, Vd = keys(tt, s["dash"], 0.2)
                L.append("var ds=st.property('ADBE Vector Stroke Dashes');"
                         f"ds.addProperty('ADBE Vector Stroke Dash 1').setValue({Vd[0][0]:.2f});ds.addProperty('ADBE Vector Stroke Gap 1').setValue({Vd[0][1]:.2f});"
                         f"KS(ds.addProperty('ADBE Vector Stroke Offset'),{js(Td)},{js([v[2] for v in Vd])});")
        if s.get("fill") and s["fill"][3] > 0:
            To, Vo = keys(tt, s["fop"], 0.5)
            L.append(f"var fl=g.addProperty('ADBE Vector Graphic - Fill');fl.property('ADBE Vector Fill Color').setValue({js(s['fill'][:3] + [1])});"
                     f"KS(fl.property('ADBE Vector Fill Opacity'),{js(To)},{js([v * s['fill'][3] for v in Vo])});")
    # ---- motion
    if s["mode"] == "A":
        rows = s["tr"]
        Tp, Vp = keys(tt, [r[:2] for r in rows], 0.25)
        Ts, Vs = keys(tt, [r[2:4] for r in rows], 0.08)
        Tr, Vr = keys(tt, [r[4] for r in rows], 0.04)
        L.append(f"XF(l,{js(list(s['anchor']))},[{js(Tp)},{js(Ts)},{js(Tr)}],{js(Vp)},{js(Vs)},{js(Vr)});")
    else:
        if typ in ("sprite", "video"):
            pins = [p if p else next(x for x in s["pin"] if x) for p in s["pin"]]
            Tq, Vq = keys(tt, [[c for pt in p for c in pt] for p in pins], 0.3)
            L.append("tr(l).property('ADBE Anchor Point').setValue([0,0]);tr(l).property('ADBE Position').setValue([0,0]);"
                     "var cp=fx(l,'ADBE Corner Pin');")
            for ci in range(4):
                L.append(f"KS(cp.property('ADBE Corner Pin-000{ci + 1}'),{js(Tq)},{js([[v[2 * ci], v[2 * ci + 1]] for v in Vq])});")
        else:
            L.append("tr(l).property('ADBE Anchor Point').setValue([0,0]);tr(l).property('ADBE Position').setValue([0,0]);")
    To, Vo = keys(tt, s["op"], 0.4)
    L.append(f"OP(l,{js(To)},{js(Vo)});")
    if s.get("blur"):
        Tb, Vb = keys(tt, [b * 2 for b in s["blur"]], 0.1)
        L.append(f"BL(l,{js(Tb)},{js(Vb)});")
    if s.get("mask"):
        Tm, Vm = keys(tt, [[c for pt in q for c in pt] for q in s["mask"]], 0.4)
        L.append(f"MASK(l,{js(Tm)},{js([[[v[i], v[i + 1]] for i in range(0, 8, 2)] for v in Vm])});")
    if s.get("blend"):
        L.append(f"l.blendingMode=BlendingMode.{s['blend']};")
    a, b = max(0.0, s["a"] / FPS - t0), s["b"] / FPS - t0
    L.append(f"l.inPoint={a:.4f};l.outPoint={b:.4f};")
    if typ != "video":
        L.append("MB(l);")
    return "try{" + "\n".join(L) + f"\n}}catch(e){{L('ERR layer '+{js(name)}+' '+e+' line '+e.line);}}"


def write_jsx(specs, sections, out_jsx, aep, log, sprite_dir, name, D, shutter, frames_out):
    """sections: [(id, label, start, dur)] (precomps). The JSX builds the project and saves it."""
    lines = [PRELUDE.replace("__LOG__", json.dumps(log.replace(os.sep, "/")))]
    lines.append("app.beginSuppressDialogs();try{")
    lines.append("L('start '+app.version);app.newProject();var PJ=app.project;")
    lines.append("var FO=PJ.items.addFolder('Locanda footage');var CO=PJ.items.addFolder('Locanda scenes');var FT={};")
    files = sorted({s["file"] for s in specs if s["type"] in ("sprite", "video")})
    for f in files:
        p = f if os.path.isabs(f) else os.path.join(sprite_dir, f)
        lines.append(f"try{{var it=PJ.importFile(new ImportOptions(new File({js(p.replace(os.sep, '/'))})));it.parentFolder=FO;FT[{js(f)}]=it;}}"
                     f"catch(e){{L('ERR import {f} '+e);}}")
    lines.append("L('imported '+el());")
    lines.append(f"var MAIN=PJ.items.addComp({js(name)},1080,1920,1,{D:.4f},{FPS});MAIN.motionBlur=true;MAIN.shutterAngle={shutter};MAIN.shutterPhase=-{shutter / 2:.0f};")
    lines.append("var C=MAIN;")
    secmap = {sid: (lab, st, du) for sid, lab, st, du in sections}
    # paint order: CSS z-index first (the name pill has 60: above every scene), then DOM order
    zsec = {}
    for s in specs:
        if s["sec"] in secmap:
            zsec[s["sec"]] = max(zsec.get(s["sec"], -10 ** 6), s.get("z", 0))
    specs = sorted(specs, key=lambda s: (zsec.get(s["sec"], s.get("z", 0)) if s["sec"] in secmap else s.get("z", 0)))
    order, seen = [], set()
    for s in specs:
        key = s["sec"] if s["sec"] in secmap else None
        tag = ("sec", key) if key else ("lay", id(s))
        if tag not in seen:
            seen.add(tag)
            order.append((key, s))
    for key, s in order:
        if key is None:
            lines.append(layer_js(s, 0.0))
        else:
            lab, st, du = secmap[key]
            lines.append(f"var PC=PJ.items.addComp({js(lab)},1080,1920,1,{du:.4f},{FPS});PC.parentFolder=CO;PC.motionBlur=true;PC.shutterAngle={shutter};"
                         f"PC.shutterPhase=-{shutter / 2:.0f};var C=PC;")
            for s2 in specs:
                if s2["sec"] == key:
                    lines.append(layer_js(s2, st))
            lines.append(f"var C=MAIN;var pl=MAIN.layers.add(PC);pl.startTime={st:.4f};pl.name={js(lab)};pl.motionBlur=true;try{{pl.collapseTransformation=false;}}catch(e){{}}")
            lines.append(f"L('scene {key} '+el());")
    lines.append("L('layers done '+el());")
    lines.append(f"PJ.save(new File({js(aep.replace(os.sep, '/'))}));L('saved '+el());L('COMP '+MAIN.id+' '+MAIN.name);")
    for t, fp in frames_out:
        lines.append(f"try{{MAIN.saveFrameToPng({t:.4f},new File({js(fp.replace(os.sep, '/'))}));}}catch(e){{L('ERR frame {t} '+e);}}")
    lines.append("L('frames '+el());")
    lines.append("}catch(e){L('FATAL '+e+' line '+e.line);}")
    lines.append("app.endSuppressDialogs(false);L('DONE '+el());")
    with open(out_jsx, "w", encoding="utf-8-sig") as f:
        f.write("\n".join(lines))
    return out_jsx
