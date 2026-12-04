# Premiere mode + the Premiere MCP (patch 183, 2026-11-22)

Ziad (2026-11-22): «أهم حاجة عندي»: a version with small text problems -> "open the project in Premiere" -> the SAME timeline with
everything: change a text, move a thing, put an effect. Two modes: «وضع بريمير» and «وضع الأداة بس».

## The two modes (app setting `premiere_mode`, Settings > «وضع بريمير»)
- **الأداة بس** (default): nothing changes. «افتح في بريمير» (tab 6 next to the approve buttons, tab 7 card «بريمير») still works:
  it makes the project first when there is none (job `premiere_only`, minutes) and opens it when that is done.
- **بريمير**: every build that passes its checks (exit 0) also queues `premiere_only`, so the button opens at once.
- Opening: Premiere starts when closed; the panel (Window > UXP Plugins > Locanda Reels, open once, Premiere remembers) runs
  `open_project` + `open_sequence`. A request waiting for Premiere is dropped after 5 min.
- A project changed in Premiere (by Ziad or by Claude through the bridge) is never overwritten: `prproj.keep_edited` moves it aside as
  `<reel> (تعديلاتك YYYY-MM-DD HHMM).prproj` (the file `<prproj>.locanda.json` remembers what the tool wrote). «اعمله من النسخة
  الجديدة» = a fresh project from the newest version.

## Claude inside Premiere: MCP `locanda-premiere` (scripts/premiere_mcp.py)
Registered for Claude Code (user scope) by `_setup/premiere_panel.ps1` step 5; the app's chat may call it (`mcp__locanda-premiere`).
Road: MCP -> engine `/api/premiere/op` (token `~/.locanda/bridge_token`, this PC only) -> the panel runs ONE named command (OPS in
`premiere-panel/main.js`) -> result. Each change = one undo step in Premiere ("Locanda: ...").

| tool | does |
|---|---|
| premiere_status / premiere_reels | engine, panel, open project; recent reels with / without a project (and stale) |
| premiere_open_reel {reel, rebuild} | the reel's project in Premiere (starts Premiere; makes the project first if missing) |
| premiere_open_project {path} | any .prproj |
| premiere_timeline | every clip by track: start / end / name / off |
| premiere_texts | every native text: v, index, start, end, words, font, size, colour (saves the project first) |
| premiere_set_texts {edits} | words / size / colour / font of texts, ALL in one call (see below) |
| premiere_transform | Motion position [x, y] 0..1, scale, rotation, opacity, or keys: moves a text or any clip |
| premiere_clip | rename, off / on, trim, slide |
| premiere_effect / premiere_transition / premiere_param / premiere_volume / premiere_marker | effects, transitions, any field, levels, notes |
| premiere_frame {at} | a picture of the sequence as Premiere renders it: LOOK after every visible change |
| premiere_save / premiere_export | save; export (path, .epr preset, queue = Media Encoder) |
| premiere_learn {reel} | Ziad's Premiere edits back into the tool (premiere_sync.py) |
| premiere_command {name, args} | any other panel command |

**Texts:** Premiere 26.3's UXP API cannot read or write "Source Text" (getStartValue null, getKeyframePtr "Illegal Parameter type").
`premiere_set_texts` saves, closes the project, rewrites only those texts in the file (`scripts/prproj_edit.py`), reopens it, puts the
sequence and the playhead back: ~15 s per call, Premiere's undo history starts fresh, a backup `<prproj>.bak_text_<time>` stays.
A text Ziad retyped by hand in Premiere may be stored in a binary form: it is reported, change it in Premiere.
`prproj_edit.py texts|set <file>` does the same on a closed project from the command line.

## What the Premiere project holds (premiere.py + prproj.py, unchanged design) and the fidelity fixes of patch 183
Takes (zoom in Motion), scenes WITHOUT their text (one clip per scene), backups switched off, speaker windows, fx, every scene text and
caption line as NATIVE text (font, size, colour, stroke, shadow, entrance / exit keys), voice, each SFX at its level, music with ducking.
Checked frame by frame against the tool's render (Premiere's own `exportSequenceFrame`) on Client G v2 and Hilux20:
- word-by-word lines re-centre each time a word appears: `mogrt.sample` now records `path` (the move after the land) -> Position keys.
  Before, every word sat at its landing place, all on top of each other.
- texts that turn or tilt differently inside one group (spinning wheel labels) stay in the scene picture (not native text); a steady
  tilt becomes Rotation.
- a group that holds other groups (a phone with a wheel inside) takes only its own words, and the no-text scene layer hides only
  the words that became native text (before, the wheel's labels vanished from the picture and came back as a list).
- a number with % inside an Arabic line ("خصم 5%") showed "%5": wrapped in LRI / PDI (invisible) by `prproj_edit.bidi_fix`.
Known limits: a caption that reveals word by word shows its whole line at once; typewriter / per-letter effects become a fade.

## Checks after a change in this area
`premiere_frame` at 4-6 moments vs the tool's render (ffmpeg frame of 06_render/<name>.mp4 or the preview), side by side.
