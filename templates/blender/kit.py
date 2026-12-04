# Blender scene kit (patch 157). Runs INSIDE Blender (blender.exe -b --factory-startup --python scene.py), never in the skill's Python.
# scripts/blender_scene.py writes 05_build/blender/<id>/scene.py = BL_CTX + this file + the beat's scene (03_plan/blender/<id>.py)
# indented inside `def _scene(K):`. Times are SECONDS from the beat start; K.DUR is the beat length. Units: 1 Blender unit = 1 m.
# Arabic text: Blender cannot shape Arabic (letters come out unjoined), so K.text() never uses a Blender text object. Pass 1
# (BL_CTX["pass"] == "texts") only records every K.text() call; blender_scene.py draws each one as a transparent PNG in Chromium
# (real shaping, the brand font) and pass 2 puts those PNGs on planes. A scene must therefore call K.text() with the same
# arguments in both passes (no randomness, no reading files that change between passes).
import json
import math
import os
import sys

import bpy
from mathutils import Vector

CTX = BL_CTX  # noqa: F821  (defined by the generated header)


def _hex(c, alpha=1.0):
    """'#F2D21B' / brand key / (r,g,b) -> linear RGBA (Blender colours are linear; hex is sRGB)."""
    if isinstance(c, (tuple, list)):
        return tuple(c) + ((alpha,) if len(c) == 3 else ())
    c = CTX["colors"].get(c, c) if isinstance(c, str) else "#ffffff"
    if not str(c).startswith("#"):
        c = "#ffffff"
    c = c.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)

    def lin(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return (lin(int(c[0:2], 16)), lin(int(c[2:4], 16)), lin(int(c[4:6], 16)), alpha)


class Kit:
    def __init__(self):
        self.FPS = CTX["FPS"]
        self.W, self.H = CTX["W"], CTX["H"]
        self.FRAMES = CTX["frames"]
        self.DUR = CTX["DUR"]
        self.ROOT = CTX["root"]
        self.PASS = CTX["pass"]
        self.texts = []          # pass 1: the K.text() requests
        self.cam = None
        self._log = []

    # ------------------------------------------------------------ basics
    def f(self, t):
        """seconds from the beat start -> Blender frame (frame 1 = t 0)."""
        return int(round(float(t) * self.FPS)) + 1

    def log(self, msg):
        self._log.append(str(msg))
        print("BLK " + str(msg))

    def path(self, p):
        """A path in the scene: absolute, or relative to the reel folder."""
        p = str(p)
        return p if os.path.isabs(p) else os.path.join(self.ROOT, p)

    def color(self, c, alpha=1.0):
        return _hex(c, alpha)

    def setup(self, bg="bg2", exposure=0.0, motion_blur=0.5, samples=48, view="Standard", look=None, bloom=False):
        """Scene, resolution, frames, Eevee, colour management, world colour. motion_blur = shutter (0 = off)."""
        sc = bpy.context.scene
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        sc.render.engine = "BLENDER_EEVEE"
        sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = self.W, self.H, 100
        sc.render.fps, sc.render.fps_base = self.FPS, 1.0
        sc.frame_start, sc.frame_end = 1, self.FRAMES
        sc.render.film_transparent = False
        try:
            sc.eevee.taa_render_samples = int(samples)
        except AttributeError:
            pass
        sc.render.use_motion_blur = motion_blur > 0
        if motion_blur > 0:
            sc.render.motion_blur_shutter = float(motion_blur)
        try:
            sc.view_settings.view_transform = view
        except TypeError:
            self.log(f"WARN view transform {view} unknown")
        if look:
            try:
                sc.view_settings.look = look
            except TypeError:
                pass
        sc.view_settings.exposure = exposure
        w = bpy.data.worlds.new("bg") if not sc.world else sc.world
        sc.world = w
        w.use_nodes = True
        bgn = w.node_tree.nodes.get("Background")
        bgn.inputs[0].default_value = _hex(bg)
        bgn.inputs[1].default_value = 1.0
        self.world = bgn
        return sc

    # ------------------------------------------------------------ materials
    def _mat(self, name, color=None, image=None, emit=1.0, rough=0.5, metal=0.0, alpha=1.0, shadow=True):
        """emit > 0: the colour / picture shows at its true value whatever the light (text, logos, photos);
        emit = 0: a lit surface (ground, boxes) that takes light, shadows and depth of field."""
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        col_src = None
        a_src = None
        if image:
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = bpy.data.images.load(image, check_existing=True)
            tex.extension = "CLIP"
            col_src, a_src = tex.outputs["Color"], tex.outputs["Alpha"]
        if emit > 0:
            em = nt.nodes.new("ShaderNodeEmission")
            em.inputs["Strength"].default_value = emit
            if col_src:
                nt.links.new(col_src, em.inputs["Color"])
            else:
                em.inputs["Color"].default_value = _hex(color or "ink")
            surf = em.outputs[0]
        else:
            p = nt.nodes.new("ShaderNodeBsdfPrincipled")
            if col_src:
                nt.links.new(col_src, p.inputs["Base Color"])
            else:
                p.inputs["Base Color"].default_value = _hex(color or "bg1")
            p.inputs["Roughness"].default_value = rough
            p.inputs["Metallic"].default_value = metal
            surf = p.outputs[0]
        if a_src is not None or alpha < 1.0:
            tr = nt.nodes.new("ShaderNodeBsdfTransparent")
            mix = nt.nodes.new("ShaderNodeMixShader")
            if a_src is not None and alpha < 1.0:
                mul = nt.nodes.new("ShaderNodeMath")
                mul.operation = "MULTIPLY"
                nt.links.new(a_src, mul.inputs[0])
                mul.inputs[1].default_value = alpha
                fac = mul.outputs[0]
            elif a_src is not None:
                fac = a_src
            else:
                fac = None
                mix.inputs[0].default_value = alpha
            if fac is not None:
                nt.links.new(fac, mix.inputs[0])
            nt.links.new(tr.outputs[0], mix.inputs[1])
            nt.links.new(surf, mix.inputs[2])
            surf = mix.outputs[0]
            for k, v in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND")):
                try:
                    setattr(m, k, v)
                    break
                except (AttributeError, TypeError):
                    pass
        nt.links.new(surf, out.inputs["Surface"])
        try:
            m.use_transparent_shadow = True
        except AttributeError:
            pass
        m["fade"] = 1.0
        return m

    def fade(self, obj, keys):
        """Opacity keys [(t, 0..1)] on a K.image / K.text / K.plane object (its material's mix factor is driven by a value node)."""
        for m in obj.data.materials:
            nt = m.node_tree
            mix = next((n for n in nt.nodes if n.type == "MIX_SHADER"), None)
            if mix is None:
                self.log(f"WARN fade on {obj.name}: material has no alpha (made with alpha=1 and no picture)")
                return
            val = nt.nodes.get("FADE")
            if val is None:
                val = nt.nodes.new("ShaderNodeValue")
                val.name = "FADE"
                mul = nt.nodes.new("ShaderNodeMath")
                mul.operation = "MULTIPLY"
                src = mix.inputs[0].links[0].from_socket if mix.inputs[0].links else None
                if src is not None:
                    nt.links.new(src, mul.inputs[0])
                else:
                    mul.inputs[0].default_value = mix.inputs[0].default_value
                nt.links.new(val.outputs[0], mul.inputs[1])
                nt.links.new(mul.outputs[0], mix.inputs[0])
            for t, v in keys:
                val.outputs[0].default_value = float(v)
                val.outputs[0].keyframe_insert("default_value", frame=self.f(t))
        return obj

    # ------------------------------------------------------------ objects
    def _plane(self, name, w, h, mat, at=(0, 0, 0), rot=(90, 0, 0)):
        bpy.ops.mesh.primitive_plane_add(size=1, location=at)
        o = bpy.context.active_object
        o.name = name
        o.scale = (w, h, 1)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        o.rotation_euler = [math.radians(r) for r in rot]
        o.data.materials.append(mat)
        return o

    def image(self, path, height=1.0, at=(0, 0, 0), rot=(90, 0, 0), emit=1.0, alpha=1.0, name=None, width=None):
        """A picture (png with alpha = a cut-out) on a plane standing up (facing -Y, the default camera side). height in metres."""
        p = self.path(path)
        if not os.path.exists(p):
            self.log(f"ERROR picture missing: {path}")
            raise FileNotFoundError(p)
        img = bpy.data.images.load(p, check_existing=True)
        iw, ih = img.size
        if width and not height:
            height = width * ih / max(1, iw)
        w = width or height * iw / max(1, ih)
        nm = name or os.path.splitext(os.path.basename(p))[0]
        return self._plane(nm, w, height, self._mat(nm, image=p, emit=emit, alpha=alpha), at, rot)

    def plane(self, w, h, color="accent", at=(0, 0, 0), rot=(90, 0, 0), emit=1.0, alpha=1.0, name="plane"):
        return self._plane(name, w, h, self._mat(name, color=color, emit=emit, alpha=alpha), at, rot)

    def box(self, size=(1, 1, 1), color="bg1", at=(0, 0, 0), rot=(0, 0, 0), emit=0.0, rough=0.45, metal=0.0, bevel=0.0, name="box"):
        bpy.ops.mesh.primitive_cube_add(size=1, location=at)
        o = bpy.context.active_object
        o.name = name
        o.scale = size
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        o.rotation_euler = [math.radians(r) for r in rot]
        if bevel > 0:
            md = o.modifiers.new("bevel", "BEVEL")
            md.width, md.segments = bevel, 4
        o.data.materials.append(self._mat(name, color=color, emit=emit, rough=rough, metal=metal))
        return o

    def ground(self, color="bg2", size=200, z=0.0, rough=0.35, metal=0.0):
        """A lit floor that catches shadows and reflections (emit 0)."""
        bpy.ops.mesh.primitive_plane_add(size=size, location=(0, 0, z))
        o = bpy.context.active_object
        o.name = "ground"
        o.data.materials.append(self._mat("ground", color=color, emit=0, rough=rough, metal=metal))
        return o

    def text(self, s, size=120, weight=800, color="ink", height=None, at=(0, 0, 0), rot=(90, 0, 0), bg=None, pad=0,
             radius=0, name=None, emit=1.0, align="center", max_w=None, latin=False):
        """Arabic / any text as a transparent picture on a plane (drawn by Chromium with the brand font, see the file header).
        size = font px on a 1080-wide frame; height = plane height in metres (default: size / 1080 * 2.2). bg / pad / radius: a
        filled box behind the text (a pill when radius is large). Pass 1 returns a stand-in plane of about the same size."""
        key = f"t{len(self.texts):02d}"
        req = {"key": key, "text": str(s), "size": int(size), "weight": int(weight), "color": self._css(color),
               "bg": self._css(bg) if bg else "", "pad": int(pad), "radius": int(radius), "align": align,
               "max_w": int(max_w or 0), "latin": bool(latin)}
        self.texts.append(req)
        if self.PASS == "texts":      # a stand-in plane so the rest of the scene runs the same way in both passes
            hgt = height or (size * 1.25 / 1080.0 * 2.2)
            return self._plane(name or key, hgt * max(1, len(str(s))) * 0.5, hgt, self._mat(name or key, color=color, alpha=0.99), at, rot)
        png = os.path.join(CTX["out"], "texts", key + ".png")
        if not os.path.exists(png):
            self.log(f"ERROR text picture missing: {png}")
            raise FileNotFoundError(png)
        img = bpy.data.images.load(png, check_existing=True)
        iw, ih = img.size
        hgt = height or (ih / float(CTX.get("text_scale", 2)) / 1080.0 * 2.2)     # drawn at text_scale x for close cameras
        return self._plane(name or key, hgt * iw / max(1, ih), hgt, self._mat(name or key, image=png, emit=emit), at, rot)

    def _css(self, c):
        c = CTX["colors"].get(c, c) if isinstance(c, str) else c
        return str(c)

    def empty(self, at=(0, 0, 0), name="target"):
        o = bpy.data.objects.new(name, None)
        bpy.context.scene.collection.objects.link(o)
        o.location = at
        return o

    def parent(self, child, par):
        child.parent = par
        return child

    # ------------------------------------------------------------ light
    def light(self, kind="AREA", at=(3, -4, 6), energy=600, color="#ffffff", size=3.0, aim=(0, 0, 1), name=None, shadow_soft=None):
        d = bpy.data.lights.new(name or kind.lower(), kind)
        d.energy = energy
        d.color = _hex(color)[:3]
        if kind == "AREA":
            d.size = size
        elif kind in ("POINT", "SPOT") and shadow_soft is not None:
            d.shadow_soft_size = shadow_soft
        if kind == "SUN":
            d.angle = math.radians(size)
        o = bpy.data.objects.new(d.name, d)
        bpy.context.scene.collection.objects.link(o)
        o.location = at
        self.aim(o, aim)
        return o

    def aim(self, obj, target):
        """Point an object's -Z (lights, camera) at a point once (no constraint)."""
        tv = Vector(target) if not hasattr(target, "location") else target.location
        d = tv - obj.location
        obj.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()

    # ------------------------------------------------------------ camera
    def camera(self, lens=35, fstop=2.8, focus=None, at=(0, -8, 1.6), target=(0, 0, 1.2), sensor=36):
        """The camera tracks an empty `K.cam_target` (move both with K.key for a camera move); focus = an object or a distance."""
        d = bpy.data.cameras.new("cam")
        d.lens, d.sensor_width, d.sensor_fit = lens, sensor, "HORIZONTAL"
        d.clip_start, d.clip_end = 0.05, 500
        c = bpy.data.objects.new("cam", d)
        bpy.context.scene.collection.objects.link(c)
        c.location = at
        tgt = self.empty(target, "cam_target")
        con = c.constraints.new("TRACK_TO")
        con.target, con.track_axis, con.up_axis = tgt, "TRACK_NEGATIVE_Z", "UP_Y"
        d.dof.use_dof = fstop > 0
        if fstop > 0:
            d.dof.aperture_fstop = fstop
            if hasattr(focus, "location"):
                d.dof.focus_object = focus
            else:
                d.dof.focus_object = tgt if focus is None else None
                if focus is not None:
                    d.dof.focus_distance = float(focus)
        bpy.context.scene.camera = c
        self.cam, self.cam_target = c, tgt
        return c

    # ------------------------------------------------------------ animation
    def key(self, obj, prop, keys, ease="smooth", index=-1):
        """keys = [(t seconds, value)]; prop = 'location' / 'rotation_euler' (degrees given, converted) / 'scale' / any float prop
        on obj or obj.data (e.g. 'lens'). ease: smooth (ease in-out, the default), out (fast start, soft land), in, linear, hold."""
        tgt, name = obj, prop
        if not hasattr(obj, prop) and hasattr(obj, "data") and hasattr(obj.data, prop):
            tgt = obj.data
        for t, v in keys:
            if prop == "rotation_euler":
                v = [math.radians(x) for x in v]
            if prop == "scale" and isinstance(v, (int, float)):
                v = (v, v, v)
            setattr(tgt, name, v)
            tgt.keyframe_insert(name, frame=self.f(t), index=index)
        self._ease(tgt, name, ease)
        return obj

    def _fcurves(self, idb):
        ad = getattr(idb, "animation_data", None)
        act = ad.action if ad else None
        if not act:
            return []
        if hasattr(act, "fcurves"):
            return list(act.fcurves)
        out = []
        for layer in act.layers:
            for strip in layer.strips:
                for cb in strip.channelbags:
                    out.extend(cb.fcurves)
        return out

    def _ease(self, idb, path, ease):
        for fc in self._fcurves(idb):
            if fc.data_path != path:
                continue
            for kp in fc.keyframe_points:
                if ease == "linear":
                    kp.interpolation = "LINEAR"
                elif ease == "hold":
                    kp.interpolation = "CONSTANT"
                elif ease in ("out", "in", "inout"):
                    kp.interpolation = "EXPO" if ease == "out" else "SINE"
                    kp.easing = {"out": "EASE_OUT", "in": "EASE_IN", "inout": "EASE_IN_OUT"}[ease]
                else:                                   # smooth: bezier, flat handles = ease in-out with no overshoot
                    kp.interpolation = "BEZIER"
                    kp.handle_left_type = kp.handle_right_type = "AUTO_CLAMPED"

    def pop(self, obj, t, dur=0.5, scale=1.0, rise=0.0):
        """Appear: scale 0 -> scale (soft land), optional rise in metres."""
        loc = tuple(obj.location)
        self.key(obj, "scale", [(t, 0.001), (t + dur, scale)], ease="out")
        if rise:
            self.key(obj, "location", [(t, (loc[0], loc[1], loc[2] - rise)), (t + dur, loc)], ease="out")
        return obj

    # ------------------------------------------------------------ run
    def done(self):
        """Pass 1: write the text requests. Pass 2: render the frames."""
        if self.PASS == "texts":
            with open(os.path.join(CTX["out"], "texts.json"), "w", encoding="utf-8") as fh:
                json.dump({"texts": self.texts, "log": self._log}, fh, ensure_ascii=False, indent=1)
            print("BL_TEXTS_OK", len(self.texts))
            return
        sc = bpy.context.scene
        if not sc.camera:
            raise RuntimeError("the scene made no camera (K.camera)")
        fr = os.path.join(CTX["out"], "frames")
        os.makedirs(fr, exist_ok=True)
        sc.render.image_settings.file_format = "PNG"
        sc.render.image_settings.color_mode = "RGB"
        sc.render.filepath = os.path.join(fr, "f_####")
        step = int(CTX.get("step") or 1)
        sc.frame_step = step
        if CTX.get("save_blend"):
            bpy.ops.wm.save_as_mainfile(filepath=os.path.join(CTX["out"], "scene.blend"))
        bpy.ops.render.render(animation=True)
        with open(os.path.join(CTX["out"], "render_log.json"), "w", encoding="utf-8") as fh:
            json.dump({"ok": True, "log": self._log, "frames": self.FRAMES, "step": step}, fh, ensure_ascii=False, indent=1)
        print("BL_RENDER_OK")


def run(scene_fn):
    K = Kit()
    try:
        scene_fn(K)
        K.done()
    except Exception as e:      # noqa: BLE001
        import traceback
        traceback.print_exc()
        with open(os.path.join(CTX["out"], "render_log.json" if CTX["pass"] != "texts" else "texts.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"ok": False, "error": f"{type(e).__name__}: {e}", "log": K._log}, fh, ensure_ascii=False, indent=1)
        print("BL_ERROR", e)
        sys.exit(3)
