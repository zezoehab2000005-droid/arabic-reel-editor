# QA checklist (P0 / P1 block delivery)

## Automatic (qa.py)
| Level | Check |
|---|---|
| P0 | 1080x1920, audio present |
| P1 | loudness −14 ±1 LUFS, true peak ≤ −1 dBTP |
| P1 | caption line inside the safe area (not in the bottom 420 px Instagram/TikTok UI band) |
| P2 | 30 fps; dead air > 0.8 s inside the reel |

## Claude looks (contact sheets from render.py --check and qa.py)
| Level | Check |
|---|---|
| P0 | wrong client, wrong logo or wrong handle; a number or claim the speaker did not say |
| P1 | caption or card over the eyes or mouth; Arabic spelling error; broken or letter-split Arabic |
| P1 | text in the top 250 px, the bottom 420 px, or under the right-hand button column (150 px) |
| P1 | AI B-roll > 3 s, with text/faces/artefacts, or not colour-matched |
| P2 | a card that reads as a slide (static background, 3+ text levels) |
| P2 | two cards colliding; captions jumping between zones |

## Ziad listens once (`preview` gate / final)
- The SFX sit under the voice, and no SFX lands on a key word.
- The music doesn't fight the voice.
- The first 1.5 s stop the scroll.

Platform safe area used everywhere: top 250 px, bottom 420 px, right 150 px of 1080x1920.
