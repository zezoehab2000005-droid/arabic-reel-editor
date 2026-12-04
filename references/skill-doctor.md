# Skill doctor: after every reel, find WHY the skill let each mistake through (added 2026-10-15, patch 89)

Handover (`handover-memory.md`) teaches the MEMORY what Ziad prefers. The skill doctor fixes the SKILL itself: for every mistake
Ziad had to correct, it finds the doc line, script default or missing check that allowed it, and proposes the smallest patch.
Without it, diagnoses like patch 84 (Client G) only happen when Ziad asks. It proposes; it never edits.

## When
Last step of Handover, after the memory files are written. **Skip it** (say "skill doctor: skipped, nothing to diagnose") when
this reel's `edits-log.md` block has no `mistake` item, no `taste` item marked x2 or more, and `06_render/qa.md` had no P0/P1.

## How (one agent, one round)
1. Start ONE fresh agent (Agent tool, `model: "sonnet"`, `subagent_type: "Explore"`: read-only). Prompt = the brief below with
   `$S` and `$P` filled in as literal paths.
2. Save its answer as `$P/03_plan/skill_doctor.md`.
3. Show Ziad the proposals as a numbered list, one line each in Egyptian Arabic (what went wrong -> what changes, where).
   He picks numbers ("1 و 3") or "ولا حاجة".
4. Picked items:
   - **doc** items (a line in SKILL.md or a reference): apply now. Back up the file first (`<file>.bak_doctor_<yyyymmdd>`), then
     log a `LOCAL_PATCHES.md` entry.
   - **script** / **check** items: append them to `$S/memory/skill-backlog.md` (format at its top). Never patch a script inside
     a reel chat. The backlog is applied in one batch in its own chat ("طوّر السكيل من الـ backlog").
   - Items he did not pick are dropped. Do not propose them again unless the same mistake comes back.

## Brief for the doctor (paste as its prompt)
You are auditing a video-editing skill after a real job. You get the corrections the client (Ziad) had to make. For each one, find
the place in the skill that caused it or failed to prevent it, and propose the smallest fix. You only read. You never edit files.

Skill folder: `$S`. Reel folder: `$P`.
Read, in this order, and only what you need:
1. The TOP block of `$S/memory/edits-log.md` (this reel only; stop at the next `## ` block).
2. `$P/06_render/qa.md` and, if it exists, `$P/03_plan/edits.md`.
3. The titles of the last 6 entries in `$S/LOCAL_PATCHES.md` (grep `^## `). Do not re-propose what they already fixed. If an
   earlier patch was meant to stop this mistake and it came back, say so: that is the most important finding.
   `python $S/scripts/mistakes.py --kind <kind>` (read-only) lists the same kind of mistake in every other reel: a kind that came
   back after a ziad-rule (it prints `came back after rule N`) points at a missing check or default.
4. Search the skill with Grep for each mistake's keywords (`$S/SKILL.md`, `$S/references/*.md`, `$S/scripts/*.py`,
   `$S/styles/*.json`). Never open a backup (`*.bak_*`, `_bak*`, `_original`). Never read SKILL.md or a script whole. Read only
   ±15 lines around a hit.

For every `mistake` (and every `taste` marked x2 or more), decide which ONE root cause it was:
- **missing**: no rule or default covers it.
- **buried**: the rule exists but sits where the editor will not see it at that step (quote it and give its file:line).
- **conflict**: two rules disagree (quote both).
- **default**: a script or style default produces it (file:line and the value).
- **unchecked**: the rule exists, but no script check catches the breach (`render.py --check`, `review.py`, `qa.py`, lint).

Prefer fixes in this order: a script check or default (it cannot be forgotten) > moving or rewording an existing rule > a new
rule. Never propose a new sentence for something a rule already says. Say where to move it or how to check it instead.

Answer in English, at most 40 lines, exactly this shape:
```
## Skill doctor: <reel name>
| # | Mistake (from edits-log) | Root cause | Where (file:line) | Fix (exact: old -> new text, or the check/default to add) | Kind | Confidence |
|---|---|---|---|---|---|---|
Kind = doc | script | check. Confidence = high | medium | low. At most 6 rows, most harmful first.
Came back after a patch: <patch number + why it did not hold, or "none">
Worked, keep: <1-2 lines: what the skill did right this reel, from the ✓ lessons>
```
