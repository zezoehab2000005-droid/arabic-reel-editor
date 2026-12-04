# AI scenes: the files, the hand-off to Ziad, settings (Google Flow / Gemini Omni Flash)

> **The prompt rules live in `nano-banana-prompts.md` (stills) and `omni-flash-prompts.md` (clips); how the shot meets the real footage
> lives in `ai-reality-blend.md`.** This file is only the formats and the hand-off. Check every prompt with `scripts/prompt_check.py $P`.
> When AI is allowed and how long a shot may be: SKILL.md non-negotiable 3.

**v1 is manual:** Claude writes the prompts, Ziad generates them in Flow (or uploads them in the app), each saved as `04_assets/ai_broll/<ID>.mp4` (or .png/.jpg for a still).
**v2 (later):** the Gemini API model `gemini-omni-1.1-flash` (3-10 s per clip, 9:16, up to 1080p, image refs as first/last frame). Every clip carries an invisible SynthID watermark. Pricing needs checking on the account.

## What Claude hands Ziad for every AI scene (in the chat message itself, not only in a file)
(a) its ID and where it lands, (b) when it starts from his video: the frame, cut with `python $S/scripts/frame.py $P <ID> <time> [--end <time>]`
(-> `04_assets/refs/<ID>_start.png`, from the rough cut; say which moment it is), (c) the copy-paste prompt in English (motion-only when a
first frame is attached: the `omni-flash-prompts.md` template, timed `[0-1s] ... [1-3s] ... [3-4s]`, an audio line, a short avoid
line), (d) the settings and the file name. A frame with the speaker's face: the fixed "From Ziad's frame" sentences (keep the face,
identity, hair, clothes and expression exactly; mouth closed, he does not speak; lips rule in `ai-reality-blend.md`).

## 03_plan/ai_scenes.json (the app's AI card reads it)
```json
[{"id": "B01", "at": "12.4s @كلمة", "why": "one Arabic line: what the scene shows and why AI",
  "blend": "morph|object|behind|build|portal|chain|hero|element|restyle|broll",
  "concept": "...", "alt_concept": "...",
  "image_prompt": "English still prompt for Nano Banana, or an EDIT of his frame ('Using the attached image ...'), or \"\" when the
                   frame goes straight to the clip", "alt_image_prompt": "...",
  "image_from": "A01 (the scene whose still 'the attached image' is; required for every edit, \"\" for a still from scratch)",
  "style_ref": "A01 (a still sent ONLY for the look of a new picture, or \"\")",
  // prompt_check.py fails a loop (A02 edits A01 while A01 edits A02, 2026-10-29): the first still of every chain is made from scratch
  "prompt": "English MOTION prompt for Omni Flash", "alt_prompt": "...",
  "look": "the client look's ai_look line", "use": "trim|speed|full",
  "animate": true, "frame": "04_assets/refs/B01_start.png", "end_frame": "",
  "settings": "9:16 · 1080p · 4s", "tool": "Omni Flash | Veo 3.1 | Seedance 2.0 | Nano Banana Pro",
  "redo": false, "reason": "", "redo_prompt": "Keep everything the same, but <one change> (an edit turn, not a new prompt)"}]
```
- **AI transitions** (`ai-transitions.md`, the AI edit option): id `T01...`, `"tx": "speaker>card"` (ends: speaker / card / ai / broll),
  `"move"`, `"slot"` (s on screen), `"card_at"`, `"use": "ramp"`, `"tool": "Omni Flash | Seedance 2.0 | Seedance 2.5"`, `"settings":
  "Frames · 9:16 · 720p · 4s"`, `frame` + `end_frame` (a card side: `frame.py ... --end-src build`), `"no_face": true` for a face-free crop.
  `blend` may be `"tx"`. Seedance refuses a frame with a real face (prompt_check.py: error).
- `animate:false` = a STILL: Ziad generates only the image; you animate it in code (`broll` with the image = slow push, or a scene `img`
  item with `idle:"float"`, parallax layers, light sweeps, text over it). Prefer the still whenever coded motion is enough.
- `animate:true` = a CLIP (image -> Omni Flash), only for real organic motion (a person moving, water, a transformation).
- Omni Flash clips are 4 s minimum: plan the slot (`use`: trim the best part, `speed` on the broll beat, or a 4 s scene).
- Frame rate (patch 131): Flow / Omni / Veo give 24 fps today; the reel is 30 fps. Pick 30 fps when the tool shows a frame-rate
  choice (never write fps into the prompt text). Plan speeds the build keeps clean for 24 fps: 1.25 (slot up to 3.2 s of a 4 s clip)
  or 2.5 (slot up to 1.6 s); any other free speed is snapped to the nearest that fills the slot.
