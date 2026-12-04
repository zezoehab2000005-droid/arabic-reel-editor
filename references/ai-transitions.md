# AI edit: AI clips as transitions (Seedance / Omni Flash): v1.0, 2026-10-28 (patch 104)

Ziad: «عايز اضيف اختيار ان يبقي ف مونتاج قوي بال ai لمشاهد من سيدانس او اومني فلاش تبقي ترانزشن مع مشهد الموشن ... او افكار زي دي».
A short AI clip whose FIRST frame is the shot before it and whose LAST frame is the shot after it: the speaker's room folds into the
motion card, the camera dives into his phone and comes out as the card's background, the card's circle becomes the lamp behind him.
How AI shots meet reality in general: `ai-reality-blend.md`. Stills: `nano-banana-prompts.md`. Plain Omni rules: `omni-flash-prompts.md`.
Formats and the hand-off: `flow-prompts.md`. Check: `scripts/prompt_check.py $P` (fix every ✗). Research + sources: bottom of this file.

## The option (Ziad picks it per reel in the app; the client's `style.json` "ai_edit" is the default)
`03_plan/meta.json` "ai_edit" (`gate.py` prints `AI EDIT`, the first chat line says it):
| value | what the reel gets |
|---|---|
| `off` (default) | AI only where a scene needs it (SKILL.md 2a). AI transitions allowed but not planned for |
| `transitions` | 2-4 AI transition clips at the main turns (out of the hook, into the strongest card, into the CTA) |
| `heavy` | every section turn goes through an AI clip (about one every 8-15 s, build warns below max(3, length/15)), plus 1-2 AI hero scenes (`ai-reality-blend.md`); the motion cards enter and leave through AI clips |
Not for `kind` vo / music reels (no speaker to blend with: use the card>card / ai>card paths only if Ziad asks); `kind: ai` reels are all AI anyway.

**What this mode relaxes, on purpose:** "AI is a per-reel option, never a quota" (Ziad asked for it) and the 3 s plain-AI warning (a
transition is not plain B-roll). **What still holds (patch 88 "not AI-edited" + the non-negotiables):** no text inside any generation
(all words are code on top, after the clip lands), no lip-sync faces (the speaker side <= 1.5 s on screen or on a pause), no other
real faces, the pace's speaker share (transition seconds count as scene time), reading time, and the rhythm rules: never the same move
twice in a row or twice in a reel (build `REPEAT`, `AI TELL`), slots of different lengths, at most ONE white flash in the reel (the build warns on a second
`"type": "white"` transition, patch 151; the `light-wipe` move below counts as that one flash too, by eye), and a
real pause before the payoff. The AI is visible on purpose; the EDIT must still feel human.

## The paths (`tx`: "<from>><to>") and the moves
| tx | first frame | last frame | typical use |
|---|---|---|---|
| `speaker>card` | his frame at the cut (`frame.py`) | the card's first frame (`frame.py --end-src build`) | into a full motion scene |
| `card>speaker` | the card's last frame (`--src build`) | his frame where he comes back | out of a scene, back to him |
| `speaker>ai` / `ai>speaker` | his frame / an AI still | an AI world still / his frame | into / out of an AI hero scene |
| `ai>card`, `card>ai`, `card>card` | stills / card frames | card frames / stills | no face at all: the easy one for Seedance |

