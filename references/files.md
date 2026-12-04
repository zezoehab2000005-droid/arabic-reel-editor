# Files of the skill (what each one is for)

Moved out of SKILL.md on 2026-10-11 to save tokens. Never open a script to learn a reel.json field: `reel-json.md` is the complete reference.

## scripts/
- `from_proposal.py`: a new client + trial reel from the proposal skill's `Handoff_*.zip` (or an unpacked folder in `<root>/_inbox/`): client files, reel, brief.md, vision.md (musts), client_brief.md, proposal_handoff.md, 03_plan/proposal/.
- `proposal_return.py`: packs `06_render/Return_<client>_<date>.zip` (proposal_return.json, video, covers, 03_plan/proposal/) for the proposal skill's phase 2.
- `03_plan/variant.json`: a reel variant made from the app's tab 7 (patch 108): parent / root reel paths, what changes (scenes / edit / hook), Ziad's note, sibling variants. SKILL.md step 11.
- `reel_format.py` / `03_plan/format.json`: the reel's format (data / story / street / talk) chosen before the first idea; `gate.py` prints its playbook from `references/formats.md` (patch 110).
Stage commands (the app calls the same ones):
- `locanda.py`: clients, reels, status, paste line, `learn`
- `analyze.py`: prep -> transcribe -> face_track -> burned text (patch 132) -> take suggestion -> SUMMARY.md
- `build_all.py`: one command per round (`--board`, `--critic`, `--no-preview`, `--review`, `--verbose`); exit 3 = preview QA FAIL, exit 4 = files made but check rows open (patch 120)
- `finish.py`: final render + QA (`--premiere`, `--premiere-only`); a final that passed QA writes the Handover reminder `03_plan/handover.json` (`pending` / `queued` / `sent` by the app, `done` / `skipped` by `--handover-done` / `--handover-skip`, patch 129)
- `cover.py`: step 9, the cover photo, run by `finish.py` after every final render (best speaker frame, clean cut-out matched to the stage, `03_plan/cover.json` + client `cover.json` + brand colours -> `templates/cover/cover.html` -> PNG + 3:4 grid + `_frames.jpg`; `--frame <t>`); `references/cover-photo.md`
- `app_job.py`: queue a heavy job in the running app
- `bg.py`: run any script in the background, log in `$P/00_logs/`, short summary

