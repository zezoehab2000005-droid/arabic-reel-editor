# Motion craft: smooth, physical, hand-animated (patch 107, 2026-11-02)

Ziad: «مبيطلعش سموز عايزهم يطلعو سموز وكأنهم طبيعيين مش تول AI». Read this before writing any `custom` beat, together with
`taste-rulebook.md` (what to show) and `motion-styles.md` (which look). This file is HOW things move.

A viewer calls motion "AI" when it moves like math, not like a thing: it teleports, every part arrives at once, it slides in
straight lines at constant speed, it fades instead of travelling, and it loops like a metronome. A motion designer in After Effects
fixes each of these by hand. The rules below are those fixes.

## 1. Motion blur is automatic: never fake it
- At 30 fps a `power4.out` slide of 1300 px moves about 300 px in its first frame. The browser draws each frame razor-sharp, so the
  eye sees a strobe. A camera would record a smear. The build now adds that smear itself (`MB()` in `build.py`): every fast move of x / y /
  xPercent / yPercent / scale / rotation under 1.6 s gets a blur along its direction that follows its own speed curve (strong on the
  fast frames, zero once it settles), like a 180-degree shutter.
- So: **do not** add `filter: blur(...)` to an entrance to "smooth" it (the old `rise` / `K.rise` / `K.words` blur-fade is gone;
  that fade-up is the CapCut-template look). An element whose tweens animate `filter` is skipped by `MB()`, so a fake blur also
  switches the real one off. A focus pull, where the blur IS the idea, is still fine: `K.rise(s, t, {blur: 12})`.
- The speaker's footage (any layer holding a `<video>`: punch-ins, drift, B-roll push) never gets the zoom / spin blur: a flat blur
  on his face reads as out of focus. The whole frame is never whipped or blurred (ziad-rules 6).
- Video cadence (patch 131): a 24 fps clip at 1x on the 30 fps reel repeats every 4th frame (a stutter on every move). The build
  snaps free B-roll speeds to a clean one (1.25x / 2.5x for 24 fps) when the clip still fills the slot, and plays AI ramps on one
  smooth speed curve. It never blends frames (ghosting = blur on the video); motion interpolation is a per-clip opt-in for
  face-free B-roll (`"interp": true`). A 24 / 25 fps talking head cannot be fixed in the edit: prep.py warns, ask for 30 fps.
- Punch-ins on the speaker: the default is a 0.16 s power3.out zoom (half of it in frame 1) eased back after `hold`. An editor's
  punch is either a cut to a tighter frame or a slow push of 0.45 s or more, held to the next cut: `"steady_punch": true` (= `"ease"` since patch 134) / `"cut"`
  (opt-in, patch 122, reel-json.md "The living camera"). An eased punch never runs under 0.45 s (the build clamps `dur`).
- Fast moves now look good, so use them on GRAPHICS: a card that flies in from off screen, a slam, a scene that slides off. Never on the video itself (ziad-rules 6).
- Off switches: `motionBlur: false` on one tween, `data-nomb` on an element (e.g. a crisp UI screenshot that must stay readable while
  it slides), `"motion_blur": 0` in reel.json for the whole reel (`0.25` = a lighter shutter, `1` = maximum).

- Slow moves are smooth too: without its own layer a slow drift / push / float snaps to whole pixels (measured: still on 52 of 80
  frames, then a jump). The build sets `will-change: transform` on every element with a slow or looping move (not on things that
  grow past 1.5x, which would go soft). In a custom beat do not set `will-change` yourself on something that scales up a lot.

