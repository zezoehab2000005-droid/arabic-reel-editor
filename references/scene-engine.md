# Scene engine: how Claude invents scenes (not fills templates)

> **Since 2026-10-15 (Ziad): motion scenes are `custom` beats by default** (SKILL.md "Scenes are written, not filled"). The `scene` beat below is for light text play over the speaker; never fill a full scene with `prop` icons.

Templates make every reel the same reel. This is the process that makes scenes up. Run it in Chat 1 while the scenes are discussed (before the `scenes` gate). At the treatment the scenes are fixed: only anchors, timing and fields are added.
A reel can be **motion-led** (pace motion): most of the runtime is full motion + typography scenes built ONLY from what is said (the speaker framed inside scenes or hidden). See `motion-styles.md` and `ref-library-2026-09.md` for the look.

## 1. Ideation: per key sentence, before any beat
Take every sentence that carries an idea (skip filler) and fill its **scene card** (`creative-room.md`: SAID, VISION, JOB, LITERAL,
IDEA, TYPE, HERO, MATERIAL, CHANGE, STORY, IN / OUT, WITH SPEAKER, SOUND, SOURCE, ALT). Three moves that make the IDEA slot strong:
1. **Verb:** what is being said, in one verb? (kills, hides, grows, drowns, connects, wastes, wins): that is the JOB of the scene.
2. **Metaphor:** what real-world thing does that verb? List 5, keep the least obvious one that is still readable in one second.
3. **Twist:** one unexpected property: a scale change, physics (things fall, pile, get sucked in), a camera move through the scene, a broken pattern.
TYPE is one of the 5 scene types in `creative-room.md` (never the same twice in a row; real B-roll / screen recordings first when they
exist; a full scene is a `custom` beat). Every item lands on a spoken word (`on:"@word"`, never guessed seconds), and the build's TRUTH
CHECK table (what is said under every beat) is read: no invented numbers or claims.
How many options go to Ziad is set by the workflow mode (SKILL.md: `discuss` Safe / Bold / Wild on the key moments, `plan` 1 pick + 1
alternative per moment, `auto` your pick).

## 2. Variety and density rules (checked before build)
- No two consecutive scenes with the same background, entrance or transition.
- Share of full scenes by pace (SKILL.md "Pace"): pace `motion` = mode `mix` with 70-85% full scenes (85%+ only for mode `motion`, the full-motion `kind` reels); a scene changes (or its camera moves to a new part of the "world") every 2–4 s; something lands on every key word.
- calm / balanced: one visual event every 3–4 s ON AVERAGE, placed by the words (a quick pair, then a hold), never on a metronome (`taste-rulebook.md` "AI-edited"); leave some sentences bare so the next scene lands.
- Colour is a timeline: introduce the accent late; flood / sunburst scenes are events, not the default.
- Never an empty frame: the first item lands at ≤ 0.3 s after the scene starts (build warns).
- One new move per reel that Claude has not used in that client's last reels.

## 3. Speech anchors (every time field)
Any time in reel.json can be a word instead of seconds:
- `"@word"` start of the word · `"@word:end"` its end · `"@two words"` a phrase · `"@word#2"` 2nd occurrence · `"@word+0.1"` offset.
- Arabic is matched loosely (hamza/alef forms, ى/ي, ة/ه, diacritics, a leading ال/و/ب/ل/ف/ك).
- Beats: `t:"@word"`, `until:"@word"` (end = that word). Items: `on:"@word"` (landing time), `leave:"@word"`.
- `zoom`, `transitions`, `sfx`, `speaker` events take anchors too. The build prints an ANCHORS table and warns for every word it cannot find.
- If the transcript is late/early vs the voice, `sync_audit.py` measures it and tells you the `captions.sync_offset` to set; everything moves with it.

## 4. The `scene` beat (spec)
```json
{"type":"scene","t":"@أول","until":"@تاني","bg":"sunburst","light":false,"c1":"accent","c2":"pop",
 "halftone":"bottom","vignette":true,"lightsweep":0.4,"particles":{"n":24,"kind":"spark"},
 "camera":{"from":1.0,"to":1.12,"rx":4,"ry":-8},
 "items":[ ... ], "out":"whip|zoom|fade|none", "captions":false, "hit":true}
```
Canvas 1080x1920, px, centre-anchored. `at` = seconds from the scene start; `on` = a spoken word (preferred).

**Backgrounds (`bg`):** `gradient` `paper` (+`light:true`) `grid` `dots` `stripes` `checker` `spot` (+`spot:[x%,y%]`) `sunburst` (`rays`, `spin`) `flood` `solid` (`c1`) `none` (transparent: items float over the video / speaker window).
**Overlays:** `halftone` bottom/top/full · `vignette` · `lightsweep` (seconds or true) · `particles` `{n, kind: dust|spark, color}` (seeded, deterministic).
**Camera:** a dict `{from,to,x0,y0,x,y,rx0,ry0,rx,ry,ease}` (rx/ry = 3D tilt in degrees) or a list of moves `[{"t":0,"scale":1},{"t":1.4,"scale":1.3,"x":-80,"y":120,"ry":-6,"dur":1.2}]` to travel through a big layout.

