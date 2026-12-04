# Ziad's memory (survives every reel, never shipped in a skill zip)
This folder is what the skill learned from Ziad's edits. **Back it up before installing a new skill zip, and never overwrite it.**

- `ziad-rules.md`: ONLY rules Ziad explicitly called fixed. Binding for EVERY reel; they beat the defaults in `references/`.
- `lessons.md`: what worked (✓) and what failed (✗) in earlier reels, with a context tag. Soft: Claude uses what matches and may deviate with a reason.
- Client preferences and the client's **Signature** (keeps one client's reels a series) live in `<root>/<client>/notes.md`.
- Client memory now lives with the client in the workspace: `<root>/<client>/notes.md`, `client.json`, `style.json` (see `scripts/locanda.py`).
- `edits-log.md`: one block per reel, every correction Ziad made (the raw history rules are promoted from).
- `skill-backlog.md`: script / check fixes Ziad approved from the skill doctor, applied in one batch in their own chat.

How it grows: during a reel every correction goes into `$P/03_plan/edits.md`. At Handover Claude proposes which ones become rules
(lesson -> lessons.md / client -> the client's notes.md / fixed -> ziad-rules.md, only if Ziad says so / this reel only); Ziad picks; Claude writes them. Also logs what worked. Keep each file short: merge, don't pile up.
