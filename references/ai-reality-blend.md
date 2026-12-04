# AI blended with reality: v1.0, 2026-10-07

Ziad: "I don't want the AI scenes to be just something generated and dropped in as B-roll. It can be a full blend with reality: while the
speaker talks something in the frame changes, a transition between reality and AI, or for real estate a picture that starts to build
itself." His own example: `<demo folder>\DEMO .mp4` (92 s, every AI shot Omni Flash; study 2026-10-07 below).

**Using AI at all is a per-reel choice** (offered as an option, never a quota; many reels need none). Then, **default for every AI scene: pick a BLEND first, plain B-roll last.** Write it in `ai_scenes.json` `blend`. The prompt rules stay in
`nano-banana-prompts.md` / `omni-flash-prompts.md`; this file is about HOW the AI shot meets the real footage.

## The blends (pick per moment, never the same one twice in a reel)
| blend | what the viewer sees | how it is made | reel.json |
|---|---|---|---|
| `morph` | the real frame turns into the AI world (or back): his desk becomes a city, the room melts into the beach | start frame = his frame at the cut (`frame.py $P B01 <t>`), optionally end frame = his frame where it returns (`--end <t+slot>`); Omni animates between them | `broll` + `"seamless": true` (no push, no grade, no grain, short cross-blend; `"in"/"out": "cut"` for a hard frame-matched cut) |
| `object` | ONE thing in the real frame changes while the rest stays real: the model on the table lights up and becomes a glowing 3D map, his coffee cup becomes a tiny tower | start frame from his video; prompt "only the <object> changes; everything else, the person and the camera stay exactly still" | `broll` + `seamless`; keep it short or on a pause (see Lips) |
| `behind` | he stays real and keeps talking, the WORLD around him is AI: he stands on the construction site, then in the finished garden | AI background clip (no person in it), his cut-out on top (board: a still matte per board frame; preview / final: `cutout.py` for `behind` beats, run by build_all.py after the board gate) | `broll` + `"behind": true` (+ `veil` 0-0.3 to sit him in) |
| `build` | the thing he talks about builds itself: empty plot -> foundations -> scaffold -> finished tower; a blueprint that turns real | Nano Banana: the FINISHED still first, then edit it backwards into earlier stages (same camera, same light); Omni: start = an earlier stage, end = the next one; chain 2-3 clips | `broll` beats back to back, each `seamless` with `"in":"cut"` so the chain reads as one shot |
| `portal` | the camera pushes INTO something real (his phone screen, a window behind him, the model) and comes out in the AI world | start frame from his video, prompt "the camera pushes into the <screen> and through it into <world>"; exit with a match cut | `broll` + `seamless` on the way in |
| `chain` | one long impossible camera move made of 3-4 clips: aerial over the palm -> down the facade -> onto the terrace | each clip's LAST frame (extract it) is the next clip's FIRST frame | `broll` beats back to back, `"in":"cut"` |
| `hero` | a stylised 3D world for a number or a product: a gold villa on a pedestal with a light ring, a number bursts in | Nano Banana still in the client look (leave room for the number), Omni animates the light/camera only | `broll`, the number and words are CODE on top (scene / counter) |
| `element` | an AI object enters the real frame next to him (a 3D house model floats by his hand) | Nano Banana on a plain solid background -> remove the background -> transparent PNG | scene `img` item (`frame:"cutout"`, `idle:"float"`, `shine`) over `bg:"none"` |
| `restyle` | the real frame becomes a paper-craft / clay / blueprint version of itself for a beat, then back | Nano Banana EDIT of his frame ("turn this exact image into ...; same composition"), Omni from real -> restyled | `broll` + `seamless` |

