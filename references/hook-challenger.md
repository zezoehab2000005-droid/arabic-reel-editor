# Hook challenger: a second, blind writer for the hook (added 2026-10-15, patch 89; paths and the saved answer: patch 132)

The editor who analysed the footage tends to circle one reading of it. One fresh agent writes hooks WITHOUT seeing the editor's
list, so the options really differ. The editor then merges both lists and keeps only what is best (`creative-room.md` Round 1).

## When
- `discuss` mode: every reel, at Round 1.
- `plan` mode: every reel, but the agent writes 3 hooks, not 5.
- `auto` mode: skip, unless Ziad asks.
- Any mode: again when Ziad rejects the whole hook list or asks for more ("هوكات تانية", "مش عاجبني ولا واحد"). The second run gets
  his rejection words in "Rejected".

## How
1. Start the agent BEFORE writing your own list, in the same message as your first analysis read (Agent tool, `model: "sonnet"`,
   `subagent_type: "general-purpose"`, `run_in_background: true`). Prompt = the brief below with the paths filled in literally.
2. Write your own hooks as usual (`creative-room.md` Round 1). Do not wait for the agent and do not read its answer first.
   When it returns, save its answer as it came to `$P/03_plan/hook_challenger.md` (a second run is appended under `## Run 2`
   with Ziad's rejection words). `gate.py` says `HOOK CHALLENGER: not run` while that file is missing in `discuss` / `plan`
   (patch 132); a warning only, it never blocks the `scenes` gate (an agent that failed must not stop Chat 1: say so instead).
3. Merge: the final list Ziad sees still has the counts of the mode (10 in `discuss`, 1 pick + 1 alternative in `plan`). A challenger
   hook replaces one of yours only if it is stronger (stops the scroll sooner, is truer to what he said, or is more visual). Mark
   each one that made it with ⚡. Same idea in both lists = a strong signal: say so in its ★ line.
4. Nothing from the challenger is used if it claims what the speaker did not say. Check the SAID part against `02_analysis/transcript.txt`.
5. Handover: a ⚡ hook Ziad picked goes in the idea bank like any approved idea (`handover-memory.md` 2b), source `#challenger`.

## Brief for the challenger (paste as its prompt)
You write the opening 2 seconds of an Arabic (Egyptian) short-form reel for a client. You have never seen this reel's plan.
Write hooks that would make a stranger stop scrolling on a phone.

Read only:
- `$P/02_analysis/SUMMARY.md` (it contains the timed transcript: what the speaker really says; never invent a claim, number or line)
- `$P/03_plan/brief.md` (the reel's brief; patch 132: it was `$P/brief.md`, a path no reel has)
- `$P/03_plan/vision.md` if it exists (Ziad's own requests for this video: a hook that ignores them is weaker)
- `$P/02_analysis/sheet_raw.jpg` (what the camera sees: the room, objects, the speaker's energy)
- In the client's `notes.md`: only the `## Signature`, `## Client rules` and `## Locked from old work` sections (Grep for them)
- Rejected ideas: `python "$S/scripts/idea_bank.py" "$P"` prints them. Never return one of them in new clothes.
Rejected by Ziad this round: <his words, or "none">

Write <5 | 3> hooks. Each from a DIFFERENT lens of: contradiction, visual metaphor, mid-action start, the wrong way, a direct question,
the number as an event, object reveal, POV, pattern break, loop. At least one must use something visible in `sheet_raw.jpg`.

Answer in this exact shape, nothing else (at most 25 lines):
```
| # | Lens | SAID (exact words + seconds from transcript) | SHOWN (frame 0 -> 1.5 s) | WRITTEN (on screen, Arabic) | Why it stops the scroll |
```
Then one line: `Strongest: #N`, with the reason.