Gates, memory, checks:
- `mistakes.py`: read-only, every reel's `[mistake]` notes grouped by kind; kinds seen in 2+ reels = candidates for Ziad's one-line OK (`--all`, `--kind`, `--json`, `--scope <reel>` = the newest notes block's lines without a reading or scope) (patch 129)
- `gate.py`: gate state, NEXT step, approvals, CLIENT LOOK / REFS; `NO IN/OUT` / `IN/OUT KIND UNKNOWN` for full scenes in scenes.json (or reel_map.md's `in / out` column) with no planned entrance / exit (patch 126, advisory)
- `frameio_notes.py` + `frameio_extract.js`: the client's Frame.io review notes (link / add / report / done / pull / refs: downloads the versions the client liked into refs/) -> notes.md; `references/frameio.md`
- `wa_chat.py`: the client's WhatsApp chat for one reel (export zip / txt, loose voice notes and photos, pasted messages) -> `03_plan/client_chat/chat.json` + `media/`, each message tagged brief / ref / asset / ignore in the app; `transcribe <reel>` turns the voice notes into text (faster-whisper, the app's `voices` job, queued before the analysis); `brief <reel>` writes `03_plan/client_brief.md` (Claude reads it in Chat 1).
- `identity_from_refs.py`: a client's identity measured from its refs (palette, what stays on screen, big frames) for Claude to propose; `--logo` crops a logo from a video
- `frameio_api.py`: official Frame.io V4 API, read-only (`frameio_notes.py setup / login / status / pull`); secrets in `%APPDATA%\Locanda\frameio\`,
  Ziad's setup steps in `_setup/اقرأني - فريم io API.md`
- `client_taste.py`: client feedback not yet written to notes.md
- `color_check.py`: HDR/SDR tags check, `--fix` re-tags in seconds
- `face_check.py`: graphics, captions and behind items (no cut-out) covering the speaker's real face per moment (patch 118: face.json samples -> edit time via cut.take_map, sized into the hidden `#faceprobe` inside `#punch`); writes 05_build/face_report.json; `! FACE CHECK DID NOT RUN` when it cannot look
- `read_check.py`: reading time, text pace, smooth `pass` text; writes 05_build/read_report.json every run (`ran_at`)
- `overlap_check.py`: texts / captions / cards / the name pill on top of each other (`OVERLAP`), text cut by its box (`CLIPPED`), more message blocks at once than the pace allows (`CROWDED`), pile-ups during entrances / exits (`CROSSING`, P2 note), text landed on text burned into the footage (`ON BURNED TEXT`, note, patch 132); patch 119; writes 05_build/overlap_report.json; in `build_all.py --board`, `render.py --check` and qa.py
- `motion_check.py` (patch 130): motion and boundary faults from the built page (the GSAP timeline + per-frame boxes), frames and the clips: `FAST JUMP` (> 120 px between two frames with no motion blur), `TEXT OVERSHOOT` (an ease past its end > 8 % on text, calm / balanced), `HARD EXIT` (a beat gone in one frame, not on a cut), `SPEAKER OFF` (#whip shifted / scaled / blurred outside its own tweens), `BLUR ON VIDEO`, `BLACK EDGE` (page geometry, or `--video` frames), `SPEAKER SOFT` (face crop vs the same frame of talk.mp4; hyperframes snapshots or `--video`), `JUDDER` (mpdecimate on 05_build/hf/assets clips, cached in 05_build/motion_assets.json); writes 05_build/motion_report.json; advisory, in `build_all.py --board`, `render.py --check` (`REEL_MOTION=0` skips both) and review.py (`--video` = the draft)
- `contrast_check.py` (patch 132): text that does not stand out from the footage behind it (`LOW CONTRAST`: under 3:1 / 4.5:1 against the ring of pixels right around its glyphs, outline and shadow counted, and a colour difference under 45); real frames of the page as built and with every glyph transparent (hyperframes snapshots; the board's frames reused; a copy of the page in 05_build/.contrast/off shares hf/assets by a junction removed at the end); writes 05_build/contrast_report.json + contrast_rows.jpg (crops); advisory, in `build_all.py --board` (`REEL_CONTRAST=0` skips, ~2-4 min), listed on the storyboard and to the critic
- `burned_text.py` (patch 132): captions / titles burned into the footage (any colour, no OCR: dense strong edges that hold still for 0.5 s and change their words; text that stays the same is "scene"); 02_analysis/burned.json (analyze.py runs it; `--video clip.mp4` for a B-roll file); intake_check asks about it, overlap_check reports `ON BURNED TEXT`
- `dip_check.py` (patch 125): luma dips at full-scene boundaries, animated speaker grows and the reel end (snapshots of the page, or `--video` frames); `BLACK FLASH` / `LUMA DIP` / `DARK END`; reads 05_build/boundaries.json (written by build.py), writes 05_build/dip_report.json; advisory, in `build_all.py --board` and `render.py --check` (`REEL_DIP=0` skips)
- `check_summary.py` (patch 120): one verdict from the check reports of THIS build (read / face / safe / overlap / size_report.json, each written every run with `ran_at`): open rows, `accept_warnings` waivers (listed, never a pass), checks that did not run or are older than the page; writes 05_build/check_summary.json and the storyboard's checks block; `build_all.py` exits 4 on open rows (`REEL_CHECKS=advisory` = old exit 0); fix passes counted in 05_build/.check_rounds.json (cap 1, patch 124; word-by-word READING rows = notes)
- `prompt_check.py`: checks ai_scenes.json prompts and blend fields (+ AI transitions: `tx`, frames, Seedance face ban, Omni one-shot)
- `doctor.py`: checks the tools

Analysis and cut:
- `prep.py`: transcode, HDR tone-map, voice loudness, hiss clean; writes 02_analysis/source.json (source fps) and warns on a 24 / 25 fps talking head (patch 131)
- `transcribe.py`: faster-whisper with word times, plus the take table; holes > 3 s with voice in them are transcribed again (reel language + any other language heard there, the surer pass wins) -> `02_analysis/gaps.json`, and `02_analysis/listen.txt` lists the numbers, Latin words, low-confidence and gap words to check by ear before the board (`--gaps-only` for an existing words.json, `--no-gaps`; patch 129)
- `face_track.py`: YuNet face detection, falling back to Haar; `caption_zone()` = the reel-wide caption zone rule, `box_at()` = the box at a source second, the caption floors / pill band constants shared with build.py (patch 123)
- `cut.py`: takes to A-roll, words retimed to edit seconds, `--suggest` for a single clean take
- `frame.py`: start / end frame for an AI shot (`--src` / `--end-src build` = a motion card of the built reel, captions hidden)
- `grade.py`: speaker colour grade (`--auto`, `--preview`, `--apply`)

Build and render:
- `build.py`: reel.json to HyperFrames HTML (captions, anchors, speaker layout, zooms, beats, transitions, sound, music, warnings); writes 05_build/layout.json (patch 123: the layout context per beat = the CSS vars `--face-*` / `--cap-*` / `--pill-top` and `LAYOUT` in the page, the caption line per take, the planned camera) and 05_build/boundaries.json (patch 125: full-scene starts / ends, animated speaker grows, the scenes held under the next entrance); patch 127: two-shot transition stills `hf/assets/trNN_out.jpg` and a beat's grab stills `hf/assets/grab_bNN_K.jpg` (ffmpeg frames of talk.mp4); patch 131: B-roll clips retimed to a clean 30 fps cadence (`snap_speed`: 24 fps -> 1.25x when it fills the slot; frames numbered, not re-timestamped), the AI ramp as one smooth setpts time map (`ramp_plan` / `ramp_setpts`), opt-in `interp` (minterpolate) gated by `has_face` (face_track YuNet)
- `scene.py`: the scene engine (backgrounds, overlays, camera, items, effects, safe clamp with camera zoom)
- `sync.py`: speech anchors (`@word`) -> edit seconds
- `sound.py`: the sound planner v1.0 (tiers, heroes, shapes, timing)
- `music.py`: sound engineer (track by mood, trim, bed level, ducking, drop-outs, sound_table.md)
- `sound_mix.py` (patch 154): the sound of the BUILT page mixed offline, no render -> `05_build/sound_mix.wav`; `--master` (the render's gain + limiter), `--from` / `--to`, `--aba <old>` (old / new / old at the same loudness, `_aba.m4a`), `--onto <mp4>` (new sound on an existing picture); for listening samples (`sound-design.md` "How to sample sound for Ziad")
- `ae_scene.py` (patch 155): After Effects renders a beat that has `"ae"` -> `05_build/ae/<id>/<id>.mp4` (+ `scene.aep`, `scene_log.txt`, `05_build/ae_status.json`); `--status` / `--dry` / `--frames N` (look frames) / `--only` / `--force`; never sends into an After Effects it did not start. Kit: `templates/ae/kit.jsx`; scenes: `03_plan/ae/<id>.jsx` (`references/ae-scenes.md`)
- `blender_scene.py` (patch 157): Blender renders a beat that has `"blender"` -> `05_build/blender/<id>/<id>.mp4` (+ `blender.log`, `texts/`, `05_build/blender_status.json`); `--status` / `--dry` / `--frames N` / `--only` / `--force` / `--blend`. Kit: `templates/blender/kit.py`; scenes: `03_plan/blender/<id>.py` (`references/blender-scenes.md`)
- `storyboard.py`: 3 real frames per motion scene -> board.jpg + storyboard.html; `--clips` / `--clips-only` (patch 126, opt-in): a ~1.2 s 360x640 15 fps clip per full-scene boundary / speaker grow from 05_build/boundaries.json -> 05_build/storyboard/tx/txNN.mp4 + tx/clips.json (the app's board shows them under each scene; `--clips-only` keeps storyboard.html's time so the app does not start a new review round)
- `render.py`: lint, snapshots, safe check, sync audit, draft, preview (standard quality since patch 132; `REEL_PREVIEW_Q=draft` = the old fast one), final, overlay
- `safe_check.py`: runtime safe-margin check on the real frames (playwright); its own dense sampler (landings, beats, seams, 1.5 s grid, up to 60) also from `render.py --check` since patch 120 (was 24 snapshot times); writes 05_build/safe_report.json every run (`ran_at`)
- `sync_audit.py`: transcript word times vs the real voice -> `captions.sync_offset`
- `cutout.py`: speaker cut-out for `behind` scenes / broll / custom: the full windows (cut_bNN.webm, after the board gate; build_all.py runs it), `--stills` = the 3 board frames per beat (cuts_fNNNNNN.png, build.py makes them itself), `--status`; CUDA first, prints the provider that really ran (patch 128). 05_build/behind_status.json = build.py's per-beat state (read by storyboard.py)
- `studio.py`: open HyperFrames Studio, read the selection, diff, undo
- `qa.py`: format, loudness, dead air, safe margins, caption sync, sound density, contact sheet
- `qa_fix.py`: applies fixable QA findings, re-renders
- `review.py`: evidence + metrics for the critic (since patch 130 also motion_check.py on the reviewed video: `MOTION (advisory)` flags + motion_report.json; since patch 132 `edges/` = 540 px frames at 5 fps around every beat edge and `ziad/` = ziad-rules.md, the client's notes.md and ziad_catches.md, the [mistake] lines of the last 2 reels)
- `sam2_mask.py` (patch 176): per-frame mask of a THING in the real footage (car, TV, sign, wall, product) with SAM 2.1 in its own venv (`D:\locanda-cache\sam2\venv`): `--peek <s>` = that frame with a 100 px grid (LOOK, pick points), then `--from --to --at --pos "x,y;.." --neg ".." [--box] [--mask png] [--fix "t:x,y,+"] [--scale 0.5] --name <obj>` -> `04_assets/masks/<obj>/m%04d.png` (soft, one per frame of the window) + `sheet.jpg` + `info.json`; prints `!!` for empty frames / area jumps. Replaces driving After Effects Object Matte (2026-11-19: same mask, IoU 0.96, no hand work). Speaker cut-out stays `cutout.py`.

Premiere:
- `premiere.py`: every layer as its own clip, FCP7 XML, SRT
- `prproj.py`: writes the real .prproj with native text
- `mogrt.py`: samples every text block (feeds prproj; old AE MOGRT path)
- `premiere_sync.py`: brings Premiere timeline edits back into reel.json

Sound library and references:
- `sfx_kit.py`: RETIRED 2026-11-02 (the synthesised SFX; reels use recorded sounds only); `peak_time()` is still used by sfx_import.py
- `sfx_import.py`: import Ziad's own sound packs (role guessed from names)
- `ref_study.py`: reference reels -> numbers + motion / cut / fast sheets
- `get_font.py`: download a Google font into the reel

App and program:
- `updater.py`: auto-update from GitHub releases, keeps user data
- `accounts.py`: owner tool: who may sign in

## app/
Ziad's desktop app in the Locanda identity. Shortcut "Locanda Reels" (Desktop and workspace root): `pythonw app/server.py --app` opens its own
native window (pywebview on WebView2; an Edge app window only as a fallback), no console, server on 127.0.0.1:8765 only, quits ~25 s
after the window closes but never mid-job. Reel page = 7 guided steps (start, scenes, AI scenes, storyboard, build, preview + notes,
final), the in-app Claude chat as a side drawer, timed notes saved to `03_plan/app_notes.json` and an `<!-- app -->` block in
`03_plan/edits.md` (read it in Chat 3), Ziad's own gate buttons. Jobs log to `$P/00_logs/app-*.log`. `premiere-panel/`: the Premiere
panel (see `premiere-panel.md`).

## Other folders
- `memory/`: Ziad's FIXED rules, `lessons.md`, the edits log, `workspace.json` (see `memory/README.md`; never overwritten by an update)
- `styles/A|B|C|D.json`: style presets (caption look, zoom, rhythm limits, sound)
- `brand/_template/brand.json`: the client kit template
- `templates/`: GSAP, OFL Arabic fonts (Alexandria, Readex Pro), `props/` (25 flat SVG props)
- `library/sfx/`: the SFX kit and `manifest.json` (real packs beat the synth kit)
- `library/music/`: licensed tracks (Ziad fills it)
- `library/overlays/`: light-leak / film-burn / brush clips for `transitions` `overlay`
- `examples/v03_demo.reel.json`: motion-led demo (its speaker window is an old layout: do not copy it)

## references/
- `workflow-gates.md`: brief, direction, treatment templates, take selection
- `creative-room.md`: roles, reel map, 5 scene types, integration, hooks, Safe/Bold/Wild, storyboard, checklist, where ideas come from
- `modes-and-styles.md`: full-motion `kind` reels, style A-D, mode talk / mix / motion, direction.md contents
- `scene-engine.md`: inventing scenes, anchors, the `scene` beat spec, effects, safe margins
- `reel-json.md`: the complete reel.json field reference
- `recipes.md`: tested reel.json snippets and the "Wanted" list
- `sound-design.md`: sound v1.0 (levels, timing, music, config, library)
- `grade.md`: colour check and colour grade
- `critique.md`: the critic brief (8 scores, caps, 16 failure modes)
- `hook-challenger.md`: the blind second hook writer (Chat 1, sub-agent, merged in marked ⚡)
- `skill-doctor.md`: after Handover, traces each mistake to the skill line / default / missing check and proposes the fix
- `handover-memory.md`: the memory steps at Handover
- `ai-reality-blend.md`: the 9 blends, lips rule, seamless how-to
- `nano-banana-prompts.md` / `omni-flash-prompts.md`: still and motion prompt rules
- `ai-transitions.md`: the AI edit option (off / transitions / heavy): Seedance / Omni Flash clips as transitions between the speaker, AI scenes and motion cards (paths, moves, card side, tool choice, prompts, reel.json `tx` + `ramp`, sources)
- `flow-prompts.md`: flow_prompts.md / ai_scenes.json formats, the app's AI card, settings
- `omni-pipeline.md`: Nano Banana -> Omni Flash steps and settings
- `ref-learning.md`: studying new references
- `motion-craft.md`: how things move (automatic motion blur, speed vs distance, overlap, arcs, springs, camera, idle): read before writing custom beats
- `ref-2026-10-06.md`, `ref-library-2026-09.md`, `style-library.md`, `taste-rulebook.md`, `idea-bank.md`, `motion-styles.md`, `motion-styles-ziad-14.md`: libraries, grep on demand
- `premiere-export.md`, `premiere-panel.md`: Premiere handoff and panel
- `arabic-rules.md`, `qa-checklist.md`, `tools-setup.md`, `credits.md`, `scenes-json.md`