**AI clips as TRANSITIONS** (speaker -> AI -> motion card and back, Seedance / Omni Flash, the app's "مونتاج AI" option):
`ai-transitions.md`. The blends below are the moments; a transition is the seam between two shots.

## Lips: the one hard rule
Omni regenerates the person: his mouth will NOT follow the voice. So while he is talking and his face is visible:
- use `behind` (real speaker on top, AI only around him), or
- keep a `morph` / `object` clip to 1.5 s or less, or place it on a pause / breath, or where his face is turned or small (`"no_lips": true`).
build.py warns on a `seamless` clip over 1.6 s without `no_lips`. Every AI shot that keeps the speaker uses the fixed sentences of
`omni-flash-prompts.md` "From Ziad's frame": "The attached image is the first frame. Keep the man's face, identity, hair, clothes and
expression exactly as in the first frame. His mouth stays relaxed and closed; he does not speak." plus "Audio: soft room tone only,
no dialogue, no music." (a generated voice makes the model move his lips). Camera locked-off or a very slow push; the change happens
away from his face. `prompt_check.py` makes these an error.

## Making it seamless
- The cut time is in EDIT seconds: cut the frame with `frame.py` from the rough cut AFTER `cut.py` (a frame from the raw take will not
  match). Re-cut the frames if the cut changes. On a graded reel `frame.py` reads the graded cut (patch 152), so grade first; the
  build warns `START FRAME STALE` / `START FRAME FRAMING` when the frame no longer matches the build (`ai-transitions.md`).
- The clip starts on that exact frame: `"seamless": true`, `trim` 0, no push. If Omni drifts in colour in the first frames, keep the
  default 0.12 s cross-blend (`xfade`) or hide it behind a flash / light leak.
- Coming back: give Omni the end frame = his frame at `t + slot` (with `speed` 2: the frame at t + 2 s for a 4 s clip).
- Light match: say the A-roll light in the prompt ("soft daylight from the left like the source image"); for `behind`, generate the world
  with light from the SAME side as on his face and at his camera height, or he looks pasted on (the DEMO's beach shots).
- Sound: the change has a visible cause, so it gets ONE designed sound (a riser into it, a soft hit when it lands, a reversed swell
  coming back); the engine adds none by itself for seamless / behind beats.

## Lessons from Ziad's DEMO (demo, 92 s, 2026-10-07)
What works (keep): the real Palm model in the lobby becomes a glowing gold 3D map (object -> hero, 4.6 s); the presenter placed in the
garden / construction site / glass lobby (behind); a gold villa on a pedestal with a light ring and the price bursting in (hero); "the
project is no longer just a plan on paper" over blueprint lines turning into the real aerial (build); a continuous fly-up of the facade
from 4 clips (chain); the reel opens and closes in the real lobby with the model (reality frames the AI).
What to do better:
- every reality <-> AI switch was a white flash (53.6 s, 58.3 s ...): one flash per reel; the rest morph, portal, match cut or behind
- ~35 s of pure AI montage (54-81 s) with tiny captions and no presenter: break it with her (behind) every 6-8 s and give the facts
  readable type, not 30 px subtitles
- pasted-on presenter (light from another side, no shadow, no contact with the ground): match the light, add a soft contact shadow, veil
- a glass-frame number panel repeated 4 times in a row (810, 750, 750, 3.5): one panel style, but a new staging for each number
- AI text inside the picture went soft: the numbers and words are always code on top

## In ai_scenes.json
Add `blend` (one of the names above), `frame` (start) and `end_frame` when used, and for `behind` say "empty space where the speaker
will stand, light from the <side>, camera at chest height" and "Avoid: people" in the image prompt; the `behind` clip is locked-off
(his cut-out does not move, a moving plate makes him float). `prompt_check.py` checks the fields.

## Lessons from Client J v2 (Dilated Cardiomyopathy, 2026-10-29; read in the review of 2026-11-10)
A voice-over reel with no speaker: 10 AI clips played back to back as `seamless` beats. Two facts to keep for every reel with several AI shots:
- **One master still.** Every shot of that reel was edited from ONE master still (the same subject, look and light), and one clip
  starts on the frame the clip before it ends on (a `chain`). That is why the shots read as one world. So: make the master still
  first, make every other still as an EDIT of it (Nano Banana edit, "same composition, same light"), never a fresh prompt per shot.
- **One generation size per reel.** Its clips came in two sizes: some 1080x1920, most 720x1280 (ffprobe), back to back, so the
  picture goes sharp, soft, sharp from one shot to the next. Pick the size before the first generation (1080 when the tool offers
  it) and regenerate a clip that came out smaller. The build prints `MIXED RES` when the AI clips of a reel differ (patch 152).

## PROVEN on Client I «Palm Springs من الصفر - نسخة 2» (Ziad 2026-11-13: «حلوين كلهم» — approved, no notes)
Use these first on the next reel (Ziad: «لما ريل جديد يجي نجرب فيه ال AI»). Files: that reel's 03_plan/gen/*.py + PROGRESS_v2.md.
- **Foreground pass bridge (recipe 5 + 1):** T01, the camera slides past her into her own olive tree outside, the leaves fill the
  frame, it comes out in the gallery on the REAL next frame. Omni 1.2 Frames, Start = build frame (with the build's zoom), End = the
  real next frame; build `"ramp": true`. No dissolve anywhere.
- **Real push hands over to AI, lands on a code / Blender frame 0 (recipes 2 + 7):** P02 a real crop push into the LED wall behind
  her (its frame 0 MUST match the build's zoom at that second: `fix_p02_start.py`), T02 through the LED dots onto the satellite map
  = the Blender scene's frame 0. Trim Omni's first frames if it pulls back first, blend the start over enough frames that the
  build's ramp (x3) still leaves ~6 OUTPUT frames, and warp + fade the last frames onto the next scene's frame 0.
- **In-place light on her REAL take (recipes 3 + 4):** T03, the scale model lights up on «توقيت دخولك»: Nano Banana edit of the real
  frame = lit model; the lit-minus-real difference added (ADDITIVE, never a ratio) to every real frame under the glass edge, windows
  on left -> right, tracked (phaseCorrelate). Beat: `"behind": true, "cutout": false` (patch 158), made from talk_cut UNZOOMED:
  it then rides the build's zoom and stays under every card (as a top broll it hid the S13 card). Omni with a locked prompt
  changed nothing here.
- Frame check traps found on it: the build shows real shots ~4-10 % BRIGHTER than frames cut from talk_cut, so colour-match an AI
  clip to the PREVIEW (`fix_t01_colour.py`); a window opening right after an AI clip needs `"enter": "fade"` (patch 158).

## Candidate recipes from the AI-moment hunt (2026-11-13, 18 reels read by 3 agents; 1, 2, 3, 4, 5, 7 now proven above, the rest untested)
Full per-reel ideas: `_audit/ai-real-ideas-2026-11-13/{realestate,products,talk}.md` (+ SUMMARY.md). Use these when planning
`ai_scenes.json`; mark which one you used, so Ziad's verdict can promote or drop it.
1. **Real-to-real bridge**: Start AND End frames both real (last frame of shot A, first frame of shot B, or a real B-roll frame); the
   AI only carries the 1-2 s journey between them, ideally inside a silence (gap >= 0.6 s in words.json, a laugh, the tail after
   the last word). Seen in all three groups.
2. **Push first in code, then hand over**: a real crop push takes the face out of frame before the Omni clip starts (check the raw
   resolution for how far the crop can go); the voice runs on, no lips to redraw.
3. **Patch under a natural line**: lock the Omni camera and lay back only the region past a real hard edge (glass top of a model,
   window frame, neon band, top of the frame) with a soft mask; the speaker stays the untouched real take for any length. Track the
   mask on a handheld shot (an object's own outline per frame: `sam2_mask.py`, patch 176).
4. **The room's own light / object is what changes**: a sun patch, a window, a lamp, a neon, a model's windows, a door. Only changes
   that real object could make (lights on, blinds, shadows sweeping, a door opening): Omni keeps the shapes, nothing to dissolve.
5. **The subject's own foreground pass** (Client I's leaf pass made general): mist from a diffuser, fire from an oven, steam, fabric,
   paper, sand gust fills the frame and hides the change.
6. **Generate forward, play reversed**: always generate real -> AI (Omni holds a real Start best); reverse the clip when the story
   has to land on reality.
7. **Land on the next code scene's frame 0**: the AI End still = the first frame of the code / Blender scene that follows.
8. **Never generated**: a sponsor's product body (a car shows only as dust, headlights, a door seam), a real person who was not
   filmed, signs / logos / letters (lay the real ones back over the AI clip; glow in code), faces on a wall of photos.
Shot type -> blend: locked tripod -> `behind` matte or a region patch; handheld selfie -> push into an object / portal; no camera
footage (voice-over over scans) -> a shape match scan -> AI (X-ray -> organ).
