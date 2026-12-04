# Creative room (v0.6, 2026-10-18): four roles, one scene card per moment, a reel map, storyboards BEFORE anything is built

Ziad's rule (2026-09-29): the reel is decided at the start of the chat. Claude brings many creative ideas, we discuss them, every motion scene gets a storyboard, and only then does anything get built. Execution is the easy part; the ideas are the job.

## The four roles (Ziad approves between them)
The same Claude wears four hats in order, each with ONE written output. How often Ziad is asked between them is set by the workflow mode (SKILL.md): `discuss` = after each hat; `plan` = once, with the whole `reel_map.md` / `scenes.json`; `auto` = not before the storyboard.
| # | Role | Question it answers | Output (saved in 03_plan/) |
|---|---|---|---|
| 1 | **Creative director** (المخرج الإبداعي) | What is the one idea, the feeling, the new move? | `direction.md`: idea, mood, the hook, the one "new move" |
| 2 | **Creator** (المبدع) | Which scene ideas, hooks and metaphors? (many, wild allowed) | `ideas_vN.md`: in `discuss` mode 10 hooks + Safe/Bold/Wild per key moment; in `plan` mode 1 pick + 1 alternative per moment |
| 3 | **Director** (المخرج) | Which scene type at each moment, how do scenes enter, leave and interact with the speaker? | `reel_map.md` + storyboard |
| 4 | **Editor** (المونتير) | Exact takes, cuts, timing on words, sound, render | `reel.json`, build, one critic round |
The creator brings quantity, the director chooses and cuts, the editor executes. Never let the editor invent late: a new idea during the build goes back to the creator step and Ziad.

## The scene card: from what is said (and Ziad's description) to a scene that can be built
One recipe for every moment, in every mode (it replaces the separate verb / metaphor, hero / material / change and setup / action /
payoff lists that used to live in four places). Fill it BEFORE pitching a scene: `discuss` = said as prose in the message, `plan` /
`auto` = the row in `reel_map.md` and the `idea` in `scenes.json` (IDEA + HERO + CHANGE in one sentence). An empty slot is where a scene
goes generic; Ziad's description of a scene ("عايز الخريطة تنور وبعدين تطفي") fills VISION and seeds IDEA, it never skips the rest.
| slot | answer with |
|---|---|
| SAID | the exact spoken words it sits under (the truth check starts here: nothing on screen the speaker did not say) |
| VISION | the `vision.md` / brief line it serves, or "-" (every vision line lands in some row, or gets one line why not) |
| JOB | what the viewer must feel or learn, as one verb (doubt, compare, trust, want, remember) |
| LITERAL | the obvious picture of the words: written down so it is NOT the hero (an accent at most) |
| IDEA | the literal pushed through at least two lenses ("Beyond the literal icon" below), the strongest kept: a verb + an object ("the belief switches off"), never an adjective ("a creative, dynamic scene") |
| TYPE | one of the 5 scene types + why here, in one line ("it looks cool" is not a reason) |
| HERO | what fills about half the frame |
| MATERIAL | footage / photo cut-out / screen / product / type / data / AI still / code drawing (stock icons = not finished) |
| CHANGE | what transforms, on which word (`@word`) |
| STORY | setup (frame 1 already has the world, <= 0.5 s) / action (on the word) / payoff (holds 0.4 s+) |
| IN / OUT | how it enters from the speaker and how it returns (never a plain cut both ways for a full scene); in `scenes.json` the scene's `in` / `out` (a kind + a note, `scenes-json.md`), in `reel_map.md` an `in / out` column: `gate.py` warns `NO IN/OUT` for a full scene without it (patch 126) |
| WITH SPEAKER | behind him, carried from his frame, anchored to him, him framed big inside it, or hidden (why) |
| SOUND | the one hit and what sits under it, each with a visible cause |
| SOURCE | `#original`, `bank: <entry>`, `ref: <reel>`, `ziad` |
| ALT | one real contender: another IDEA, not another prop or colour |
Example (Client A metro P1, approved, from `idea-bank.md`): SAID «قرب العقار من المترو ما سبب كافي عشان سعره يزيد» · JOB doubt a belief
· LITERAL a metro icon · IDEA the belief is built on a real map, then switched off · TYPE 4 full (it needs a stage) · HERO satellite
Dubai, Business Bay station · MATERIAL real map tiles + SVG highlights · CHANGE every highlight switches off on `@كافي` · STORY fly over
/ dive and light up the buildings, path, price tag / all off · SOURCE #original.

