# Colour: the check and the grade (moved from SKILL.md, 2026-10-11)

## Colour check (once, right after the analysis)
iPhone footage is HDR (HLG, 10-bit, bt2020). `prep.py` tone-maps it to SDR bt709, and every derived file must carry bt709 tags too.
Run `python $S/scripts/color_check.py $P`:
- `OK` = colours are fine, re-run NOTHING.
- `[TAGS]` = SDR pixels with HDR tags (wrong colours in Chrome, the app and the Claude pane): `color_check.py $P --fix` re-tags in seconds
  without re-encoding, then `build_all.py`.
- `[BAD]` (HDR pixels in a derived file) = the only case that needs `prep.py` again.
Never re-run prep -> cut -> build -> storyboard for a colour problem without this check: each round costs about 10 minutes and does not fix
wrong tags. `build_all.py` runs the check itself; if it is not OK when `build.py` is about to run, fix that first.

## Colour grade (stage 4c, before the build)
The speaker footage gets a light grade so the reel looks like one piece and matches the client's look.
`03_plan/grade.json` = `{"preset": "natural", "brightness": 0, "contrast": 0, "saturation": 0, "temperature": 0, "tint": 0, "vignette": 0, "lut": ""}`.
Presets: none / natural / warm / cool / punchy / cinematic. The preset is the base; the numbers (-100..100, vignette 0..100) add on top.
Order of truth: Ziad's grade for this reel > the client's default (`style.json` -> `grade`, also its Signature in `notes.md`) > none.
1. First reel or no default: `python $S/scripts/grade.py $P --auto` (measures a few frames, writes a GENTLE `natural` grade), then LOOK at
   `05_build/grade/*_before.jpg` / `*_after.jpg`: natural skin, whites not tinted, nothing crushed or clipped. Say in one line what you did
   and why; Ziad fine-tunes in the app ("تلوين الفيديو": sliders with live before/after) or tells you.
2. Never push a strong look on a client without a default; `punchy` / `cinematic` only when the client's Signature or Ziad asks. Same grade
   for every take (`match_takes` is not implemented: if two takes differ in light, say so).
3. No render needed: `build_all.py` applies the grade when it changed (`talk_graded.mp4`, audio copied) and `build.py` uses it.
   AI B-roll keeps its own `grade: match`; `seamless` / `behind` AI clips get no grade.
4. At Handover, write the final grade into the client's Signature and offer to make it the client default (the app's checkbox
   "خليه الافتراضي للعميل ده" does it).
In the `auto` workflow just run step 1 and mention it in the summary.