**Items**
| kind | key fields | notes |
|---|---|---|
| `prop` | `prop`, `size`, `label`, `rot` | 25 flat SVG props in brand colours |
| `text` | `text` (`*kw*`, `\n`), `size`, `w`, `weight`, `color`, `align`, `fx`, `sub`, `sync` | size auto-fits `w`. `sync:true` = each word appears exactly when it is said |
| `counter` | `counter:{to,prefix,suffix,decimals,dur}`, `size`, `fx` | only numbers the speaker said |
| `shape` | `shape`: circle rect pill bar burst ring bracket chevron, `w`,`h`,`fill`,`opacity`,`points`,`blur` | decorative, allowed to bleed |
| `panel` | `panel:{title, rows:[{icon:check/cross/dot/star/play, text, tag}], glow}`, `w`, `h` | glass UI card; rows tick in one by one; each row can take its own `on:"@word"` |
| `img` | `img` (04_assets/... or @kit/...), `frame`: none paper polaroid tape phone, `fx`: bw halftone, `w`,`h`,`fit` | screenshots, logos, product shots |
| `scribble` | `scribble`: circle underline strike cross arrow check, `w`,`h`,`color`,`width`,`dur` | hand-drawn on the word |
| `orbit` | `orbit:[prop names]`, `r`, `size`, `turns`, `ring` | props circling a centre |
| `link` | `link:[idA,idB]`, `curve`, `color`, `width`, `arrow` | line draws from A to B |

Every item also takes: `id`, `x`, `y`, `at`/`on`, `in`, `idle`, `leave`, `rot`, `tilt:{rx,ry}`, `dim:true`, `bleed:true`, `pass:true` (texture text allowed to fly by fast: not timed by read_check.py, checked for smoothness instead), `sfx` (role or false), `repeat:{n,dx,dy,stagger,lit}`.
**Entrances (`in`):** pop rise settle slam drop spin left right grow swipe wipe fade zoomblur stamp flip emerge mask typeon. No `in` = `pop`; with reel.json `"calm_in": true` (patch 121) text with no `in` rotates settle / rise / mask / emerge (no overshoot) in calm / balanced pace. `settle` = a calm pop (scale .92 + 36 px rise, power3.out).
Every fast entrance / leave gets real motion blur from the build (`motion-craft.md`); `rise` no longer blur-fades.
**Idle:** float pulse wiggle spin sway shake (float / sway also drift slowly on the other axis, so the loop never repeats). **Text `fx`:** metal neon outline ribbon shadow glitch stack (Latin only).
`color:"ink"` follows the scene (dark on light/flood/sunburst backgrounds, light on dark ones).

## 5. Safe margins (automatic, and checked)
- Keep key content inside L60 · T250 · R930 · B1500 (platform UI). The engine moves items into that box, **taking the camera zoom and tilt into account**, and warns when an item is bigger than the box at that zoom.
- `bleed:true` (and every `shape`) is exempt: use it for decoration that should touch the edges.
- `render.py --check` runs `safe_check.py`: it seeks the real composition at every check time and measures every visible text/prop/image box. Any `! SAFE MARGINS` row = move/shrink it or lower the camera zoom. QA fails (P1) on any row.

## 6. Patterns Claude can compose (recipes, not templates)
As `scene` beats these are light text play over the speaker; for a full scene they are ingredients of a `custom` beat (written for the
idea, with real material), never a full scene filled with `prop` icons.
- **Word-built sentence:** `sync:true` text with `in:"mask"`, keyword with `fx:"metal"`, a `scribble` circle `on` the keyword, camera push 1.0→1.12.
- **Hero word on a sunburst:** `bg:"sunburst"` + halftone + spark particles, a `burst` shape spinning behind a `slam` text, `hit:true`.
- **UI proof:** `spot` bg + vignette, `panel` rows ticking in on the words, tilted `ry:-10`, `orbit` of related props behind it.
- **Paper board:** `paper` + `light:true` + halftone, `img` with `frame:"tape"` dropping in, handwritten `scribble` arrow to a text.
- **Chaos → order:** 6 props fly in, `link` chain connects them, camera pushes to the centre one.
- **Growth:** `bar` shapes `grow` one after another, `arrow`/`rocket` rises, counter up.
- **Row of options, one lit:** `repeat:{n:4,dx:220,lit:2}` of a prop, the lit one pulses.
- **Speaker in a window:** `bg:"none"` scene with text above, plus a `speaker` window event (`reel-json.md`).
- Anything else: a `custom` beat (HTML + GSAP), or an Omni clip.

## 7. When the built-in kit is not enough
- A look the props cannot make (3D, clay, realistic): go OMNI (still → Omni Flash → `broll` beat).
- Graphics that must live with his footage (a thing leaves his frame and becomes the scene, a scene closes into his face or his window, a word carried into the next scene): a `custom` beat with `K.grab` / `K.carry` / `K.expand` / `K.collapse` (patch 127, `recipes.md` "Graphics that live with the video"); the scene engine has no such item.
- A missing prop: add an SVG to `templates/props/` (viewBox 0 0 100 100, colours from `var(--p1..p4)`).
- Always `render.py --check` and LOOK at the snapshots. Usual failures: accent-on-accent contrast, clutter (more than 3 things moving at once), props covering the face.
