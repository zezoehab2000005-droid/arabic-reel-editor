# Recipes: tested reel.json snippets for moves that look hand-edited

Copy, then re-anchor every `@word` to the new speech and change the text/assets. Each one was built and snapshotted on a real reel.
Grows from Ziad's references (`ref-learning.md`): a technique seen 3+ times gets a recipe here.

## Talking head that never sits still (every talk / mix reel)
```json
"drift": 0.03,
"punch": ["@<the stressed word of the hook>", {"t": "@<a word he repeats>", "all": true, "to": 1.18}],
"captions": {"look": "highlight", "maxWords": 3, "maxChars": 19}   // look chosen per reel: highlight (calm / balanced) or kinetic (motion)
```
Punch only the stressed words that matter: at most ~4 a minute in calm / balanced (~6 in motion), never two words in a row. The cut snaps reset the punch. `"steady_punch": true` (per reel) = a slow 0.6 s push held to the next cut (Ziad's pick, patch 134), no zoom that comes and goes; with no cut for 6 s+ it cuts back wide 4 s after the punch.

## Product hero (ads)
```json
{"type": "scene", "t": "@<product name>", "until": "@<next idea>", "bg": "spot", "vignette": true, "in": "zoom", "out": "push",
 "camera": {"from": 1.0, "to": 1.08},
 "items": [
  {"id": "nm", "text": "*<product name>*", "x": 540, "y": 430, "size": 120, "on": "@<product name>", "in": "mask"},
  {"id": "pk", "img": "04_assets/products/<file>.png", "x": 540, "y": 1000, "w": 420, "on": "@<product name>", "in": "pop",
   "frame": "glass", "shine": 0.5, "reflect": true, "idle": "float"}]}
```
Then the product can stay as a small card while the speaker talks: a `bg:"none"` scene with the same `img` (`w` 300, top-right
x 800 y 520, `frame:"cutout"`, `idle:"float"`), never over the face.

## Hero word slam with weight
```json
{"type": "scene", "t": "@<word>", "until": "@<next>", "bg": "sunburst", "halftone": "bottom", "hit": true, "shake": 16, "in": "flash",
 "particles": {"n": 24, "kind": "spark"},
 "items": [{"id": "hw", "text": "*<word>*", "x": 540, "y": 900, "size": 220, "on": "@<word>", "in": "slam", "fx": "shadow"}]}
```

## Section change with a light leak (Locanda's own reels)
```json
"transitions": [{"t": "@<first word of the new section>", "type": "overlay", "src": "library/overlays/<leak>.mp4", "dur": 0.9}]
```
No pack yet (library/overlays is empty): `{"type": "leak"}` (coded warm sweep). The overlay pack (patch 132, CRIT-5): 6-10 licensed
clips, 1080x1920 (or 16:9, the build covers the frame), on BLACK, 0.6-1.2 s, named by look (`leak_warm_01.mp4`, `burn_edge_01.mp4`,
`paper_wipe_01.mp4`); the rules and the licence line per file are in `library/overlays/README.md`. Section turns only (2-3 a reel,
the style's max), never on every cut; show the overlay frame on the board so Ziad approves the look once per client.

## Speed ramp into a B-roll (patch 132, MGV-10: the engine had it since patch 104 / 131, no reel used it)
When: the client's own footage (or an AI clip) is LONGER than its slot and has one clear move (a car passing, a door opening, a
walk-in), at a turn of the talk. Not in a calm reel's quiet stretch (rule 2): one or two ramps a reel at most.
```json
{"t": "@<word that starts the move>", "until": "@<word where his point lands>", "type": "broll", "src": "04_assets/clip.mp4",
 "ramp": 3, "in": "cut", "out": "cut", "sfx": ["whoosh"]}
```
- `ramp` (true = 3, or the middle speed): the whole clip plays inside the slot, near 1x at both ends, fast in the middle on a smooth
  curve (patch 131), and lands on the clip's LAST frame; `"ramp_curve": "steps"` = the old 5 steps. It replaces `speed`.
- Pair it with a no-blur entrance (`in` / `out` cut, push or a mask; ziad-rules 6: no whip blur) and ONE whoosh on the fast part.
- Pick a clip whose last frame is a calm, readable picture (the ramp lands there); 2-6 s of source into a 1.2-2.5 s slot reads best.
- The critic may suggest a ramp only where such footage exists (critique.md); it never adds one to a calm reel just for motion.

## Kinetic talking head (the default look for motion pace; calm / balanced when chosen; refs r10 r09 r02)
```json
"captions": {"look": "kinetic", "emph": ["<the 4-8 words that carry the idea>"]},
"punch": ["@<stressed word>"],
"transitions": [{"t": "@<first word of section 2>", "type": "invert"}, {"t": "@<first word of section 3>", "type": "blur"}]
```
Between the full scenes the speaker stays alive through cuts, punch-ins, kinetic lines and `bg:"none"` text play; how much is set by the reel's pace (holds on the speaker are fine in calm / balanced).

## Speaker in a circle over a full motion scene (r06 r09 r03)
```json
"speaker": [{"t": "@<word>", "mode": "window", "x": 540, "y": 560, "w": 380, "h": 380, "r": 190, "border": 6, "dur": 0.45},
            {"t": "@<back to talk>", "mode": "full", "dur": 0}],
"beats": [{"type": "scene", "t": "@<word>", "until": "@<back to talk>", "bg": "grid", "captions": false,
           "items": [ <checklist panels / pills / UI under the circle, y 900-1450> ]}]
```
The shot shrinks into the circle (iris), the content builds under it, then he is back full frame on a cut (`dur: 0`, ziad-rules 6;
an animated grow is covered by the scene + a brand stage since patch 125 but waits for Ziad's OK, `_audit/ultracode-2026-11-04/taste/P10/`).

## Speaker card on a motion stage (r10 r04)
Same as above with a card: `"w": 600, "h": 760, "r": 36, "border": 8` centred (`x 540, y 900`), scene `bg:"spot"` / `"flood"`, and 2-3
small `text` labels pinned on the card corners (`size` 40, `fx:"ribbon"`), a big step number (`"1 - ..."`) as a pill over its bottom.
Speaker card top-right while a full scene plays (Ziad asked for it): `"x": 815, "y": 560, "w": 380, "h": 480, "r": 28`.
Half and half: `"x": 540, "y": 1240, "w": 900, "h": 760, "r": 30` (speaker bottom, the scene in the top half).

## Text on an arc around the head (r06 r09)
```json
{"id": "arc", "kind": "text", "arc": 340, "text": "<4-6 words>", "size": 66, "x": 540, "y": "<face top - 120>", "on": "@<word>", "color": "accent"}
```
In a `bg:"none"` scene over the speaker, or over a silhouette / spot scene.

**Ziad 2026-11-07: REJECTED, off. The five sections from here down to "Graphics that live with the video" (patches 141-146: born from the last scene, marks, stack and dim, live numbers, verbs and the burst, the thread) came from the prompt-motion study; the two test reels made with the kit (Client D, Client I) looked worse to him. The code is still in the build, but do not plan any of it into a reel: only if he asks for it in that reel, and show him a sample first.**

## Born from the last scene (patch 142, TASTE: no new code, a recipe on K.expand)
The strongest studied films have almost no hard cuts: the last object of one scene grows into the next scene (samuel-spitz-974923,
sudeepsd-1a3485, twoclipping-5cba86). In the NEXT full custom beat: `K.expand("#{{ID}}", {{T}}, {from: "#{{ID:S8}}-card", d: .55})`
(`{{ID:S8}}` = the section of the beat with `"id": "S8"`): the new scene opens out of the old card's box by its clip-path, text stays
sharp. Give the new scene's background the old card's colour so the grow reads as ONE object. The old beat ends on that card, still.

## Hand-made marks (patch 143) and stack and dim (patch 144), over the speaker
- `K.mark` = the marker pen of an editor: underline the key word, circle the number, (`as: "strike"` is OFF for Ziad: ziad-rules 7, a
  line over a word looks bad; dim the wrong word and slap the right one under it instead), highlight a phrase, an arrow with a short note. Seen in paulo-kombucha-96431c,
  chatgptastra-0d95c7, ajith-io-c52e09. Mark an inline `<span>` that stays on screen; one mark per idea; land it 0.3-0.6 s after the word.
- `K.stack` = the best 9:16 Arabic-over-speaker fit of the study (davidmarcus-a28a60): 2-4 short lines, each on its spoken word, the
  older ones step up and fade to grey. Lines under the face, above the captions (layout vars); `"captions": false` on that beat.

## Live numbers (patch 145)
`K.odometer` instead of `K.count` when the number is the hero: real digit reels, the fast low digits smear (motion blur), leading zeros
dim (`pad: 2` shows 002,480). One value drives more: `drive: [["#{{ID}}-bar", {scaleX: 1}]]` (start the bar at `transform: scaleX(.05)`).
Ideas from the study: a bill growing next to a fixed price, a gauge going past 100 % into red, a counter racing next to a still 0.

## Verbs and the burst (patch 146)
- `K.verb` = the word does what it says: «بيقع» falls, «تقيل» lands heavy and shakes the scene, «اتكسر» breaks, «بسرعة» comes fast,
  «طار» flies off (zheke-38deff, roundtablespace-d3a1be, hanifproduktif-54bdee). One or two per reel, on the key verb only; these are
  deliberate moves with overshoot, not the calm default for read text.
- `K.burst` = one drum fill before the CTA: 6-11 single words / colour flips at 0.12-0.25 s on the music grid, then a hard calm (the
  CTA lands still). Never twice in a reel.

## The thread (patch 141, TASTE: opt-in; from the prompt-motion.com study, `_research/prompt-motion/analysis/SYNTHESIS.md`)
The strongest of the 100 studied films carry ONE object through every scene (a dot, a pill, a ring): it is the dot of a number, then
the underline of the key word, then the frame around the price, and on the CTA it becomes the logo. Unrelated graphics then read as one
story, and that is what stops them looking like a template (hbcoop-de365c, ultimaxbt-bbebf5, twoclipping-221cab, 1littlecoder-9fef89).
- Turn it on: top-level `"thread": {"size": 34}` (colour = the accent; reel-json.md has every option).
- Plan it like a character: where it is born (the hook), what it becomes in each graphics beat (2-6 steps), where it waits while he
  talks (`park` in a free corner, or `hide`), and its last job (the logo / the CTA button).
- Steps on the beats: `"thread": [{"at": .9, "to": "#{{ID}}-h1", "as": "line"}, {"at": 4.6, "as": "park"}]`.
  Good jobs: `line` under the key word, `ring` around the logo / a face in a photo / a number, `outline` around the saving, `box` behind
  a word (put the word's own z above it in the beat if it must read on top), `dot` as the full stop / the i-dot, `logo` at the end.
- Timing: 0.5-0.8 s travels; a step lands just after the hero arrives (overlap, motion-craft 3), never with it.
- Do not: put it on his face, give it more than one job at the same moment, or move it in every beat (a still beat lets it rest).
Tested on an Client D copy (2026-11-07): an underline under the hook headline, a ring around the Uber Eats logo, an underline under 290,
an outline around «استرداد», parks between. Ziad saw the test on 2026-11-07 and rejected it (the banner above).

## Graphics that live with the video (patch 127, TASTE: opt-in, samples in `_audit/ultracode-2026-11-04/taste/P12/`)
The footage-to-scene handoff (`creative-room.md` technique 4) without hand-typed pixels. Fields in `reel-json.md` (custom beats: the kit).
**Ziad 2026-11-05 (taste/P12): the frozen-face handoff below is NOT convincing and the two-shot transitions are rejected («وحشين سيبهم دلوقتي»). Keep `K.carry` for graphics; use the grab / two-shot recipes only if he asks in that reel (the build warns).**
His face becomes the scene, then flies into it (client-a IMG_6374 test, S5 at 9.28 s):
```json
{"type": "custom", "id": "S5", "t": "@خلينا", "full": true, "html": "...", "js": "...", "grab": [{"box": "face", "pad": 0.2}]}
```
```js
K.grab("#{{ID}}-grab0", {{T}});                                            // his frame of that moment, exactly over the live picture
K.expand("#{{ID}}-st", {{T}}, {from: "#{{ID}}-grab0", d: .6, r: 60});     // the stage opens out of his face (clip-path, text sharp)
K.carry("#{{ID}}-grab0", {{T}} + .32, "#{{ID}}-dot", {d: .7, fade: true}); // and his face flies into the timeline dot
```
A scene closes back into his face (S6 at 25.31 s): `const f = LAYOUT["{{ID:S8}}"].face; K.collapse("#{{ID}}-st", 25.31, [f[2], f[0], f[3] - f[2], f[1] - f[0]], {d: .55, r: 120});`
(or `"speaker"` when he comes back in a window). A word / price carried into the next scene: `K.carry("#{{ID}}-pn", 29.62, "#{{ID:S8}}-nb", {d: .43, fit: "height"})`
(IMG_6862: the same y / scale its hand-written tween had). Rules: one carry per handoff, hero first; the carried thing never crosses his face
(run `render.py --check`: face_check / safe_check see it mid-path); fonts load before the second measure (done by itself).

Section change where both shots move (no blur, speaker -> speaker; top-level `"two_shot": true`):
```json
"two_shot": true,
"transitions": [{"t": "@<first word of section 2>", "type": "push", "dir": "left"}, {"t": "@<section 3>", "type": "iris"},
                {"t": "@<section 4>", "type": "wipe", "dir": "right", "edge": true}]
```
`zoom` (zoom-through into his face), `diamond`, `bars`, `split` too. On a take seam it joins two takes; inside one take it slides to the next point.
One or two per reel at the real turns (they are louder than a cut); a full scene's own edge is its `in` / `out`, never a two-shot.

## Wanted (the engine cannot do it yet: closest thing today)
- Speaker silhouette (black cut-out with a rim light) against a glowing circle (r06 r10 r11): closest = `behind:true` + `bg:"spot"`.
- A map with a route drawing between pins (r12): closest = a `scribble` path + `prop` pins.
- WebGL shader transitions (glitch, swirl, ripple, light-leak, cinematic-zoom) between back-to-back full scenes: HyperFrames 0.8.114
  has them (`@hyperframes/shader-transitions`), but they need the reel split into sequential full-frame scenes, render ~2x slower and
  do not show in snapshots. Closest today: scene `in`/`out` (iris, wipe, push, zoom), `transitions` overlay/leak, and the
  two-shot transitions above (opt-in). The HyperFrames online catalog (whip-pan-cut, zoom-through, svg-mask-reveal) was not ported (`credits.md`).
- (Done) Motion blur on fast moves: automatic since patch 107 (`motion-craft.md`), never on his footage (ziad-rules 6).
