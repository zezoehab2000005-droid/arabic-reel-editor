# Handover: keep what Ziad taught you (moved from SKILL.md, 2026-10-11; do not skip: this is how the skill improves)

1. Read `$P/03_plan/edits.md` and run `studio.py diff $P` for any hand edits in Studio not logged yet (and `03_plan/premiere_edits.json`
   if `premiere_sync.py` recorded Premiere edits).
2. Show Ziad one short list with TWO parts.
   - (i) What failed: each correction, tagged `mistake` (a craft or technical error Claude made that Ziad had to fix: text before its
     word, a card outside the safe box, a wrong sound, a ghost head...), `taste` (a preference: it could go either way), `client` (this
     client's taste), or `reel` (this one only), in one concrete line (numbers, names, timings).
   - (ii) What worked: the 2-4 moments Ziad praised or the critic scored highest (hook, a scene, a transition, the sound), each as a ✓
     lesson with its context.
   A `mistake` is not a matter of taste; when unsure between `mistake` and `taste`, use `taste`. Ziad confirms or re-tags.
2b. **Grow the idea bank** (`references/idea-bank.md`, format at its top): 2-5 entries for the scenes Ziad approved or praised (said /
   shown / why / build, tags, source = client / reel / date, `#original` when it was your own idea), and every scene he rejected goes
   under "Rejected" with his words. This is how the next reel starts from what worked instead of from zero.
3. **Learn from repeated mistakes by yourself (no need to be asked).** Run `python $S/scripts/mistakes.py` (read-only, patch 129): it
   reads every reel's `03_plan/edits.md` and `edits-log.md`, groups the `mistake` lines by kind (face, overlap, safe, centre, sound,
   blur, ...) and prints the kinds seen in 2+ reels with the quoted lines and reel names. A kind marked `CANDIDATE` goes to Ziad in
   ONE line («اعتمد 1 و 3 كقواعد ثابتة؟»): the numbers he OKs become `[auto xN]` rules (the groups are keyword guesses, so they need
   his eye); a kind marked `came back after rule N` is a skill-doctor case (a check or default is missing), not a new rule. Also
   search `lessons.md` and `edits-log.md` for the same concrete `mistake` from an EARLIER reel (any client). 2nd time: write it into `ziad-rules.md` as a fixed rule marked `[auto xN]` right away and tell Ziad in one
   line ("اتعلمتها لوحدي: ... ، امسحها لو مش عاوزها"); from then on it is a preflight check. 1st time: a ✗ lesson (promoted on the 2nd).
   `taste`, `client` and `reel` items are never auto-promoted; a rule written because Ziad said so has no marker.
4. Write:
   - `mistake` (1st time) and `taste` -> `$S/memory/lessons.md` (format at its top; merge duplicates, mark `xN`, keep it under ~60 lines)
   - `mistake` (2nd time) and anything Ziad calls fixed -> `$S/memory/ziad-rules.md`
   - `client` -> the client's `notes.md` (Client rules) and `brand.json` `do` / `dont`
   - identity or style changed and Ziad agrees -> `python $S/scripts/locanda.py learn $P` (reel brand/style -> client.json/style.json,
     old ones kept in `_history/`)
   - all of them -> one block at the top of `$S/memory/edits-log.md`
5. **Client Signature.** Update `## Signature` in the client's `notes.md` (3-6 lines: caption look, sound density, transition vocabulary,
   intro/outro/CTA, colour use, the style/mode that fit, the grade) from what was delivered and approved. Save the reel as the client's
   template if Ziad wants. This keeps the client's reels one series.
6. A `fixed` rule that is a mechanical default (a size, gain, timing, colour role): offer to change the default in the script or
   `styles/*.json` too, and log it in `LOCAL_PATCHES.md`.
6b. **A new rule rewrites what it contradicts, in the same patch** (patch 129; old lines kept losing to new rules: blur exits, bouncy
   text, the punch rate). Before you write a rule into `ziad-rules.md`, `lessons.md` or a client's `notes.md`, Grep `SKILL.md`,
   `references/*.md` and `styles/*.json` for its subject and rewrite every line that says the opposite (do not just append); a
   script default that disagrees goes to the skill doctor / backlog. Name the rewritten lines to Ziad in the same message.
7. The same `reel`-tagged fix in `edits-log.md` for the 2nd time: re-tag it `mistake` (then step 3 applies) or `client`.
8. **Skill doctor** (`references/skill-doctor.md`): after steps 1-7 are written, one read-only agent traces each `mistake` to the
   skill line, default or missing check that let it through and proposes the fix; Ziad picks. Memory fixes Ziad; the doctor fixes the skill.
   Skipped when this reel had no `mistake`, no `taste` x2+ and no QA P0/P1.
9. **Close it:** `python $S/scripts/finish.py $P --handover-done` (or `--handover-skip` when Ziad says not this reel). finish.py /
   qa_fix.py leave `03_plan/handover.json` `pending` after a final that passed QA; the app shows it in tab 7 with a button that queues
   this Handover to the reel's chat (or queues it by itself when Ziad turns on «كلود يعمل الـ Handover لوحده»). A client round after
   a done Handover asks again. It is a reminder, never a block on the delivery. A queued Handover never applies script fixes: the
   skill doctor's proposals still wait for Ziad's pick.

## Preflight (every build, Chat 2 and 3)
Before sending a preview, walk through `ziad-rules.md` line by line against the build (`reel.json`, `--check` output, frames you looked at)
and fix any breach silently; run the matching ✗ lessons as a second, softer pass. Say "preflight: N rules checked" in one line.