Moves (`move`; pick by the line he says; one per clip; a reel uses each at most once):
| move | what the viewer sees | works best | prompt core (the route, not the end frames) |
|---|---|---|---|
| `push-through` | the camera dives into a real object (phone screen, window, cup, a dark doorway) and comes out in the card | speaker>card | "steady push-in toward the phone screen, accelerating; the screen fills the frame and its light opens onto the last frame" |
| `match-morph` | a shape in his room becomes the card's hero shape at the SAME place and size (round lamp -> pie chart, door -> phone) | speaker>card, card>speaker | "the camera holds still; the round lamp flattens into the teal circle of the last frame" |
| `unfold` | his room folds into flat layers of the brand colours that become the card (paper, panels, tiles) | speaker>card | "starting at the walls, every surface folds flat into layered paper panels in teal and white" |
| `pull-out` | the card turns out to be a screen / poster / sign in a real space, the camera pulls back to his frame | card>speaker | "slow pull-out; the flat card becomes a lit screen on the wall behind the man" |
| `whip` | a fast pan with motion blur from him to the card's world | speaker>card (Omni), card>card | "the camera whip-pans to the right with heavy motion blur and lands on the last frame" (use: ramp, not speed) |
| `particle` | the frame breaks into sand / ink / paper confetti that re-forms as the card | any, best card>card | "the image breaks into fine teal sand that drifts left and settles into the shapes of the last frame" |
| `hand-off` | an object leaves his hand toward the lens, fills the frame, becomes the card's hero object | speaker>card | "the key in his hand rises toward the lens until it fills the frame and becomes the gold key of the last frame" |
| `light-wipe` | a beam / lens flare sweeps across and reveals the other shot (counts as the reel's one flash) | any | "a warm beam sweeps from left to right and reveals the last frame behind it" |
| `world-dive` | the camera flies down / up into a miniature world that is the card's layout (map, city, desk) | speaker>ai>card chains | "the camera dives down onto the desk, which becomes the street map of the last frame" |
| `dolly-zoom` | his background stretches (vertigo) before the cut into the card: emphasis on a shock line | speaker>card | "the camera dollies forward while zooming out; the room stretches behind him; it ends exactly on the last frame" |
Ideas beyond the table: a match on colour (his red shirt fills the frame and is the red card), on motion (his hand swipe continues as the
card's wipe), on darkness (he leans into shadow, the card opens from black). Invent; write the name in `move`.

## Plan (Chat 1)
- `reel_map.md` gets a column **AI tx** (`speaker>card · push-through · T01`), filled with the scene card's IN / OUT. `transitions`: pick the
  2-4 turns where a viewer must feel "new part"; `heavy`: every section turn, the hook's first second may be one.
- Place the cut ON motion (a gesture, a turn, a lean) or on a breath; never mid-word on a stressed word (the word belongs to his face).
- `ai_scenes.json`: one entry per clip, id `T01...` (fields below). Name the card it touches by time (`card_at`).
- Scenes gate as usual. **Order changes for card frames:** after the `scenes` gate run the board build (`build_all.py --board` /
  `app_job.py $P storyboard`) with the cards written and the transitions as placeholders, THEN cut the frames, write / check the prompts,
  and Ziad generates while he reviews the board. Frames into speaker-only paths (speaker>ai) can be cut right after `cut.py`.

## The card side (the card is half of the transition)
- A card that RECEIVES a clip opens already composed at its start time: no entrance on the background and hero shape (the clip just
  "became" it). Its words come in AFTER the landing (0.2-0.5 s later), in code; the first frame has NO text (an AI model letters any text
  it sees and the end of the clip would show warped words).
- A card that HANDS OVER to a clip holds still for its last 0.15 s (no exit animation) and its last frame has no text either: fade the
  words out 0.3 s before the end.
- Make the card's first frame a good landing: one big shape or colour field where the AI motion can end (the match-morph shape at the
  same place / size as the object in his frame), brand colours, no thin lines (AI turns them to mush).
- Cut the card frame: `frame.py $P T01 <his t> --end <card t + 0.03> --end-src build` (captions hidden). Re-cut when the card changes.
  His frame comes from the rough cut, graded when the reel is graded (patch 152: `frame.py --src cut` reads `talk_graded.mp4`
  when it exists and is not older than `talk_cut.mp4`, the same file the build plays; before, the frame was always ungraded), but
  when a zoom / punch is running at his t the build is framed tighter: cut it with `--src build` one frame outside the clip
  (start: clip t - 0.03, end: clip end + 0.03).
- `frame.py` leaves `<ID>_start.json` / `<ID>_end.json` next to each png (time, cut / raw / build, the video's signature). For a
  broll beat that is `seamless` or `tx: "speaker>..."` and names its `frame` (or its `ai_id`), the build reads the start sidecar
  and warns: `START FRAME STALE` (the speaker video changed after the frame was cut: new cut or new grade, re-cut and generate
  again) and `START FRAME FRAMING` (the build shows him over x1.02 at the frame's time and the frame was not cut with
  `--src build`). No sidecar (a frame cut before patch 152) = no check. Prints only.

## Which tool
- **Omni Flash** (Google Flow, `gemini-omni-1.1-flash`): the default whenever a frame shows HIS FACE. Flow: Video -> Frames -> add start
  frame + end frame; 4 / 6 / 8 / 10 s (take 4 s for a ramp to ~1.2 s, 6 s for a slow morph), 9:16, 720p (360p draft to test the move:
  half the credits). It makes several shots by default: "One continuous shot, no scene cuts." is mandatory. English only.
- **Seedance 2.0 / 2.5** (Dreamina / CapCut, Higgsfield, BytePlus): very good at fast camera moves, whips, particle / liquid
  transformations and speed ramps, BUT it refuses input images that contain a real human face (BytePlus, since 2026-02-10). So use it
  for `card>card`, `ai>card`, `card>ai`, and for speaker paths only when the pinned speaker frame shows no face (a crop on his hand / the
  object / the background: cut it with frame.py then crop, set `no_face: true`), then a hard cut or blur join back to the real him.
  Use the strict **first + last frame** mode (not "reference images": those only look similar); both frames the same pixel size
  (frame.py gives 1080x1920 for both); 4-5 s, 9:16, 720p; it has no negative field and adds subtitles in portrait by itself: end with
  "No subtitles, no text, no dialogue, no BGM." 2.5 reads `0-1s` / "At the 2-second mark"; 2.0 timing is loose (say the order).
- **Veo 3.1** (Flow, Frames to video, 4 / 6 / 8 s): a fallback with the Omni template.
- Both make ~24 fps (the reel is 30 fps: 24 fps at 1x repeats every 4th frame = judder). Take 30 fps when a tool offers it
  (settings line `· 30 fps`). The build (patch 131) plays a ramp as one smooth time map (no speed steps); a plain B-roll clip at a free
  speed snaps to 1.25x / 2.5x when it still fills the slot (`reel-json.md` broll `speed`).

## The prompt (English, 50-110 words; Step 0 brief of `omni-flash-prompts.md` first: SAID / IDEA / SUBJECT / BEAT / CAMERA / LIGHT / SLOT / KEEP)
Describe the ROUTE between the frames, never the frames themselves (the model sees them). One camera move (or "the camera holds still"
for a morph: a fixed-camera pair with a moving prompt drifts away from both frames). Cause and order: what moves first, what stays.
If the result looks like a cross-fade, the frames are too different or the motion too slow: add a physical route (a push, a fold) and
speed words for the middle.

**Omni Flash (speaker>card, his face in the first frame)**:
```
The attached image is the first frame. The second image is the last frame. [CAMERA: one move + speed]. [0-1s] [the start: he finishes
the gesture, the object catches light]. [1-3s] [the ONE route: what moves into what, in which order]. [3-4s] it settles exactly on the
last frame. Keep the man's face, identity, hair, clothes and expression exactly as in the first frame. His mouth stays relaxed and
closed; he does not speak. Light stays as in the first frame. Audio: soft whoosh only, no dialogue, no music. One continuous shot, no
scene cuts. Avoid: text, letters, new objects, warped hands.
```
**Seedance (card>card / ai>card / a face-free speaker crop)**:
```
[CAMERA: one move + speed]. [0-1s] [the start]. [1-3s] [the route, with its physical cause]. [3-4s] the frame lands exactly on the last
frame and holds still. [KEEP: the colours and shapes of the last frame stay flat and clean]. One continuous shot. No subtitles, no
text, no dialogue, no BGM.
```
Rules that `prompt_check.py` enforces for a `tx` entry: `frame` for a speaker / card start, `end_frame` for a speaker / card end, the
"ends exactly on the last frame" sentence, Omni's one-shot sentence, Seedance + a face = error, the face sentences when "speaker" is in
the path, `move`, `slot` 0.5-2.2 s, no two transitions in a row with the same move; plus all the motion-prompt checks.

## ai_scenes.json (a transition entry; the app's AI card shows it as "ترانزشن: المتكلم ← كارت موشن")
```json
{"id": "T01", "tx": "speaker>card", "move": "push-through", "at": "12.40s @الموبايل", "card_at": 13.62, "slot": 1.2,
 "why": "Arabic line: what the viewer sees and why it is a transition here",
 "concept": "...", "alt_concept": "...", "blend": "tx",
 "frame": "04_assets/refs/T01_start.png", "end_frame": "04_assets/refs/T01_end.png",
 "image_prompt": "", "prompt": "...", "alt_prompt": "...", "look": "<the reel's ai_look line>",
 "tool": "Omni Flash", "settings": "Frames · 9:16 · 720p · 4s · 30 fps if offered", "use": "ramp", "no_face": false}
```

## In reel.json (the clip Ziad uploads; `reel-json.md` broll row "tx")
```json
{"type": "broll", "t": "@الموبايل", "dur": 1.2, "src": "04_assets/ai_broll/T01.mp4", "src_kind": "ai", "ai_id": "T01",
 "tx": "speaker>card", "move": "push-through", "ramp": true, "in": "cut", "out": "cut", "sfx": ["whoosh"],
 "frame": "04_assets/refs/T01_start.png", "end_frame": "04_assets/refs/T01_end.png"}
```
- `ramp`: the whole clip fills the slot exactly and lands on its last frame, both ends near 1x (they ARE the neighbouring frames), the
  middle ~3x faster (`"ramp": 4` = more), on a smooth sin² speed curve (16 pieces, one continuous time map: patch 131; `"ramp_curve":
  "steps"` on the beat or in reel.json = the old 5-step ramp).
  With a 4 s clip in a 1.2 s slot the ends run ~2.4x: give the slot >= 1/3 of the clip, or `trim` the drifting first frames
  (`trim` 0.05-0.2) and `trim_end` a jumpy landing (Seedance joins: about 6 frames = 0.25 s).
- Joins: `in`/`out` `cut` when the frame matches (the default for a real first / last frame), `blur` when the AI drifted at that end
  (a hard cut inside a 0.18 s blur + light pulse: reads as camera motion), the default cross-blend only into / out of the speaker.
- The card it lands on starts exactly at the clip's end; the card it leaves ends exactly at its start: build.py warns otherwise
  (`AI transition ... ends at ... but the next card starts at ...`). The build prints `# AI EDIT (<mode>): N transition clip(s) [...]`.
- Sound: ONE designed sound per transition (`sfx`: whoosh / riser / swell, it lands at 40 % of the slot, the change); the music runs
  through. No grade / grain / push on the clip (it is seamless); if the clip is visibly cleaner than his phone footage, ask in the
  prompt for "natural phone-camera grain" rather than grading in the build.
- Missing clip: the board shows the start frame melting into the end frame, labelled "AI T01 speaker>card ...". Never a preview with
  a placeholder: wait for the file or replace the beat with a coded transition and say so.

## Review the upload (`<ID>_check.jpg`)
Reject: the end does not reach the card (a cross-fade look, a different layout), text or letters anywhere, his face changes or his mouth
moves, a second shot inside the clip, warped hands, flicker. 80 % right = `redo_prompt` in the same thread ("Keep everything the same,
but the push reaches the screen one second earlier."); a bad landing alone = `out: "blur"` + `trim_end` before a regeneration.

## Worked examples (each passes `prompt_check.py`)
**T01 speaker>card · push-through · Omni Flash** («كل ده من الموبايل», 1.2 s, ramp)
`The attached image is the first frame. The second image is the last frame. Steady push-in toward the phone in his hand, accelerating
toward the end, 35mm. [0-1s] he lifts the phone slightly and its screen lights up. [1-3s] the screen fills the frame and its teal glow
spreads to the edges. [3-4s] it settles exactly on the last frame. Keep the man's face, identity, hair, clothes and expression exactly
as in the first frame. His mouth stays relaxed and closed; he does not speak. Audio: soft whoosh only, no dialogue, no music. One
continuous shot, no scene cuts. Avoid: text, letters, readable screen UI.`

**T02 card>speaker · pull-out · Omni Flash** (out of the price card, back to him on a breath, 1.0 s)
`The attached image is the first frame. The second image is the last frame. Slow pull-out, easing out, 35mm. [0-1s] the flat teal card
holds still. [1-3s] the camera draws back and the card becomes a lit screen on the wall behind the man, the room appearing around it.
[3-4s] the move eases and lands exactly on the last frame. Keep the man's face, identity, hair, clothes and expression exactly as in the
last frame. His mouth stays relaxed and closed; he does not speak. Audio: soft room tone only, no dialogue, no music. One continuous
shot, no scene cuts. Avoid: text, letters, new objects.`

**T03 card>card · particle · Seedance 2.0** (the "before" card dissolves into the "after" card, 1.4 s)
`Locked camera, the frame does not move. [0-1s] the white bar chart on the dark teal card stands still. [1-3s] the bars break into fine
white sand that drifts to the left and swirls, then settles into the round shapes of the last frame. [3-4s] the frame lands exactly on
the last frame and holds still. The teal background and its colours stay flat and clean. One continuous shot. No subtitles, no text, no
dialogue, no BGM.`

**T04 speaker>card · match-morph · Seedance 2.5 with a face-free crop** (the round lamp beside him -> the card's circle, 1.0 s)
The first frame = his frame cropped to the lamp and the wall (no face; `no_face: true`), the reel cuts hard from the real him to this
crop on a breath. `The camera holds still. [0-1s] the round paper lamp glows softly on the beige wall. [1-3s] the lamp flattens and its
warm light turns into a solid teal circle while the wall becomes flat cream. [3-4s] it lands exactly on the last frame and holds. The
circle stays in the same place and size. One continuous shot. No subtitles, no text, no dialogue, no BGM.`

## Sources (research 2026-10-28; full notes in the side-session folder `research_ai_transitions.md`)
1. BytePlus, Seedance 2.5 prompt guide (first / last frame roles, timestamps, transitions, "seamless video transition"): https://docs.byteplus.com/docs/ModelArk/seedance-2-5-prompt-guide (2026-10-16)
2. BytePlus, Seedance 2.0 tutorial (4-15 s, 9:16, strict first + last frame, real-face ban): https://docs.byteplus.com/docs/ModelArk/seedance-2-0 (2026-09-29)
3. BytePlus, Seedance 2.0 prompt guide (formula, one camera move per shot, ID drift, join trim 6 / 1 frames, subtitles in portrait): https://docs.byteplus.com/docs/ModelArk/seedance-2-0-prompt-guide (2026-09-28)
4. BytePlus, portrait videos with Seedance (real-face ban + workarounds): https://docs.byteplus.com/docs/ModelArk/seedance-portrait-asset-guide (2026-10-08)
5. Google AI for Developers, Gemini Omni Flash (9:16, FIRST / LAST frame, single-shot rule, English, negatives in the prompt): https://ai.google.dev/gemini-api/docs/omni (2026-09-23)
6. Google blog, Gemini Omni 1.1 Flash (whip-pan and zoom-into-screen transition prompts): https://blog.google/innovation-and-ai/technology/developers-tools/build-with-gemini-omni-1-1-flash/ (2026-08-27)
7. Google Flow Help, models and features (Omni 4-10 s, frames, 360p draft): https://support.google.com/flow/answer/16352836 ; creating videos (Frames UI): https://support.google.com/flow/answer/16353334
8. Runware, Omni Flash 1.1 first-and-last-frame guide (describe the route, "no camera movement" for fixed pairs): https://runware.ai/docs/models/google-gemini-omni-flash-1-1/guides/first-and-last-frame (2026-08-27)
9. Dreamina, planning first and last frames for a transition (matching scale and light): https://dreamina.capcut.com/ai-video/plan-first-last-frame-transition (2026-10-15)
10. Google Cloud, Veo 3.1 prompting guide (5-part formula, first / last frame): https://cloud.google.com/blog/products/ai-machine-learning/ultimate-prompting-guide-for-veo-3-1 (2025-10-16)
11. Higgsfield help, Seedance (transition = first + last frame between clip A's end and clip B's start): https://higgsfield.ai/creator-hub/help-center/ai-models/how-do-i-use-seedance (2026-09-09)
12. Seedance.tv transitions guide (match cut, whip, push-through, light-wipe wording; unofficial): https://www.seedance.tv/blog/seedance-video-transitions-guide-2026 (2026-06-30)
Not confirmed: Omni's exact API durations and fps (24 assumed), whether Flow accepts a frame of the speaker (a non-famous person)
every time: test ONE clip from his frame before planning a heavy reel on Omni speaker paths; exact credits per clip.
