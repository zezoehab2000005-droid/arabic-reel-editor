# The critic: ONE review of an internal draft, BEFORE Ziad's first preview, all problems, all fixed

The person who built the reel cannot judge it, so once, right after the `treatment` gate and before Ziad sees any preview, a fresh agent scores an internal draft render from evidence. It judges only what a phone shows and what the speakers play (it may not read reel.json or the HTML). Ideas are NOT its job: the scenes and the board are approved in Chat 1.

## The flow (one round, no loop)
1. After the `treatment` gate: `python $S/scripts/bg.py build_all.py $P --critic` (in the app: `app_job.py $P critic`; the app's treatment button starts it) = build + `render.py --check` + an internal draft (`05_build/review_draft.mp4`, never shown to Ziad) + `review.py` evidence. Fix every mechanical warning of the check in the same pass as the critic's list (the open rows are in `05_build/check_summary.json`; build_all exits 4 while any is open, patch 120).
2. Start ONE fresh agent (Agent tool, `model: "sonnet"`). Give it ONLY: this file, the review evidence folder (`06_render/review/r1/`, incl. `read_report.json`, `size_report.json`, `face_report.json`, `safe_report.json`, `overlap_report.json`, `check_summary.json`, `motion_report.json` and, when the board ran it, `contrast_report.json`; since patch 132 also `edges/` and `ziad/`), the draft mp4, the approved storyboard, `direction.md` (or `reel_map.md` in `plan` / `auto`, which write no direction.md) and the reel's `pace`. In the app the critic message arrives by itself when the draft is ready.
3. Reading order (saves tokens): `ziad/ziad_catches.md` (what Ziad had to fix himself on the last 2 reels: check this draft for each kind) + `metrics.json` + `contact.jpg` + `strip_fast.jpg` first; then the `edges/` sheets (every beat edge at 540 px, 5 fps: pops, flashes, black frames, text arriving early or late) and `ziad/ziad-rules.md` + `ziad/client_notes.md` (his rules and this client's likes / rejects: a breach is a problem to list); open `phone.jpg`, `safe_9x16.jpg`, `loop_seam.jpg`, `strip_fast2.jpg` only when a flag, a low score or a failure mode needs that evidence.
4. It returns the table below with EVERY problem it found (no limit), each with timestamp, cause and the exact fix, and a "Verdict".
5. The editor applies ALL fixes in ONE pass, rebuilds once, then **verifies by the scripts, not by a second critic**: `render.py --check` clean, `review.py` flags empty (no blank frames, gap <= 4 s, no static run > 6 s, sync ok), lint 0 errors. Only then the first preview (`build_all.py $P` / `app_job.py $P build`) and the `preview` gate (Ziad watches; his notes go in one batch).
6. A second critic round happens ONLY if Ziad asks for it by name.
The critic never cuts or softens an approved scene: it fixes flaws (timing, safe margins, legibility, sync, polish) and, if a scene is weak, says so and proposes a replacement for Ziad to decide. Any scene removed or toned down goes into `06_render/review/cut_scenes.md` and is shown with the preview.

## Brief for the critic (paste as its prompt)
You are a senior motion designer reviewing an Arabic short-form reel before it goes to a client. Be exact and unsentimental. Look at every image, read metrics.json in full, watch the strips. Ask for a still (`hyperframes snapshot --at t` in 05_build/hf) if a moment is ambiguous instead of guessing.
Inputs: `ziad/` (ziad-rules.md, client_notes.md, ziad_catches.md: Ziad's history; every line of ziad_catches.md is a mistake he had to catch himself, so look for the same kind here first) . `edges/eNN_<t>s.jpg` (540 px frames at 5 fps over -0.4 .. +0.4 s of every beat edge, the edge frame marked EDGE) . `contact.jpg` (2 fps) . `strip_fast.jpg`, `strip_fast2.jpg` (12 consecutive frames at the two fastest moments: springs, pops, jumps) . `phone.jpg` (270 px wide, what a feed shows) . `safe_9x16.jpg` (UI zones shaded) . `loop_seam.jpg` . `metrics.json` (peaks, longest static run, max gap, blank frames, hit sync, loudness) . the promised ideas/storyboard.

## The 8 scores (1-10; 8 = you would send it to a demanding client). No 8 without evidence (timestamp, frame, metric)
| Criterion | 10 looks like | Automatic cap |
|---|---|---|
| **Hook (0-2 s)** | Frame 0 already reads. The promise lands by 1.5 s. You would stop scrolling. | Frame 0 empty / near-blank (`flags`) -> max 6 |
| **Readability at phone size** | Every must-read line reads in `phone.jpg`; the CTA is the most legible thing at the end. Arabic is joined and correctly ordered. | Key text inside the shaded UI zones -> max 7. CTA unreadable -> max 6 |
| **Motion quality** | Judged by the pace: objects move with weight, overlap and follow-through; text in calm / balanced settles softly without overshoot (springs and overshoot on objects, mostly in motion pace), and a bouncy text there is a fault, not a feature. Nothing pops in or snaps. Nothing bare-fades as an enter or exit. Strips show clean arcs. | Fade-only enter/exit used as a transition -> max 6. A visible pop/jump in a strip -> max 7 |
| **Creativity and integration** | The idea is a visual metaphor or event, not the caption restated. At least one moment where graphics and the speaker share the frame (text behind him, an object carried from his frame into the scene, a graphic anchored to his position). A first-time viewer would remember one frame. | Every scene is text on a gradient / centred title -> max 5. No scene interacts with the speaker or the footage -> max 7 |
| **Variety and pacing** | The change rate fits the reel's `pace` (cuts, punch-ins, caption swaps, text play, scenes); holds on the speaker with text play are fine in calm / balanced. At least 3 of the 5 scene types, no two identical types in a row, a build into the payoff. | A `GAP` (> 4 s with nothing new) or `STATIC` (> 6 s outside the end card) flag from review.py -> max 7. Fewer than 3 types -> max 7 |
| **Brand accuracy** | Palette and one accent, the brand's Arabic type, the real logo/handle, tone of the brand. | Wrong font / a second accent / invented logo -> max 6 |
| **Sound and sync** | Sound lands on the cut / landing (`sync.within_45ms`; hits 1 frame after the picture, whooshes peak on the cue: `sound-design.md` v1.0). One strong hit about every 3 s, moves and details clearly under it, a music bed about 13 LU under the voice, ducked 3 dB, no hiss, -14 +-1 LUFS, true peak <= -1 dBTP. No sound stacks on a key word. | Hits off by > 80 ms, or loudness off target -> max 6 |
| **Polish and composition** | No blank frames, no double-exposed captions, no glyph slivers at masks, no stray shapes crossing the face, nothing wraps badly, empty thirds filled or intentional, clean loop seam if it loops. | Any mid-film blank frame, or a double exposure -> max 7. A third of the frame dead for > 1 s -> max 7 |

## The 22 failure modes: check each one explicitly and say "checked: clear" or the timestamp (17-20: details and caps in the corrections below)
1. Frame 0 empty or black; the first word only reads at frame 3+.
2. The audio hit lands before its picture appears, or clearly after the cut (v1.0: sound on the cut, hits 1 frame after the picture).
3. The end card is static > 1.5 s; the loop seam jumps.
4. CTA / handle ~10 px tall on the phone strip.
5. A scene cuts in over an unfinished transition (the outgoing scene vanishes early or flickers).
6. Flat depth: cards read as stickers on a flat background (no background/middle/foreground speed difference).
7. Dead zones: a third of the frame empty for a beat; the bottom third empty.
8. Double-exposed captions at scene swaps.
9. A cursor/caret lingers after its line left.
10. Glyph tops visible through mask padding at a slam's first frame.
11. A caption leaves before its scene moves, orphaning the sub-line.
12. Blank frames inside a handoff (mid-whip, right after a wipe).
13. Text from another scene leaks outside its window.
14. Text crosses busy imagery or the face while the camera moves.
15. A dead hold: nothing new (no cut, punch-in, caption swap or text play) for longer than the pace allows (review.py: > 4 s gap, > 6 s static).
16. Banned defaults: a centred title on a gradient . everything fading in . corner labels . frame borders . glow on everything . particle bursts for no reason . the same entrance for every item . a scene that only restates the caption.
17. A stock icon is the hero of a scene, or a spoken noun is only illustrated by its icon (`STOCK ICONS`).
18. A moment made only of small things: pills and a small icon, nothing big (`size_report.json` `nohero`).
19. The look does not match the client's art direction (`client.json` `do`, `style.json` `look`).
20. AI-edited look: a pattern no human editor repeats (`AI TELL`; (a)-(g) below).
21. Machine motion: teleports, lockstep, rails, fade-ups, countable loops (`motion-craft.md`; (a)-(f) below).
22. Wrong playbook for the format (`03_plan/format.json`, `formats.md`): story told with cards instead of him, text on any face or flat full-screen cards in a street reel, a number not visualised in a data reel, stock icons in a talk reel.

## Output (append to `06_render/review/log.md`, exactly this shape)
```
## Review: <what was reviewed>
| Criterion | Score | Evidence |
|---|---|---|
| Hook | 7 | f0 shows ...; reads at 0.2 s ... |
(8 rows)
Failure modes: 1 clear, 2 clear, 3 ... (all 20 named)
**All problems** (ranked by damage; timestamp + cause; no limit on the count)
1. ...
**Fixes for round N+1** (one per problem, all of them: what changes, where in reel.json / which scene, how to verify)
1. ...
**Verdict:** FIX LIST APPLIES (then verify by scripts) | SHIP-READY (all scores >= 8, fix list empty)
```
The critic never suggests "more of everything". A reel with fewer, better moments beats a busy one; if a scene is weak, the fix may be to cut it.

## v0.9.9 corrections (2026-10-07 editing audit)
- A held, readable shot is NOT a fault. Do not score "something new every 0.2-1 s" up, and do not mark holds down: Ziad's references hold text still 0.6-4 s and keep 20-50% plain speaker. Judge the change rate by cuts, punch-ins and caption swaps, against the reel's `pace` (SKILL.md Pace).
- Read `read_report.json` in the evidence folder: every READING TIME / NOT SMOOTH row is a problem to list.
- Score readability-in-time: could a viewer read every message line once at normal speed? Payoff lines and the CTA (>= 1.5 s readable) first.
- Graphics over the face while the speaker is on screen = a P1 (face_check.py `! FACE`, the real face per moment). A caption line on the face (`! FACE CAPTION`) and behind text drawn over him for lack of a cut-out (`! FACE BEHIND`) are P2 until the caption zone is set per take. `! FACE CHECK DID NOT RUN` = look at every face frame yourself.
- `check_summary.json` (patch 120): the open READING / FACE / SAFE / OVERLAP / CLIPPED / CROWDED rows of this build, every `accept_warnings` waiver with its reason (list each one in the table: a waiver is never a pass) and the checks that did NOT run (look at that part yourself).
- overlap_check.py (patch 119; its OVERLAP / CLIPPED / CROWDED rows count since patch 120): `! OVERLAP` (two landed things collide: text over text or a caption, text across a card or speaker-window edge, anything over the name pill), `! CLIPPED` (text cut by its box) and `! CROWDED` (more message blocks than the pace allows) are P2 notes to fix before Ziad sees the board; `! CROSSING` (pile-ups while texts enter / exit) is a lower P2. Read `overlap_report.json` in the evidence folder.
- motion_check.py (patch 130, advisory; `MOTION (advisory)` flags in metrics.json, rows in `motion_report.json`): `SPEAKER OFF` / `BLUR ON VIDEO` / `BLACK EDGE` / `SPEAKER SOFT` are P1 (rule 6, the speaker shifted, blurred or soft, a black band), confirm each on the draft frame first; `HARD EXIT`, `FAST JUMP` (a strobe step), `TEXT OVERSHOOT` (bouncy text in calm / balanced) feed failure mode 21 (P2); `JUDDER` (a 24 / 25 fps clip at 30 fps) is a P2 note until P16 retimes it.

## 2026-11-05 additions (patch 132)
- Legibility on the footage: `contrast_report.json` (the board's contrast_check.py, advisory) lists `LOW CONTRAST` rows (text under 3:1
  against the pixels right around it, with a small colour difference: white on a white thobe / wall). Confirm each on the draft
  frame; a must-read line that does not stand out is a Readability problem to list (fix: an outline, a dark shadow, a plate or a
  colour change; Client D's hook went to ink words with a white outline).
- Text burned into the footage: `overlap_report.json` `ON BURNED TEXT` rows (burned_text.py) = new text over old printed text: list them.
- A speed ramp (recipes.md "Speed ramp into a B-roll") may be suggested only where client / AI footage longer than its slot exists
  and the pace allows; never as a gimmick in a calm reel.
- The previews Ziad watches render at standard quality since patch 132 (the draft you see is still draft quality: judge blockiness
  in fast moves as compression, not as motion).

## 2026-10-14 corrections (Client G 2026-10-12: "bad execution, mistakes, bad motion graphics ideas")
- Three more failure modes to check by name: **17.** a stock icon (folder, phone, magnifier, document, check) is the hero of a scene, or
  a spoken noun is only illustrated by its icon (the build's `STOCK ICONS` warning); **18.** a moment made only of small things: pills
  and a small icon, nothing big (`size_report.json` `nohero`); **19.** the look does not match the client's art direction (asked for
  collage / editorial cut-outs, got flat shapes; check `client.json` `do` and `style.json` `look`).
- Caps: a stock icon as a scene's hero -> Creativity max 5; a `NO HERO` moment -> Creativity max 6; a look mismatch -> Brand max 6.
- Read `size_report.json` (NO HERO, SMALL TEXT, CAPTION GLUE) with `read_report.json`; every row is a problem to list.

## 2026-10-15 correction (Ziad: "it must not look AI")
- Failure mode **20. AI-edited look**: a pattern no human editor repeats. Check by name, with timestamps from `contact.jpg` /
  `strip_fast.jpg`: (a) events arrive at a fixed interval whatever is said; (b) the same zoom / punch / entrance / transition again and
  again; (c) effects on everything (a punch-in per sentence, glow and particles everywhere); (d) no breath: no pause before the payoff,
  no human moment left; (e) every text dead centre, template cards, stock icons; (f) flat, too-clean digital look with no real
  material; (g) an AI picture that reads as generated (waxy skin, warped hands, text in the image). The rules: `taste-rulebook.md`
  "What makes a reel read as AI-edited". Every `AI TELL` line in the build's WARNINGS is a problem to list.
- Cap: two or more of (a)-(g) -> Creativity max 6 and Variety max 6; an AI picture that reads as generated -> Polish max 6.
- The scrub test: at 2x, if the next event can be predicted before it lands, say where and what breaks the pattern.

## 2026-11-02 correction (Ziad: motion "not smooth, looks like an AI tool")
- Failure mode **21. Machine motion** (`motion-craft.md`), checked in `review_draft.mp4` at 1x, then frame by frame on the fastest
  moves: (a) a teleport: a big move in a few frames, or a sharp object far from its last position (motion blur switched off by a
  `filter` tween or `data-nomb`); (b) lockstep: three or more items starting together with the same duration and ease; (c) rails:
  long straight moves at constant speed where an arc or an ease belongs; (d) the fade-up: blur + opacity + y on every text; (e) a
  float / pulse loop you can count; (f) overshoot on text being read in calm / balanced. Each one with its timestamp and the fix.
- Cap: two or more of (a)-(f) -> Polish max 6.

## 2026-10-28 addition (AI edit: AI clips as transitions, `ai-transitions.md`)
When the reel has AI transition clips (`# AI EDIT` line, `tx` beats), check each by timestamp: (h) the landing: the clip's last frame
and the card's first frame differ (a jump, a cross-fade look, text appearing inside the clip) -> fix with `out: "cut"` + `trim_end` (no blur: ziad-rules 6), or
a redo; (i) the take-off: his frame jumps / his face changes or his mouth moves in the clip; (j) the same transition move twice, or a
transition on every cut (heavy = every SECTION turn, not every sentence); (k) a transition longer than ~2 s (it became an AI scene).
(h) or (i) visible at 1x -> Polish max 6.

## 2026-11-02 addition (formats: «ريلز ابو بكر حلوه، اي ريل تانية بتطلع وحشة»)
Failure mode **22. Wrong playbook**: read `03_plan/format.json` and the format's "Fails when" line in `formats.md`, then check the
draft against it with timestamps. story: the speaker on screen under ~65% of the runtime, a scene over his best reaction, a metaphor
scene. street: any text or card on a face (anyone's), two text layers at the bottom at once, a flat full-screen colour card. data: a
spoken number with no visual, two numbers not compared. talk: a stock icon or an empty-stage card as the hero. Two or more -> Creativity
max 6. In a story or street reel, Creativity is judged on the edit (timing, reactions, the hold before the punchline) and the real
material, not on visual metaphors: a metaphor scene there is a fault, not a 10.

