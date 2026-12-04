# Premiere Pro handoff (v0.9.9: every layer separate)

```bash
python $S/scripts/finish.py $P --premiere     # final render + QA, then the overlay build and the layered Premiere project
# or by hand, after the final:
python $S/scripts/build.py    $P --overlay    # graphics-only composition (transparent, no A-roll)
python $S/scripts/premiere.py $P              # renders each layer, copies the sounds, writes the XML
```
Everything lands in `06_render/premiere/`. In Premiere: **File → Import → `<name>_premiere.xml`**. A 1080x1920 30 fps sequence:
- **V1:** each chosen take as its own clip from `02_analysis/talk.mp4` (re-trim every cut); snap zooms set in Motion → Scale.
- **V2:** the motion scenes, ONE CLIP PER SCENE (cut from `graphics.mov`, ProRes 4444 alpha): move, trim or delete any scene alone.
- **V3:** the same scenes WITHOUT their text (switched off; the MOGRT version uses it).
- **V4:** overlays: transitions, light leaks, flashes (`fx.mov`). An "invert" flash is a white frame meant for the Difference blend mode: set it on that clip in Premiere if it shows white.
- **V5:** captions (`captions.mov`). **Editable captions:** `<name>_captions.srt` holds the same lines as text. File → Import the SRT, drag it on the timeline: it becomes a caption track you can edit, restyle, or upgrade to graphics; then hide V5.
- **A1/A2:** voice. **A3…:** every sound effect as its own clip (`sfx/`), at its own level. **Last track:** music, with the ducking as volume keyframes.

## The real project: `<name>.prproj` (2026-10-07, no After Effects)
`premiere.py` ends by calling `scripts/prproj.py`, which WRITES the Premiere project directly (gzip XML). Ziad double-clicks it:
- **Takes** (talk.mp4, snap-zoom scale in Motion) · **Scenes** = the scenes WITHOUT their text (`graphics_notext.mov`, one clip per scene)
  · **Scenes with text (off)** (backup) · **Speaker in window** (`speaker.mov`) · **Transitions FX** · **Captions video (off)** (backup)
- **Text 1..n:** every text of the scenes as a NATIVE Premiere text graphic (Properties > Text: words, font, size, colour, stroke,
  shadow, position), entrance / exit as eased Position / Scale / Opacity keyframes. Arabic = RTL, logical order kept.
- **Captions 1..n:** every caption line as native text; each word keeps its own font / size / colour (runs), the line's tilt in Rotation.
- Voice (A1/A2), every SFX at its level, music L/R with the ducking as Level keyframes.
How: every object is cloned from `scripts/prproj_template.xml.gz` = a project saved by Premiere 2026 itself (an import of our XML +
one Type-tool text), fresh IDs, this reel's values. Source Text is written in the JSON form of Premiere's own Essential Graphics
templates (param Version 2). `python prproj.py <reel> --check` re-reads a project: gzip, unique IDs, every reference resolves, tracks, texts.
Re-run alone (no re-render): `python scripts/prproj.py <reel>` (samples captions / renders speaker.mov only if missing).
Fonts: the PostScript name of the installed font with the glyphs of the text; kit web fonts only in `mogrt/fonts_to_install` are
reported: install them (right-click > Install for all users) or Premiere substitutes. Kit subsets (Arabic / Latin) of one weight are
merged into ONE file `<Family>-<Weight>.ttf` (patch 97): two installed files with one PostScript name make Media Encoder swap the font
in the export only. Uninstall any old `almarai-arabic-400-normal`-style files first.
**Speaker windows:** the overlay has no speaker, so scenes that frame him (plan `speaker` mode `window`: circle / card) came out empty.
`premiere.render_speaker` renders the MAIN build with only the speaker wrapper (clipped video + accent ring) visible inside those
windows -> `speaker.mov` (alpha) on its own track above the scenes (rendered, not a Premiere mask: Premiere's mask data is a binary
format we have no sample of; position / scale / opacity of that clip stay editable).
Limits: typewriter / per-word kinetic animation become a fade / pop; an odometer digit reel becomes its final digit.
Never verified by opening in Premiere from a script (no headless Premiere): if it refuses to open, import the XML (fallback, below).

## (old) Editable text: MOGRT templates (After Effects) - abandoned 2026-10-07, AE's licence window blocks scripted runs
`premiere.py` also turns EVERY on-screen text block (not the captions: they come as the SRT) into a `.mogrt` (`scripts/mogrt.py`):
1. The overlay page is played every 0.05 s and each text block is measured: words, font, weight, colour, size, landed position, when it
   appears / lands / leaves, and how it enters (slam, pop, rise, drop, slide, typewriter, fade). -> `premiere/mogrt/blocks.json`
2. The scenes are rendered once more WITHOUT those texts (`graphics_notext.mov`: cards, pills, icons stay; the glyphs go).
3. After Effects builds one comp per block (same place and size; entrance / exit as expressions on two sliders) and exports
   `premiere/mogrt/<nn>_<words>.mogrt`. Controls in Premiere's Essential Graphics: النص (text and font), اللون, الحجم, المكان,
   مدة الدخول, مدة الخروج (+ الظل when the text had a shadow).
4. Then After Effects asks Premiere (BridgeTalk) to open the XML as `premiere/<name>.prproj`, switch the scenes to their no-text
   version and drop every `.mogrt` at its time on new tracks on top, and save. Premiere is started if it is closed.
If After Effects is open, missing, or stops at an Adobe licence / sign-in window (the app closes it after 4 min), nothing breaks:
the XML still opens with every layer (V2 = scenes WITH text, V3 = the same scenes without text, switched off), and
`premiere/mogrt/build_mogrt.jsx` builds the templates when Ziad runs it inside his open After Effects
(File > Scripts > Run Script File; it does not close or change his project). `cues.txt` lists where each template goes.
Fonts: AE and Premiere use installed fonts only; kit web fonts are converted to `.ttf` in `premiere/mogrt/fonts_to_install/`.
`premiere.py <project> --no-mogrt` skips all of this.

Limits:
- Only the TEXT becomes editable (MOGRT). Shapes, cards, icons and 3D moves of a scene stay a picture: change those in `reel.json` and rebuild.
- Punch-in pushes from `zoom` (with `dur`) are not in the XML; re-add them as keyframes if needed.
- Re-trimming a take in Premiere does not move the captions or scenes. For big timing changes edit `reel.json`, rebuild, export again.
- Files moved: Premiere asks to relink; point it at `06_render/premiere/` and `02_analysis/`.
- Time: four layer renders (about 1-2 min each for a 30 s reel) plus After Effects (a few seconds per template).
