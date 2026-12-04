# Nano Banana prompts (stills and start frames): v2.0, 2026-10-18

> How the AI shot meets the real footage (morph, behind, build, portal ...): `ai-reality-blend.md`. Plain B-roll is the last choice.
> Clips from these stills: `omni-flash-prompts.md`. `scripts/prompt_check.py $P` checks every prompt before Ziad sees it.

Ziad 2026-10-07: "the prompts and the AI pictures are not smart or creative enough" (literal translations of the words, "cinematic"
filler, no lens, no text space, no look line, no alternative). v2 (2026-10-18) adds the brief, a fixed template that opens with a verb,
material words, a short avoid line, labelled reference images and fixed wording for an edit of his own frame.

Models (Flow and the Gemini app): **Nano Banana** = Gemini 2.5 Flash Image; **Nano Banana 2** = Gemini 3.1 Flash Image (fast, good);
**Nano Banana Pro** = Gemini 3 Pro Image (best light, detail and reference handling: hero shots, several reference images, edits of
his frame). All read **full sentences much better than keyword lists**: brief it like a director briefs a photographer. Set 9:16 in the
tool AND say it in the prompt. Up to 14 reference images; name each by its role.

## Step 1: the concept (before any prompt)
Never write the prompt straight from the spoken word. For every AI scene write THREE one-line concepts, then pick:
1. **Literal**: the thing that was said, shot well (the safe fallback).
2. **Metaphor / visual pun**: the idea shown through something else. "المونتاج أهم حاجة" -> a film strip tied into a ribbon around a
   gift box; "عقارات" -> a house key that is itself a tiny skyscraper; "+40 عميل" -> 40 matching coffee cups lined up, one of them teal.
3. **Bold look**: the literal or the metaphor pushed by one strong device: scale shift (a miniature city on a desk), material swap (a
   building of folded paper, a camera carved from teal glass), impossible physics (objects floating in a perfect grid, a frozen splash),
   top-down knolling, one object on a seamless sweep in the brand colour, tilt-shift miniature, a diptych (before | after), a macro
   texture so close it becomes abstract.
Pick the one a viewer understands in under 1 s AND that nobody else would have made. The picture must still SAY the spoken line: a
metaphor is fine when the line is obvious in it (key-skyscraper = real estate); a mood shot that only feels right is not (Locanda
rejected one on 2026-10-06: "ملوش علاقة بالكلام"). If the client's notes.md Rejects say literal only, pick 1 and push it with 3's look.
Write it into `ai_scenes.json` as `concept`, the runner-up as `alt_concept` with its own `alt_image_prompt`.
Sources: your own wide visual knowledge (editorial photography, Apple / Nike / Spotify campaigns, magazine covers, surreal product
photography, Arabic street and home details), then Ziad's references for the direction. Never only his refs.

## Step 2: one LOOK line for the whole reel
If the client has an approved look (`<client>/style.json` `look.ai_look`), use it. Otherwise write one look sentence in `reel_map.md`
and copy it word for word into every text-to-image prompt (and `ai_scenes.json` `look`). It fixes medium, light, palette and grade.
- **Photoreal commercial**: "Photoreal commercial still, soft key light from the left, deep teal shadows and warm orange highlights,
  clean matte surfaces, subtle film grain"
- **3D clay**: "Soft matte clay 3D render, rounded forms, studio softbox light, pastel teal and peach palette, gentle ambient occlusion"
- **Paper craft**: "Layered paper cut-out diorama, visible paper fibres and soft drop shadows between layers, warm top light"
- **Editorial collage**: "Editorial collage, black and white photo cut-outs with torn edges on flat teal paper, halftone texture, one
  orange accent"
- **Glass and chrome**: "Frosted glass and brushed chrome objects, caustic light patterns, dark teal backdrop, crisp reflections"
- **Tilt-shift miniature**: "Tilt-shift miniature photograph, high angle, very shallow focus band, saturated toy colours"
- **Neon night**: "Night scene, wet asphalt, teal and orange neon reflections, light haze, high contrast"
- **Film stock** (a camera name changes the whole picture): "shot on a Fujifilm medium-format camera, natural colour, fine grain" /
  "cheap disposable camera with direct flash" (raw, nostalgic)
Match the A-roll: a warm tungsten room gets a warm look; never a cold blue AI picture next to a warm room.

## Step 3: the template (as sentences, in this order)
```
Create a vertical 9:16 [photograph / 3D render / paper diorama] of [SUBJECT + MATERIAL + one telling detail], [STATE: what is
happening at this instant]. [SETTING, as simple as it can be: "on a seamless dark-teal paper sweep"]. [LIGHT: direction, quality,
colour]. [CAMERA: lens + angle + depth of field, e.g. "100mm macro, eye level, shallow depth of field"]. [LOOK line]. [COMPOSITION for
9:16 + the Arabic text: "The <subject> sits in the lower half; the top third is empty plain <colour> background for a headline."]
[EMPTY STATES said positively: "The background is plain and empty."] Avoid: text, letters, logos, watermark, people [max 6].
```
- Open with a verb ("Create", "Generate"; for an edit "Using the attached ...") and the subject in the first clause: the model weights
  the first clause most.
- Material, not just the object: "a brass house key", "a matte white ceramic cup", "navy blue tweed", not "a key", "a cup", "a suit".
- Say empty things as what they are ("an empty street", "a plain teal wall") and keep the avoid line short.
- Composition: subject in the middle or lower third; say which third is empty for the headline; with `behind` say where he will stand.
- Length: 60-120 words. Shorter is vague, longer starts to fight itself.

