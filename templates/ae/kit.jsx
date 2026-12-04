// templates/ae/kit.jsx : the shared After Effects kit of the Locanda reel skill (patch 155).
// scripts/ae_scene.py glues three things into ONE generated file (05_build/ae/<id>/scene.jsx, UTF-8 with BOM):
//     var AE_CTX = {...};          the reel's numbers: W, H, FPS, DUR, frames, root, out, brand colours, fonts
//     <this file>                  defines AE (helpers only, nothing is built here)
//     AE.run(function (comp) {     the beat's own scene: 03_plan/ae/<id>.jsx, written per reel like a custom beat's html / js
//         ...
//     });
// A scene is free code: it may use the helpers below or raw ExtendScript on `comp`. Times are seconds from the beat start.
// Rules that are not taste (measured on AE 26.3, _audit/ae-bridge-2026-11-11/poc_report.md):
//   - ExtendScript is ES3: no let / const / arrows, no trailing comma in a literal, no Array.indexOf / map / forEach.
//   - one Arabic word = one text layer; never per-character 3D or a per-character animator (it breaks the joining).
//   - the focus distance is KEYED (an expression on it rendered no depth of field); aperture ~380 px is a visible blur, 30-60 is none.
//   - Shadow Diffusion is hidden on a parallel light; a card high in the air throws a dark slab on the ground (cards cast no shadow).
//   - a script can only write through app.project.save(): the log goes out as folder names in scene_log.aepx.
//   - AE.run never touches a project that has a file or any item: an After Effects the user opened is left alone.