## 2. Speed: distance against time
- The first frame of an `.out` ease is the fastest. With motion blur that reads as speed, but a big move in very little time is still
  a teleport: keep moves over 800 px at 0.45 s or more, and moves over 300 px at 0.3 s or more. `slam` / `stamp` are the
  exceptions, and they are short on purpose. Only with the opt-in `"calm_in": true` (patch 121, TASTE, waiting for Ziad's eye;
  not the default) moves over ~500 px take 0.65-0.8 s with power3.out (power2.out for 1000 px and more), so the first frame moves
  about 150 px, not 350: scene `left` / `right` and `K.slide` (when no `d` is given) do it by themselves and build.py lists custom
  moves that still jump > 160 px in frame 1. Without the flag this is not a rule (Client D Trial, Ziad's benchmark, has such moves).
- Fast in, long settle: the move is 70% done in the first third, and the last 30% takes its time (`expo.out`, `power4.out`,
  springs). It should land on the word and then stop completely, not crawl into place for a second.
- Linear (`ease: "none"`) only for things that never start or stop on screen: camera drift through a whole scene, spin, grain,
  a ticker. Everything that starts or stops gets an ease.

## 3. Nothing arrives alone (overlap and follow-through)
- **Overlapping action:** the parts of one idea do not start together. The hero first, then its label 0.08-0.15 s later, the
  shadow / glow / underline after that. Same start time + same duration + same ease on 3 items = the template look.
- **Follow-through:** what is attached to a moving thing settles after it: a tag on a card, a ribbon, a sub-line. Give it the
  same move with 0.06-0.1 s delay and a softer ease, or a small spring (`SP("default")`).
- **Stagger with a curve:** `stagger: {each: .07, ease: "power1.in"}` (the gaps shrink) or `.from: "center"` reads as a gesture;
  a flat `stagger: .09` on every list reads as a machine. Vary it between scenes.
- **Opacity is quick, position is slow:** a thing should be solid while it is still travelling. Opacity done in the first 30-40% of
  the move (`K.arc` does this), then the position finishes. A long fade at the same rate as the move is a slideshow.

## 4. Paths: arcs, not rails
- Real things move on arcs. Animate x and y on separate tweens with different eases (x `power3.out`, y `power2.out`) and the path
  bends. `K.arc(s, t, {x: -700, y: 260, d: .7})` does that (and the quick opacity).
- A thing that comes from a direction has weight: a small rotation that settles (`rotation: -6 -> 0`) on a card that slides in from
  the side, a tiny squash on a landing (scaleY .94 for 2 frames, then a spring back), only on objects, never on text being read.

## 5. Springs and overshoot: a little, on objects
- Overshoot 3-8% on objects (props, cards, photos, buttons). Text that is read lands without overshoot in calm / balanced pace
  (`taste-rulebook.md`). `back.out(2.4)` on everything is the "bouncy template". Measured overshoot: back.out(1.7) 10%,
  back.out(2.4) 18%, back.out(3) 25%, `SP("playful")` 30%, `SP("default")` 10%, `SP("snappy")` 5.5%, `SP("heavy")` ~0.
  build.py prints `MOTION: ... overshoot > 8%` for text in calm / balanced (scene items and custom tweens whose selector is a word
  element; selectors held in variables are not checked). `"calm_in": true` makes the defaults calm (patch 121, opt-in).
  What the kit does today: `K.pop` with no `spring` option uses `SP("playful")` (the 30% above); with `"calm_in": true` it uses
  `SP("snappy")` (5.5%). So in a reel without `calm_in` a bare `K.pop` is outside the 3-8% range: pass `{spring: "default"}` or
  `{spring: "snappy"}` unless the object is a light, fun one. The default itself was left as it is (review 2026-11-10).
  `motion_check.py` (patch 130) measures it on the built page instead: every text tween's ease, selectors in variables and
  caption words included (`TEXT OVERSHOOT`, calm / balanced), plus `FAST JUMP` (> 120 px in one frame with no motion blur) and
  `HARD EXIT` (gone in one frame); advisory, in `render.py --check`.
- Springs: `SP("default")` or `SP("snappy")` for UI, `SP("heavy")` for big things, `SP("playful")` only for a light, fun object.
  Heavy things move slower and overshoot less than light things in the same scene: that difference is what feels real.

## 6. Exits and the camera
- Exits are faster than entrances and accelerate (`power3.in`, 0.25-0.35 s), or leave with the camera (the scene slides out,
  `MB()` blurs the move; no filter). Not every item needs an exit: a cut is an exit. A FULL scene's own edges are planned, not
  left to chance (patch 125): a cut on a seam / speaker move / scene change, or an `in` / `out` on the beat; build.py warns
  `HARD CUT INTO FULL SCENE` / `HARD EXIT` otherwise, and holds the scene before under a fade-in so it never dips to black.
- The camera has its own rhythm, never the hero's: a slow drift / push through the scene (linear is fine there), and when it MOVES
  mid-scene it eases in and out (`power2.inOut`, `sine.inOut`) and lands just after the hero, not with it.
- A camera that is perfectly still on a full-screen scene is a slide. A camera that bobs on a loop is a screensaver. Use one
  continuous drift plus at most one real move per scene.

## 7. Idle: alive, not looping
- An idle loop on one axis repeats exactly, so it looks like a metronome. `idle: "float"` / `"sway"` now add a slower drift on the
  other axis (golden-ratio period), so the path never repeats. In custom beats do the same: two `sine.inOut` yoyo tweens on x
  and y with periods like 1.6 s and 2.6 s, amplitude a few px (2-3% of the item), never the same period for two items.
- Text that is being read does not float. Idle is for objects and backgrounds.

## 8. Quick check before the build (each "no" is a fix)
1. Does every fast move have room (distance vs time, section 2)?
2. Do the parts of each scene arrive at different times, hero first?
3. Is any path a straight rail where an arc would read better?
4. Did I put a `filter: blur()` on an entrance? (remove it: the build blurs real motion)
5. Do the two biggest moves of the scene use different eases / durations?
6. Does the camera move on its own rhythm?
7. After landing, is the text completely still while it is read?
8. Is every text over the speaker placed from the layout vars (`top:calc(var(--face-bottom) + 30px)`, `var(--cap-top)`,
   `var(--pill-top)`; reel-json.md custom beat rules, patch 123), not a fixed top? A punch-in or seam zoom moves his face; the
   vars follow it (the face box over the whole beat), a fixed pixel does not.
9. Is there ONE idea or one material carrying the graphics from beat to beat (the client's own shape, photo or colour that comes
   back, a shape that becomes the next scene), or is each beat a fresh start? A reel of fresh starts reads as a template
   (prompt-motion study, 2026-11-06). Not the thread kit of patch 141: Ziad rejected it (2026-11-07, `recipes.md`).
