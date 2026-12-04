# Sound design (v1.0, 2026-10-06): measured against Ziad's references

> **Read first.** Ziad on Locanda CUTS (2026-10-06): "the result was great but the sound design is terrible". v1.0 rebuilt the
> automatic design from measurements of all his references (the 12 of `_refs/2026-10-06`, the 3 Locanda reels in `Locanda/refs`,
> QUIS `REFRENCE`, Client A's 2 metro refs), separated into voice / drums / bass / other with demucs and compared with the CUTS
> render the same way. Full numbers: `_audit/sound-2026-10-06.md`.
>
> **Rule 1 stays:** every sound has something VISIBLE behind it (`memory/ziad-rules.md`). `seam_swish`, `risers` and `fill` stay OFF.

## What the references do (and what CUTS did)
| | references (median, range) | CUTS v0.9 |
|---|---|---|
| music bed under the voice | **13 of 18** reels, every Locanda reel among them (1 more in part; the 3 short motion pieces r03 r04 r07 are scored with dense SFX only; Client A's 2 metro refs have none); bed **15.5 LU under the voice** (6-24; new refs 6-18, Locanda's own 18-24); ducked only **0-3 dB** | none |
| music + SFX layer loudness vs voice | **-8 LU** (-15.6 .. +3) | -20 LU |
| loudest SFX (p90 of 50 ms peaks vs the voice) | about **0 dB** (-10 .. +10) | -7 dB |
| strong hits (within 3 dB of the voice) | **~20 per minute** = one every ~3 s | 0 |
| event length (within 20 dB of its peak) | **0.1-0.35 s**, p80 0.4-0.7 s; whoosh pre-roll ~0.2 s, risers 1-2.5 s | 1.0 s median, up to 3.5 s |
| event colour | 52% low thumps, 25% **bright** (clicks, snaps, air whooshes), tonal pops ~5% | 75% low, 0% bright; 11 tonal pops |
| timing on cuts | sound starts **on the cut** (median -10 ms), whoosh peaks on the cut | hits 100 ms late by design |
| over bare speaker shots | music carries; SFX only on visible moves, ~0.6x the motion density | same rule |
| silence before a hit | not systematic; the music drops out 0.2-0.7 s before a hit in 4 of 12 music reels | none |
| spectrum | sub (<60 Hz) -13.5 dB, air (6-12 kHz) -20 dB | sub -21, air -37 (the phone voice is dull) |

## How sound.py works (v1.0)
1. **Collects** every visual event: scene entrances and exits, every item landing (text slam -> impact, pop-in -> pop, scribble, img paper/tape -> paper, panel rows -> ui/tick, orbit -> sparkle, counters -> ticks), transitions, manual `sfx`.
2. **Hero moments:** cuts INTO a full motion scene, the hook hit (< 1.2 s), then manual big hits (impact / stamp / thud / drop), never two within `hero_gap` (3.5 s). About 6 in a 27 s reel. Each gets a **sub layer** on its cue, and other tails stop 0.1 s before it lands (the "clear the stage" gap). The same moment asked twice (a scene's own whoosh 60 ms before the transition's) keeps only the hero.
3. **Variants:** each role rotates its real (`imp-*`) variants; manifest `"auto": false` = a misfit for automatic use (still playable by id). Item pops alternate: 2 of 3 are bright **clicks**, 1 of 3 a tonal pop (`pop_click`).
4. **Shape:** only a window around the file's peak plays (`SHAPE`: max pre-roll / max tail per role, with fades): whoosh 0.40 / 0.45 s, swish 0.20 / 0.30, riser 1.8 / 0.1 (it stops at the hit), impact 0.06 / 0.9, sub 0.06 / 1.1, pop 0.03 / 0.3, click 0.02 / 0.15, glitch 0.06 / 0.4, ui 0.12 / 0.7. No more 3.5 s tails; a glitch can no longer peak 3 s after its flash.
5. **Level by measurement:** the voice is measured (median 50 ms level while words are spoken, from the talk track), every baked clip is measured, and its gain puts its 50 ms peak at its target **relative to the voice**:

   | tier | target | roles |
   |---|---|---|
   | hero hit | 0 dB | the hero moments (a hero whoosh -3, its sub -3) |
   | T1 hit | -3 dB | impact stamp thud drop sub |
   | T2 move | -7 dB | whoosh riser swell rewind glitch |
   | T3 detail | -11 dB (click -13, tick -13.5, sparkle -14, swish -12, scribble/paper -13) | pop click tick ui sparkle swish ... |
   | sub layer | -6 dB | under hero hits |

   Non-hero sounds on speech drop 1-1.5 dB; over a music bed every SFX sits 1.5 dB lower (`music_trim_db`). Positive gain is baked into the clip (up to -1 dBFS sample peak), the rest goes to `data-volume` (HyperFrames allows +12 dB). Louder hits now meet render.py's true-peak limiter in the master, as in the references (their true peaks sit at 0 .. +0.7 dBTP).
6. **Timing:** whoosh / riser / swell / rewind peak ON the cue; hits land `lead_frames` (default **1** = 33 ms; was 3) after the picture. Every baked clip is measured again (sync check, +-45 ms).
7. **Stereo:** whoosh / swish / rewind / zap sweep L->R / R->L; small details (click tick pop ui sparkle ...) sit a little left or right in turn; hits and subs stay centred. (Risers no longer sweep: a 2 s sweep wanders and skewed the sync measure.)
8. **No music = a loud warning** in the build (`NO MUSIC under this reel ...`): `library/music` ships empty and Ziad must fill it with licensed tracks.
9. Writes `05_build/sound_plan.json` (stats: voice level, heroes, levels, music yes/no) and the SOUND table (time, role, tier, `*` hero, target dB re voice, file, cue, length, pan, pitch, source).

## Music (scripts/music.py, the sound engineer)
`python scripts/music.py <reel> [--folder D:/Music] [--mood energetic] [--apply]`
- Folder: `--folder`, reel.json `music.folder`, env `LOCANDA_MUSIC`, `<reel>/04_assets/music_library`, then the skill's **`library/music`** (empty: Ziad fills it; any file names, the mood is read from the sound).
- **Level by loudness:** the bed sits `bed_lu` (default **-13 LU**) under the voice, measured (voice LUFS vs the excerpt's LUFS). Was a fixed -26 dB volume, which left a mastered track ~25 LU under the voice. build.py measures it too when `gain_db` is missing.
- **Ducking 3 dB** under speech (attack 0.12 s, release 0.5 s); was 9 dB, a pump the references do not have. So -13 LU in pauses, -16 under speech (references: median -15.7).
- **Drop-outs:** the bed drops out (-18 dB) for 0.3 s before the first hero hit after 2 s, then at most one hero hit every 12 s (`music.stops: false` turns it off, or give a list of times).
- Starts on the strongest 4-bar phrase that fits, on a downbeat, and runs to the END of the reel (footage + `outro_hold` + any beat past it; patch 191: it used to stop with the last word and leave the end hold silent); `03_plan/sound_table.md` is the editable table.
- Drop + riser on the first full motion scene ONLY when the reel asks for it: `sound.risers: true` (and density not minimal) or `music.drop: true` (patch 191; it used to be added to every reel).
- `--apply` never moves a scene start in a talk reel (scenes are timed to his words): beat-snapping is opt-in with `music.snap: true`, and even then a start within 0.25 s of a spoken word stays (patch 191).

## Config
reel.json `"sound"` overrides the style's `"sound"`:
```json
"sound": {"levels": {"hero": 0, "t1": -3, "t2": -7, "t3": -11, "layer": -6}, "role_db": {"pop": -2}, "hero_gap": 3.5,
          "pop_click": true, "layers": true, "lead_frames": 1, "pan": true, "pitch_jitter": 0.06, "master_db": 0,
          "bed": "none", "risers": false, "seam_swish": false, "fill": false, "sfx_mode": "hero"}
```
`"sfx_mode": "hero"` is the DEFAULT since patch 136 (Ziad 2026-11-06: «الساوند افيكتات بتاعت السكيل كلها مش عجباني»: the library sounds bad to him, so until a new library is in, only the important moments sound; before that it was patch 129's per-reel opt-in). In EVERY pace only the hero moments sound (`hero_gap` 5 s), plus `sfx` list entries marked `"hero": true` or `"keep": true` (the rest of a hand-written list is dropped too), beats marked `"hero": true` or `"sfx": true` and transitions with their own `sfx`. `"sfx_mode": "all"` brings back the full design, per reel only, when Ziad asks. When you plan a reel, do NOT write a long `sfx` list: mark the 3-6 moments that deserve a hit (`"hero": true`) and let the rest stay quiet. Measured on scratch copies: Client D 30 -> 9 sound moments, Client I Palm Springs 44 -> 7, Client G v2 34 -> 5.
The build prints `SFX hero only: N of M sound moments kept`. Sample for Ziad: `_audit/ultracode-2026-11-04/taste/P14`.
`"sound": false` turns the automatic design off. Per item `"sfx": "impact"` (role or library id) or `"sfx": false`; per beat `"sfx": false`.
The styles' old `sfx_gain_db` numbers are no longer used for levels (they were guesses for the v0.9 mix); use `role_db` for a per-role trim.
Music: reel.json `"music": {"src", "gain_db", "bed_lu": -13, "duck_db": 3, "stops": "auto" | false | [t, ...], "gain_mode"}`.
The level is baked INTO the ducking points since patch 129 (`data-volume` 1): HyperFrames 0.8.114 plays a volume lane's points as
absolute volume and ignored `data-volume`, so before that every bed played at its file level and `bed_lu` / `gain_db` changed nothing
(Client C, Client H). Premiere gets the same level (premiere.py multiplies the two). `gain_mode`: `"legacy"` = the old level, `"fixed"` =
always apply; unset = apply, except a pre-lowered copy (the old workaround: `_m23` / `-26dB` / `bed` / `leveled` in the name, or
under -28 LUFS) under a cut of 3 dB or more, which keeps its own level with a `PRE-LOWERED MUSIC` warning. `MUSIC LEVEL` warns when
a rebuild moves the music against the reel's last build. Under about -34 dB the renderer's 0.005 smoothing can flatten the ducking.

## The library (library/sfx)
- **2026-11-06 (patch 138): every sound is MEASURED and picked for its moment** (Ziad: «المهم انك تستخدم الاصوات صح»). `sfx_import.py`
  measures each file (`eff` audible length, `hits` separate attacks, `bright`, `low` = deep share, `weight` heavy / light) on import, and
  `python scripts/sfx_import.py x --retag` re-measures the whole library. It fixes a role the sound does not behave like (a 0.25 s
  "whoosh" plays as a swish, a 1 s "swish" as a whoosh, a 0.3 s "riser" as a swish) and keeps messy files out of automatic use
  (`"auto": false`: 3+ attacks in a hit = a drum roll, 2+ attacks in a move, a cut-down 3 s glitch pack); they still play by id.
  `sound.py` `Pool.fit_of()`: hero hits take the HEAVY impacts / subs, other hits the light ones; a whoosh on a cut between scenes (or a
  hero) is a full pass-by (>= 0.8 s), a whoosh on one element <= 1.1 s; item swishes / pops / clicks / ui <= 0.35 s so no tail runs
  under the words. A filter that leaves fewer than 2 sounds is skipped (rotation still avoids repeats).
- **2026-11-06 (patch 137): NEW library.** Ziad disliked every old sound («الساوند افيكتات بتاعت السكيل كلها مش عجباني»). The 134
  imports from his Locanda_SFX packs moved to `library/sfx/_imported_retired_20261106` (with `manifest_retired.json`, not deleted).
  In their place: 76 sounds from Pixabay (Pixabay Content License) and Mixkit (Mixkit Sound Effects Free License: commercial and social
  media use, no attribution, never redistribute the files on their own), none marked AI-generated: impact 9, sub 6, whoosh 11, swish 13,
  pop 9, click 8, ui 6, riser 5, glitch 6, shutter 2, rewind 1. Every manifest entry names its source URL and licence. Roles with no sound
  yet borrow the nearest one (`NO_REAL` in sound.py: drop -> sub, thud -> impact, tick -> click, sparkle -> ui, scribble -> swish,
  swell -> riser). Old reels that name `imp-<role>-<n>` get the new sound with that id when the new library has it. An id whose
  role has no file in the new library (`imp-thud-4`, `imp-tick-2`, `imp-drop-3`) plays a sound of that ROLE through `NO_REAL`
  (thud -> a light impact, tick -> a click, drop -> a sub), fitted to the moment like any role (patch 152; before, such an id fell
  back to the bare prefix `imp` and played the first sounds of the whole library, clicks, whatever was asked). A name with an
  unknown role (`imp-foo-2`) plays nothing and warns. In the default hero mode these old manual sounds are dropped anyway unless
  the entry says `"hero": true` / `"keep": true`; the fix matters when an old reel is rebuilt with `"sfx_mode": "all"`. Listening file for Ziad:
  `_audit/sfx-library-2026-11-06/all_new_sounds.mp3` (+ .txt with times and ids): drop any he dislikes with `"auto": false` or move it out.
- 134 recorded sounds (`imp-*`) only. 2026-11-02 (Ziad: «الساوند ديزاين وحش جدا في التول خليه يتشال اي اصوات ai»): the 122 synthesised
  sounds moved to `library/sfx/_synth_retired_20261102` (not deleted), `sfx_kit.py` refuses to run, `sound.py` never plays a synth entry, and
  the generated drone / air beds are gone (`"bed"` other than `"none"` warns and plays nothing). Roles with no recorded sound play the
  nearest real role: stamp -> impact, paper -> swish, zap -> glitch. An old synth id a reel still names (`click-b`) plays a real sound of its role.
- 2026-11-02: Ziad's 5 sounds added: imp-tick-10 (Digital Text), imp-ui-12 (Menu Complete), imp-pop-6 (Pop click), imp-swish-16 (Opening),
  imp-tick-11 (Crank, `"auto": false`: only by id).
- 2026-10-06: imported from Ziad's local `Locanda_SFX` folder the sounds that match the references best by measurement: 8 short bright swishes (swish_fast, swipe, slide_ui, whoosh_short_03), 5 bright clicks (click_01/02, key_single_01, key_space, mouse_click), 2 key ticks, 5 glitch bursts (glitch_01..03, static_burst, tv_off_collapse), hook_punch_short (impact), zoom_in_punch and transition_whoosh_hit (whoosh), message_out (ui).
- 16 misfits marked `"auto": false` with the reason in `"why"`: the six "swishes" that are really line-draw / bar-fill sounds (imp-swish-1..6), the counter tick roll and the typing burst, the low electric chopper and the long crackle filed as glitches, the meme sting / cash register / game jingle filed as ui, a city-lights swell filed as sparkle, a power-down filed as thud, a 2.4 s dramatic sting filed as impact. Ask for them by id when the picture needs exactly that.
- What fits the references (nearest by MFCC / centroid / length): imp-impact-8 / -10 / -11 for hits, imp-whoosh-5/6/7 and the new swipes for air whooshes, imp-whoosh-15 / imp-drop-3 for low boom-whooshes, imp-tick-6 and the new clicks for bright clicks. The tonal pops (imp-pop-*) are only right for ~1 in 3 item pops.
- Import more: `python scripts/sfx_import.py <folder> --role <role>`; only licensed sounds. Still missing in Ziad's packs: real cinematic boom-whooshes with a stereo tail, paper / card slides, short risers (0.5-1 s).

## Rules of taste (v1.0)
1. Hierarchy, not volume: one strong hit about every 3 s at voice level, moves 7 dB under, details 11-14 dB under. Everything audible; nothing on top of a key word at full level.
2. Short: a sound lives 0.1-0.4 s around its peak; a whoosh pre-rolls ~0.2-0.4 s; a riser stops on the hit.
3. Colour: mix low thumps with bright clicks / air; a reel of only low booms and tonal pops sounds cheap.
4. Music sits ~13 LU under the voice in pauses, ~16 under speech, ducked 3 dB, and drops out for 0.3 s before a hero hit now and then.
5. The final mix is -14 LUFS +-1, true peak <= -1 dBTP (render.py).
6. Every sound has something visible behind it (rule 1).

## How to sample sound for Ziad (review 2026-11-10)
Ziad on the sound samples so far: «مش عارف ايه اللي اتغير». A +2.5 dB EQ or +3 dB of music inside a video sample reads as "no
difference". A sound sample is made like this:
1. **Audio only.** He listens, he does not watch: an audio file, or the same picture under both versions. No new render for a
   sound question.
2. **Level-matched.** Old and new at the same integrated loudness. The louder one always sounds better, so a level difference
   hides the real change.
3. **Old, new, old.** The same 15 to 20 s three times in one file, a short silence between. Going back to the old one is what
   makes the change heard.
4. **One change he can name.** "Now there is music", "now every card has a tick", "the music stops before the price". If the
   change cannot be said in one sentence like these, it is too small to sample. Never two changes in one file.
5. Tell him in the message what changed and at which second.

### Listening without a render (patch 154)
`python scripts/sound_mix.py <project>` mixes the sound of the BUILT page (voice, every SFX clip, the music with its volume lane) into `05_build/sound_mix.wav` in a few seconds, with no render. The file is the mix before the master; add `--master` to get the same gain to -14 LUFS and limiter as the delivered video. `--from 12 --to 20` keeps a window.
To judge a sound change, make an old / new / old file: build the reel with the old setup and mix it (`-o old.wav --master`), change the sound in `reel.json`, build again, then run `python scripts/sound_mix.py <project> --master --from 12 --to 32 --aba old.wav`. It writes `sound_mix_aba.m4a`: old, new, old again, 0.3 s of silence between, both at the same loudness (the louder one is lowered), so the ear compares the design and not the level. The old file can also be a rendered mp4. Keep the window at 15 to 20 s.
`--onto <final.mp4>` puts the new mix on an existing render (picture copied untouched, whole reel only) when the picture did not change, so Ziad can watch the new sound without a new render. The tool only reads the page: it plans nothing, so always build first, and a `<video>` that is not muted is reported because its sound is not in the mix.