var AE = (function () {
    var C = AE_CTX, K = {}, LOG = [], T0 = new Date().getTime(), IMG = {}, FONTS = {};
    K.C = C; K.W = C.W; K.H = C.H; K.FPS = C.FPS; K.DUR = C.DUR;
    K.comp = null;

    // ---------- log / small tools ----------
    K.log = function (s) { LOG.push(String(s)); };
    K.tryDo = function (label, fn) { try { return fn(); } catch (e) { K.log("WARN " + label + ": " + e.toString() + " line " + e.line); return null; } };
    K.hex = function (h) {
        h = String(h).replace("#", "");
        return [parseInt(h.substr(0, 2), 16) / 255, parseInt(h.substr(2, 2), 16) / 255, parseInt(h.substr(4, 2), 16) / 255];
    };
    // a brand colour by its name in brand.json ("accent", "ink", "bg2" ...) or a literal "#RRGGBB" / "RRGGBB"
    K.color = function (c) {
        var v = (C.colors && C.colors[c] !== undefined) ? C.colors[c] : c;
        if (!/^#?[0-9a-fA-F]{6}$/.test(String(v))) { K.log("WARN colour " + c + " is not #RRGGBB: white used"); v = "FFFFFF"; }
        return K.hex(v);
    };
    K.dist = function (a, b) { return Math.sqrt((a[0] - b[0]) * (a[0] - b[0]) + (a[1] - b[1]) * (a[1] - b[1]) + (a[2] - b[2]) * (a[2] - b[2])); };
    K.rnd = function (seed) { var s = seed || 7; return function () { s = (s * 16807) % 2147483647; return s / 2147483647; }; };
    function tg(l) { return l.property("ADBE Transform Group"); }
    K.tg = tg;

    // ---------- fonts: the client's family at the nearest weight, else the fallback (always logged) ----------
    var WEIGHTS = [[/thin|hairline/i, 100], [/extra\s*light|ultra\s*light/i, 200], [/light/i, 300], [/medium/i, 500], [/semi\s*bold|demi/i, 600],
                   [/extra\s*bold|ultra\s*bold/i, 800], [/black|heavy/i, 900], [/bold/i, 700], [/regular|normal|book|roman/i, 400]];
    function weightOf(style) { for (var i = 0; i < WEIGHTS.length; i++) { if (WEIGHTS[i][0].test(style)) return WEIGHTS[i][1]; } return 400; }
    // role = "display" / "body" / "latin" (brand.json fonts) ; weight = 100..900 (default: the heaviest face the brand lists)
    K.font = function (role, weight) {
        var f = (C.fonts && C.fonts[role]) ? C.fonts[role] : null;
        if (!f) return C.fallbackFont;
        var want = weight || f.weight || 800, key = f.family + "|" + want;
        if (FONTS[key] !== undefined) return FONTS[key];
        var best = null, bestD = 1e9, seen = [];
        K.tryDo("font lookup", function () {
            var all = app.fonts.allFonts;
            for (var a = 0; a < all.length; a++) {
                for (var b = 0; b < all[a].length; b++) {
                    var ft = all[a][b];
                    if (ft.familyName != f.family) continue;
                    if (/italic|oblique/i.test(ft.styleName)) continue;
                    seen.push(ft.postScriptName);
                    var d = Math.abs(weightOf(ft.styleName + " " + ft.postScriptName) - want);
                    if (d < bestD) { bestD = d; best = ft.postScriptName; }
                }
            }
        });
        if (!best) { K.log("FONT FALLBACK " + role + ": family " + f.family + " is not installed for After Effects -> " + C.fallbackFont); best = C.fallbackFont; }
        else K.log("font " + role + " " + want + ": " + best + " (of " + seen.join(" ; ") + ")");
        FONTS[key] = best;
        return best;
    };

    // ---------- keyframes ----------
    function easeDims(prop) {
        var t = prop.propertyValueType;
        if (t == PropertyValueType.ThreeD) return 3;
        if (t == PropertyValueType.TwoD) return 2;
        return 1;   // spatial properties and 1D properties take one ease
    }
    // keys: [[time, value], ...] ; every key eased to a stop with the given influence (default 70)
    K.animate = function (prop, keys, influence) {
        var i, k, n = easeDims(prop), e = [], inf = influence || 70;
        for (i = 0; i < keys.length; i++) prop.setValueAtTime(keys[i][0], keys[i][1]);
        for (i = 0; i < n; i++) e.push(new KeyframeEase(0, inf));
        for (k = 1; k <= prop.numKeys; k++) {
            if (prop.isSpatial) {
                prop.setSpatialAutoBezierAtKey(k, false); prop.setSpatialContinuousAtKey(k, false);
                var z = (prop.propertyValueType == PropertyValueType.ThreeD_SPATIAL) ? [0, 0, 0] : [0, 0];
                prop.setSpatialTangentsAtKey(k, z, z);
            }
            prop.setInterpolationTypeAtKey(k, KeyframeInterpolationType.BEZIER, KeyframeInterpolationType.BEZIER);
            prop.setTemporalEaseAtKey(k, e, e);
        }
    };
    K.popIn = function (l, t0, dur, from) {            // scale settle + fade
        var s = tg(l).property("ADBE Scale").value, f = (from === undefined) ? 1.2 : from;
        K.animate(tg(l).property("ADBE Scale"), [[t0, [s[0] * f, s[1] * f, s[2] * f]], [t0 + dur, s]], 80);
        K.animate(tg(l).property("ADBE Opacity"), [[t0, 0], [t0 + Math.min(0.2, dur), 100]], 50);
    };
    K.riseIn = function (l, t0, dur, dy) {             // slide up (dy px from below) + fade
        var p = tg(l).property("ADBE Position"), v = p.value, d = (dy === undefined) ? 80 : dy;
        K.animate(p, [[t0, [v[0], v[1] + d, v[2]]], [t0 + dur, v]], 85);
        K.animate(tg(l).property("ADBE Opacity"), [[t0, 0], [t0 + dur * 0.6, 100]], 50);
    };
    K.fadeIn = function (l, t0, dur) { K.animate(tg(l).property("ADBE Opacity"), [[t0, 0], [t0 + (dur || 0.25), 100]], 50); };
    K.fadeOut = function (l, t0, dur) { var o = tg(l).property("ADBE Opacity"); o.setValueAtTime(t0, 100); o.setValueAtTime(t0 + (dur || 0.25), 0); };
    K.growX = function (l, t0, dur) {                  // a bar drawn from its middle
        var s = tg(l).property("ADBE Scale").value;
        K.animate(tg(l).property("ADBE Scale"), [[t0, [0, s[1], s[2]]], [t0 + dur, s]], 85);
    };
    // a straight move from one position to another: slow start (influence a), long landing (influence b)
    K.move = function (l, t0, t1, from, to, a, b) {
        var p = tg(l).property("ADBE Position"), k, z = (from.length == 3) ? [0, 0, 0] : [0, 0];
        p.setValueAtTime(t0, from); p.setValueAtTime(t1, to);
        for (k = 1; k <= 2; k++) {
            p.setSpatialAutoBezierAtKey(k, false); p.setSpatialContinuousAtKey(k, false); p.setSpatialTangentsAtKey(k, z, z);
            p.setInterpolationTypeAtKey(k, KeyframeInterpolationType.BEZIER, KeyframeInterpolationType.BEZIER);
        }
        p.setTemporalEaseAtKey(1, [new KeyframeEase(0, a || 20)], [new KeyframeEase(0, a || 20)]);
        p.setTemporalEaseAtKey(2, [new KeyframeEase(0, b || 88)], [new KeyframeEase(0, b || 88)]);
    };

    // ---------- materials / masks ----------
    K.mat = function (l, o) {
        var m = l.property("ADBE Material Options Group");
        if (o.casts !== undefined)    m.property("ADBE Casts Shadows").setValue(o.casts ? 1 : 0);
        if (o.acceptsS !== undefined) m.property("ADBE Accepts Shadows").setValue(o.acceptsS ? 1 : 0);
        if (o.acceptsL !== undefined) m.property("ADBE Accepts Lights").setValue(o.acceptsL ? 1 : 0);
        if (o.ambient !== undefined)  m.property("ADBE Ambient Coefficient").setValue(o.ambient);
        if (o.diffuse !== undefined)  m.property("ADBE Diffuse Coefficient").setValue(o.diffuse);
        if (o.specular !== undefined) m.property("ADBE Specular Coefficient").setValue(o.specular);
    };
    K.roundMask = function (l, w, h, r, feather) {
        r = Math.min(r, w / 2, h / 2);
        var k = r * 0.5523, s = new Shape();
        s.vertices    = [[r, 0], [w - r, 0], [w, r], [w, h - r], [w - r, h], [r, h], [0, h - r], [0, r]];
        s.inTangents  = [[-k, 0], [0, 0], [0, -k], [0, 0], [k, 0], [0, 0], [0, k], [0, 0]];
        s.outTangents = [[0, 0], [k, 0], [0, 0], [0, k], [0, 0], [-k, 0], [0, 0], [0, -k]];
        s.closed = true;
        var m = l.property("ADBE Mask Parade").addProperty("ADBE Mask Atom");
        m.property("ADBE Mask Shape").setValue(s);
        if (feather) m.property("ADBE Mask Feather").setValue([feather, feather]);
        return m;
    };

    // ---------- text: one word (or one short phrase) = one layer, anchored on its baseline, centred ----------
    // o: {size (300), color ("ink"), font ("display" role or a PostScript name), weight, name, casts (true), flat (false = 3D layer)}
    // the layer gets .userW / .userTop / .userH (its box at scale 100, top is negative = above the baseline)
    K.word = function (str, o) {
        o = o || {};
        var l = K.comp.layers.addText(str);
        l.name = o.name || ("W " + str);
        var sp = l.property("ADBE Text Properties").property("ADBE Text Document"), d = sp.value;
        var fn = o.font || "display";
        d.font = (C.fonts && C.fonts[fn]) ? K.font(fn, o.weight) : fn;
        d.fontSize = o.size || 300; d.applyFill = true; d.fillColor = K.color(o.color || "ink"); d.applyStroke = false;
        d.tracking = 0;
        d.justification = ParagraphJustification.CENTER_JUSTIFY;
        var rtl = /[؀-ۿ]/.test(str);
        K.tryDo("direction " + l.name, function () {
            d.direction = rtl ? ParagraphDirection.DIRECTION_RIGHT_TO_LEFT : ParagraphDirection.DIRECTION_LEFT_TO_RIGHT;
        });
        sp.setValue(d);
        if (!o.flat) { l.threeDLayer = true; K.mat(l, { casts: o.casts !== false, acceptsL: false, acceptsS: false }); }
        l.motionBlur = true;
        var r = l.sourceRectAtTime(0, false);
        tg(l).property("ADBE Anchor Point").setValue(o.flat ? [r.left + r.width / 2, 0] : [r.left + r.width / 2, 0, 0]);
        l.userW = r.width; l.userTop = r.top; l.userH = r.height;
        return l;
    };
    K.place = function (l, pos, scalePct) {
        tg(l).property("ADBE Position").setValue(pos);
        if (scalePct !== undefined) tg(l).property("ADBE Scale").setValue(l.threeDLayer ? [scalePct, scalePct, scalePct] : [scalePct, scalePct]);
    };
    // scale a word so it is `width` px wide; returns the scale factor (1 = 100 %)
    K.fit = function (l, width) { var s = width / l.userW; K.place(l, tg(l).property("ADBE Position").value, s * 100); return s; };
    // words stacked in lines, one common scale, the block standing on `bottom` (y of the lowest ink).
    // o: {x (W/2), bottom, width (fit of the WIDEST word), gap (46), z (0), zStep (-30 per line), size, colors: ["accent", "ink" ...], font, weight}
    // returns {layers, scale, top, bottom, mid, bases: [baseline y per line]}
    K.stack = function (words, o) {
        o = o || {};
        var i, ls = [], maxW = 0, x = (o.x === undefined) ? K.W / 2 : o.x, gap = (o.gap === undefined) ? 46 : o.gap;
        for (i = 0; i < words.length; i++) {
            ls.push(K.word(words[i], { size: o.size || 300, color: (o.colors && o.colors[i]) ? o.colors[i] : (o.color || "ink"), font: o.font, weight: o.weight, casts: o.casts }));
            if (ls[i].userW > maxW) maxW = ls[i].userW;
        }
        var s = (o.width || K.W * 0.6) / maxW, y = o.bottom, bases = [], z0 = o.z || 0, zs = (o.zStep === undefined) ? -30 : o.zStep, top = y;
        for (i = words.length - 1; i >= 0; i--) {
            var desc = (ls[i].userTop + ls[i].userH) * s;      // ink under the baseline
            var base = y - Math.max(0, desc);
            bases[i] = base;
            K.place(ls[i], [x, base, z0 + zs * i], s * 100);
            top = base + ls[i].userTop * s;
            y = top - gap;
        }
        return { layers: ls, scale: s, top: top, bottom: o.bottom, mid: (top + o.bottom) / 2, bases: bases };
    };

    // ---------- shapes ----------
    // a rounded solid in the world. o: {name, color ("accent"), w, h, pos, radius, casts (true), flat}
    K.bar = function (o) {
        var l = K.comp.layers.addSolid(K.color(o.color || "accent"), o.name || "BAR", Math.round(o.w), Math.round(o.h), 1);
        if (!o.flat) { l.threeDLayer = true; K.mat(l, { casts: o.casts !== false, acceptsL: false, acceptsS: false }); }
        l.motionBlur = true;
        if (o.radius) K.roundMask(l, Math.round(o.w), Math.round(o.h), o.radius, 0);
        if (o.pos) tg(l).property("ADBE Position").setValue(o.pos);
        return l;
    };
    // a pill with a word inside. o: {text, pos, h (110), pad (60), color ("accent"), ink ("accentInk"), size (64), font, weight}
    // returns {box, text}
    K.pill = function (o) {
        var t = K.word(o.text, { size: o.size || 64, color: o.ink || "accentInk", font: o.font, weight: o.weight, casts: false, name: "PILL " + o.text });
        var h = o.h || 110, w = t.userW + 2 * (o.pad === undefined ? 60 : o.pad);
        var box = K.bar({ name: "PILL box", color: o.color || "accent", w: w, h: h, pos: o.pos, radius: h / 2 });
        K.place(t, [o.pos[0], o.pos[1] - (t.userTop + t.userH / 2), o.pos[2] - 8], 100);
        t.moveBefore(box);
        return { box: box, text: t };
    };

    // ---------- pictures ----------
    // rel = a path inside the reel folder ("04_assets/gfx/a.jpg") or an absolute path
    K.img = function (rel) {
        if (IMG[rel]) return IMG[rel];
        var f = new File(/^([A-Za-z]:|\/)/.test(rel) ? rel : (C.root + "/" + rel));
        if (!f.exists) throw new Error("missing file " + rel);
        var it = app.project.importFile(new ImportOptions(f));
        K.tryDo("alpha " + rel, function () { if (it.mainSource.hasAlpha) { it.mainSource.alphaMode = AlphaMode.STRAIGHT; } });
        IMG[rel] = it;
        return it;
    };
    // a photo card standing in the world. o: {name, w (world px), pos, ry, rz, radius (26), frame (12 px white rim, 0 = none), frameColor, casts (false)}
    // returns the layer; .frameLayer = its rim, .userScale = its scale factor
    K.card = function (rel, o) {
        o = o || {};
        var it = K.img(rel), l = K.comp.layers.add(it), s = (o.w || 600) / it.width, rad = (o.radius === undefined) ? 26 : o.radius;
        l.name = o.name || ("CARD " + rel); l.threeDLayer = true; l.motionBlur = true;
        if (rad) K.roundMask(l, it.width, it.height, rad / s, 0);
        var t = tg(l);
        t.property("ADBE Position").setValue(o.pos || [K.W / 2, K.H / 2, 0]);
        t.property("ADBE Scale").setValue([s * 100, s * 100, s * 100]);
        t.property("ADBE Rotate Y").setValue(o.ry || 0);
        t.property("ADBE Rotate Z").setValue(o.rz || 0);
        K.mat(l, { casts: !!o.casts, acceptsL: false, acceptsS: false });
        l.userScale = s; l.frameLayer = null;
        var rim = (o.frame === undefined) ? 12 : o.frame;
        if (rim) {
            var b = rim / s, fw = Math.round(it.width + 2 * b), fh = Math.round(it.height + 2 * b);
            var fr = K.comp.layers.addSolid(K.color(o.frameColor || "#F4F4F4"), l.name + " rim", fw, fh, 1);
            fr.threeDLayer = true; fr.motionBlur = true;
            K.roundMask(fr, fw, fh, (rad + rim) / s, 0);
            fr.parent = l;
            var ft = tg(fr);
            ft.property("ADBE Position").setValue([it.width / 2, it.height / 2, 4 / s]);
            ft.property("ADBE Scale").setValue([100, 100, 100]);
            ft.property("ADBE Orientation").setValue([0, 0, 0]);
            ft.property("ADBE Rotate X").setValue(0); ft.property("ADBE Rotate Y").setValue(0); ft.property("ADBE Rotate Z").setValue(0);
            K.mat(fr, { casts: !!o.casts, acceptsL: false, acceptsS: false });
            fr.moveAfter(l);
            l.frameLayer = fr;
        }
        return l;
    };
    // a card (with its rim) that only appears at t0 (something that sits behind an earlier subject)
    K.late = function (card, t0, dur) {
        K.popIn(card, t0, dur || 0.5, 0.8);
        if (card.frameLayer) K.animate(tg(card.frameLayer).property("ADBE Opacity"), [[t0, 0], [t0 + 0.2, 100]], 50);
    };
    // a cut-out picture (png with alpha) standing in the world. o: {name, w, pos, ground (y of the floor: its bottom edge sits on it), sink (30), casts (true)}
    // returns the layer; .userH = its world height, .userTop = y of its top edge
    K.cutout = function (rel, o) {
        o = o || {};
        var it = K.img(rel), l = K.comp.layers.add(it), s = (o.w || 800) / it.width, h = it.height * s;
        l.name = o.name || ("CUT " + rel); l.threeDLayer = true; l.motionBlur = true;
        var pos = o.pos || [K.W / 2, K.H / 2, 0];
        if (o.ground !== undefined) pos = [pos[0], o.ground - h / 2 + (o.sink === undefined ? 30 : o.sink), pos[2]];
        tg(l).property("ADBE Scale").setValue([s * 100, s * 100, s * 100]);
        tg(l).property("ADBE Position").setValue(pos);
        K.mat(l, { casts: o.casts !== false, acceptsL: false, acceptsS: false });
        l.userScale = s; l.userH = h; l.userTop = pos[1] - h / 2;
        return l;
    };

    // ---------- the world ----------
    // a 2D backdrop: soft radial from `inner` to `outer`. o: {inner ("#303030"), outer ("bg2"), center [x, y], edge [x, y]}
    K.bg = function (o) {
        o = o || {};
        var l = K.comp.layers.addSolid(K.color(o.outer || "bg2"), "BG", K.W, K.H, 1);
        K.tryDo("bg ramp", function () {
            var fx = l.property("ADBE Effect Parade").addProperty("ADBE Ramp");
            fx.property(1).setValue(o.center || [K.W / 2, K.H * 0.45]); fx.property(2).setValue(K.color(o.inner || "#303030"));
            fx.property(3).setValue(o.edge || [K.W / 2, K.H * 1.12]); fx.property(4).setValue(K.color(o.outer || "bg2"));
            fx.property(5).setValue(2);   // radial
        });
        l.moveToEnd();
        K.bgLayer = l;
        return l;
    };
    // a lit floor that takes shadows. o: {y (1300), color ("#343434"), grid (true), gridColor ("accent"), gridOpacity (38), cell (50), center [x, z], scale (400)}
    K.ground = function (o) {
        o = o || {};
        var l = K.comp.layers.addSolid(K.color(o.color || "#343434"), "GROUND", 2000, 2600, 1), t = tg(l), c = o.center || [1250, 2500];
        l.threeDLayer = true; l.motionBlur = true;
        t.property("ADBE Position").setValue([c[0], (o.y === undefined) ? 1300 : o.y, c[1]]);
        var sc = o.scale || 400;
        t.property("ADBE Scale").setValue([sc, sc, sc]);
        t.property("ADBE Rotate X").setValue(-90);
        if (o.grid !== false) {
            K.tryDo("grid", function () {
                var g = l.property("ADBE Effect Parade").addProperty("ADBE Grid");
                g.property("Size From").setValue(2);       // width slider
                g.property("Width").setValue(o.cell || 50);
                g.property("Border").setValue(1.6);
                g.property("Color").setValue(K.color(o.gridColor || "accent"));
                g.property("Opacity").setValue((o.gridOpacity === undefined) ? 38 : o.gridOpacity);
                g.property("Blending Mode").setValue(2);   // normal: grid over the solid
            });
        }
        K.roundMask(l, 2000, 2600, 300, 260);
        K.mat(l, { casts: false, acceptsS: true, acceptsL: true, ambient: 100, diffuse: 60, specular: 8 });
        return l;
    };
    // small floating discs (parallax + bokeh). o: {n (22), seed (7), box [x0, x1, y0, y1, z0, z1], colors ["accent", "ink"], keep: [[camPos, subject], ...]}
    // keep = view corridors that stay empty (camera position -> its subject)
    K.dots = function (o) {
        o = o || {};
        var r = K.rnd(o.seed), n = (o.n === undefined) ? 22 : o.n, bx = o.box || [-500, 3100, 60, 1160, -700, 5900], keep = o.keep || [], made = 0, tries = 0;
        while (made < n && tries < 20 * n + 50) {
            tries++;
            var px = bx[0] + r() * (bx[1] - bx[0]), py = bx[2] + r() * (bx[3] - bx[2]), pz = bx[4] + r() * (bx[5] - bx[4]), bad = false;
            for (var si = 0; si < keep.length; si++) {
                var cz = keep[si][0][2], sz = keep[si][1][2];
                if (pz > cz - 100 && pz < sz + 150 && Math.abs(px - keep[si][0][0]) < 0.62 * (pz - cz) + 160) bad = true;
            }
            if (bad) continue;
            var dsz = 14 + Math.round(r() * 26);
            var dot = K.comp.layers.addSolid(K.color(r() < 0.7 ? ((o.colors && o.colors[0]) || "accent") : ((o.colors && o.colors[1]) || "ink")), "DOT " + made, dsz, dsz, 1);
            dot.threeDLayer = true; dot.motionBlur = true;
            K.roundMask(dot, dsz, dsz, dsz / 2, 0);
            tg(dot).property("ADBE Position").setValue([px, py, pz]);
            tg(dot).property("ADBE Opacity").setValue(55 + r() * 40);
            K.mat(dot, { casts: false, acceptsL: false, acceptsS: false });
            made++;
        }
        return made;
    };

    // ---------- lights ----------
    // o: {ambient (42), key (150), keyColor ("#FFF6D8"), from [x, y, z], to [x, y, z], shadow (75 = darkness, 0 = no shadows)}
    K.lights = function (o) {
        o = o || {};
        var amb = K.comp.layers.addLight("AMBIENT", [K.W / 2, K.H / 2]);
        amb.lightType = LightType.AMBIENT;
        amb.property("ADBE Light Options Group").property("ADBE Light Intensity").setValue((o.ambient === undefined) ? 42 : o.ambient);
        var key = K.comp.layers.addLight("KEY", [K.W / 2, K.H / 2]);
        key.lightType = LightType.PARALLEL;
        tg(key).property("ADBE Position").setValue(o.from || [200, -2200, -900]);
        tg(key).property("ADBE Anchor Point").setValue(o.to || [1000, 1300, 1100]);   // its point of interest
        var lo = key.property("ADBE Light Options Group"), sh = (o.shadow === undefined) ? 75 : o.shadow;
        lo.property("ADBE Light Intensity").setValue((o.key === undefined) ? 150 : o.key);
        lo.property("ADBE Light Color").setValue(K.color(o.keyColor || "#FFF6D8"));
        if (sh) K.tryDo("shadows", function () {
            lo.property("ADBE Casts Shadows").setValue(1);
            lo.property("ADBE Light Shadow Darkness").setValue(sh);
        });
        return key;
    };

    // ---------- the camera: stops (a hold with a slow drift) joined by curved moves ----------
    // o: {zoom (900 px, about a 30 mm lens on 1080), aperture (380; 0 = everything sharp), blur (100),
    //     stops: [{p0: [x,y,z] camera at the start of the hold, p1: camera at its end, s: [x,y,z] the subject = point of interest = focus,
    //              t0: hold start (first stop: 0), t1: hold end (last stop: DUR)}, ...],
    //     moves: [{out: [dx,dy,dz], inn: [dx,dy,dz]}, ...]  move i joins stop i -> stop i+1: bezier handles relative to the leave / arrive key
    //            (omit = a straight line)}
    // The moves leave and arrive at the drift speed of the holds (no dead stop, no jerk). One stop = one continuous drift.
    K.camera = function (o) {
        var st = o.stops, n = st.length, i, zoom = o.zoom || 900;
        var cam = K.comp.layers.addCamera("CAM", [K.W / 2, K.H / 2]);
        var co = cam.property("ADBE Camera Options Group");
        co.property("ADBE Camera Zoom").setValue(zoom);
        var ap = (o.aperture === undefined) ? 380 : o.aperture;
        co.property("ADBE Camera Depth of Field").setValue(ap ? 1 : 0);
        if (ap) { co.property("ADBE Camera Aperture").setValue(ap); co.property("ADBE Camera Blur Level").setValue((o.blur === undefined) ? 100 : o.blur); }
        var cp = tg(cam).property("ADBE Position"), poi = tg(cam).property("ADBE Anchor Point"), fd = co.property("ADBE Camera Focus Distance");
        var kt = [], kv = [], pv = [], vel = [], Z3 = [0, 0, 0];
        for (i = 0; i < n; i++) {
            var t0 = (i == 0) ? 0 : st[i].t0, t1 = (i == n - 1) ? K.DUR : st[i].t1, p1 = st[i].p1 || st[i].p0;
            kt.push(t0); kt.push(t1); kv.push(st[i].p0); kv.push(p1); pv.push(st[i].s); pv.push(st[i].s1 || st[i].s);
            vel.push(K.dist(st[i].p0, p1) / Math.max(0.001, t1 - t0));
        }
        for (i = 0; i < kt.length; i++) { cp.setValueAtTime(kt[i], kv[i]); poi.setValueAtTime(kt[i], pv[i]); fd.setValueAtTime(kt[i], K.dist(kv[i], pv[i])); }
        for (i = 1; i <= kt.length; i++) {
            var si = Math.floor((i - 1) / 2), leaving = (i % 2 == 0), mv = null, v = vel[si];
            var tin = Z3, tout = Z3;
            if (leaving && si < n - 1 && o.moves && o.moves[si] && o.moves[si].out) tout = o.moves[si].out;
            if (!leaving && si > 0 && o.moves && o.moves[si - 1] && o.moves[si - 1].inn) tin = o.moves[si - 1].inn;
            cp.setSpatialAutoBezierAtKey(i, false); cp.setSpatialContinuousAtKey(i, false);
            cp.setSpatialTangentsAtKey(i, tin, tout);
            cp.setInterpolationTypeAtKey(i, KeyframeInterpolationType.BEZIER, KeyframeInterpolationType.BEZIER);
            cp.setTemporalContinuousAtKey(i, false); cp.setTemporalAutoBezierAtKey(i, false);
            cp.setTemporalEaseAtKey(i, [new KeyframeEase(v, (!leaving && si > 0) ? 78 : 33)], [new KeyframeEase(v, (leaving && si < n - 1) ? 62 : 33)]);
            poi.setSpatialAutoBezierAtKey(i, false); poi.setSpatialContinuousAtKey(i, false);
            poi.setSpatialTangentsAtKey(i, Z3, Z3);
            poi.setInterpolationTypeAtKey(i, KeyframeInterpolationType.BEZIER, KeyframeInterpolationType.BEZIER);
            poi.setTemporalEaseAtKey(i, [new KeyframeEase(0, (!leaving && si > 0) ? 72 : 33)], [new KeyframeEase(0, (leaving && si < n - 1) ? 55 : 33)]);
        }
        var fl = []; for (i = 0; i < kt.length; i++) fl.push(kt[i].toFixed(2) + "s=" + Math.round(K.dist(kv[i], pv[i])));
        K.log("camera: " + n + " stops, zoom " + zoom + ", aperture " + ap + ", focus " + fl.join(" "));
        if (K.bgLayer) K.bgLayer.moveToEnd();
        return cam;
    };
    // how much of the world a camera `dist` px away sees: [width, height]
    K.view = function (dist, zoom) { var z = zoom || 900; return [K.W * dist / z, K.H * dist / z]; };

    // ---------- run: the only entry point ----------
    K.run = function (scene) {
        app.beginSuppressDialogs();
        var ok = false, saved = false;
        // an After Effects the user is working in is never touched: this only runs in an empty, never-saved project
        var busy = false;
        try { busy = (app.project && (app.project.file !== null || app.project.numItems > 0)); } catch (e0) { busy = false; }
        if (busy) { app.endSuppressDialogs(false); return; }
        try {
            K.log("AE " + app.version + " lang " + app.isoLanguage + " | kit " + C.kit + " | " + C.id + " " + C.W + "x" + C.H + " " + C.FPS + " fps " + C.frames + " frames");
            app.newProject();
            var comp = app.project.items.addComp("scene", C.W, C.H, 1, C.frames / C.FPS, C.FPS);
            comp.bgColor = K.color("bg2");
            K.tryDo("renderer", function () { comp.renderer = "ADBE Advanced 3d"; });   // Classic 3D
            comp.motionBlur = true; comp.shutterAngle = 180; comp.shutterPhase = -90;
            K.tryDo("motion blur samples", function () { comp.motionBlurSamplesPerFrame = 16; comp.motionBlurAdaptiveSampleLimit = 64; });
            K.comp = comp;
            scene(comp);
            K.log("layers: " + comp.numLayers + " | renderer " + comp.renderer);
            ok = true;
        } catch (e) {
            K.log("ERROR " + e.toString() + " line " + e.line);
        }
        try {
            K.log("script ms: " + (new Date().getTime() - T0) + " | ok=" + ok);
            try { app.project.save(new File(C.out + "/scene.aep")); saved = true; } catch (e2) { LOG.push("SAVE ERROR " + e2.toString()); }
            for (var li = 0; li < LOG.length; li++) app.project.items.addFolder("LOG " + (li < 10 ? "00" : (li < 100 ? "0" : "")) + li + " " + LOG[li].replace(/[<>&"]/g, " "));
            try { app.project.save(new File(C.out + "/scene_log.aepx")); } catch (e3) { }
        } catch (e4) { }
        try { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); } catch (e5) { }
        app.endSuppressDialogs(false);
    };

    return K;
})();
