# Locanda Reels

**An AI reel editor for Arabic short-form video, driven by Claude Code.**

Locanda Reels turns raw talking-head footage into a finished 9:16 Arabic reel (Instagram Reels, TikTok, YouTube Shorts) that looks hand-edited. Claude Code is the editor: it plans the reel with you, then runs the scripts in this repo to cut, caption, animate, mix and export it.

It is built and used daily at Locanda Productions, a small video studio in Egypt, to deliver client reels.

## Why it exists

Most AI captioning and auto-edit tools are built for English and break on Arabic:

- word timing drifts, so captions don't match the speech
- right-to-left layout and letter joining break inside animated text
- dialects such as Egyptian Arabic are transcribed badly

Arabic has over 400 million speakers, and many creators in the region still fix captions by hand. Locanda Reels is built for Arabic first.

## What it does

- **Planning with a human in the loop:** brief, scene ideas, one storyboard, treatment. Each step waits for the editor's approval (`scripts/gate.py`) before anything is rendered.
- **Takes and cuts:** transcription (faster-whisper), take selection, jump cuts, silence removal.
- **Word-synced Arabic captions:** RTL-correct, animated, kept inside safe margins.
- **Motion and typography scenes:** HTML/GSAP scenes rendered with HyperFrames, text behind the speaker (cutout), face tracking.
- **Sound:** music picked by mood, ducking under speech, SFX placed on cues, loudness and sync checks.
- **Review:** automatic checks on the rendered video (`scripts/review.py`, `qa.py`) plus one critic pass by a second Claude agent.
- **Hand-off:** a Premiere Pro project (`.prproj`) and a UXP panel so a human editor can finish, plus a cover photo.
- **Desktop app:** a local web app (`app/`) for the team: reels, approvals, client notes, Frame.io review comments.

## Layout

| Path | What it is |
|---|---|
| `SKILL.md` | The Claude Code skill: the full workflow and rules Claude follows |
| `scripts/` | The pipeline (prep, transcribe, cut, build, render, music, QA, Premiere export) |
| `references/` | Editing guides Claude reads: captions, motion, sound design, critique |
| `templates/`, `styles/` | Scene and caption templates |
| `app/` | Local desktop app (Python server + HTML UI) |
| `premiere-panel/` | Premiere Pro UXP panel |
| `_setup/` | Windows setup script and Python requirements |
| `tests/` | Tests for the app's access control |

## Requirements

- Windows 10/11 (macOS and Linux are on the roadmap)
- Python 3.12, Node.js, ffmpeg
- Claude Code (Claude Desktop or CLI) with your own Claude account
- An NVIDIA GPU is optional; it makes rendering and transcription faster

## Install

```powershell
git clone https://github.com/zezoehab2000005-droid/arabic-reel-editor "C:\LOCANDA PRODUCTION\LOCANDA REELS SKILL"
powershell -NoProfile -ExecutionPolicy Bypass -File "C:\LOCANDA PRODUCTION\LOCANDA REELS SKILL\_setup\setup_laptop.ps1"
```

The setup installs missing tools and Python packages, links the skill into `~/.claude/skills`, and runs `scripts/doctor.py`. Then open Claude Code in a folder with your raw footage and say "edit this reel" (or «منتج الريل ده»).

The first transcription downloads the speech model (about 3 GB) once.

## Not included

- The sound-effects and music library: bring your own files into `library/sfx` and `library/music`.
- Client data, brand kits and the studio's private memory files.

## Roadmap

- macOS and Linux support
- Better dialect transcription and caption timing
- English docs for every script and a contribution guide
- More tests for the pipeline

## License

MIT, see [LICENSE](LICENSE). Bundled third-party files keep their own licenses: GSAP (`templates/`, GreenSock standard license) and the fonts in `app/fonts` (SIL Open Font License).
