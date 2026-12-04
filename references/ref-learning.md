# Learning from Ziad's reference reels (v0.9)

Ziad sends reels he likes ("ادرس الريفرنسات دي" / a folder / the app's references tab). The goal is NOT to describe them: it is to turn
each one into things the engine can do next time, so every reel gets a little more like the work he admires. Cheap by design: Claude
reads 3 small images + one table per reel, never the video.

## Where they live
- General taste (any client): `<workspace root>/_refs/` (`python $S/scripts/locanda.py root` prints the root). Study output: `_refs/_study/`.
- One client's look: `<root>/<client>/refs/` (the app's "الريفرنسات" tab adds and studies them by itself; output `refs/_study/`).

## 1. Study (machine, ~8 s per reel, run in the background)
`python $S/scripts/bg.py ref_study.py "<folder>" --out "<folder>/_study"` (already-studied reels are skipped; `--max 40`).
Per reel: `<name>_motion_NN.jpg` (THE MAIN ONE since 2026-10-06: the whole reel every 0.1 s while something moves, 1 frame/s over a still shot, yellow label = moving; Ziad: the 3-picture study missed the animation), `<name>_sheet.jpg` (the whole reel, time on every frame), `<name>_cuts.jpg` (before/after every cut = the transition
vocabulary), `<name>_fast.jpg` (the 3 fastest moments, 8 frames each = the motion style), and one row in `REF_SUMMARY.md`:
cuts per minute, median shot, first cut, flashes, fast moments per minute, low hits/s and bright transients/s (the sound design), LUFS.

## 2. Look (Claude, once per reel)
Read `REF_SUMMARY.md`, then for each reel ALL its `_motion_NN` sheets in order (that is where text animation, scene builds and transitions show), then `_cuts` (how do they get from shot to shot?), `_fast`
(how do things move: springs, whips, slams, masks, camera?), `_sheet` (layout, type, colour, captions, B-roll, how much is talking head).
Answer, in one line each:
1. Hook: what happens in the first second (and the first cut time)?
2. Rhythm: shots per minute, where they slow down, where they go fast.
3. Transitions: which kinds, how often, where (sections only, or every cut)?
4. Motion: the 1-2 signature moves (a whip with blur, a mask wipe, a zoom punch on a word, light leaks, a 3D tilt ...).
5. Type and captions: size, weight, colour, where on the frame, box / highlight / outline.
6. Speaker integration: full frame, cut-out, text behind, windows, B-roll ratio.
7. Sound: hits per second, swishes, music character (from the numbers + what the pictures imply).

## 3. Turn it into engine moves (the point of the exercise)
For every technique, write where it maps in reel.json (`references/reel-json.md`): `punch`, caption `look`, scene `in`/`out`, `shake`,
`transitions` `overlay`/`leak`, `img` `frame:"glass"` + `shine`, a scene recipe, or a `custom` beat with the K kit.
- Append to `references/idea-bank.md` (format at its top): what was said / what was shown / why it works / **how to build it here**,
  with its content and form tags. **A study is not done until its entries are in the bank** (32 references were studied before
  2026-10-14 and the bank was still empty, so the next plans started from zero). `python $S/scripts/idea_bank.py --stats` shows it grew.
- A technique seen in 3+ references (or that Ziad points at) becomes a recipe in `references/recipes.md`: a short named reel.json
  snippet that builds it (tested once with `build.py` + `hyperframes snapshot` on a scratch copy of a reel).
- Something the engine cannot do: one line in `references/recipes.md` § "Wanted" (what, which reference, the closest thing today).
- Never copy a creator's layout 1:1; take the principle (timing, contrast, the kind of move).

## 4. Report to Ziad (short)
Three to six lines in Egyptian Arabic: what these references have in common, the 2-3 moves now available (and the reel.json field
for each), and anything that needs a decision or an asset from him (an overlay pack, a font, a music mood).
