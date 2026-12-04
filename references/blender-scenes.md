# Blender scenes (patch 157)

A motion-graphic scene can be rendered by Blender (Eevee) instead of the page: real 3D space, a camera that travels, depth of
field, motion blur, lights, a reflective floor, the reel's real photos and cut-outs as planes in depth. Same contract as the After
Effects bridge (`references/ae-scenes.md`): Blender makes ONE CLIP per beat and `build.py` puts it in the beat's slot. Transcript,
cut, captions, sound, checks and the Premiere export do not change.

Status (2026-11-12): the bridge works end to end on the scratch reel `_audit/refs-2026-11-10/sample/Hilux20` (scene, clip, page,
preview). The LOOK is not developed: the test scenes are technical proofs. Ziad's priority is camera movement and depth.

## Where Blender belongs (Ziad, 2026-11-12, after the first test scene: «وحش اوي ... ملوش لازمه»)
«ممكن بليندر نستخدمه ف نوع فيديوهات تانية عقارات او حاجه نقدر نعدل علي المشهد الحقيقي او نربط المشهد الحقيقي ب حاجه 3d وcgi،
لكن فيديو زي ده مظنش». So: NOT for a talking-head news / talk reel (photos floating in a black 3D space read as cheap). Use it
when the job is CGI on real footage: real estate (a building / interior extended or dressed in 3D), a real shot with a 3D object
tracked into it, a product in a real place. That needs camera tracking + compositing over the real plate, which this bridge does
not do yet (it renders an opaque scene): build that when such a reel comes, sample first.

## When Blender, when After Effects, when the page
- Blender: depth and camera flights, many objects in 3D, a floor with reflections, light. Runs headless, needs no window, does not
  care whether Ziad has Blender or After Effects open. Free.
- After Effects: 2.5D layers, AE effects and expressions, a scene Ziad may want to open and tweak in AE. Needs AE closed.
- The page (custom html / js): text-heavy graphics, anything the checks must read (text inside a clip is pixels: no check reads it).

## The beat

```json
{"type": "custom", "id": "S5", "full": true, "html": "...", "js": "...", "blender": "03_plan/blender/S5.py"}
```

- `"blender"`: the scene file, a path inside the reel folder. `custom` / `scene` beats. `"id"` required, `"full": true` required,
  no `"behind"` (the clip is opaque), not together with `"ae"`.
- The beat's own `html` / `js` is the FALLBACK the page shows while the clip is missing, stale or failed.
- `"in"` / `"out"` / `"sfx"` work as on a full custom beat. A reel without the field builds byte-identical to before.

## The scene file `03_plan/blender/<id>.py`

Python run inside Blender as the body of `def _scene(K):` (so no indentation at the top level of the file). The kit is
`templates/blender/kit.py`. 1080x1920, 30 fps, exactly the beat's length (`K.DUR` seconds). Times are seconds from the beat start.
Units are metres; the camera looks along +Y; a standing plane faces -Y (towards the camera). Raw `bpy` is allowed.

Kit (options in the comments of `templates/blender/kit.py`):
- `K.setup(bg, motion_blur=0.5, samples=48, view="Standard", exposure=0)`: clears the scene, Eevee, frames, world colour.
  `view="Standard"` keeps brand colours exact; `"AgX"` is softer and more filmic.
- `K.image(path, height, at, rot=(90,0,0), emit=1, alpha=1)`: a photo / png cut-out on a plane (emit 1 = true colours).
- `K.text(s, size, weight, color, at, height=None, bg=None, pad=0, radius=0, max_w=0, latin=False)`: text as a plane (see below).
- `K.plane / K.box / K.ground / K.light / K.empty / K.parent`.
- `K.camera(lens, fstop, focus, at, target)`: a camera that tracks the empty `K.cam_target`; move both with `K.key`.
  `fstop` 0 = no depth of field; `focus` = an object or a distance (default: the target).
- `K.key(obj, prop, [(t, value)], ease="smooth"|"out"|"in"|"inout"|"linear"|"hold")`: rotation in degrees.
- `K.fade(obj, [(t, opacity)])`, `K.pop(obj, t, dur, scale, rise)`.
- Colours: brand keys (`accent`, `ink`, `bg2` ...) or hex.

