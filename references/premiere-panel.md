# Premiere panel (v1.0, 2026-10-11)

Ziad: "make the program a plugin inside Premiere, fully interactive: any edit I make there, it knows, without spending more credits
or making results with problems". The install offers: the separate app, the Premiere panel, or both.

## How it is built
- **Engine** (always installed): the same Python app (`app/server.py`) on 127.0.0.1:8765: analysis, Claude, builds, renders.
  Premiere cannot run Python, so the engine stays outside. Without a window it runs as `server.py --engine` (started by the panel
  through `locanda://start`, registered by `_setup/premiere_panel.ps1`; it quits after 30 min unused and never in the middle of a job).
- **Panel** (`premiere-panel/`, UXP, Premiere Pro 25.6+): `manifest.json`, `index.html`, `main.js`. Packed to
  `premiere-panel/LocandaReels.ccx` and installed with Adobe's UnifiedPluginInstallerAgent by `_setup/premiere_panel.ps1` (the
  installer's "premiere" component runs it; double-clicking the .ccx also installs it). Opens from Window > UXP Plugins > Locanda Reels.
- The panel never calls Claude. Every Premiere action is local; the sync is a script (`scripts/premiere_sync.py`): no credits.

## What the panel does
| button | Premiere side | engine side |
|---|---|---|
| ابعت الكليب المختار | reads the selected clip's media path | `/api/premiere/send` -> new reel for the client, analysed, auto-Claude as usual |
| ريلز جاهزة -> افتحه هنا | `importFiles` the reel's `_premiere.xml` (+ `_captions.srt`), opens the sequence | `/api/premiere/reels` lists reels with a Premiere export |
| شوف التعديلات / طبّقها | reads every clip of the open sequence (name, start, end, in, out, disabled) | `/api/premiere/sync` -> `premiere_sync.py` compares with `<name>_map.json` |
| الواجهة الكاملة | a webview of the app page (if the Premiere build has no webview, the page opens in the browser) | the normal app |
The reel page (step "النهائي", card "بريمير") can ask the open panel to import or read the edits: `/api/premiere/request` queues it,
the panel polls `/api/premiere/next` every 1.5 s and answers `/api/premiere/result`.

## What comes back from Premiere (premiere_sync.py)
- Applied to reel.json (only on "طبّقها"; backup `reel.json.bak_premiere_<time>`): the takes ("take N" clips on V1: trims, razor
  splits, deletes, order -> plan `takes`), the scenes ("scene bNN" on V2: moved / trimmed -> numeric `t` / `dur`; deleted or disabled ->
  beat removed). Then build again (`build_all.py`).
- Recorded only (03_plan/premiere_edits.json + `<client>/_learn/feedback.jsonl`, read by `client_taste.py` at the start of the next
  chat): sound effects and music moved / trimmed / deleted / muted, and every clip added in Premiere (B-roll, titles, adjustment layers,
  effects stay in Premiere).
- Clip names are the link: premiere.py names them "take N", "scene bNN", the SFX file names, "music", and writes `<name>_map.json`.
  A clip renamed in Premiere counts as deleted + added.

## Rules (to avoid broken results)
- After the handoff **Premiere is the master**. Sync back only when the engine must redo something (a new final, new layers). A new
  export is imported as a NEW sequence: grades and effects added on the old sequence are not carried over automatically.
- The sync reports anything it cannot map instead of guessing; scenes it cannot find in reel.json are left untouched.
- After an applied sync the usual checks run on the next build (reading time, face, safe margins, caption sync).
- When the reel's chat starts and `03_plan/premiere_edits.json` has new entries, read the last one (it is short) and treat it as
  Ziad's edits: do not undo them.

## Not verified yet / limits
- Written against the Premiere UXP API (`premierepro` module); tested here only up to installing the .ccx. Every Premiere call is
  awaited and wrapped; if an API name differs on Ziad's Premiere build, the panel log shows the error line.
- Caption text edited in Premiere (SRT track) and MOGRT text values are not read back yet.
