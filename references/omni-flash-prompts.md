# Omni Flash / Veo prompts (clips): v2.0, 2026-10-18

> How the AI shot meets the real footage (morph, behind, build, portal ...): `ai-reality-blend.md`. Plain B-roll is the last choice.
> Stills and start frames: `nano-banana-prompts.md` (the concept and the LOOK line come from there). Settings: `omni-pipeline.md`.
> `scripts/prompt_check.py $P` checks every prompt before Ziad sees it; fix every ✗.
> AI clips as transitions between his footage and the motion cards (first + last frame, Seedance or Omni): `ai-transitions.md`.

v2 (2026-10-18): Ziad wants a short description from him to become a prompt that gives a clearly better clip. The v1 prompts were
right in spirit but loose: no brief, timing as prose, no audio line (the model then invents a voice or music, and a face may start
talking), long "no ..." lists (Google's guides: describe the wanted state, keep the exclusions short), no fixed wording for his face.

## What the generators are (Flow runs both)
- **Omni Flash** (`gemini-omni-1.1-flash`): ONE continuous shot, 3-10 s (we plan 4 s), 9:16. Takes a first frame, a last frame and
  reference images; can EDIT a clip it made, turn by turn ("keep everything the same, but ..."). Good at: one camera move, organic motion
  (cloth, liquid, smoke, hair, light), cause and effect, a transformation between a first and a last frame. Bad at: several shots in
  one clip, text, hands doing fine work, crowds, fast choreography, a face that must stay exact during a big move.
- **Veo 3.1** (Flow, or the API): 4 / 6 / 8 s, 9:16, first + last frame ("Frames to video"), "Ingredients to video" (reference images
  for a character, product or place). Official formula: cinematography + subject + action + context + style. Veo also reads `[00:00-00:02]`
  timestamps as separate shots: we do NOT use that for a reel slot (one beat = one shot), only for a 2-shot test Ziad asks for.
- Both generate sound: the reel mixes its own, but say the audio anyway (below) or the model adds speech or music and moves lips.

## Step 0: from Ziad's description to the brief (fill it before writing a word of prompt)
Ziad usually writes one Arabic line ("عايز الكوباية تتحول لبرج وهو بيتكلم عن العقارات"). Turn it into this brief, in your head or in
`ai_scenes.json` `why` / `concept`. Every empty slot is a vague clip.
| slot | answer with | example |
|---|---|---|
| SAID | the spoken words the shot sits under | «عقارات؟» at 12.4 s |
| IDEA | the concept picked from 3 (`nano-banana-prompts.md` step 1) | his coffee cup turns into a glass tower |
| SUBJECT | the ONE thing that moves + its material | a white ceramic cup -> a slim glass tower with warm-lit windows |
| BEAT | what happens, with its physical cause, split over the seconds | 0-1 s still, 1-3 s it grows upward, 3-4 s the windows light up |
| CAMERA | one move + its speed, the framing, the lens | locked-off, medium close-up, 50mm |
| LIGHT | direction / quality / colour, matched to his A-roll | soft window light from the left, as in the frame |
| LOOK | the reel's one look line (only for text-to-video) | "Photoreal commercial ... subtle film grain" |
| SLOT | `use` trim / speed / full + the seconds on screen | trim, 1.5 s on screen |
| KEEP | what must not change (his face, the room, the table) | the man, the desk, the room stay exactly as in the first frame |
| AVOID | max 6 things this shot tends to break | text, new objects, warped hands |

## The template (copy it, fill it, delete the brackets)
**A. Image to video (the default: a Nano Banana still or his frame as the FIRST frame).** The picture already fixes the subject, look and
composition: describe only TIME. Never re-describe the picture (no "9:16 photograph of", no look line): it fights the frame.
```
[CAMERA: one move + speed, e.g. "Locked-off camera, medium close-up, 50mm."] [SUBJECT named in a few words, e.g. "The white cup on
the desk"]: [0-1s] [the start state, often still]. [1-3s] [the ONE action with its cause]. [3-4s] [the payoff: it settles / a light
hits / a stop]. [Secondary motion, max 2: steam, dust in the light, a shadow moving]. [KEEP: "The man, the desk and the room stay
exactly as in the first frame."] [Face line, when a person is in the frame: see "From Ziad's frame"]. Audio: soft room tone only, no
dialogue, no music. One continuous shot, no cuts. Avoid: [max 6, e.g. text, letters, new objects appearing, warped hands].
```
**B. Text to video (no still: only when a still would not help).** First half = the still recipe as sentences (subject + material,
setting, light, lens and framing, the LOOK line), second half = template A from the camera on. Prefer A: the still is cheap to redo.
**C. First + last frame (morph, controlled reveal, return to his frame).** Two matching stills (`nano-banana-prompts.md` "start + end").
Describe the JOURNEY in one move: "The camera holds. [1-3s] The key slowly unfolds into an open front door; warm light spills out.
[3-4s] It settles on the last frame." Say "ends exactly on the last frame".

Length: 50-110 words. Verbs carry it; adjectives do not. Full sentences, not tag lists.

## The parts, how to write each
1. **Camera, one move only, with speed and framing.** Vocabulary: very slow push-in / pull-out, dolly left / right, crane up / down,
   orbit 30 degrees, top-down rotate, rack focus from foreground to subject, locked-off, subtle handheld drift, a short snap zoom at
   the end. Framing: extreme close-up, close-up, medium close-up, medium shot, wide. Lens: 24mm (space), 35-50mm (natural), 85-100mm
   (product, compression), macro. Speed words: very slow, steady, easing out, accelerating toward the end. Two moves = two clips.
2. **The beat over the seconds** (`[0-1s] ... [1-3s] ... [3-4s] ...`): this is what makes the useful 1.5-2 s predictable. Put the
   strongest moment between 1 s and 3 s for `trim`; one smooth move for `speed`; a payoff at 3-4 s for `full`. Never time past the
   clip length (`settings` says 4 s = nothing "at 6 s").
3. **Cause, not adjectives**: "the liquid spills toward the camera because the cup tips", "the paper buildings unfold upward one after
   another from left to right", not "dynamic, energetic movement".
4. **KEEP, stated positively** (the official guides: describe the wanted state): "the background and the table stay perfectly still",
   "the room stays exactly as in the first frame". This works better than "no background movement".
5. **Audio line, always**: "Audio: soft room tone only, no dialogue, no music." (`ai-reality-blend.md`: a generated voice moves lips).
6. **One continuous shot + a SHORT avoid list** (max 6): text, letters, logos, new objects appearing, warped hands, camera shake.

## From Ziad's frame (his real frame is the first frame; the speaker must stay himself)
The fixed sentences (copy them word for word; `prompt_check.py` looks for them):
- "The attached image is the first frame." (and "The second image is the last frame." when there is one)
- "Keep the man's face, identity, hair, clothes and expression exactly as in the first frame." (woman / person as fits)
- "His mouth stays relaxed and closed; he does not speak." (the voice is the real take; Omni cannot lip-sync)
- "Light stays as in the first frame: <soft window light from the left>."
Rules that keep the face: the camera is locked-off or a very slow push (a fast orbit redraws the face), the change happens AWAY from
the face (his hand, the desk, the window, the background), the face is small or turned when the change is big, the clip on screen is
<= 1.5 s or on a pause (`no_lips`). For a long change while he talks, use `behind` instead (his real cut-out on top).

## Plan the clip for the slot (`ai_scenes.json` `use`)
- `trim`: the best 1.5-2 s are used: the action peaks between 1 s and 3 s, never at 0 s (the first frames often drift).
- `speed`: the whole move at 1.25-2.5x (`"speed": 2.5`): describe a slow, smooth move; fast moves sped up look broken (no "fast", "whip").
  The clips are 24 fps: 1.25x and 2.5x are the clean speeds (one source frame per reel frame); the build snaps other free speeds to
  them when the clip still fills the slot (patch 131, `reel-json.md` broll `speed`).
- `full`: the scene is 4 s long: the clip needs a payoff at the end (a reveal, a stop, a light hitting).

## Redo by EDIT, not by a new prompt
When 80 % of a clip is right, Ziad edits it in the same Flow / Omni thread with ONE change per turn: "Keep everything the same, but
slow the push-in to half the speed." / "... but the windows light up one by one, bottom to top." / "... but warm up the light." Write
that line into `ai_scenes.json` `redo_prompt` with the `reason`. A new prompt only when the concept itself failed.

## Moves that look designed, not generated (pick by the concept, vary between reels)
Reveal by depth (rack focus), scale reveal (macro detail -> pull out: the brick is a building), transform (first + last frame, one
object becomes another), assembly (parts fly in and lock in order, a final settle), light as the action (a beam sweeps and reveals),
gravity beat (something drops and lands at ~1 s), parallax push (foreground / subject / background layers, slow push-in), match-cut start
(the clip opens on a shape matching the last frame before it).

## Banned and risky words (`prompt_check.py` flags them)
Filler: cinematic, epic, stunning, beautiful, amazing, breathtaking, gorgeous, masterpiece, 4k, 8k, ultra realistic, hyper detailed,
trending, award winning, moody, vibrant, professional, dramatic, dynamic: say what is on screen instead. Vague: something, stuff,
things, various, some kind of, nice, cool, aesthetic. Several shots: "cut to", "next shot", "montage", "multiple angles", "fast-paced",
"scene changes". Arabic in a prompt: never (the models then try to letter it).

## Worked examples (talking-head reels; each one passes `prompt_check.py`)
**1. `object` from his frame: real estate, «عقارات؟» (use: trim, 1.5 s on screen, on a breath)**
- IDEA: the white cup on his desk grows into a glass tower. Start frame: `frame.py $P B01 12.4`.
- prompt: `The attached image is the first frame. Locked-off camera, medium shot, 35mm. The white cup on the desk: [0-1s] it stands
  still. [1-3s] it stretches upward into a slim glass tower with warm-lit windows, as if growing from the saucer. [3-4s] the windows
  light up from the bottom floor to the top. Keep the man's face, identity, hair, clothes and expression exactly as in the first frame.
  His mouth stays relaxed and closed; he does not speak. Light stays as in the first frame. Audio: soft room tone only, no dialogue,
  no music. One continuous shot, no cuts. Avoid: text, new objects, warped hands.`

**2. `portal` from his frame: an online shop, «كل ده من الموبايل» (use: full, 4 s)**
- IDEA: the camera pushes into the phone in his hand and comes out in a bright shop. First frame his frame, no last frame.
- prompt: `The attached image is the first frame. Steady push-in toward the phone screen in his hand, accelerating toward the end, 35mm.
  [0-1s] the push starts slowly; the man stays in focus. [1-3s] the screen fills the frame and its light grows warm. [3-4s] the camera
  passes through the glass into a sunlit shop with wooden shelves and folded shirts, and the move eases to a stop. Keep the man's face,
  identity, hair, clothes and expression exactly as in the first frame. His mouth stays relaxed and closed; he does not speak. Audio:
  soft room tone only, no dialogue, no music. One continuous shot, no cuts. Avoid: text, logos, readable screen UI.`

**3. `hero` still -> clip: a number, «+40 عميل» (use: speed 2; the number is CODE on top)**
- IDEA: 40 matching white coffee cups in a perfect grid, one teal. Still from `nano-banana-prompts.md` example 3.
- prompt: `Very slow push-in over the 4 seconds, top-down. The grid of white cups: [0-1s] everything is still in soft light. [1-3s] a
  warm beam of light sweeps across the grid from left to right. [3-4s] the beam stops on the single teal cup, which catches a bright
  highlight. Thin steam rises from the teal cup. The cups and the table stay perfectly still and solid. Audio: soft room tone only, no
  dialogue, no music. One continuous shot, no cuts. Avoid: text, numbers, new objects appearing.`

**4. `behind` background plate: he "stands" in the finished garden, «ده شكل الكمبوند بعد التسليم» (use: full)**
- The still has no people and room where he stands (`nano-banana-prompts.md` example 4). The camera must be locked: his cut-out does not
  move, so a moving background makes him float.
- prompt: `Locked-off camera at chest height, 35mm, the frame does not move. The empty garden path: [0-1s] still, late-afternoon sun from
  the left. [1-3s] the palm leaves sway gently in a light breeze and the water in the fountain ripples. [3-4s] a soft gust moves the
  leaves once more and settles. The path, the buildings and the light stay exactly as in the first frame; the centre of the path stays
  empty. Audio: soft room tone only, no dialogue, no music. One continuous shot, no cuts. Avoid: people, text, camera shake.`

**5. `restyle` first + last frame: his room becomes paper-craft and back, «الفكرة كلها على الورق» (use: trim, 1.4 s, no_lips)**
- First frame = his frame at 30.2 s, last frame = the Nano Banana EDIT of it into paper-craft (`nano-banana-prompts.md` "From his frame").
- prompt: `The attached image is the first frame. The second image is the last frame. Locked-off camera, medium shot, 35mm. [0-1s] the
  room stays real. [1-3s] starting at the walls and moving toward the man, every surface folds into layered paper cut-outs with soft
  shadows. [3-4s] it settles exactly on the last frame. Keep the man's face, identity, hair, clothes and expression exactly as in the
  first frame. His mouth stays relaxed and closed; he does not speak. Audio: soft room tone only, no dialogue, no music. One continuous
  shot, no cuts. Avoid: text, flicker, warped hands.`

## Before -> after (CUTS 2026-10-07, S4 «برودكت أو سيرفس»)
- Was: "Hand sets the box down, the phone on tripod holds still, slow camera push-in, soft teal light flicker" (a hand doing fine work,
  no timing, "flicker" = random, a literal picture of the words, no audio line).
- Now (still = the seesaw in `nano-banana-prompts.md`, use: speed 2): `Locked-off camera with a very slow push-in over the 4 seconds,
  85mm. The wooden seesaw: [0-1s] it rests tilted down to the left. [1-3s] the left end slowly rises and the seesaw settles perfectly
  level with a small soft bounce. [3-4s] the warm rim light brightens once on the brass bell. Fine dust drifts in the light. The
  background and the objects stay solid and still. Audio: soft room tone only, no dialogue, no music. One continuous shot, no cuts.
  Avoid: text, new objects.`