## Arabic text
Blender cannot shape Arabic (the letters come out separate). `K.text()` therefore never uses a Blender text object: pass 1 runs the
scene only to list the `K.text()` calls, Chromium draws each one as a transparent PNG with the reel's brand font (`brand.json`
`fonts.display` + `fonts.latin`) at 2x, and pass 2 puts those PNGs on planes. A scene must make the same `K.text()` calls in both
passes (no randomness, no reading files that change).

## Running it

```
python build.py <reel>                 # writes 05_build/plan_resolved.json (the beat's real length)
python blender_scene.py <reel> --frames 30   # look check: every 30th frame as jpg in 05_build/blender/<id>/look/
python blender_scene.py <reel>         # the clip: 05_build/blender/<id>/<id>.mp4 + .sig
python build.py <reel>                 # the clip goes into the beat (report table # BLENDER SCENES)
```

`--only <id>`, `--force`, `--status`, `--dry` (only writes `scene_texts.py` / `scene_render.py`), `--blend` (also saves
`scene.blend` to open in Blender and look around). Blender: `E:\Tools\Blender\blender-5.3.0-windows-x64\blender.exe`
(portable; `BLENDER_PATH` overrides), always run with `-b --factory-startup` (Ziad's Blender settings are never read or changed).
Log: `05_build/blender/<id>/blender.log`. The clip is reused while its signature holds (scene file, kit, brand, beat length, every
picture the scene names). `render.py` refuses a preview / final while a Blender beat shows its fallback (`REEL_NO_BLENDER=1`
renders the fallback, only when Ziad asked).

Cost measured (2026-11-12, this PC): 100 frames with 48 samples + motion blur = about 2 minutes; a look check of 4 frames ~10 s.

## Traps found while building it (Blender 5.3)
- `transform_apply()` applies location and rotation too by default: the kit passes `location=False, rotation=False`.
- Actions are layered: there is no `action.fcurves`; the kit reads F-curves through the channelbags.
- `Material.use_nodes` / `World.use_nodes` print a deprecation warning (removed in Blender 6): harmless now.

## Recipe: numbers standing on a REAL satellite map (2026-11-13, Client I «Palm Springs من الصفر» N1a-N2)
Ziad on the 2.5D page version: «البار بتاع الأسعار على الخريطة وحش نعمله 3d». The 3D version (APPROVED by Ziad 2026-11-13: «حلوين كلهم») and what made it work:
- ONE world for the whole map sequence: a generator (`03_plan/gen/gen_blender_map.py` in that reel) writes every beat's scene from
  the same world code, so columns grown in one beat stand in the next and the camera flies on from where it stopped.
- The satellite picture as a LIT ground (`K._mat(image=..., emit=0, rough=0.95)`, 1 m = 100 px) on a big sand `K.ground` a hair
  below it: shadows land on the real map, and a frame corner past the map reads as sand, not as an edge.
- No sky, no map edge: lens 55 on 9:16 (vertical FOV ~60 deg) and camera pitch >= ~50 deg; check the frame-top ray
  (pitch - 30 deg) still hits the map. An overview of several plots: pitch ~80 deg from higher up, not a wider lens.
- Light: key SUN from BEHIND the subject (+Y), a little to one side, ~40 deg up, so each shadow falls toward the camera beside
  its own column (a side sun threw an off-screen column's shadow across the frame as a stripe); a second SUN from the front with
  `use_shadow = False` keeps the visible faces bright; world strength ~0.45 (0.9 washed the shadows out).
- Labels / rings: `obj.visible_shadow = False` (a faded label still casts a shadow). Label planes tilted to face the camera
  (rot X = 90 - pitch). Height in metres (0.4-0.55 m at ~10 m away), not the default size.
- Growth: scale (0.001,0.001,0.001) until the beat, then (1,1,0.001) -> (1,1,1); a stacked part hidden in x/y too, or it floats as
  a flat tile in the air. Key the hold BEFORE `K.pop` (the last `K.key` on a property sets the ease of all its keys).
- Arabic pill with a Latin number: wrap the number in U+2066 ... U+2069 («7–9M» came out «9M–7»).
- Text the checks must read (titles) stays page text: a non-full custom overlay beat over the clip (`captions: false`).
- A dive that must land on an AI clip's first frame: end top-down at height = (crop height / 2) / tan(30.2 deg) for lens 55,
  target 1 cm north of the centre (image up = north), and fade the clip's first frame in on a flat plane for the last 0.6 s.
- Cost: ~1,000 frames for 33 s at 48 samples ~ 30 min on this PC; look checks every 20th frame ~40 s per beat.
