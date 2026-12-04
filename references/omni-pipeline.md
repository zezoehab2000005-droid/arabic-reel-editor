# Omni Flash pipeline (manual in v1)

> **Prompt rules: `nano-banana-prompts.md` (stills) and `omni-flash-prompts.md` (clips). Blends with the real footage: `ai-reality-blend.md`.
> File formats and the hand-off: `flow-prompts.md`.** Check with `scripts/prompt_check.py $P`.

Ziad generates in Google Flow (or uploads in the app's AI card); Claude writes every prompt and the shot list.

## When to use Omni
- AI is a per-reel option, never a quota (SKILL.md non-negotiable 3). Use it where it truly beats code or real footage: a cinematic or 3D
  shot the coded props cannot make (product hero, place, metaphor, clay/3D object), or a blend from Ziad's own frame.
- Never: Arabic text inside the picture, logos, tiny UI text (text is always code on top); other real people, celebrities, or client
  faces that are not in his own footage. A blend from his own frame may keep his face (the fixed sentences in `omni-flash-prompts.md` "From Ziad's frame").

## Two ways to make a shot
**A. Text -> video (fast).** One clip = one shot = one camera move; prompt by `omni-flash-prompts.md`.

**B. Nano Banana still -> Omni animate (more control, consistent look; the default).**
1. Generate the still in Nano Banana (or Nano Banana Pro) by `nano-banana-prompts.md` (concept, the reel's one look line, lens, light,
   room for the Arabic text, negatives). 9:16. Or start from his real frame (`frame.py`) for a blend.
2. Check it: no warped hands, no gibberish text. Regenerate or edit until clean.
3. Upload it to Flow as the **first frame** (optionally another as the last frame for a controlled move or a return to his frame).
4. Prompt only the MOTION (`omni-flash-prompts.md` template: one camera move, `[0-1s] / [1-3s] / [3-4s]` beats, what stays, the audio
   line, one continuous shot, a short avoid line).
5. Save as `04_assets/ai_broll/<ID>.mp4`. Almost right? Edit it in the same thread, one change per turn ("Keep everything the same,
   but ..."), before writing a new prompt.
Consistency across shots: the same look line, palette and lens words in every prompt; reuse a character/subject reference image.

## Settings (Gemini API model `gemini-omni-1.1-flash`; same in Flow)
Veo 3.1 in Flow instead: 4 / 6 / 8 s, "Frames to video" for first + last frame, "Ingredients to video" for reference images; same
prompt template. Check the resolution Flow offers on the account (Omni launched at 720p in some places).
9:16 · 1080p (720p is enough for tests) · 4 s MINIMUM (plan the slot: trim the best 1.5-2 s, or `"speed": 1.5-2.5` on the broll beat, or
give it the full 4 s) · 24 fps · audio is generated: ignore it, the reel mixes its own sound, but every prompt still says "Audio: soft room tone only, no dialogue,
no music" (otherwise the model invents a voice and a face may move its lips).
Every clip carries an invisible SynthID watermark that cannot be removed (viewers cannot see it; platforms may label AI content).

## In the reel
- Plain B-roll: `{"type":"broll","src":"04_assets/ai_broll/B01.mp4","src_kind":"ai","grade":"match","caption":"..."}`. `grade:"match"`
  softens contrast and the grain overlay is automatic. Keep it short (about 3 s; a hard cut in, a whip or a match cut out).
- Blends: `"seamless": true` (frame-matched, no push / grade / grain / whoosh) or `"behind": true` (`ai-reality-blend.md`).

## To fill in (ask Ziad when relevant)
- His old Custom GPT's system instructions: scene-breakdown format, prompt templates, rules learned the hard way (face preservation,
  Arabic text rendering, content filters).
- His favourite morphing-transition prompts for portrait intros.
