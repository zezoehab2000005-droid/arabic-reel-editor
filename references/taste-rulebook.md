# Taste rulebook: what makes it look hand-edited

Sources:
- Locanda's own reels, measured (`style-library.md`)
- ghost-editor (MIT)
- HyperFrames embedded-captions and talking-head-recut (Apache-2.0)
- bang-motion (MIT)
- saas-motion-kit (MIT)
- claude-youtube-editor (MIT)
- cut-video (MIT)

## Editing
1. Transcribe everything, choose from the table, and cut on word times. Never cut on segment times.
2. Use snap zooms between takes, never crossfades. The framing changes on every cut (wide / medium / tight, picked per cut by the build) so the jump cut reads as intentional; never one zoom level for every cut.
3. Keep the speaker's rhythm: pauses under 0.5 s stay, and dead air over 1 s goes.
4. Open strong: something visible happens within the first 0–1.5 s (title, snap, card). Never start on a fade.
5. End on the payoff line plus the CTA; the CTA / end card stays readable at least 1.5 s.

## Motion
1. **It is video, not slides.** Every full-screen scene has a living background and a moving camera; every item enters with intent; objects and backgrounds keep a subtle idle motion, while text that is being read lands and HOLDS still (reading time). A still card is rejected.
2. **Two text levels max** per card: one big line or number, plus one small line. In calm / balanced one text block on screen at a time; the payoff line gets the MOST time, not the least.
3. **Rhythm is set by the reel's pace** (SKILL.md "Pace"): calm / balanced = the speaker with text play carries much of the reel, holds are fine, full scenes on chosen moments (Locanda median: one visual event every 3.2 s, placed by the words, not on a metronome); motion pace = the scene or camera changes every 2–4 s and something lands on every key word. Calm limits motion SCENES, not text play.
4. **Motion follows the word:** every item lands ON the word it illustrates (`on:"@word"`, `sync:true` text), never before it. No guessed seconds.
5. **Strong effects, one hero per scene:** metal/neon/outline text, sunburst, halftone, particles, 3D camera tilt, scribbles, taped photos, glass UI panels. One hero element per scene; max 3 things moving at once; everything else supports it.
6. **Full animation scenes are welcome in the middle:** a 3–8 s scene that pictures what is said is better than a cut back to the speaker, as long as it is built only from the spoken words.
7. **Easing, by pace:**
   - text entries: VARIED (slam, stamp, typeon, word swap, zoom-in, emerge, arc, settle ...; no filter blur, ziad-rules 6), never one move for every text. In calm / balanced read text lands WITHOUT overshoot (power3.out / power4.out over short moves, `SP("snappy")` at most); build.py prints `MOTION: ... overshoots` above 8% (patch 121). Moves: over 800 px at 0.45 s or more, over 300 px at 0.3 s or more (motion-craft.md 2)
   - pops with overshoot (`back.out(2)`, `SP("default")` / `"playful"`) and springs: objects (3-8% in calm / balanced), bigger mostly in motion pace
   - opt-in `"calm_in": true` (reel.json or the client's style.json, patch 121; Ziad 2026-11-05: chosen per reel from its idea and rhythm, not one default): the build does this by itself for scene text without `in`, the captions, chips / counter / CTA and `K.pop`, and slows moves over ~500 px to 0.65-0.8 s power3.out / power2.out (scene `left` / `right`, `K.slide`; only with the flag)
   - exits: `power3.in` in 0.3 s
   - never linear, except slow background drift
   - smooth = physical (`motion-craft.md`, 2026-11-02): motion blur is automatic (never a fake `blur()` fade-up), parts arrive at different times (hero first, label / shadow 0.08-0.15 s after), paths arc, opacity finishes early while the position settles, idle drifts on two axes
8. **Heavy transitions** (flash, whip) only between sections, at most 5 per reel (style max); at most 2 camera shakes per reel in calm / balanced.

## Variety (no two reels feel the same)
- **Invent, don't fill.** Cards with text are the weakest scene. Prefer an invented scene per key idea (`scene-engine.md`): a metaphor drawn with props, text as motion, a full animation, or an Omni clip.
- **Style is a menu.** A reel can change style scene by scene. Cohesion comes from the brand (colours, fonts, corners, sound), not from one style.
- Keep the brand's fonts, colours and caption look across a client's reels.
- Change the order of card types, the accent use and the music bed between reels.
- One new move per reel (a custom beat, a new transition). Everything else stays proven.
- Before building, check the client's last 3 reels. If this plan repeats their card order, reshuffle it.

## Safe margins
- Key content stays inside L60 · T250 · R930 · B1500 at every moment, camera zoom included. `safe_check.py` measures the real frames; QA fails on any violation. Decoration may bleed (`bleed:true`).

## Captions
0. Captions follow the voice word by word: each line appears 0.05 s before its first word and each word lights on its own time. `sync_audit.py` checks the transcript against the real voice; if it says late/early, set `captions.sync_offset`.
1. Captions go below the chin or above the head, and never over the eyes or mouth (`face_track.py` decides).
2. 1–4 words a line (`maxWords` 4; `kinetic` 3), at most 22 characters, one line. The accent marks MEANING (see "AI-edited" 6).
3. Captions hide behind full-screen cards unless the style says `overCards`.
4. Fix spelling, and drop fillers ("يعني", "إمم") with `fixes: {"word": ""}`.

## Sound (v1.0; the numbers live in `sound-design.md`)
1. Voice at -14 LUFS in prep. Never lift the finished mix.
2. Hierarchy, not density: one strong hit about every 3 s at voice level, moves and details clearly under it (tiers in `sound-design.md`); every sound has a visible cause; the sound lands on the cut.
3. Never the same file twice in a row, never the same SFX within 0.25 s; short sounds, a sub under hero hits; no automatic risers, seam swishes or fill.
4. A music bed under the whole reel, about 13 LU under the voice, ducked 3 dB under speech. Pick the mood from the direction. Platform-library music is fine for posting.

## Not-AI checklist (the viewer test)
- In talk reels real footage is the spine. AI is a per-reel option: plain AI B-roll stays short (about 3 s), colour-matched and grained; blends from Ziad's own frame follow `ai-reality-blend.md` (may keep his face; `seamless` / `behind` skip grade and grain). Never text in a generation, never other real people's faces.
- No perfectly symmetric layouts. Vary card positions.
- There are imperfections a human leaves in: a natural pause, a laugh, a look away.

### What makes a reel read as "AI-edited" (2026-10-15, Ziad: "it must not look AI") and the rule against each
A viewer does not spot one effect; they feel a PATTERN that no person would repeat. Each rule below breaks one pattern.
1. **A metronome.** Something happens every N seconds no matter what is said (a beat every 3.0 s, a zoom on every cut, a punch
   on every sentence). Rule: the words set the rhythm: a quick pair of events, then a long hold, then the payoff. Build: `AI TELL ... metronome`.
2. **One value everywhere.** The same zoom level on every cut, the same push on every take, the same 1.15 punch, items floating in
   lockstep, every scene ~3 s long. The engine now varies these by itself (wide / medium / tight framings per cut, per-take drift
   in or out or locked off, per-punch amount, per-item idle period and size); never force them back to one value. Build: `AI TELL ... scenes all last`.
3. **Effects on everything.** A punch-in on every sentence, a transition at every scene change, glow and particles everywhere,
   a sound on every word. Rule: at most ~4 punch-ins a minute in calm / balanced (~6 in motion), on the 2-4 words that matter, never two in a row; most scene changes are
   plain cuts; one hero effect per scene. Build: `AI TELL ... punch-ins`, `AI TELL: all N transitions`.
4. **The speaker with no breath.** Every pause removed, the payoff line rushed. Rule: keep one real pause (0.4-0.8 s) before the
   payoff or the turn of the talk, and leave in at least one human moment (a laugh, a look away, a self-correction that sounds alive).
   Remove fillers, not personality.
5. **Template layouts.** Every text dead centre on a gradient, the same card order as the last reel, stock icons. Rule: text sits
   off-axis, against the speaker, a prop or the hero; scenes are written for the idea (`custom`), not filled. Build: `AI TELL ... dead centre`,
   `STOCK ICONS`, `TEMPLATE SCENE`.
6. **Karaoke captions as the only idea.** Every word lighting up in turn is the auto-caption look. Rule: the accent marks MEANING:
   put the key words in `captions.emph` (kinetic) or let one word per line carry the accent; the caption look stays the client's.
7. **Too clean.** Flat digital colour, static grain, perfect vector shapes only. Rule: real material (his footage, the client's
   photos, screens, products, paper, hand-drawn scribbles) in every full scene; grain moves (the build animates it); B-roll is graded to
   match.
8. **Sound with no cause.** Whooshes on cuts with no move, a riser into nothing, the same swish every time. Already law in
   `sound-design.md`: every sound has something visible behind it, never the same file twice in a row.
9. **AI pictures that look generated.** Waxy skin, warped hands, text inside the image, a perfect symmetric product shot.
   Already law in `ai-reality-blend.md`: short, graded, grained, blended with his real frame; reject an upload with any artefact.
The test before the preview: scrub the reel at 2x. If you can predict the next event before it lands, the rhythm is a template: change it.

## v0.9.9 (2026-10-07 editing audit)
Folded into Motion 1-3, 7, 8 and Editing 5 on 2026-10-18 (the old "hold 0.3-0.6 s, no longer" CTA rule is withdrawn). One rule stays
here: real footage (B-roll, screen recordings) beats a coded UI mock-up: ask Ziad for it first.