## From his frame (an EDIT of `04_assets/refs/<ID>_start.png`: restyle, object, the last frame of a morph)
Use Nano Banana Pro. Fixed sentences (copy them; `prompt_check.py` looks for "keep ... face"):
```
Using the attached image (a frame from the speaker's video), change only [THE ONE THING: "the white cup on the desk into a slim glass
tower with warm-lit windows"]. Keep the man's face, identity, hair, clothes, expression and pose exactly the same. Keep the room, the
framing, the camera angle and the light exactly the same. Vertical 9:16. Avoid: text, letters, extra fingers.
```
For a restyle: "Turn this exact image into [a layered paper-craft diorama]; same composition, same pose, the man's face stays
recognisable as the same person." Never ask an edit to "improve" or "beautify" his face: it becomes another person.

## Start + end frame pairs (for a controlled move, a build, a morph)
Generate the START, then EDIT it into the end in the same thread ("Same scene, same camera, same light; the key has turned into an open
door") so the two match. For `build`: make the FINISHED still first, then edit it backwards (scaffold, foundations, empty plot).

## Reference images (consistency across scenes)
Name each by its role at the start: "Using the first attached image as the mascot (same proportions, colours and material) and the
second as the room, create ...". For a product or character in several scenes: generate the first image, then pass it as the
reference for the next ones. Same look line, same lens family, same palette words in every prompt.

## Rules that save regenerations
- **No Arabic (or any) text in the picture.** The models letter Arabic now, but it is still unreliable and it fixes the words before the
  edit is final: the text is code, on top. English only when it IS the idea and short (a sign that says "OPEN"); still prefer code.
- No other real people, celebrities, client faces not in his footage, real brand logos.
- Hands: at most one, simply posed, or none. Screens: "the screen shows soft abstract light" (never readable UI).
- Leave space: an image that fills every pixel leaves no room for the reel's typography.
- Editing beats regenerating: at 80 % right, ask for the ONE change in the same chat ("make the background darker teal, keep everything
  else exactly the same").
- A start frame for a clip: compose for the move that follows (room on the side the camera travels to; the subject off the edge if it
  will grow).

### Banned filler (prompt_check.py flags it)
cinematic, epic, stunning, beautiful, amazing, breathtaking, gorgeous, masterpiece, 4k, 8k, ultra realistic, hyper detailed, highly
detailed, trending, award winning, moody, vibrant, professional, dramatic, dynamic; vague: something, stuff, things, various, some kind
of, nice, cool, aesthetic. Replace each with what it means: "cinematic" -> "anamorphic 40mm, low key light, teal shadows"; "moody" ->
"one hard light from the left, the right half falls into black".

## Worked examples (each passes `prompt_check.py`)
**1. «عقارات؟» (CUTS 2026-10-07 S2): metaphor + bold look.** Was: "A modern residential tower at golden hour ... cinematic ...".
`Create a vertical 9:16 product photograph of a single brass house key standing upright on its ring, its blade shaped as a slim glass
skyscraper with tiny warm-lit windows. The key stands on a seamless dark-teal paper sweep. Hard warm sunlight from the upper right
throws a long tower-shaped shadow across the floor to the left. 100mm macro lens, eye level with the key, shallow depth of field.
Photoreal commercial still, deep teal shadows, warm orange highlights, subtle film grain. The key sits in the lower half; the top third
is empty plain teal for a headline. Avoid: text, letters, logos, people.`
- alt: a miniature city of white towers rising out of a phone screen like a pop-up book (tilt-shift, 45 degrees, 50mm).

**2. «برودكت أو سيرفس» (S4): the seesaw.**
`Create a vertical 9:16 photograph of a small oak seesaw on a seamless dark-teal sweep: on the left end a matte white product box, on the
right end a brass service bell, the seesaw tilted down to the left. Soft key light from the upper left, warm orange rim light from the
right. 85mm, eye level, shallow depth of field. Photoreal commercial still, deep teal shadows, warm orange highlights, subtle film
grain. The seesaw sits in the lower third; the top half is plain teal for a headline. Avoid: text, logos, people.`

**3. «+40 عميل»: a hero still for a number (the number is code).**
`Create a vertical 9:16 top-down photograph of forty matte white ceramic coffee cups in a perfect grid of five by eight on a pale oak
table, every cup identical except one glazed deep teal in the fourth row. Soft even daylight from the left, short soft shadows to the
right. Top-down flat lay, 50mm, everything sharp. Photoreal commercial still, deep teal shadows, warm orange highlights, subtle film
grain. The grid fills the lower two thirds; the top third is empty plain oak for the number. Avoid: text, numbers, logos, people.`

**4. `behind` plate: «ده شكل الكمبوند بعد التسليم».**
`Create a vertical 9:16 photograph of an empty garden path in a finished residential compound, low white villas and tall palms on both
sides, a small stone fountain on the right. Late-afternoon sun from the left, long soft shadows to the right, matching the window light
on the speaker's face. 35mm, camera at chest height, deep focus. Photoreal commercial still, deep teal shadows, warm orange
highlights, subtle film grain. The centre of the path in the lower half is empty space where the speaker will stand; the top third is
open sky for a headline. Avoid: people, text, logos, cars.`

**5. From his frame (the last frame of a `restyle`): «الفكرة كلها على الورق».**
`Using the attached image (a frame from the speaker's video), turn this exact image into a layered paper-craft diorama with visible paper
fibres and soft drop shadows between layers. Keep the man's face, identity, hair, clothes, expression and pose exactly the same and
recognisable. Keep the room layout, the framing, the camera angle and the soft window light from the left exactly the same. Vertical
9:16. Avoid: text, letters, extra fingers.`
