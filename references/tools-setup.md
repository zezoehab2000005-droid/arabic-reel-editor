# Tools setup on Ziad's PC (Windows) and what makes it faster

## Required (once, ~20 min)
```powershell
winget install OpenJS.NodeJS.LTS        # Node 22+ (HyperFrames)
winget install Gyan.FFmpeg              # ffmpeg with NVENC
winget install Python.Python.3.12
pip install faster-whisper opencv-python
pip install playwright                 # safe-margin checker (uses HyperFrames' Chrome, no browser download)
python <skill>/scripts/sfx_import.py "D:/SFX/MyPack" --dry-run   # then without --dry-run: your own packs
python <skill>/scripts/doctor.py       # everything OK?
```
Install the HyperFrames skills in Claude Code too (they teach Claude the framework in depth):
`claude plugin marketplace add heygen-com/hyperframes` then `claude plugin install hyperframes@hyperframes`

## Speed (NVIDIA card)
| Step | CPU | With GPU | How |
|---|---|---|---|
| Whisper large-v3, 1 min of speech | ~3–6 min | ~10–20 s | NVIDIA driver + CUDA 12 cuBLAS + cuDNN 9 (`pip install nvidia-cublas-cu12 nvidia-cudnn-cu12`). doctor.py shows "CUDA for whisper (1 GPU)" |
| prep / cut encode | libx264 | h264_nvenc | automatic when ffmpeg has NVENC (`REEL_NO_GPU=1` turns it off) |
| HyperFrames render | software capture | Chrome GPU + `--gpu` encode | automatic: render.py passes `--gpu` when NVENC exists; Chrome GPU is auto-probed |

Measured in the cloud sandbox with no GPU: a 19 s reel rendered in 4 min 42 s. Expect much faster on the PC. Measure the first real reel and note it here.

## Recommended connections (in order of value)
1. **Gemini API key** (`setx GEMINI_API_KEY ...`):
   - `hyperframes snapshot --describe` gives an AI description of every frame, as a second pair of eyes for QA.
   - A future `ref_study` edit log.
   - v2: Omni Flash B-roll straight from the pipeline.
2. **Licensed SFX library** (e.g. an Epidemic Sound / Artlist subscription, or free Mixkit):
   - Drop files in `library/sfx/`.
   - Add them to `manifest.json` with a `role`.
   - The synth kit is only a starter.
3. **Music library** (Artlist / Epidemic / YouTube Audio Library): a `C:\Locanda\Music` folder with mood-named files.
4. **Pexels API** (free stock video): real B-roll before any AI B-roll. Real footage never looks AI.
5. **Google Drive for Desktop:** keep `C:\Locanda\Clients` and `Reels` synced so the team shares brand kits and projects.

## SAM 2 object masks (patch 176, installed 2026-11-19)
Its own Python so the skill's never changes (~5 GB on D:). Already done on Ziad's PC; on a new PC:
```powershell
python -m venv D:\locanda-cache\sam2\venv
D:\locanda-cache\sam2\venv\Scripts\python.exe -m pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cu126
$env:SAM2_BUILD_CUDA=0; D:\locanda-cache\sam2\venv\Scripts\python.exe -m pip install --no-cache-dir "git+https://github.com/facebookresearch/sam2.git" opencv-python-headless
curl.exe -L -o D:\locanda-cache\sam2\ckpt\sam2.1_hiera_large.pt https://dl.fbaipublicfiles.com/segment_anything_2/092824/sam2.1_hiera_large.pt
```
Other places: env `LOCANDA_SAM2_PY` (the venv python.exe) and `LOCANDA_SAM2_CKPT`. Speed on the RTX 3060: ~0.3 s per 1080x1920 frame + ~15 s load, 1.6 GB VRAM.
The same venv also has CoTracker3 (point tracking, `ckpt\cotracker3_scaled_offline.pth`; 16 GB VRAM peak at 540x960 for 165 frames: run in chunks) and MatAnyone (tested badly on Client C: 39 min, took the car as her; not used). No skill script for them yet.

## HyperFrames version (patch 132)
The skill is tested on HyperFrames **0.8.114** exactly (`_common.HF_VERSION`): vendor/hyperframes/package.json pins `"0.8.114"` (no caret) and the npx fallback (no vendored copy) runs `hyperframes@0.8.114`, never `@latest`. `doctor.py` prints the vendored version against the pin. render.py relies on internals of this version (the GPU probe env, the post-write hang killer, the local .bak_gpuprobe fix in its dist), so an upgrade is its own tested patch.

## HyperFrames commands the skill uses or you can use by hand
- `hyperframes lint` / `snapshot --at` / `render` (render.py runs them).
- `hyperframes check` (lint + runtime + layout + contrast) and `inspect --json` (finds invisible text, overflow): good second opinion when a frame looks wrong.
- `hyperframes browser path`: the Chrome it uses; `safe_check.py` reuses it (or `HYPERFRAMES_BROWSER_PATH`).
- `hyperframes beats <music>`: beat times of a music track, to land scene changes on the beat (optional, manual).
- `hyperframes remove-background <video>`: transparent speaker, for text-behind-the-speaker moves (optional, slow on CPU).

## v0.3 checks (automatic in render.py --check and qa.py)
- `safe_check.py <project>`: measures every visible text/prop/image at every check time against the safe box. Needs `playwright` (pip); without it the check says "skipped" and never blocks.
- `sync_audit.py <project>`: compares word times with the real voice envelope of the cut, prints the exact `captions.sync_offset` if they drift, and lists words that start in silence.

## v0.5 tools
- **HyperFrames Studio at the end of a reel:** `python scripts/studio.py open $P` starts `hyperframes preview --background` and opens the browser. Ziad edits by hand (text, timing, position). `studio.py where $P` tells Claude which element he selected (`preview --context`), `studio.py undo $P` = `hyperframes history undo`. Then render WITHOUT rebuilding: `python scripts/render.py $P`. `build.py` backs up any Studio edit (05_build/studio_backups/) before it would overwrite it; `studio.py diff $P` shows what changed so Claude can port it into reel.json.
- **Critic:** `python scripts/review.py $P --round 1` (about 70 s) writes the evidence folder; `references/critique.md` is the brief for ONE fresh Sonnet agent. One review, all findings fixed in one pass, verified by the scripts.
- **Music:** `python scripts/music.py $P --folder <folder> --mood <mood> [--apply]`.
- **Cut-out (text behind the speaker):** `python scripts/cutout.py $P`. First run downloads the human-segmentation model (~170 MB) and onnxruntime. CPU about 0.6 s per frame, only the `behind` windows are processed.
- Not tested here: GPU speed, Studio on Ziad's PC (it worked headless in the cloud), imported real packs.
