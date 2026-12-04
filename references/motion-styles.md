# Motion styles: the menu Claude pitches from

**Rule:** styles are a MENU, not a lock. A reel may use one style throughout, or change style scene by scene when the story changes (pain → solution → proof → CTA). What keeps the reel one piece is the **brand** (colours, fonts, corner shape, sound), not one style. Never repeat the same style for every scene by default, and never mix more than 3 in one reel.

Route per style: **CODE** = Claude builds it as a `scene` beat (props, text, shapes, counters, links) in HyperFrames. **OMNI** = generate in Flow / Omni Flash (`omni-pipeline.md`). **MIX** = coded frame + Omni clip.
Ziad's own 14-style library is in `motion-styles-ziad-14.md` (keywords for image prompts). This file adds how to BUILD each one and 10 more from the 2026 research.

## A. Ziad's 14 (from his Custom GPT library)
| # | Style | Route | How to build it |
|---|---|---|---|
| 1 | 3D Minimal / Cinematic Render | OMNI | Nano Banana still → Omni animate. Premium/trust. Code fallback: layered SVG with soft shadows + slow camera push |
| 2 | Isometric Motion Graphics | CODE | CSS-transform isometric blocks or SVG at 30°, blocks stack in with `drop`, labels `rise`. For flows, growth, steps |
| 3 | SaaS Flat 2D | CODE | `scene` with props + 2–3 colours + `pop`/`slam`. The default workhorse |
| 4 | Kinetic Typography | CODE | text-only `scene`: words `slam`/`swipe` at different sizes and directions, one accent word. Best hook + punchline |
| 5 | Glassmorphism | CODE | translucent panels (`backdrop-filter` is heavy: keep panes small, or fake with semi-opaque white + blur on a blob bg) |
| 6 | Claymorphism | OMNI/MIX | soft 3D objects are best generated as stills, then animated as layers (parallax, pop-in) |
| 7 | Corporate Memphis / flat characters | CODE/OMNI | `person` prop + flat shapes; for richer characters, Nano Banana stills cut out on transparent bg |
| 8 | Whiteboard / hand-drawn | CODE | line-draw with `link` (stroke draw) + paper bg + hand font; marker underline on keywords |
| 9 | Mixed media / collage / grunge | CODE/MIX | paper bg + torn-edge clip-paths + stickers/tape shapes, slightly choppy 12 fps feel via `steps()` eases |
| 10 | Retro / Y2K / VHS | CODE | grain + scanline overlay + chromatic offset on text (`text-shadow` ±3px), warm grade |
| 11 | Authentic raw / anti-polish | REAL | use real footage, handheld, imperfect light. Antidote to "looks AI". Prefer over AI B-roll |
| 12 | Animated infographic / data viz | CODE | `counter` + `chart` prop + bar `grow` + `link` lines. Anything with numbers |
| 13 | Liquid / fluid morphing | CODE/OMNI | SVG gooey filter (blur + contrast) between blobs as a transition or a number reveal |
| 14 | Particle / abstract | CODE | rising particles as background layer (opacity ≤ .35 behind text) |

## B. Added from research (Envato, VideoBolt, bang-motion, saas-motion-kit, HyperFrames)
| # | Style | Route | Notes |
|---|---|---|---|
| 15 | Poster colour-block | CODE | full-bleed brand colour fields that swap every scene, giant cropped type. `bg:"flood"`, `bg:"solid"` |
| 16 | Editorial light | CODE | paper bg, thin rules, big empty space, calm camera. `bg:"paper", light:true` |
| 17 | Brutalist mono | CODE | black/white, hard grid, mono font, hard cuts, blinking cursor. `bg:"grid"` |
| 18 | Luxury dark | CODE/OMNI | near-black + one gold/brand highlight, slow light sweeps, wide-tracked serif |
| 19 | Grainy gradient | CODE | 2–3 saturated blobs + heavy grain, slow rotation. `bg:"gradient"` + camera drift |
| 20 | Modular layouts | CODE | framed cut-out tiles in a grid, stacked strips, bold type (editorial) |
| 21 | Hybrid 2D + 3D | MIX | flat illustration interacting with a 3D-rendered object (Omni clip inside a flat frame) |
| 22 | Dispersion / glass shapes | CODE | translucent gradient shapes with soft edges drifting; calm modern |
| 23 | Hand-drawn / craft as luxury | CODE | frame-by-frame feel: line wobble, imperfect circles; contrast to generative uniformity |
| 24 | Analog texture overlay | CODE | dust, paper fibre, light artefacts over clean layouts to feel made by a human |
| 25 | Stage cartoon (explainer, no captions) | CODE | one full-frame "stage" per idea, full of moving props, camera only pushes IN (1.08–1.9x), cuts between stages |
| 26 | Screen-tour / UI mockup | CODE | phone/laptop props with content sliding inside, cursor `cursor` prop clicking |

## C. Picking styles for a scene (decision aid)
- **Hook (0–2 s):** Kinetic Typography (4), or a Omni cinematic clip (1), or a prop slam (3). Never a slow fade.
- **Explain a concept / steps:** Isometric (2), SaaS flat (3), whiteboard (8), stage cartoon (25).
- **Numbers / proof:** infographic (12) + counter; poster colour-block (15) for the one big number.
- **Emotion / story:** Omni cinematic (1) or real footage (11); flat characters (7) for "the customer".
- **Contrast / before-after:** split screen, `paper` vs `grid` scene, or a match cut of shape (see `scene-engine.md` transitions).
- **CTA:** brand colour flood (15) + one prop + the follow button.

## D. Transitions that carry meaning (use each once per reel)
Match cut (shape/motion/colour) · Object carry (a prop from scene A becomes part of B) · Type carry (a word becomes the next title) · Cursor carry · Push-through · Whip pan with blur · Dolly-out reveal · Focal iris · Text mask · Split stack · Paper fold / ink bleed · Freeze & rewind · Speed ramp (recipe: `recipes.md` "Speed ramp into a B-roll") · Time-lapse tick. Keep a quiet base of plain hard cuts and spend a narrative transition only where the story turns. (Full atlas: saas-motion-kit `creative/transition-atlas.md`, MIT.)

## E. Motion-led reels (v0.3, from Ziad's 2026-09 references)
Most of the runtime is full motion + typography built only from the spoken words; the speaker appears in a window or at the start/end. How to build it with the engine (`reel.json` `"mode":"motion"`):
- **Chapter worlds:** each idea gets a background world (`sunburst`, `spot`+vignette, `paper`+halftone, `grid`, `stripes`) and one hero object; the world changes when the idea changes.
- **Type is the image:** `sync:true` text with `in:"mask"`, one hero word with `fx` metal / neon / outline, a small `sub` line (two weights), a `scribble` on the keyword.
- **The camera travels:** camera list moves across a bigger layout, 3D tilt `rx/ry` for UI and screen scenes.
- **Texture:** halftone, particles (dust / spark), light sweep, taped photos (`img` `frame:"tape"`), glass UI `panel`s, `orbit`s of props.
- **Speaker as a guest:** `speaker` window events (rounded, glowing border) between scenes, `bg:"none"` scenes to write around him.
- **Sound carries it:** density `rich`, a riser into each chapter, an impact on the hero word (`sound-design.md`).
Keep one hero element per scene and max 3 moving things; spend strong effects on the words that matter.
