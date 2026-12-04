# Reel kind, style, mode and direction.md (moved from SKILL.md, 2026-10-11)

## Full-motion reels from the app (`03_plan/meta.json` "kind"; the first message says it too)
No speaker on screen in all three: `"mode":"motion"`, scenes cover 95%+, `speaker` events never used (the raw clip is black).
- `vo` (motion graphics on a voice-over): the voice drives everything as usual (words, anchors, kinetic captions or text scenes).
  Every sentence is a scene; change world or camera every 2-4 s.
- `ai` (AI animation): the reel is all AI by design. Write the story scene by scene on the voice, ONE fixed style line (character,
  palette, paper / 3D / flat, lighting) repeated in every image prompt so all scenes match, then `ai_scenes.json` for EVERY scene
  (mostly stills, `animate:false`; clips only where it must really move). Arabic type, transitions, sound and camera moves are yours,
  in code, over the images. Build with coded placeholders until the files arrive, never instead of them.
- `music` (no voice): `02_analysis/words.json` is empty on purpose and `03_plan/script.md` holds the on-screen text. Time scenes in
  SECONDS (`t` / `until` numbers) on the music beats (`music.py $P --file 04_assets/music/<file> --apply`: with no voice it sets the
  music as the main track, -15 dB, no ducking); captions off; every text line is a `text` item that types / slams in on a beat; the raw
  clip is silence, so the music is the only sound bed + the scene SFX.

## Style and mode: AUTO or FIXED (read `03_plan/style.json`)
`preset` = `A|B|C|D` and `mode` = `talk|mix|motion` mean the client fixed it: use it, do not re-pitch it. `auto` (or empty) = YOU decide
for THIS reel from `02_analysis/SUMMARY.md`, the face/footage and the transcript, write it into `reel.json` (`"style"`, `"mode"`) and one
line of reason into `direction.md` so Ziad can overrule it at the gate. Never leave `"style"` out on auto (build.py falls back to A with a
warning).
- **Style:** **A** = points / tips / lists, or a service ad; **B** = seated interview / expert / story, numbers and credibility, calm;
  **C** = tech / AI / trading / digital tools, screens and apps to show; **D** = a place, factory, shop or product that can be filmed
  (B-roll), speaker opens / closes. Two fit: pick the one matching the speaker's energy and the goal. A fixed style is still a MENU:
  single scenes may borrow from `motion-styles.md`.
- **Mode** (follows the reel's `pace`, SKILL.md "Pace"):
  - **talk**: the speaker is the spine, scenes cut in. Strong face / energy or serious content, little to illustrate.
  - **mix** (`"mode":"mix"`): full motion scenes (speaker hidden) alternate with motion OVER the full-frame speaker (`bg:"none"` scenes,
    text behind him). The build prints the MIX split and warns if one kind is missing. calm / balanced: 25-55% scenes;
    **pace motion = mode `mix` with 70-85% full scenes.**
  - **motion** (`"mode":"motion"`): only for the full-motion `kind` reels (vo / ai / music). build.py warns below 85% scenes, so do not
    use it for a talk reel on pace motion.
  - The speaker is never parked in a small box over a plain background. Ziad's reference library is mostly SPEAKER-led (about 14 of
    the 20 in ref-library-2026-09; every reference video on disk is 61-100% speaker): the references are fast through CUTS and real
    footage, not through graphics.

## direction.md (written after the scenes are agreed)
- the chosen ideas, hook and the one "new move"
- the style direction as a MENU, not a lock (`motion-styles.md`): usually 1-3 styles across the reel; the brand keeps it cohesive
- the reel mode and the pace, with one line of reason
- the caption plan: the look (`captions.look`, chosen per reel, see SKILL.md Pace), or NO captions with the key words as word-synced
  typography scenes
- the sound plan in one line: bed, music mood (`sound-design.md`)
- the structure (sections with target seconds) and the target length
