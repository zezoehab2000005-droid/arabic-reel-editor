# Cover ideas Ziad liked (study the thinking, never copy the layout to another client)

Ziad 2026-11-02 on Client C's four: «حلوين الاربعه» (after the face was made smaller and everything put in the safe zone).
On Client E he picked A «الشريط» from seven. Each file in `styles/` is the real code (kit.js helpers, references/cover-photo.md).

## Why they work: the recipe behind every one
1. **One idea per cover, tied to THIS client or THIS story.** Not "a nice layout": a sentence you can say. «she presents the car at
   its launch» (showroom), «her own Instagram captions» (yellowbox), «the brand's engraved badge is the hook» (firstedition),
   «a reviewer's verdict» (spec), «the twist line huge on the real studio» (Client E band).
2. **One hero, then the face.** The eye goes: the hero (the price / the line / the badge) -> her face -> the rest. Never two heroes.
3. **Real material is the scene.** The cut-out or the real frame, a real product PNG, a real brand photo. No drawn props.
4. **The client's own habits.** Client C writes in yellow boxes -> a style made of them. Client E's studio is dark -> the real frame.
5. **Spoken words and numbers only**, the strongest one big (399), the rest small (eyebrow, sub, a spec card).
6. **The face at a human size:** about 290-330 px wide with the shoulders, the head top under y 300, never a face-filling crop
   (Ziad: «وشها قريب جدا»). A client may ask for a big face (Client E: `limits.face` 560 in its cover.json).
7. **Inside the safe zone:** key text x 80-1000 / y 300-1500, the handle / mark up to 1680. The kit audits it (`SAFE ...` lines,
   `_board_safe.jpg`); a cover with a SAFE line is not sent.
8. **Depth:** the face over the number (showroom, depth), the car in front of her body, a fade from the stage into her shoulders.
9. **Layout follows the face, not fixed numbers:** `place()` returns `window.FACE` (head, chin); put text at `FACE.chin + gap`,
   `fitBox()` the block to y 1500. The same style then survives another frame, another reel, another headline length.

## Round 2 on Client C (Ziad: «الخلفية ممكن يكون فيها لعب اكتر و يكون العنوان كرياتف اكتر»)
10. **The background plays too:** a plain black stage reads empty. Use a real frame of the reel / the brand's own film behind the
    speaker with `scene(C.media.x, {dim, blur, tint, glow, vig})`: Client C's light-grid launch hall, the desert road, the cockpit,
    the car's red rear. Grade it down (dim .3, tint .25) so the face and title still win; save the frames in
    `04_assets/broll/cover_bg_*.jpg` and list them in cover.json `"media"`.
11. **The title is designed, not typed:** `ghost()` outline echoes behind a slam number, `stackNum()` a price tag (399 + ألف / ريال
    stacked), a line between two thin accent rules, a word as an outline over a solid number, one box per word staggered like
    the client's captions. One device per cover, not all at once.
12. **Fade her by mask, not by a black box:** `fadeOut(img, y0, y1)` so the background still shows under her shoulders.
13. **Ziad may write the line himself** («يكتب مثلا اول اصدار لسيارة سعودية»): his words win; log them in cover.json `_line1_why`.

14. **A flag / national emblem** («علم سعودية بتدريج خفيف»): the official file (Wikimedia Commons, public domain) in
    `04_assets/broll/cover_flag_*.png` and cover.json `"media": {"flag": {"src", "band": [writing top, bottom], "opacity"}}`.
    `flagWash()` puts its writing (the Shahada) WHOLE above the head with a soft fade; the style gives room with `flagRoom()`.
    Never behind the head (the Shahada split in two read broken), never flipped / rotated, under text, or under a car / feet:
    the audit flags text over the flag's writing. A style whose top is taken (a price, a badge photo) goes without the flag.
15. **The client may not want the price on the cover** (Client C: «من غير سعر»): the claim is the hero; say so in cover.json.

## The examples
| file | client | idea | hero | suits |
|---|---|---|---|---|
| client-c_showroom | Client C | المعرض: she stands behind the car on a lit floor | the price | product / launch |
| client-c_yellowbox | Client C | صناديق العميل: her caption boxes stacked under her chin | her line | any reel of hers |
| client-c_firstedition | Client C | أول إصدار: the brand's real badge photo on top, she rises out of it | the badge | brand / edition stories |
| client-c_spec | Client C | كرت المواصفات: headline + one card of 3 spoken specs | the price | reviews / comparisons |
| client-e_band | Client E | الشريط (picked): real dark frame, turned chip, huge 2-line headline | the line | podcast clips |
| client-e_quote / depth / split / labels | Client E | the other board ideas (framed quote, giant word, accent block, stacked labels) | | |

Boards: `client-c_board.jpg`, `client-c_board_safe.jpg` (cyan = key text zone, pink = the head), `client-e_board.jpg`.
For a new client: read its notes / account, write 3-5 idea sentences like the column "idea" above FOR THAT CLIENT, then code them.
