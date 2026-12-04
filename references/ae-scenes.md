# After Effects scenes (patch 155, phase 1)

A motion-graphic scene can be rendered by After Effects instead of the page: real 3D layers, a camera that travels, depth of field,
motion blur, lights and shadows. Everything else in the skill stays as it is (transcript, cut, captions, sound, checks, Premiere
export): After Effects only makes ONE CLIP per beat, and `build.py` puts that clip in the beat's slot.

Status: the bridge works end to end on the scratch reel (2026-11-11). The LOOK is not developed yet: Ziad judged the first proof
"good idea, bad execution" and will send references (camera movement matters most, literal 3D is optional).

When to use it (Ziad 2026-11-24, «لو فيه مشاهد 3D قوي... after effects أحسن وهتطلع جودة أحسن من الـ hyper frame»): a scene that is
heavy 3D (real depth, a travelling camera, lights / shadows) or a motion-graphic look the page does badly is PLANNED as an AE scene
by default, inside the normal HyperFrames reel (only that beat; the rest stays the page). Mark it on the board («المشهد ده هيتعمل
في After Effects») with ONE look frame first, so Ziad sees it before the slower render. A plain text / card / icon scene stays HTML.

## The beat

```json
{"type": "custom", "id": "S5", "full": true, "html": "...", "js": "...", "ae": "03_plan/ae/S5.jsx"}
```

- `"ae"`: the scene file, a path inside the reel folder. Works on `custom` and `scene` beats.
- `"id"` is required (the clip and its folder are keyed by it). `"full": true` is required and `"behind"` is not allowed:
  the clip is opaque in phase 1 (no After Effects graphic over the speaker yet).
- The beat's own `html` / `js` stays in the plan: it is the FALLBACK the page shows while the clip is missing, stale or failed.
- `"in"` / `"out"` / `"sfx"` work as on any full custom beat (same section, same holds, same sound accounting).
- A reel with no `"ae"` field builds byte-identical to before the patch.

## The scene file `03_plan/ae/<id>.jsx`

Free ExtendScript, written per reel like a custom beat's html / js. It runs inside `AE.run(function (comp) { ... })` with the
shared kit `templates/ae/kit.jsx`. The comp is 1080x1920, 30 fps, exactly the beat's length (`AE.DUR` seconds). Times are seconds
from the beat start. It may use the kit helpers or raw ExtendScript on `comp`: the look is NOT fixed by the bridge.

Kit helpers (options and defaults are in the comments of `templates/ae/kit.jsx`):

| helper | what it makes |
|---|---|
| `AE.word(str, {size, color, font, weight})` | one word or short phrase = one text layer on its baseline; `.userW` / `.userTop` / `.userH` |
| `AE.fit(layer, width)` · `AE.place(layer, [x, y, z], scale%)` | size a word to a width · put it in the world |
| `AE.stack(words, {bottom, width, colors})` | words in lines, one common scale |
| `AE.bar({w, h, pos, color, radius})` · `AE.pill({text, pos})` | rounded solid · pill with a word |
| `AE.card(path, {w, pos, ry, rz})` · `AE.late(card, t0)` | photo card with a rim · a card that appears later |
| `AE.cutout(path, {w, pos, ground})` | a png with alpha standing on the floor |
| `AE.bg({})` · `AE.ground({y})` · `AE.dots({n, keep, box})` · `AE.lights({})` | backdrop · lit floor with a grid · floating discs · ambient + key light with shadows |
| `AE.camera({stops, moves, zoom, aperture})` | holds with a slow drift joined by curved moves; focus keyed on each stop's subject |
| `AE.popIn` · `AE.riseIn` · `AE.fadeIn` · `AE.fadeOut` · `AE.growX` · `AE.move` · `AE.animate(prop, keys)` | entrances and keyframes |
| `AE.color("accent")` · `AE.font("display", 800)` · `AE.tg(layer)` · `AE.log(text)` | brand colour · brand font · transform group · a line in the log |

Colours and fonts come from the reel's brand file (the client's Arabic family at the nearest weight; a fallback is logged as
`FONT FALLBACK`). A camera move with no 3D objects is fine: flat layers at different depths and one travelling camera.

Rules measured on After Effects 26.3 (not taste):
- ExtendScript is ES3: no `let` / `const` / arrow functions, no trailing comma, no `indexOf` / `map` / `forEach` on arrays.
- One Arabic word = one text layer. Never per-character 3D or a per-character animator (it breaks the joining).
- The focus distance is keyed, not an expression. Aperture ~380 gives a visible blur; 30-60 gives none; 0 = everything sharp.
- Cards cast no shadow (a card high in the air throws a dark slab on the floor).
- The text inside the clip is pixels: NO check reads it (text on a face, safe zone, reading time, size). Judge it by eye on the
  look frames, and keep words inside the safe zone yourself.

## Order of work

```
python build.py <reel>              # writes plan_resolved.json (the beat's real length)
python ae_scene.py <reel> --frames 12   # look check: every 12th frame as jpg in 05_build/ae/<id>/look/ (no clip)
python ae_scene.py <reel>           # renders every missing / stale AE clip
python build.py <reel>              # the fresh clip goes into its beat
```

- `--only <id>` one beat · `--force` render again · `--status` list the states, start nothing · `--dry` only write `scene.jsx`.
- States: `fresh` · `missing` · `stale` (the scene, the kit, the brand, a picture or the beat's length changed) · `blocked` (the
  beat cannot be an AE scene as written) · `ae_busy` · `stuck` · `script_error` (first error line in `scene_log.txt`) ·
  `render_failed` · `no_ae`. The table is saved in `05_build/ae_status.json` and printed by `build.py` under `# AE SCENES`.
- Files per beat in `05_build/ae/<id>/`: `scene.jsx` (generated), `scene.aep` (openable in After Effects), `scene_log.txt`,
  `aerender.log`, `<id>.mp4` (the page clip, H.264 1080x1920 30 fps, a keyframe per second), `<id>.sig`.
- `render.py` refuses a preview / final with `NO AE SCENE` while an AE beat shows its fallback. `--check`, `--draft` and
  `--from-raw` go on with a warning. `REEL_NO_AE=1` renders the fallback html: only when Ziad asked for it.
- Measured on the test scene (3.33 s, 35 layers): After Effects up in 17 s, script 0.6 s, render 28 s.

## How After Effects is driven on this PC, and the safety rules

- `ae_scene.py` starts its own `AfterFX.exe` (the window shows on screen: `-noui` never runs a script here), sends the scene with
  `AfterFX.com -r` into that instance, renders with `aerender.exe`, then ends the instance it started by its pid
  (`app.quit()` and a window close do not close it).
- `-r` goes into whatever After Effects is open. So when an After Effects that the script did not start is running, NOTHING is
  sent: state `ae_busy`, "close After Effects and run again". Never work around this: it protects Ziad's open project.
- The kit refuses to run in a project that has a file or any item. After Effects preferences are never changed.
- `stuck` = the After Effects window did not appear in 240 s (seen once, right after a forced close; a second run worked).
  If it repeats, open After Effects once by hand: a sign-in, update or crash-recovery window may be waiting.

## Not built yet (later phases, `_audit/ae-bridge-2026-11-11/bridge_design.md`)

- After Effects graphics over the speaker (alpha clip: proven in the PoC, 22.8 MB/s ProRes 4444, not wired).
- Text boxes of the clip handed to the checks. Per-client text treatments. The app's tabs do not show the AE state.
- True 3D models / extruded text and camera tracking of real footage were never tried.
- No preview or final of a reel with an AE beat has been rendered yet.
