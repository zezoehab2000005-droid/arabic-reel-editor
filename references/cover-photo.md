# Cover photo (step 9: the last step of every reel)

Ziad 2026-10-27: «إن كل فيديو آخر خطوة نعمله كافر فوتو». 2026-11-02 (Client C's covers came out «خرا», Client E's good): the
Client E covers were good because they were **an idea made for that client and that story**, not a template. «عايز يكون فكرة لكل
عميل و ستايل». So the tool gives the machinery; every client has ITS OWN cover styles, designed by Claude in the chat.

## How it works
- `finish.py` (the app's "ريندر نهائي") runs `cover.py <reel>` after the final render; the app shows it in "7. النهائي" (card
  "الكافر": the cover, the client's board of ideas, the frames, "اعمل الكافر تاني").
- **The kit (shared, any client)** = `cover.py` + `templates/cover/page.html` + `templates/cover/kit.js`:
  - frame: scores the A-roll every ~0.2 s (eyes open, head straight, sharp, big, centred, between words, **mouth closed**
    (teeth / gap between the YuNet mouth corners), **hands down** (skin tone under the chin)); top 5 in `_frames.jpg`.
  - the same moment from `01_raw` at full resolution (4K iPhone, mapped through `cuts.json` takes): a big face stays sharp.
  - cut-out (remove-background, solid alpha, defringe, light rim of a sheer scarf removed, gentle sharpen, skin warmth kept);
    `frame_full.jpg` + `dark` = the room is already dark (Client E studio) so a style can use the real frame, no cut-out.
  - `06_render/cover/src/cover_data.json` = everything a style gets as `window.COVER` (text, colours, cut, frame, product, media,
    chip, mark). kit.js helpers: `place(img, faceW, cx, faceTop)`, `fit(el, maxW)` (shrinks each `.line`), `lines()`, `marked()`
    (key words / phrases in the accent), `stage()`, `scene()` (a real frame as the graded background), `ghost()` (outline text), `stackNum()` (number + stacked unit),
    `fadeOut()` (mask the speaker out), `speaker()`, `fade()`, `topfade()`, `product()`, `head()`, `mark()`, `fitBox()`.
- **The client's styles** = `<client>/cover_styles/<name>.html` (one idea each; a reel-only idea in `03_plan/cover_styles/`):
  an HTML fragment with its own `<style>` if needed and `function build() { ... }` drawing with the kit. cover.py renders every
  style of the client -> `06_render/cover/styles/<name>.png` + `_board.jpg`; the cover = `"style"` in `<client>/cover.json`
  (Ziad's pick), else the first one + "NOT PICKED YET".
- **No style yet** (a new client) = cover.py makes the kit only and says `NO COVER STYLE`: no cover until Claude designs them.

## Limits the kit enforces (Ziad 2026-11-02 on Client C: «وشها قريب جدا و مش السيف زون»)
- `place()` caps the face at `LIM.face` (330 px wide: shoulders show) and pushes it down so the head top (hair / scarf, ~0.42 face
  heights above the detected face) stays under y 300. It sets `window.FACE` {x, y, w, h, head, chin}: lay text out from it.
- `fitBox(el, maxW, maxB)` shrinks a text block until its lines fit 920 px and its bottom is above y 1500.
- After `build()` kit.js audits every text: outside x 80-1000 / y 300-1500 (the `.mark` up to 1680), over the eyes / mouth, a
  head above 300. cover.py prints `SAFE <style>: ...`, writes `<style>_safe.png` + `styles/_board_safe.jpg` (cyan zone, pink head).
  A style with a SAFE line is fixed before the board goes to Ziad. A decorative glyph = class `deco` (not audited).
- A client can change them in its cover.json: `"limits": {"face": 560, "headTop": 0}` (Client E's approved big studio face).

## Designing a client's cover ideas (first reel of a client, or when Ziad wants new ones)
0. Read `references/cover-examples/README.md` first: the recipe behind the covers Ziad liked (one idea per cover tied to the
   client / story, one hero then the face, real material, the client's own habits, the face at a human size, layout from FACE).
1. Read the client: `notes.md` (who they are, likes, the account's own visual habits: Client C = yellow text boxes), client.json
   (colours, fonts, corners), the reel's story and its strongest spoken line / number, the real material in `04_assets`.
2. Write 3-5 DIFFERENT ideas, each tied to the client or the story, never Client E's layouts re-coloured. Examples that worked:
   Client E (podcast, a story with a twist): «الشريط» a turned chip + huge headline on the real dark studio frame. Client C (car
   reviewer, Client C ad): «المعرض» the car on a lit floor under her and the price; «صناديق العميل» her own yellow caption boxes;
   «أول إصدار» the brand's real engraved badge as the scene; «كرت المواصفات» her reviewer's spec card of spoken numbers.
3. Real material only (the frame, the cut-out, a real product PNG / brand photo through `"product"` / `"media"`), never a CSS
   prop pasted on a photo (Client E: «a CSS prop pasted on a photo reads cheap»). A name and a one-line comment at the top of each
   file: what the idea is and which reels it suits.
4. Pick the frame BY EYE: a sheet of face crops every 0.5 s of the A-roll, then the raw around the best: a real smile or the
   reaction the title is about, eyes open, hands down. `"frame_t"` in the reel's cover.json.
5. `cover.py $P`: zero `SAFE` lines, then LOOK at `_board.jpg`, `_board_safe.jpg` and each style full size (face sharp, no rim,
   shoulders visible), fix, send the board to Ziad. His pick -> `"style"` in `<client>/cover.json` (+ a `Cover:` line in notes.md). Next reels of that
   client use it automatically; a new idea is added as a new file, never by editing an approved one.

## The reel's cover.json (Chat 3, before the final render)
```json
{
 "frame_t": 6.5,
 "eyebrow": "أول إصدار",           "line1": "سعر سير",          "line2": "399 ألف ريال",      "key": ["399"],
 "big": "399",                     "sub": "شاملة ضريبة القيمة المضافة",                   "quote": "وأخيراً.. 399 ألف",
 "chip": [{"v": "850", "k": "حصان"}, {"v": "2.6 ث", "k": "من 0 لـ 100"}],
 "product": "04_assets/broll/car_sedan.png",
 "media": {"badge": {"src": "04_assets/broll/fe_badge.jpg", "pos": "52% 50%"}},
 "en": {"eyebrow": "...", "line1": "...", "line2": "..."}
}
```
Every key is optional except `line1` (missing = guessed from the hook + a WARNING: it reads cut off, always write it). A style
uses the keys it needs. `en` = also an English cover of the picked style (Client E). `<client>/cover.json`: `style`, `mark`
(the client's wordmark, HTML; default the handle), `colors` (`bg`, `bg1`, `accent`, `accentInk`, `ink`, `muted`). Reel wins.
`"approved": "<path>"` = a hand-made cover Ziad approved: copied as the cover, nothing rendered. `"style": "classic"` = the old
single template (templates/cover/cover.html, Client A's first layout).

## Rules
- Non-negotiable 1: every word and number on the cover was said in the reel. Unsure (Whisper doubt) = leave it out.
- Key text inside x 80-1000 / y 300-1500; the 3:4 grid crop (`_grid.jpg`) must still read.
- Nothing over the eyes or mouth; the face is the second thing seen after the title.
- One client = its own look; the same style for every cover of a client once Ziad picks it (only text, frame, material change).
- LOOK at the cover, the board and `_frames.jpg` after every final render.
