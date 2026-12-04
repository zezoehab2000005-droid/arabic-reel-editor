# Arabic rules (none of the public video skills handle these; this is our edge)

1. **Animate word by word, never letter by letter.** Splitting an Arabic word into letter spans breaks the contextual joining: the letters render isolated. For a typewriter feel, reveal whole words, or use a clip-path wipe that runs right to left on the whole line.
2. **Direction.** Put `direction: rtl` on the text element itself, not on `<html>`/`<body>` (HyperFrames lint rule). Mixed Arabic and English lines: keep the English in its own `direction:ltr` span.
3. **Digits.** Many Arabic webfont subsets have no Latin digits, so a fallback serif appears. Always list the Latin face FIRST in `font-family` (e.g. `"Alexandria Latin","Alexandria"`): the browser takes Arabic glyphs from the second family. `build.py` already does this.
4. **Numbers.** Use Western digits (0-9) unless the client's brand says Arabic-Indic (٠-٩). Counters use `en-US` grouping (70,000).
5. **Line breaking.** Keep ≤ 22 characters per caption line. Card lines auto-fit (build.py sizes the font by the longest line). No `<br>`: one span per line.
6. **Keyword highlight.** The accent box sits behind the whole word (`*كلمة*`), never half a word.
7. **Transcription (Egyptian).**
   - Whisper large-v3 writes MSA spelling and mishears names. Correct them in `captions.fixes`.
   - Pass names, brands and terms to `--prompt`.
   - Words with p < 0.4 are marked `?` in the table. Check them against the audio.
8. **Fillers to drop** in captions (they stay in the audio): "يعني" when it is a filler, "إمم", "آآ", "بص" at the start of a line when it adds nothing.
9. **Fonts.** The bundled kit has Alexandria and Readex Pro (both OFL). Clients' own fonts go in `brand.json`. Check that the woff2 includes the Arabic range before building.
10. **Bilingual sub-lines** (a small English line under the Arabic, as in many Locanda reels) are a brand choice: `sub` on kinetic cards.
