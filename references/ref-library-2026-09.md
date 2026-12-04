# Reference library (Ziad's 20 favourites, watched 2026-09-29)

How this was made: each reel was opened, sampled every ~2.6 s into a contact sheet and studied frame by frame. Sound was measured with WebAudio (event density and type only, see the last section). Transitions between sampled frames are inferred, so treat them as observations, not specs. Every "steal" maps to a feature of the engine (right column of the table at the end).

## The 20, one line each
| # | Account (reel) | Length | What it does | Steal |
|---|---|---|---|---|
| 1 | orladentcamp (chess-eagle promo) | 85 s | Cinematic ad in chapters. Each chapter is its own world: dark 3D hero object, then paper/halftone collage with flags and newspapers, then violet glass UI panels with rows and tags, then the speaker in front of a UI wall, gold chevron ribbons between chapters, brand end card | chapter worlds, glass UI panels, halftone cutout collage, ribbons |
| 2 | branceagency (doctor) | 33 s | Talking head with a neon-blue Arabic keyword next to her face, hologram people rows (one lit), social icons orbiting the speaker, blurred gold logo end card | orbit ring of props around the speaker, neon glow words, row of `person` props |
| 3 | earn.edits ("The Scream") | 42 s | No talking head. One hero object per idea (painting) in a changing room: gallery wall with spotlights, collage, grid paper, cutting mat with a hand. Tiny typographic annotations (Oil, Pastel, Paper; 1892 with a red underline). Object multiplies into 4, a censor bar stamps it. Ends on a tactile CTA scene (hands placing icons round a search bar) | hero object plus tiny labels, room per idea, object multiply, stamp, hands props |
| 4 | real-estate coach (sit-down) | 65 s | Restraint. Long bare stretches, small text at chest level, then big outlined numbers (2014, 2026, $49 MILLION) as events, screenshot stacks, screen-in-screen inserts | big number as an event, bare stretches, screenshot stacks |
| 5 | waled.edits (raw vs final) | 25 s | Arabic editorial paper look: cream paper, halftone cutout, orange block, thick Arabic headline, red scribble circles, an orange flood scene for "because" (لأنه) with a clock | paper plus orange flood, scribble circle, headline plus cutout |
| 6 | namaads (list of 5) | 33 s | Numbered list: giant rotated number badges, bilingual pill labels (Arabic bold, Latin small caps), yellow flood with halftone, text tilted along the body | rotated number badge, bilingual pill, brand flood with halftone |
| 7 | motionmixstudio (UGC) | 31 s | Neon script plus metal block type ("UGC" stacked vertically), speaker cloned, colour grade shifts to magenta on a new section, type passes behind the body | script plus block combo, vertical stacked word, metal/neon type, grade per section |
| 8 | alirezakavoosy (Trend) | 16 s | Dark room. Orange metal 3D word with sparks and crosshair guides with glowing corner nodes, giant type behind the speaker, glass UI panel; small plain captions between the big hits | metal type with sparks, guide grid with nodes, plain captions between events |
| 9 | renuka.mktg (doctor's content) | 44 s | Talking head cut with white full-screen graphic scenes: a prescription form, "3 THINGS" in an inverted triangle, a "+" answer box, a phone in an orange oval; one orange brand colour | white flat scenes as breathing space, UI form elements, one brand colour |
| 10 | Persian pink reel (Mini Marco) | 59 s | Cut-out speaker on flat pink, sunburst backdrops, scale play (tiny speaker next to a huge one), environment swaps (basketball court, studio), tilted ribbons, big number "18", phone frame insert | sunburst, scale play, ribbons and stickers, big number |
| 11 | moayad_motion_district (#sounddesign) | 36 s | Before/after breakdown. After: portrait window with a glowing amber border, yellow glow Arabic keywords, small ring/star accents. Sound design is the subject (1.46 sound events per second) | glowing frame border, ring and star accents |
| 12 | 1ykkkkk (before/after) | 30 s | Rounded speaker window with brand frame, gold glow Arabic words with slight distortion, chevron arrows sliding across | rounded window layout, chevron arrows, glow words |
| 13 | a22c Prime (brown studio) | 28 s | Sit-down speaker, alternating wide and medium framing, big elegant Arabic words at left or right of the body with a tiny sub line, thin circle arcs and fine lines, big PRIME wordmark | wide/medium alternation, fine arcs and lines, wordmark punch |
| 14 | isayevch (3D screen tour) | 42 s | The room flips into 3D: the After Effects screen sits on a tilted plane and the camera moves through it; warm blur and white-out transitions; number counter | perspective tilt scene, blur/white-out transition |
| 15 | gozmotion.ae (Godfather) | 13 s | Grey studio paper. Each scene is under 2 s: b/w photo cutout, then one concept icon (scales), then a newspaper unfolding. Small quote text at the left. Diagonal soft shadows | photo plus one concept icon plus small quote, newspaper unfold |
| 16 | a22c (red) | 27 s | Red backdrop with radial burst rays, seated speaker, white words at her sides, PRIME glitch reveal, accent sub line | sunburst backdrop, words at the sides of the body, glitch wordmark |
| 17 | jimmy.vision (editing system) | 47 s | Chapters as poster cards (blocky cutout "editor", list of names, HUD clock with crosshair, giant blurred letters), then long speaker-only stretches with tiny subtitles and one bigger emphasis word ("system", "$2,000") | poster cards, HUD crosshair, emphasis word bigger than the rest |
| 18 | ameliatherealtor1 (walking) | 30 s | Mid-size kinetic words with one colour per word, viewfinder brackets, floating screenshot cards (New listing, For Sale), social icons | per-word colour, viewfinder brackets, floating cards |
| 19 | 7p.w3 (compound) | 30 s | Speaker in front of a model; giant outlined number ("16 مليون") behind, a bold Arabic title with a light subtitle line (two weights) | two-weight title, giant outlined number |
| 20 | imzache (hooks) | 37 s | One big word per beat over B-roll cutaways (hand, sea, silhouette); yellow glow highlight words; face-tracking bracket box; bookmark icon | word per beat over B-roll, face-track bracket, save icon |

## What stands out (the five things to copy first)
1. **Every idea gets its own world.** A background plus one hero object that belongs to the idea (painting, scales, chess eagle). The world changes when the idea changes. Rooms, not cards.
2. **Text is an object in the scene.** Metal or neon type, giant outlined numbers, tilted ribbons, tiny annotations next to the hero object. Small captions at the bottom are the weakest use of text.
3. **The camera goes through the scene.** Perspective tilt, push-through, blur or white-out transitions. Nothing sits flat.
4. **Sound is a second language.** About 1 to 1.5 sound events per second: half swishes, a third hits, the rest UI/mid sounds. A big hit lands on every chapter change.
5. **Restraint.** The good talking-head reels leave long bare stretches with tiny subtitles, so the big events land.

## Sound measurement (WebAudio, 0.17 s resolution, so density and type only)
| Reel | Length | Events | Per second | Swish / hit / mid |
|---|---|---|---|---|
| orladentcamp | 74 s measured | 78 | 1.06 | 45 / 8 / 25 |
| earn.edits | 42 s | 59 | 1.40 | 22 / 23 / 14 |
| moayad (#sounddesign) | 36 s | 52 | 1.46 | 28 / 19 / 5 |

The engine's target is 1.0 to 1.5 events per second in scene-heavy stretches and about 0.5 in bare speaker stretches (`sound-design.md`).

## From reference to engine
| Pattern | Where it lives in v0.3 |
|---|---|
| chapter worlds, room per idea | `scene` `bg` (paper, grid, dots, flood, sunburst, spot, halftone) plus `hero` recipes in `scene-engine.md` |
| glass UI panels with rows | item kind `panel` |
| metal / neon / outline / ribbon / mask type | text `fx`: `metal`, `neon`, `outline`, `ribbon`, `script`, `stack` and `in:"mask"` |
| tilted 3D plane, push-through | scene `camera.rx/ry`, `tilt` on items |
| speaker as window, hidden, or shrunk | reel `speaker` layout track |
| orbit of icons round the speaker | `orbit` item |
| screenshot / photo cards, cutouts | item kind `img` (frame: paper, tape, phone) |
| scribble circle, underline | item kind `scribble` |
| sparks, dust | scene `particles` |
| text lands on the word said | `@word` anchors (`sync`) |
| sound density, variety, ambience | `sound.py` plus the expanded SFX kit |
| safe margins | clamp in `build.py` plus `safe_check.py` |

## Not copied on purpose
- Environment swaps behind a cut-out speaker (needs a clean matte or green screen). Route it through Omni or real footage when a client wants it.
- Text behind the speaker needs a person matte. Available as an optional step when `rembg` or MediaPipe segmentation runs on Ziad's PC (`references/tools-setup.md`).
- Anything that reproduces another creator's exact layout. These are patterns, not templates.