## The reel map (before any editing; the director's deliverable)
A table for the WHOLE reel, one row per sentence or beat, written from the transcript: the scene cards in short.
| time | said | vision | job | type + why | idea (hero · material · change @word) | in / out | with speaker | sound | source | alt |
Rules for the map:
- **Variety rule:** at least 3 of the 5 types in a reel, never the same type twice in a row; full scenes back to back only as the pace allows (SKILL.md "Pace": calm / balanced put a speaker beat between them, motion is free). The map shows the rhythm at a glance: if it looks like a flat line of one type, redesign.
- Bare speaker stretches with text play are allowed and useful (a breath before a hit); how much is set by the reel's pace (SKILL.md "Pace"). Cuts, punch-ins and caption swaps keep a hold alive; `review.py` only flags a fully static run over 6 s.
- Ziad approves the map with the `scenes` gate before any beat is written into reel.json (gates: scenes, board, treatment, preview).

## The 5 scene types (the skill CHOOSES per moment and says why)
| # | Type | What it is | Choose it when | Built with |
|---|---|---|---|---|
| 1 | **Plain reel** | The speaker, captions, snap zooms | The sentence carries emotion or trust; a breath between scenes | takes + zoom + captions |
| 2 | **Light graphics** | Small overlay on the speaker: keyword, counter, lower third, chips | A fact or number that needs emphasis but not a stage | `title` `chips` `counter` |
| 3 | **Integrated motion** | Graphics and speaker share the frame: text behind him, an object carried from his frame into the scene, a graphic placed by his face (one fixed position per beat: nothing follows his face or his hand today), speaker framed big inside a scene (circle / card / half and half) | The idea has a subject the speaker can interact with; the strongest "not AI" feeling | `custom`, speaker windows, `scene` with `behind:true` for text behind him |
| 4 | **Full motion scene** | 3-8 s invented world, speaker hidden or framed inside it | A metaphor, a process, a proof, the hero moment | `custom` (written for this idea; never a filled template) |
| 5 | **AI / extended** | Omni/Flow shot, blended with the real footage first (`ai-reality-blend.md`) | Something impossible or too expensive to film | `broll` `src_kind:"ai"` |
Order of preference when two fit: 3 over 2, 4 over 3 only for the hero moment, 5 only when nothing else can show it.