- The app shows the order first ("الترتيب"): one line per generation = the prompt + the picture(s) sent with it (`image_from` for a
  still, `frame` / `end_frame` for a clip) + where the result goes, a still that others edit before them. Ziad (2026-10-29): "كل برومت
  اوله استخدم صورة ف انا مش فاهم": say in the hand-off message too which picture goes with which prompt, never only "the attached image".
- Then a card per scene: the frame, the concept, copy buttons for both prompts ("برومبت بديل"), an upload button. When all are
  in, it sends "مشاهد الـ AI كلها اترفعت".
- Every upload comes back as a review request with `04_assets/ai_broll/<ID>_check.jpg` (8 frames): LOOK at it, say `<ID> تمام` and place
  it, or write `"redo": true`, `"reason"` and either a `redo_prompt` (ONE change, typed in the same Flow / Omni thread: "Keep
  everything the same, but ...") when 80 % is right, or a better `prompt` when the concept failed (the card asks Ziad for a new try).
- Reject a result with: warped hands, gibberish text or letters, plastic skin, flicker, a face that drifts from his. Never use it anyway.

## 03_plan/flow_prompts.md (one block per shot, copy-paste ready)
Put a short numbered checklist at the top ("1. B01 ... 2. B02 ...") so Ziad can work straight down it.
```
### B01 — lands at 9.95 s (2.4 s on screen), under "اللوجو مستخبي"   [blend: object]
- بالعربي: <one Arabic line: what the shot shows>
- Why AI: <why code or real footage cannot make it>
- Settings: Omni Flash · 9:16 · 1080p · 4 s · 30 fps if offered · 2 variations   (use: trim / speed 2.5 / full)
- Start frame: 04_assets/refs/B01_start.png (frame.py; add --end for a last frame)
- Image prompt: <by nano-banana-prompts.md, or "from the frame">
- Motion prompt: <by omni-flash-prompts.md: camera, [0-1s] / [1-3s] / [3-4s], keep, audio line, one continuous shot, avoid>
- Alternative: <one alternative concept + prompt>
- Reject if: warped fingers, readable gibberish text, plastic skin, flicker, a face that is not his, lips moving
- If 80 % right: <one "Keep everything the same, but ..." edit line>
- Save as: 04_assets/ai_broll/B01.mp4
```

## After generation (build.py does the rest)
- Plain AI B-roll: `"src_kind": "ai"`, `grade: "match"` (gentle contrast / desaturation) and automatic grain so it sits with phone footage;
  build.py warns when a plain AI shot runs longer than 3.2 s.
- `seamless` / `behind` clips (blends from his frame): no grade, no grain, no push, no whoosh (`ai-reality-blend.md`, `reel-json.md` broll).
- Never build around a missing clip: wait for Ziad's files or propose a coded fallback and say so.

## Generating in Flow yourself (Claude in Chrome, patch 161)

When the run has the `mcp__claude-in-chrome__*` tools, make the approved AI scenes yourself instead of handing prompts to Ziad.
- Flow is an agent chat: attach with "+" (asset panel, search box, "Add to prompt"), write "Make ONE image/video with ...". Each video asks
  "costing 7 credits": click Approve (never "Always approve"). Report the credits used at the end. Never click Upgrade or buy anything.
- Upload a local frame: "Upload media" opens a native picker. Patch `HTMLInputElement.prototype.click` to append the file input to the DOM,
  then upload the file into it (patch again after every full page load). Name uploads A05.jpg etc. and pick them by search, not by position.
- Editing an asset makes a NEW VERSION of that asset: re-upload a source under a new name before reusing it as a frame.
- Omni Flash in the agent = 720p and a daily quota. The second account (flow.google.com/u/1, PRO) has direct mode
  (Video > Frames > Start/End) and a 1080p download: prefer it. Closing its settings popup clears the Start slot, so set the frame last.
- A download stuck on "flow.google.com wants to save" is already a finished .tmp in Downloads: copy it and ffprobe it.
- Add each finished clip to the reel the same way an app upload does (tab 3 / `server.ai_scene_add`).
- Extension "not connected": the Claude extension in Chrome must be signed in to the same claude.ai account the desktop app uses right now
  (the account switcher moves the desktop app, not Chrome). Tell Ziad in one line, then fall back to prompts.