## Integrated-motion techniques (what type 3 can do today)
1. **Text behind the speaker:** `{"type":"scene","behind":true,"bg":"none","veil":0.35, items:[huge text]}` The board shows it right away (build.py mattes the 3 board frames: his frame with the background removed, patch 128); after the board gate `build_all.py` runs `cutout.py` (local background removal of just that window) and rebuilds by itself, and the preview / final refuse to render without that cut-out. The text sits between the footage and his cut-out: it peeks out around his head/shoulders. Put big words at the sides/top, keep them large enough to read the part that is not hidden. Test frame in `render.py --check`, check the edge (hair, hands).
2. **Carry an object across:** the speaker's gesture ends, a prop (phone, card, coin) continues the same direction inside a full scene (`in:"right"` matching his hand). The scene `out` returns through the same edge.
3. **Speaker framed inside a motion scene (since 2026-10-06, Ziad's references):** a circle (iris in and out), a card on a motion stage, a top-right card while a scene plays, or half and half (recipes in `recipes.md`). The speaker stays BIG and the scene lives around him. Rejected: a tiny window, or a small box over a plain background with nothing happening around it.
4. **Footage-to-scene handoff (the signature move):** an element that exists in the footage (his hand, a prop, a word, a shape born from his gesture or shirt) leaves the video and GROWS/TRAVELS until it becomes the whole next full motion scene, with no speaker on screen. The scene then hands back the same way (an element returns into the footage). Vary the carrier every time; this list is a start, not a limit: shape wipe from a gesture, a word that detaches and enlarges into the stage, a colour flood from his clothing, a frame that zooms into an object he holds, a line drawn along his movement. Build it with `K.carry` (a graphic travels onto its place in the scene, measured in the page, `recipes.md`) and the scene's own in / out. NOT his frozen frame (`"grab"` + `K.grab` / `K.expand` from his face / `K.collapse` into his face) and NOT the two-shot transitions: Ziad saw both on taste/P12 (2026-11-05) and rejected them («مش مقنع» / «وحشين سيبهم دلوقتي»); only if he asks in that reel.
5. **Mix on purpose:** every reel has BOTH integrated moments (graphics living on his footage) and at least one FULL motion-graphic scene without him, and the transitions between them use technique 4. Do not restrict a reel to one of these ideas.
6. **Graphic placed by him:** items positioned from the face box of that beat (the `--face-*` layout vars, made from `face_track`: halo, arrow, label at his shoulder), with a camera push that includes him. What the engine does today: ONE fixed box per beat (the face envelope over the whole beat; the track is 2 samples a second, a box only, no eyes, no hands). The graphic sits where his face is during the beat; it does NOT follow him when he moves, and nothing can be tied to his hand. Use it on a beat where he holds still, and keep the beat short.
7. **Colour hand-off:** a scene wipe that starts in a colour taken from his clothing/background so the cut reads as one shot.
8. **Extended AI:** an Omni/Flow clip that starts from his frame (`frame.py`, from the rough cut) and continues into a generated world: see the blends in `ai-reality-blend.md`.
Anything else (masks that follow an object, morphs, real timeline UI): a `custom` beat.

## Where ideas come from (moved from SKILL.md; Ziad, 2026-10-06/07)
- **Three sources, mixed freely.** (1) **Your own creative ideas** first: invented for this client's words and story. (2) **The general
  motion / design vocabulary**: editorial and kinetic typography, title design, Apple-style product shots, collage, 3D type, UI motion,
  documentary graphics, the best Arabic and international creators, plus `idea-bank.md`, `recipes.md`, `style-library.md`,
  `motion-styles.md`. (3) **Earlier reels, any client:** a past idea may come back only reworked into a new version for this reel's words
  (never the same scene rebuilt), so never "ban everything from the earlier reels" (that left CUTS 2026-10-07 with thin ideas).
- **References are a floor, not a ceiling.** Ziad's references give the DIRECTION and energy, and are inspiration for how a human editor
  thinks: taking a hook, text move, transition or scene from them is welcome, reworked for this client, never frame for frame. Every
  reel: at least one or two moves that are NOT in `ref-2026-10-06.md` / `recipes.md` (say which in the plan); never two reels built from
  the same few recipes.
- **Client look = the general style, approved once; ideas and scenes are new every reel.** `<client>/style.json` `"look"`:
  `{"approved": true, "summary": "...", "palette": "...", "type": "...", "captions": "...", "motion": "...", "ai_look": "<the Nano Banana look line>", "sound": "..."}`.
  `gate.py` prints it (`CLIENT LOOK`) and the scene ideas of the client's earlier reels (`USED IN EARLIER REELS`). Approved: keep it,
  do not re-pitch it, invent new scenes inside it. Not approved: propose one in the first plan (from the client's refs summary,
  notes.md Signature and past reels), ask Ziad once, then write it with `"approved": true`. Step outside the look only when Ziad asks.
- **Libraries are grep-on-demand:** `ref-library-2026-09.md`, `style-library.md`, `taste-rulebook.md`, `ref-2026-10-06.md`,
  `idea-bank.md`: grep for what a scene needs, never read them whole every chat.

## Beyond the literal icon (Client G 2026-10-12; Ziad 2026-10-14: "more creative, nicer, no mistakes")
The trap: every spoken noun becomes its stock icon (a folder for "specialist", a wheel for "wheel", a document for "PDF", a magnifier for
"see") on an empty background. That is the AI look, and `build.py` now warns `STOCK ICONS`. For every moment:
1. **Write the literal idea first, then do not make it the hero.** One line: "literal: a wheel icon". It may stay as a small accent.
2. **Push it through at least two lenses** and keep the strongest:
   - **Transformation:** the thing becomes the meaning on the key word (money rain twists into a hair strand; clips assemble into the wordmark).
   - **On the real footage:** an object acts on the speaker or his frame (a magnifier over his face, a selection box closing on him, a freeze).
   - **The viewer's own world:** the app, the screen, the receipt, the timeline they know (the reel edits itself; a comment being typed).
   - **Real material:** the client's screens, products, photos, the real numbers on a real map or chart. Collage = cut-outs of real
     pictures (`cutout.py`, product PNGs, AI stills from `nano-banana-prompts.md`), never drawn icons.
   - **Typography as the image:** the word does what it means («كثافة» inflates, «ثابت» tips over, a blade opens «المونتاج»).
   - **A physical test:** the claim demonstrated (a strand tugged down springs back).
3. **HERO, MATERIAL, CHANGE** go into the scene card. `size_check.py` flags `NO HERO` moments (only small pills and icons).
4. **SOURCE:** at least two `#original` scenes per reel; the ones Ziad approves go into the bank at Handover.
5. **No material, no collage:** if the look asks for collage / cut-outs and the reel has no pictures, ASK for material or AI stills
   before the plan (`intake_check.py` prints it in `gate.py`), or plan typography- and speaker-led scenes. Never promise collage and
   deliver flat shapes.
6. **A rejected scene gets a new IDEA, not a new prop** (Client G S8 / S16: the notebook and invoice redos were still a card on a dark frame).

## Idea bank (grows every reel)
`references/idea-bank.md`: said -> shown -> why -> how to build, from reels Ziad approved and from his references, plus a Rejected list.
`python $S/scripts/idea_bank.py $P` tags this reel's talk and prints the matching entries (`gate.py` prints the count). It grows at
Handover (the approved and the rejected scenes) and after every reference study (`ref-learning.md` step 3).

## Two directions (optional since v0.6: only when Ziad asks or cannot decide): Ziad chooses ONE, only that one is rendered
When asked, Claude prepares **two different directions** (never more) for the whole reel (not two options per scene: two complete reels on paper). Different in idea, not in colour: for example Direction A "the mistake happens on screen" (motion-led, 3 full scenes) vs Direction B "the speaker drives, graphics interact with him" (integrated, 2 scenes + text behind him).
For each direction write (one page): the hook, the reel map (5 scene types with reasons), the hero scene, the integration technique, the sound mood, and the risk.
Then `build.py` + `storyboard.py` for each (~40 s each, NO render): `03_plan/dirA/` and `03_plan/dirB/` (two reel.json files, two storyboard.html). Ziad opens both boards and picks one, or says "A but the hook of B" (mix). Only the chosen reel.json goes to the preview render. The unchosen direction is kept in the folder for the next reel.
Rule: both directions must respect the variety rule and the truth check; neither may be a weak decoy.

## Round 1 — the hook (in the first reply after analysis)
**Option counts by workflow mode:** 10 hooks and Safe/Bold/Wild only in `discuss` mode; `plan` mode = 1 pick + 1 alternative per moment (hook included); `auto` = your pick only.
In `discuss` mode write **10 hook ideas**, not 3. Each from a different lens, each one line: SAID (from the transcript) / SHOWN / WRITTEN.
Lenses (use at least 7):
1. **Contradiction:** show the opposite of what is said, then snap to the truth.
2. **Visual metaphor:** the idea as one object doing something (a logo drowning, a timeline building itself).
3. **Mid-action start:** open inside the motion scene, the speaker arrives later.
4. **The wrong way:** show the mistake happening, the speaker stops it.
5. **Direct question to the viewer**, written huge, answered by the scene.
6. **The number / the proof** the speaker says, as an event.
7. **Object reveal:** something the speaker holds or the room contains becomes the scene (look at `sheet_raw.jpg`).
8. **POV / character:** the viewer as the client, the editor, the customer.
9. **Pattern break:** a loud visual on a quiet sentence, or silence on a loud one.
10. **Loop:** the last frame leads into the first.
Mark the 3 strongest (★) with one line why each stops the scroll. Wild ideas are welcome; nothing may claim what the speaker did not say.
**Blind second writer:** in `discuss` and `plan` a hook challenger agent writes its own hooks without seeing yours; merge the stronger ones in, marked ⚡ (`hook-challenger.md`).

## Round 2 — motion scenes, 3 options each (`discuss` mode only)
Pick the 2–4 key moments (the hook, the turn, the proof, the CTA). For each moment write three options (three scene cards, side by side):
| | Safe | Bold | Wild |
|---|---|---|---|
| idea (one line) | ... | ... | ... |
| storyboard 1 setup | what we see first (≤0.5 s) | | |
| storyboard 2 action | what moves, on which word (`@word`) | | |
| storyboard 3 payoff | the frame that stays in the head | | |
| in / out | how we enter from the speaker and go back | | |
| with the speaker | how it integrates with him / the footage (behind, carried object, window, anchor) | | |
| type | which of the 5 scene types and why | | |
| sound | the hit, the riser, the texture | | |
Recommend one per row. Ziad picks, mixes, or asks for another round. Save each round as `03_plan/ideas_v1.md`, `ideas_v2.md`.
One scene can be a **hero scene** (3–5 s, even in a 15 s reel): the moment worth the most craft.

## Round 3 — the storyboard on real frames (after the scenes are written into reel.json)
1. Write each motion beat with `"idea"` and `"story": ["setup", "action", "payoff"]` (Arabic, one line each).
2. `python $S/scripts/bg.py build_all.py $P --board` (in the app's chat: `app_job.py $P storyboard`): it cuts, builds, runs the reading check and makes the storyboard (no render).
3. LOOK at `05_build/storyboard/board.jpg` yourself first and fix before showing (checklist below).
4. Send Ziad `05_build/storyboard/storyboard.html` (frames + the spoken line + the notes). He approves or changes. Only then the preview render.
5. Transitions on the board (patch 126, ON on every `--board` since patch 134; `"board_clips": false` = off): stills cannot show how a scene comes in or leaves. `storyboard.py $P --clips-only` (the app's button "اعمل كليبات الانتقالات" on the board, or reel.json `"board_clips": true` for every `--board`) adds a ~1.2 s low-res clip around every full-scene start / end and animated speaker grow (about 10 s of snapshots per boundary): under each scene in the app, and a "الانتقالات" section in storyboard.html. Use it when the reel's transitions carry the idea (a carry from his frame, scene to scene) or when Ziad asks to see them.

## Motion-designer checklist (every full scene, checked on the board)
1. **A world, not a background:** a place for the idea (an editing timeline, a desk, a phone feed, a stage). Never a line of text on an empty gradient.
2. **One hero object** that does the action of the sentence. Text is part of the scene, not a caption on top.
3. **Three depths:** background (slow), middle (the hero), foreground (fast bits, particles, a UI edge crossing the frame). Different speeds = depth.
4. **Choreography:** setup → action → payoff. Items overlap (next starts before the last ends, 0.1–0.2 s), secondary motion follows the main one, the payoff holds 0.4 s+.
5. **Easing with intent, per pace:** anticipation before a big move; calm / balanced = soft settle for text (no bouncy overshoot), motion = springs and overshoot (`back.out`) allowed, mostly on objects; fast-in slow-out for text, never linear except drift.
6. **Enter and leave through something:** an object from the speaker's frame carries into the scene (a phone, a card, a colour wipe from his shirt), or the scene collapses into the speaker's window. Not a plain cut both ways.
7. **Frame 1 is never empty:** the setup frame already has the world and one element.
8. **Sound is designed with it:** riser into the action, hit on the payoff word, small ticks on secondary motion.
When the scene engine cannot do it (morphs, a real timeline UI, a mask that follows an object), write a `custom` beat (HTML + GSAP): that is what it is for.
