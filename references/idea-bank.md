# Idea bank: what was SAID -> what was SHOWN, from reels Ziad approved and from his references (it grows every reel)

Use it in Chat 1 when a moment needs fuel: `python $S/scripts/idea_bank.py $P` tags this reel's talk (number, comparison, myth, list,
product ...) and prints the matching entries. They are proof of what worked, to REWORK for the new words and client, never to rebuild.
Every reel still brings at least two scene ideas that are not in this file (tag them `#original` in `reel_map.md`); the ones Ziad approves
come back here at Handover, so the library grows with Claude's own inventions too.

**How it grows (not optional):**
- Handover (`handover-memory.md` step 2b): 2-5 entries for the scenes Ziad approved or praised, and every scene he rejected goes to
  "Rejected" with his words.
- Every reference study (`ref-learning.md` step 3): one entry per move worth stealing, tagged with the kind of sentence it serves.
- Format: `### name` + a tag line, then Said / Shown / Why / Build (one line each). Content tags = what is said (`#hook #number
  #comparison #myth #list #question #money #product #process #place #trust #cta #rule #story #claim`); form tags = how it is shown
  (`#map #data #ui #object #typography #behind #speaker-frame #transformation #product-shot #collage #ai`).

## Entries

### Map dive, then the myth switches off
`#hook #myth #place #map #transformation` · Client A metro P1, 2026-10-03 (approved)
- Said: «قرب العقار من المترو ما سبب كافي عشان سعره يزيد»
- Shown: flight over desaturated satellite Dubai dives onto Business Bay station; nearby buildings light up, a walking path draws, a price tag rises; on «كافي» every highlight switches off.
- Why: the belief is built on screen, then switched off on the very word that denies it.
- Build: `custom` full beat over real map tiles (04_assets/maps, Esri), SVG highlights anchored to `@كافي`.

### Two numbers grow on the place they describe
`#number #comparison #map #data` · Client A metro P1 (approved)
- Said: «...كيلومتر واحد من المترو 15.5% ... بعيد عن المترو 19.8%»
- Shown: a 1 km ring expands from the station; inside it a bar grows with its counter to 15.5%; outside, a taller bar reaches 19.8%.
- Why: a two-number comparison is never left to the voice; the winner is visibly taller, on the real place.
- Build: `custom` on the same map; bar, number and ticks share ONE easing (lessons.md counters).

### Glass comparison table that counts on the words
`#comparison #number #money #data` · Client A metro P1 (approved)
- Said: «بنفس المبلغ 1,200,000 ... زيادة 186 ألف ... 238 ألف»
- Shown: a glass table (near / far x price / increase) over the blurred speaker; the same price drops into both rows; 186,000 and 238,000 count on their words; the far row glows.
- Why: same input, different result, read in one look; the unit appears only with its number.
- Build: `custom` table (glass card), counters with tick sounds; keep it inside the safe box at its biggest zoom.

### A word that tips over instead of a ≠ sign
`#myth #question #typography` · Client A metro P1 (approved after Ziad rejected a strike-through)
- Said: «نمط ثابت؟ ما حتلقى»
- Shown: «نمط ثابت؟» written on its word; «ثابت» wobbles and tips over.
- Why: the "no" is a movement, not a symbol; ≠ signs and scribble strikes looked cheap to Ziad.
- Build: text item with a custom wobble + rotate out, anchored to the denying word.

### Thermometer tubes with a ceiling
`#comparison #number #data` · Client A metro P1 (approved)
- Said: «أرباح إعادة البيع ... 22% ... ما تجاوزت 12%»
- Shown: two glass tubes; one fills to 22%, the other stops hard at a ceiling line at 12%.
- Why: growth and its limit in one image.
- Build: `custom` tubes, fill eased with the counter, a small hit at the ceiling.

### The broken link (a "no" for an abstract claim)
`#myth #rule #transformation` · Client A metro P1 (approved)
- Said: «وجود محطة مترو براها ما بتكفل قيمة أعلى»
- Shown: the station alone; a line draws up to a «قيمة أعلى ↑» card, then snaps; the card fades.
- Why: an abstract rule shown as a physical connection that fails.
- Build: `custom` SVG line (stroke-dashoffset), snap on the word, card opacity down.

### The reel edits itself (the client's own tool as the stage)
`#hook #process #ui #transformation` · Locanda cuts, 2026-10-05 (approved)
- Said: «...مونتير شاطر ... مش لاقي شغل»
- Shown: a timeline rises, the playhead runs; a razor cut flashes across the frame on «مونتير»; on «مش لاقي شغل» the clips vanish and only a blinking cursor stays.
- Why: the viewer's own world (an editing timeline) tells the story; nothing generic.
- Build: `custom` UI timeline with the K kit; razor = a white line + 2-frame flash.

### An empty slot that the viewer fills
`#cta #trust #ui #transformation` · Locanda cuts (approved)
- Said: «تنضم لـ Locanda Production»
- Shown: a big timeline with one empty glowing slot; a cyan clip flies in and snaps into it; the clips assemble into the tilted wordmark.
- Why: "join us" becomes completing a picture.
- Build: `custom` full; snap = small overshoot + click.

### The exact action, typed
`#cta #ui` · Locanda cuts (approved)
- Said: «اكتب ... شغل» (write the word in the comments)
- Shown: a comment field rises with a cursor; «شغل» lands complete; send, the comment posts with a heart. Later: a notification opens a form that fills, a big check on «على طول».
- Why: shows the viewer exactly what to do, in the app they will do it in.
- Build: `custom` UI mockups (panel items + K kit).

### A giant word as the hook event
`#hook #typography` · Locanda CUTS1, 2026-10-06 (approved)
- Said: «استنى ... استنى»
- Shown: the frame freezes and darkens; a giant outline «استنى» slams over his head; the second one fills cyan with a shake and a punch-in.
- Why: something happens in the first 0.7 s and it is the word itself.
- Build: `custom` text slam + freeze frame + punch.

### Split-flap board for a list of niches
`#list #typography #ui` · Locanda CUTS1 (approved)
- Said: «فيديوهاتك ... بالعقارات ... اللايف كوتشنج»
- Shown: an airport split-flap board above his head flips word to word; a small icon draws for each.
- Why: one object that keeps changing carries a whole list.
- Build: `custom` flap tiles (rotationX) synced to each word.

### Either / or = the two faces of one coin
`#comparison #product #object` · Locanda CUTS1 (approved)
- Said: «أي محتوى ... بتبيع ... أو ...» (a product or a service)
- Shown: speaker in a circle at the top; a coin with «برودكت» flips in the air on «أو» and lands on «سيرفس».
- Why: the choice becomes a physical flip.
- Build: `scene` full + speaker circle window; coin = rotationY with a face swap.

### A blade opens the frame on the key word
`#typography #rule` · Locanda CUTS1 (approved)
- Said: «المونتاج أهم حاجة فيهم كلهم»
- Shown: a diagonal blade crosses the frame and opens a strip with the giant word «المونتاج».
- Why: the cut itself is the subject; one huge word, nothing else.
- Build: `custom` clip-path wipe + type.

### Proof numbers roll like a meter
`#number #trust #data` · Locanda CUTS1 (approved)
- Said: «خبرتنا مع أكتر من 40 عميل و20 ممبر»
- Shown: speaker card with a glow; odometer reels roll to +40 and +20; 20 avatar dots fill.
- Why: proof with motion and weight, landing on the numbers.
- Build: `custom` odometer (stacked digits translateY) + speaker card.

### Inspection on the speaker himself
`#claim #quality #object` · Locanda CUTS1 (approved)
- Said: «عندنا الكواليتي كونترول»
- Shown: the frame darkens, a magnifier passes over his face (clean image inside), a tilted «QUALITY CONTROL» stamp lands with a shake.
- Why: the object acts ON the real footage; a magnifier icon on a blank background would be clip-art.
- Build: `custom` circular mask over the footage + stamp.

### Each promise gets a tiny living UI
`#list #process #trust #ui #speaker-frame` · Locanda CUTS1 (approved)
- Said: «مواعيد التسليمات ... التعديلات ... أي مشكلة ... هيكون موجود»
- Shown: speaker in a 640 px circle with an arc title; under it a calendar bar fills, v1 -> v2 swaps, a «!» shakes and turns into «✓».
- Why: three promises, three different small motions, the speaker still big.
- Build: `scene` full + circle window + `custom` cards.

### Paper plane into the inbox
`#cta #object #transformation` · Locanda CUTS1 (approved)
- Said: «تبعتلنا على الصفحة ... الفيديو الفري»
- Shown: a sheet folds into a paper plane, flies into a messages icon, a «1» badge pops, the handle appears; an amber «الفيديو الفري» tag slams and stays.
- Build: `custom` SVG fold (scaleX steps) + path motion.

### The question lives behind and in front of her
`#hook #question #typography #behind` · QUIS Marwa 15s Dir C, 2026-09-30 (approved)
- Said: «غيرت مكان عملك؟»
- Shown: «غيرت مكان» huge behind her hair, «عملك؟» slams in front.
- Why: depth with real footage; the question is the hook.
- Build: `scene` `behind:true` (cutout.py) + a front slam.

### A journey that rewinds to the same pin
`#story #myth #map #transformation` · QUIS Marwa 15s Dir C (approved)
- Said: «فكرت إنك غيرت ... بس رجعت لنفس المشاكل»
- Shown: an iris from her face into a city map; the road runs to a new building, new people, a new manager; on «رجعت» everything rewinds and the road loops back to the same pin.
- Why: "nothing changed" shown as a loop the viewer watches happen.
- Build: `custom` code map (roads, buildings, pin) + VHS rewind.

### Money rain twists into the product's promise
`#money #product #transformation` · فاطمة IMG_1515, 2026-10-04 (approved)
- Said: «فلوسي ... شعري»
- Shown: bills fall around her; on «شعري» they twist into one glossy hair strand.
- Why: the metaphor transforms on the word; real cut-out pictures, not icons.
- Build: `scene` with `img` cut-outs (04_assets/gfx) + a grow / sway item.

### The claim, demonstrated physically
`#claim #product` · فاطمة IMG_1515 (approved)
- Said: «ما يوقعش»
- Shown: a hair strand is tugged down, springs back; a check pops.
- Why: a claim shown as a small physical test.
- Build: `scene` full, spring ease, one check.

### The word does what it means
`#claim #typography #behind` · فاطمة IMG_1515 (approved)
- Said: «كثافة»
- Shown: «كثافة» behind her, hairline-thin, then inflates to heavy.
- Build: `scene` `behind:true`, font-weight / stroke animation.

### Hero packshot that stays as a card
`#product #product-shot` · فاطمة IMG_1515 (approved)
- Said: «الشامبو والبلسم ... اللاين»
- Shown: the bottles rise, a 3D turn and a light sweep on the drop, then shrink into a glowing glass card that stays top-right while she talks results.
- Why: the product is the hero once, then a reminder.
- Build: `scene` full with the product PNG (transparent = cut-out) + `custom` card.

### Moves from Ziad's 2026-10-06 references (detail and per-reel notes: `ref-2026-10-06.md`)
`#hook #typography #speaker-frame #ui #ai` · refs r01-r12
- A counter racing BEHIND the speaker as the hook (r01); a giant question word sweeping across with the shot blurred (r05).
- Speaker shrinks into a circle (iris) while a checklist / UI builds around him (r06 r09); speaker as a card on a stage with labels pinned on it (r10).
- Kinetic words placed in space around him, tilted, different sizes, one in accent (r10); text on an arc around the head (r06 r09 r10).
- Full-colour type card, 2-3 huge words, 0.5-1 s (r10 yellow, r11 red); collage of B&W photo cut-outs with a giant word (r02).
- AI-illustrated story on a paper texture with Arabic type building word by word (r12): the way to do collage when there is no footage.

### Numbers count beside him, under the face
`#number #money #data #speaker-frame` · Client G ref p13 (the client: «أقرب ما يكون لما نطلبه»), 2026-10-14
- Said: «يشتغلو على 50% من الحملة ... 40 ألف»
- Shown: a yellow half-pie grows 2% → 50% at his lower right while he talks; later a white pill «﷼ 0000 → 40000» rolls at his hands; full scenes: a donut ring counts 0% → 50% under a kashida title.
- Why: the number becomes an event on its word without leaving the speaker; the graphic lives in the lower half, never on the face.
- Build: `counter` (or `custom` + `K.count`) in a `bg:"none"` scene, y 1150-1350, one tick per digit step from the same easing (lessons.md counters).

### A phone rises from the bottom edge and becomes the stage
`#process #product #ui #object` · Client G ref p13, 2026-10-14
- Said: «المسوقين لما يجون ...»
- Shown: a blank phone outline slides up from the frame bottom over a navy cut, grows to the centre, then ONE big illustration pops inside it and four small signs orbit it; a counter sits under it.
- Why: a familiar object frames an abstract idea; the hero fills half the frame.
- Build: `scene` with an `img` `frame:"phone"` (or a `custom` phone) `in:"rise"`, the inner picture `in:"pop"` 0.3 s later, small items `idle:"float"`.

### Big word behind his head, figures pinned around it
`#number #rule #behind #typography` · Client G ref p23_counter (their own reel), 2026-10-14
- Said: «على مدى سنتين ... 10000 ريال ... 2000»
- Shown: «سنتين» in huge white kashida type behind the speaker (his head covers the middle), small sky-blue diamonds with tiny labels pop around it on each number.
- Why: the key word becomes the room he talks in; numbers stay small satellites.
- Build: `scene` `behind:true`, `bg:"none"`, one huge `text` (kashida with tatweel); the board shows it behind him (still mattes), the full `cutout.py` runs after the board (build_all.py).

### Numbered cards in his hand flip to reveal each point
`#list #object #speaker-frame` · Client G ref p23_cards, 2026-10-14
- Said: «3 أشياء: الكابشن، الـ SEO، الهاشتاقات»
- Shown: three glowing cards fanned at his raised hand; on each point one card grows to the centre while the shot behind blurs, flips and shows the point; later the points stack as tags at his chest.
- Why: a list told by gesture: he "holds" the points; the blur makes one point the hero.
- Build: `custom` cards anchored to his hand (x/y from a frame), `#stage` dimmed (brightness .55) and pushed back (scale .96) while a card is centred (no blur: ziad-rules 6), `rotationY` flip at the word.

### Crumpled paper unfolds into the photo
`#story #collage #transformation` · Client G ref p19 (collage art), 2026-10-14
- Said: (story of an object's history)
- Shown: on cream paper with grain, a crumpled grey ball lands and unfolds into a tilted B&W photo; a cut-out leg slides in, white hand-drawn arrows draw, a blue tape strip sticks a corner; the next build starts after a motion-blur whip.
- Why: every picture ARRIVES as paper, so the collage feels made by hand, not slid in.
- Build: `img` items `frame:"paper"` / `polaroid` / `tape` with `in:"pop"` + a short `custom` crumple (scale 0.2 + SVG turbulence → 0), arrows as `scribble` `K.draw`.

### A halftone hand presents the question on a dashed string
`#question #list #collage #object` · Client G ref p19 (collage art), 2026-10-14
- Said: (a question, then three answers)
- Shown: a B&W halftone hand at the top holds a big sky-blue «؟» hanging from a dashed line; three torn-denim labels with the answers pop in below, one per word.
- Why: the question gets a body and a hand; the answers are physical scraps.
- Build: hand = cut-out PNG or AI still with a halftone filter, `scribble` dashed path `K.draw`, labels as torn-paper `custom` shapes with `K.pop` stagger on the words.

### Video cards stack on a white page, the older ones blur
`#story #list #typography #ui` · Client G ref p20 (editorial), 2026-10-14
- Said: (a list of examples)
- Shown: a white page; rounded video cards push in one under another, every older card blurs and shrinks a little; one or two big serif words sit across each card, typed word by word in mixed sizes.
- Why: editorial rhythm: the page fills like a magazine spread, depth of field says "this one now".
- Build: `custom` white `k-bg`, cards = speaker `window`s or screenshots, older cards `filter: blur(6px)` + `scale .96`, words with `K.words`.

### Counter racing among glass cards, then a light bloom
`#number #trust #data #object` · Client G ref p22 (cut-out motion), 2026-10-14
- Said: «مليون مشاهدة ...»
- Shown: glass phone cards float at three depths in a dark space while a huge counter races 0 → 1million+; a white bloom flares from the bottom and wipes to the next scene (a hand catches falling coins; a 3D prize wheel with a pointer).
- Why: depth + speed sell scale; the bloom is the transition.
- Build: `custom`: 3-5 `k-glass` cards at different `scale`/`blur` drifting, `K.count`, a radial-gradient bloom element scaled 0 → 3.

### Real app UI under the speaker in a circle
`#process #ui #speaker-frame` · Client G refs p24_prompt / p24_400k, 2026-10-14
- Said: «اكتب البرومبت ...» / «من إعدادات انستغرام ...»
- Shown: the speaker shrinks into a circle at the top; under him a white chat box (or the real settings screen) where the text types and the right toggle lights up.
- Why: the viewer's own world: the exact screen they will use.
- Build: `speaker` `window` circle (recipes.md) + `custom` white UI card, text by `typeon`, a highlight ring on the control.

### A repeated word stacks as texture, one line stays readable
`#list #typography` · Client G ref p24_lines, 2026-10-14
- Said: «خط مناسب ...»
- Shown: the same two words repeat down the frame, alternating white and yellow, between two dotted rails; the stack scrolls, then one line is kept.
- Why: repetition = "too many"; the kept line is the message.
- Build: `custom` 10-14 spans, stagger 0.06 s, `data-pass` on the texture lines, the kept line held 1.2 s+.

### Two-weight kinetic phrase: small light line + one huge bold word
`#hook #claim #typography` · Ziad ref DZXzWSPuqqj (luxury talking head, 2026-11-02)
- Said: «Most people think luxury means a high price tag ... it doesn't ... at a turning point»
- Shown: each phrase sits over the speaker as a small light line plus ONE huge bold word (serif-italic or heavy sans) that drops in with a vertical smear and settles; the small line stays half-transparent; one word in the accent colour (pink); over a fresh cut the old phrase leaves with the whip.
- Why: the eye reads the big word first, the small line gives the sentence; a premium editorial look, not a caption bar.
- Build: `custom` text play over the speaker: 2 spans (small 38-44 px weight 400, opacity .7 / big 150-190 px weight 800), the big one `y:-120 -> 0` in 0.45 s `expo.out` (MB() smears it), the small one 0.1 s later; Arabic: the small line Almarai 400, the big word Almarai 800 in the accent colour.

### Zoom-blur whip as the cut between shots (RETIRED by ziad-rules 6, 2026-11-03: needs `allow_blur`)
`#product #place #transformation` · Ziad refs DZXzWSPuqqj + DfIP1uKu9xO (2026-11-02)
- Said: any section turn («it doesn't...», «versus the banks»)
- Shown: the last 2-3 frames of a shot get a radial / directional blur and push in, the next shot arrives already moving with the same blur, then snaps sharp; a soft whoosh on the cut; used at every section turn, not on every cut.
- Why: the cut feels like one camera move, smooth instead of a hard jump.
- Build: `transitions` `zoomblur` (section turns) + `whoosh` sound, or in a custom beat whip the scene layer `scale 1 -> 1.25` in 0.18 s `power3.in` and the next one in `1.25 -> 1` `expo.out` (MB() adds the smear). Max 3-4 per minute.

### Floating glass B-roll window above the speaker
`#list #product #product-shot` · Ziad ref DZXzWSPuqqj (2026-11-02)
- Said: «every client gets my full effort ... research, negotiation»
- Shown: a rounded glass window with a real B-roll clip slides down from the top and stops above her head; a second one stacks under it on the next word, each with a small bold label on the clip; she keeps walking under them.
- Why: proof shots without leaving the speaker; the list grows on the words.
- Build: `custom` over the speaker: `<video>` in rounded 28 px cards (thin white border 12% + soft shadow), `K.arc` from y -400, label in Almarai 800 on the card, stack on `on:"@word"`; keep the cards above the face (face_check).

### White flash + light sweep across the hero word
`#hook #number #typography` · Ziad ref DfIP1uKu9xO (beniimedia, 2026-11-02)
- Said: «buyers ... the decision ... here's a major tip»
- Shown: short white flash (2 frames) on a section cut; the key word lands in a bold accent colour (green) and a thin light streak / swoosh line passes across it once; words placed in 3D on the B-roll surface (on the document, on the ground).
- Why: the flash marks a new idea; the sweep makes a word feel premium, once.
- Build: `transitions` `flash` (white, 2 frames) on section turns only; in custom a 6 px gradient bar `x:-120% -> 120%` in 0.5 s `power2.inOut` with `mix-blend-mode: screen` over the word; 3D text = `transform: perspective(900px) rotateX(55deg)` laid on the photo's plane.

### Yellow lottery ticket with instant celebratory confetti
`#hook #product #process #typography #object #original` · Client C IMG_9716, 2026-11-18 (approved)
- Said: «مرة أحب فقرة السحب على الجوائز لأنه فيها كده وناسة وفرحة»
- Shown: a bright yellow raffle ticket with side notches slides smoothly under her chin («السحب على الجوائز»); gold and multi-coloured confetti bursts outward on «وناسة».
- Why: sets the giveaway theme physically on frame 0 and connects speaker's emotion («وناسة») directly to celebration particles.
- Build: `custom` ticket with SVG notch + GSAP particle burst on `@وناسة`.

### Comedic B&W desaturation record-scratch punch
`#story #transformation #original` · Client C IMG_9716, 2026-11-18 (approved)
- Said: «خمسة؟» (comedic slip / joke)
- Shown: sudden punch-in cut, full-frame desaturates to black & white with a subtle vignette on the joke word «خمسة؟», then snaps back to bright color and wide angle on the recovery line.
- Why: film language punchline instead of cheap emoji/stickers; lets the speaker's comedic timing breathe.
- Build: full-frame B&W filter + vignette on `@خمسة`, punch-in cut with no graphic overlays.

### Winner reveal with integrated real proof deal
`#trust #product #data #object #original` · Client C IMG_9716, 2026-11-18 (approved)
- Said: «الفائزة الأول معانا عفاف...» / «والفائز الثاني...»
- Shown: dark winner card with yellow category tag, confetti burst and prize badge; the authentic WhatsApp delivery screenshot deals in simultaneously onto the open stage with a subtle accent ring.
- Why: proof in context with the winner's name builds instant trust without an unengaging end-credits slide.
- Build: `custom` winner card with GSAP timeline; proof image deals in with slight scale and rotation.

### Two-tier showroom retail hook: cash discount rolls in, swaps to installment
`#hook #number #money #typography #original` · Client C Hyundai Offers, 2026-11-18 (approved)
- Said: «تخيلوا أن الخصم النقدي يوصل لـ 10 آلاف ريال والقسط يبدأ من 847 ريال»
- Shown: «تخيّلوا» in bright yellow, phrase builds word by word; «10,000 ريال» digits roll and lock on the word, then seamlessly swap in place to the monthly installment «847 ريال» on «والقسط».
- Why: captures the viewer with the headline discount immediately and transitions into the accessible monthly rate before the viewer scrolls.
- Build: `custom` beat (H1), GSAP counter roll + word-swap in place anchored to `@والقسط`.

### Car offer card with self-drawing free tinting tick chip
`#product #data #object #typography #original` · Client C Hyundai Offers, 2026-11-18 (approved)
- Said: «مع عازل حراري وتظليل النوافذ مجاناً»
- Shown: sleek car card slides in with car name and discount; on the free perk phrase, a branded tag/chip appears where an SVG check mark draws its stroke synchronously with the word «مجاناً».
- Why: visual reinforcement of added value (free bonus) makes the offer tangible and premium.
- Build: `custom` beat (C2) over showroom footage, SVG path stroke-dashoffset animation anchored to `@مجاناً`.

### Top ambient shade overlay for bright overhead environments
`#place #typography #product-shot #original` · Client C Hyundai Offers, 2026-11-18 (approved)
- Said: Showroom voice-over talk throughout the reel.
- Shown: a persistent, soft linear top gradient (`persist: true`) resting behind text elements across all cuts, darkening only the upper third where bright showroom ceiling spotlights blow out white Arabic text.
- Why: solves legibility across varied camera pans in reflective commercial spaces without boxed text or dark cards on the speaker.
- Build: `custom` persist beat (`SCR`), soft CSS gradient `linear-gradient(to bottom, rgba(0,0,0,0.65) 0%, transparent 100%)`.

### Giant thin architectural digits rising behind speaker with warm glow
`#hook #number #behind #typography #original` · Client A / 2026-11-18 IMG_9856 (approved)
- Said: «طرح جديد قبل الطرح بأربع أسابيع» / «1.06 مليون ... 1.56 مليون»
- Shown: giant thin Alexandria numbers (font-weight 200/800, sand/white) rising subtly from behind the speaker's shoulders, integrated with a soft navy shadow and warm glow, with untouched head/hair cutout cleanly in front.
- Why: editorial luxury feel without cheap card boxes or solid colored plates; the numbers feel architectural and embedded into the shot.
- Build: `custom` beat with cutout matte, `y: 120 -> 0`, `scale: 0.94 -> 1`, dual drop-shadow + text-shadow glow.

### Soft warm light-leak transition between teaser and real architecture
`#place #transformation #original` · Client A / 2026-11-18 IMG_9856 (approved)
- Said: Cut between brochure/teaser footage and the real interior/kitchen footage.
- Shown: warm organic light-leak flare wiping seamlessly across the cut, masking the abrupt jump in lighting and environment.
- Why: smooth cinematic transition that avoids harsh hard-cuts or synthetic whoosh transitions.
- Build: custom light leak / flare asset overlay with additive blending over the cut point (`dur: 0.5s`, `sfx: false`).

### Seamless AI architectural fly-through into speaker's real balcony frame
`#hook #transformation #ai #place #original` · Client A / 2026-11-18 IMG_9856 - نسخة 2 (approved)
- Said: «طرح جديد قبل الطرح بأربع أسابيع»
- Shown: AI fly-through diving from developer exterior facade straight through glass balcony, seamlessly transitioning (at 1.95s) directly into the speaker's real walking camera take, with «طرح جديد / خصم 4%» carried across the cut.
- Why: instantly establishes luxury architecture and scale within the first 1.5 seconds, then grounds credibility by landing on the real human speaker without a disorienting cut.
- Build: `broll` (H2.mp4) with speed 1.55, seamless transition into real frame, H2 text overlay.

### Empty showroom to AI car driving in behind real speaker (Variant Hook)
`#hook #ai #behind #transformation #product #original` · Client C / 2026-11-18 IMG_9874 - نسخة 2 (approved)
- Said: «موديلات 2027 ... وصلت»
- Shown: The Genesis showroom is empty behind Client C; at 0.00s a luxury Genesis G90 drives in from the background depth and parks precisely in its real spot right on «وصلت» (4.86s), seamlessly handing over to real footage with Client C's real speaking lips intact throughout.
- Why: Turns an abstract announcement into an impossible physical arrival that looks like high-end visual effects rather than an AI generator glitch.
- Build: Omni 1.2 Flash behind-clip (`behind: true`, 30 fps) anchored to `@وصلت` + AE Object Matte cutout with fringe decon.

### Centered 3-column unit offerings floor plan matrix
`#list #comparison #real-estate #typography #data` · client-a 2026-11-18 596 (approved)
- Said: «متاح من استوديو لـ 3 غرف»
- Shown: 3 elegant vertical glass columns (استوديو, 1 غرفة, 2 غرف) side by side centered on the frame (x 175-905); each column features room specs and luxury sand price badges rising on spoken words with subtle top title.
- Why: Replaces a dense text paragraph with a structured architectural catalog that feels editorial and effortless to scan.
- Build: `custom` centered 3-column flex layout in `S9_smart.js` using Editorial Luxury styling (warm ivory type, sand hairlines).

### Room-tracked clean editorial hairline strip
`#number #product #place #real-estate #typography` · client-a 2026-11-18 596 (approved)
- Said: «بأسعار بتبدأ من 135 ألف درهم» / «خطة دفع بعد الاستلام»
- Shown: A delicate tracked dot lands on a real interior element (door frame / oven corner); a thin sand hairline extends to clean unboxed ivory typography without solid cards or navy backing.
- Why: Keeps the apartment hero video front and center while weaving the critical numbers directly into the physical space.
- Build: `custom` tracked strip with Mocha/Blender 2D track data injected into GSAP timeline; plate folds along line to exit.

### Real standee number lights up (instead of a drawn circle)
`#number #product #object #original` · Client C IMG_0107, 2026-11-22 (approved)
- Said: the model's «10» on the HEV standee (spoken twice, 1:24 and ~1:38)
- Shown: the real 3D «10» glows golden-white, tracked to the standee, at each mention.
- Why: the object itself answers the line; a drawn oval felt like a UI overlay.
- Build: `hev_10_glow.png` tracked overlay, screen blend, `custom` beat.

### Showroom objects as scenes (price ticket, ceiling banners, invoice, charging battery)
`#money #product #object #place #original` · Client C IMG_0107, 2026-11-22 (approved board + final)
- Said: offers, prices, maintenance and finance lines of a dealer tour
- Shown: 14 custom beats built as real objects inside the showroom: ceiling banners, print tracked on the white wall behind her, a price ticket crossing 3 cuts, maintenance counter, invoice, charge battery, a screen rising from her phone.
- Why: numbers feel physical and stay in Client C's black / yellow identity, brand and bank logos as logos only.
- Build: `custom` beats with brand.json colours, leak transition, hero sound.

### Spirit level that locks on the word
`#claim #product #object #original` · Client C Hilux Hydrogen دانيا عقيل, 2026-11-25 (approved, no notes)
- Said: «توازن السيارة ممتاز ... ثابتة جداً»
- Shown: a black spirit-level vial under the line; the yellow bubble wobbles, then locks dead centre on «ثابتة».
- Why: balance is a feeling; a bubble that stops shaking on the word makes it visible in one second.
- Build: `custom` over the speakers, centred x540 below the faces; bubble x wobble (sine, shrinking) + a click on the lock.

### Giant outline "1" behind the lone car
`#claim #number #typography #original` · Client C Hilux Hydrogen دانيا عقيل, 2026-11-25 (approved, no notes)
- Said: «ما فيه غير سيارة وحدة في العالم»
- Shown: on an aerial of the one car alone on its road, a huge yellow outline «1» grows out of depth behind it, «في العالم» under it.
- Why: "only one" is shown as scale and solitude, not as a counter.
- Build: `custom` over real B-roll, 760 px text-stroke numeral (transparent fill), scale from depth + a sub hit.

### Each word does what it says
`#list #claim #typography` · Client C Hilux Hydrogen دانيا عقيل, 2026-11-25 (approved after a timing fix)
- Said: «قوية وسريعة وهادية»
- Shown: «قوية» drops heavy, «سريعة» shoots in from the side, «وهادية» floats down slowly, bigger and yellow.
- Why: three adjectives become three motions; the surprise word gets the softest, longest move.
- Build: `custom` centred; time each word on the WAVEFORM (Whisper was 0.8 s early here).

### Ledger of what the car has and has not
`#comparison #list #product #original` · Client C Hilux Hydrogen دانيا عقيل, 2026-11-25 (approved with changes)
- Said: «ما عندك الـ gear ... throttle، الفرامل، الدركسيون ... ما في sequential، ما في handbrake ... آلات أقل»
- Shown: two centred columns over real in-car / chase video: ✓ chips land on their words; a missing control dims, its chip turns dashed and a small yellow ✕ stamps on its corner (never a strike line); the columns leave and «آلات أقل» lands alone.
- Why: a spoken list of absences becomes a before/after inventory the eye can count.
- Build: `custom` over moving B-roll (never a still); split the beat where a new B-roll starts (paint order).

### Key word swept in by a hot band behind his head
`#hook #typography #behind` · Client F نسخة 1, 2026-11-25 (approved, #original grammar from the refs)
- Said: any stressed word («الموسم», «شرسة», «الكلام»)
- Shown: a solid glowing band sweeps the word in 6 f behind his head, leaves a glowing outline with a slow push; exit = the sweep reversed; head covers ~30% of the word.
- Why: depth + light; one grammar repeated reads as a series, not a template.
- Build: custom beat, CSS mask-position sweep, key word 0.75-0.9 of frame width placed from the measured head top.

### Service written in light, flash is the cut
`#product #process #typography #original` · Client F نسخة 1, 2026-11-25 (approved)
- Said: «تصوير احترافي ... فخامة»
- Shown: the service drawn as long-exposure light painting beside him; a camera flash on «فخامة»; the second flash is the cut into the website.
- Build: custom beat, SVG stroke draw + glow, flash overlay as transition.

### Website merges into his shot, then takes over
`#product #ui #transformation` · Client F نسخة 1, 2026-11-25 (approved after 3 rounds)
- Shown: the page rises from below his face and tips toward him, title on his words, camera pushes in, full scene fades up out of it (3 shots), exits shrinking into a rounded screen sliding down-right.
- Why: no hard cut; nothing over the face.

### Ledger of missing items (dim, dashed chip, ✕ badge) over real FPV video
`#list #claim #typography #behind` · Client C Hilux Hydrogen, 2026-11-26 (approved) · #original
- Said: «آلات أقل» / what the car does not have
- Shown: chips stack in one panel over a real chase; a missing item dims, goes dashed, a small ✕ stamps its corner
- Why: no strike-through line (Ziad rule), reads as an object not a template
- Build: custom beat split over the B-roll beats, B-roll listed before it

### Sponsor plate glides to the sky on the push-in
`#cta #trust #object` · Client C Hilux Hydrogen, 2026-11-26 (approved)
- Said: «أشكر .. على دعمهم»
- Shown: plate sits in the empty sky, then glides 1.6 s (sine) to top right as the camera pushes in
- Why: empty top = free space, smooth settle
- Build: custom plate, K.carry-style glide, thanks line below

### Q&A two-shot: zoom on whoever speaks, question like a caption
`#question #speaker-frame` · Client C Hilux Hydrogen, 2026-11-26 (approved)
- Said: the host's question, then the guest's answer
- Shown: close zoom on the asker while she asks, wide after, then close on the guest; words top of frame
- Why: the viewer follows the voice
- Build: reel.json zoom ranges per speaker, text at the top

### ×N proof = their real work slides behind him, then the real dashboards
`#number #claim #trust #data #behind #original` · Client F نسخة 1, client rounds 2-3, 2026-11-27 (approved by the client)
- Said: «ضاعفنا مبيعات عميلنا سبع مرات»
- Shown: their 15 real websites as 4 tilted rows sliding against each other BEHIND his cut-out (fade at the top), slowing into «سبع» while ×1..×7 rolls like a counter; then the client's real dashboard screenshots (last year, then this year) land under his chin, a ring on Total sales.
- Why: the number is proved with the client's own material, nothing retyped; the wall = volume of work, the dashboards = the claim.
- Build: behind custom beat + SAM 2 cut-out (white ghutra on a light wall loses edges with the default matte); dashboard crops as PNG cards, numbers never retyped.

### End card in the client's own website style
`#cta #trust #ui` · Client F نسخة 1, client round 2, 2026-11-27 (asked by the client: «غيّر الفريم الأخير»)
- Said: «تواصل معنا»
- Shown: their site's hero rebuilt as the end card (lavender, purple arc, orbit dots, colour logo, deep-ink headline, orange pill @handle + arrow), held 1.5 s+.
- Why: an agency's CTA should look like its own front door, not like the editor's template.

### Their photos full screen on camera-flash cuts
`#product #trust #collage #product-shot` · Client F نسخة 1, client round 4, 2026-11-28 (client: «الصور صغيرة جدا انها تبين جودة التصوير»)
- Said: «تصوير احترافي يبرز فخامة منتجك ويشد المشتري»
- Shown: 3 of their own product photos fill the frame one per spoken beat (perfume / chocolate box / cake), a warm flash on every cut, each with its own slow push / pull / drift; a small «01 تصوير احترافي» label stays up top, captions over the photos.
- Why: portfolio work only sells when it is big enough to judge; the flash ties it to the light-painting service scene before it.
- Build: full custom beat, 4:5 photos at 1536x1920 centre crop, in "custom" (the flash), out "cut" on a take seam.

### The #1 flies into the real plaque
`#hook #claim #product #typography #original` · Client F Gateaux ريل 1, 2026-11-29 (approved, 0 edits)
- Said: «Dubai's number one most ordered Christmas dessert is back»
- Shown: hero tree from frame 1, gold #1 slams + glints, flies into the plaque under her chin: DUBAI'S #1 / FESTIVE BESTSELLER.
- Why: the claim and the product are on screen at 0 s, and the plaque becomes the reel's one carrying material.
- Build: `custom` beat over her, plaque in the brand's navy-gold oval, exits 0.14 s on the take cut.

### The real chocolate plaque becomes the logo
`#cta #product #transformation #original` · Client F Gateaux ريل 1, 2026-11-29 (approved, 0 edits)
- Said: «Christmas delivery date on Gateaux.ae right now»
- Shown: macro of the real chocolate «Gateaux» plaque, match cut so it becomes the logo end card, Gateaux.ae + Shop Now pill hold 2 s.
- Why: the product itself turns into the brand; the end card needs no new graphic language.
- Build: B11 clip -> `custom` end card, same frame taken from the graded clip (no grade drop).

### Plaques hang like tree ornaments
`#list #product #typography #original` · Client F Gateaux ريل 1, 2026-11-29 (approved, 0 edits)
- Said: «stacked with our fresh cream choux ... glazed in premium chocolate»
- Shown: macro cuts of the stack; plaque «Loaded Fresh Choux» swings down on a ribbon, a second plaque hangs under it.
- Why: the script's overlay text lives inside the product world, not as a caption.
- Build: `custom` plaques with K.rise + ribbon swing over the B-roll.

### A staircase that fills as he ranks
`#list #number #question #object #ai` · Client A 2026-12-01 629 (board + preview approved, main session for Ziad) #original
- Said: «الذهب ... رقم 5 ... العقارات رقم 2 ... رقم 3 ... رقم 4 ... الاستثمار في الذات رقم واحد»
- Shown: a 3D 5-step staircase on the wall above his head (5 low left -> 1 high right in sand); each item's AI miniature rises between his hands, acts out his words, then arcs over the steps and drops onto its step on the rank word; at the end it steps back in depth for the CTA.
- Why: rank = height, so the ranking reads as climbing; one object per item keeps the speaker on screen all reel (the client's ranking refs).
- Build: one long `custom` tracker beat (TR) + one shared obj.html per item; carry() = side climb away from the face -> peak above the step tops -> drop ending on the tracker's land() time (the click 1 frame later); object sections z-index above the tracker.

### The object comes forward while the caption steps aside
`#object #ai #process` · Client A 2026-12-01 629 (approved) #original
- Said: «تقدر توصل فيه لمراحل متقدمة» / «مخاطرة محسوبة» / «الريسك فيه عالي جداً»
- Shown: the miniature on the desk grows from ~227 to ~350 px for 1-2 s and acts the line out (floors build, a balance tilt, a wobble), the captions hidden exactly for that span, then it settles back under the caption line.
- Why: a small prop under the chin reads as a sticker; a short hero moment gives it presence without fighting the captions.
- Build: obj.html box 480x350 bottom 1515, rest scale .65, `captions.hide` = the hero span, grow .45-.5 s power3.out, shrink ending when the hide ends.

### A leaderboard that fills beside his head as he ranks
`#list #number #object #ai #original` · Client A 2026-12-01 630 (board + preview approved, main session for Ziad; delivered, client r1 only on the hook type)
- Said: «الترتيب: أكثر نوع عقار بيعمل زيادة في رأس المال ... رقم 6 ... رقم 1»
- Shown: a 1..6 column beside his head; each type's AI miniature sits on the desk, acts out the word (warm light climbs the tower on «للتأجير», a ceiling on «محدودة»), then flies into its row on the word «رقم»; tall ones get a 1.2x hero moment with captions hidden; wall words + meters «الندرة / الطلب»; CTA centred on the wall over the held last frame.
- Why: the viewer sees the ranking fill in the order he says it while he stays on screen; objects acting out the words keep it from being a plain list.
- Build: one tracker beat + shared obj.html per item, flights timed on the rank word, rows 5-6 fade out when his head leans into them; hook = editorial type (ivory 400, giant «رأس المال») after the client's note.

### Three beats stacked under her chin, last tier lands on her voice
`#hook #list #speaker-frame #typography #product` · Client F Gateaux ريل 5 نسخة 2, 2026-12-02 (approved, #original)
- Said: «A little Christmas magic, a little chocolate and everyone you love.»
- Shown: on camera, «a little» CHRISTMAS MAGIC (MAGIC turns gold + a burst of star glints), «a little» CHOCOLATE in gold, «and» EVERYONE YOU LOVE stack as one title under her chin; eased push on «magic»; gone ON the take cut.
- Why: a three-part sentence becomes a three-tier title that reads from frame 0 and ends exactly where the cut does.
- Build: custom beat over the speaker, tiers on `@word` anchors, glints on «magic», steady_punch ease, exit on the cut.

### The words build a Christmas-tree shape
`#cta #list #typography #speaker-frame` · Client F Gateaux ريل 5, 2026-12-02 (approved, #original)
- Said: «Fill your Christmas with love, laughter and something delicious.»
- Shown: LOVE · LAUGHTER · SOMETHING DELICIOUS stack under the italic line, each wider than the one above, so the words form a tree; DELICIOUS gold; a star glints on top when complete.
- Why: the typography itself is the product's symbol, no icon needed.

### Light garland climbs the product
`#product #product-shot #object` · Client F Gateaux ريل 5, 2026-12-02 (approved, #original)
- Said: «With the Gato Profiterole Tree,»
- Shown: whole tree held without zoom; a thin gold light garland spirals from the plate to the topper and ends in a star flare on «Tree»; name stacked on her words.
- Why: motion on the product without cropping or zooming it (client rule: whole product, no zoom).

## Rejected (Ziad said no: never rebuild these)

### Heavy navy bold hook title on the wall (Client A 630, client r1, 2026-12-02)
`#rejected #text` · client: «شكل العنوان وحش، ممكن يبقى تايبوجرافي أحسن» — a single heavy navy line with no hierarchy; use the kicker / mid / giant-word typography instead.

### Spirit level / «تصوير احترافي» generic (Client F 2026-11-25)
`#rejected` · «الفكرة مش حلوة» (level), «فكرة وحشة» (professional photography)
- An abstract object with moving parts (bubble, tilt) did not land; replaced by two identical lines + a key phrase swept in. A redo needs a new idea.

### Strike line over a word (Client C Hilux Hydrogen, 2026-11-25)
`#rejected #comparison #typography` · Ziad: «الشطب دي شكلها وحش ان يتحط خط فوق الكلام (قاعدة)»
- Better direction: the item dims and steps back, dashed chip, small ✕ badge (ziad-rules 7).

### A yellow box behind every text (Client C Hilux Hydrogen, 2026-11-25)
`#rejected #typography` · Ziad: «مربع أصفر وراها يمشي مع كل text ... template AI واحد ووحش»
- Better direction: the key word as bigger yellow text with a soft shadow.

### Repeating the last spoken words on the end card (Client C Hilux Hydrogen, 2026-11-25)
`#rejected #cta` · Ziad: «تكفي الرالي دي ملهاش لازمة هنا»
- Better direction: the end card carries the logo only.

### 3D flip road card for a branch name (Client C IMG_0107, 2026-11-22)
`#rejected #place #typography` · Ziad: «الطريق اللي ف النص دي فكرته وحش» (answered: نخليه كتابة وخلاص)
- A black 3D-flipping branch card with a road graphic for «فرع طريق المدينة».
- Better direction: clean typography: «أنا وين؟», black name pill, yellow branch line.

### Hand-drawn oval around a real object (Client C IMG_0107, 2026-11-22)
`#rejected #object` · Ziad: «الدايرة دي وحشه»
- Better direction: light the real object (tracked glow).

### Graphic rectangles or crop marks tracing physical wall art / decor (Client A 596, 2026-11-22)
`#rejected #graphic #interior` · Ziad on preview fixes r2: «شيل المربع اللي علي الحيطة»
- Drawing white/sand SVG bounding boxes, corner crop marks or tracked lines framing decorative paintings or wall features.
- Why it failed: Feels like a technical UI overlay or tracking artifact that distracts from the warm, high-end interior ambiance.
- Better direction: Keep editorial typography floating cleanly and symmetrically centered above the speaker with negative space, without decorative frame outlines.

### Typography and captions covering luxury car bodies or grilles (Client C IMG_9874 - نسخة 2, 2026-11-19)
`#rejected #typography #product` · Client feedback round 1: «نزّلوا تحت محل ما أنا حطيته / تحت اسم السيارة / الكتابة على واجهة السيارة ما يصلح»
- Placing specs text, model badges, or captions over the car's hood, grille, or bodywork.
- Why it failed: In luxury car advertising, the vehicle's metal, paint reflections, and design lines are the primary product hero; covering them with typography ruins the premium aesthetic and frustrates the client.
- Better direction: Drop all typography and captions to the bottom floor zone (top 1412+, line 1496) below the car's tire baseline with delicate, thin typography (weight 300, size 50).

### Ambient color overlays, sheens and global grain over luxury showroom footage (Client C IMG_9874 - نسخة 2, 2026-11-19)
`#rejected #color` · Client feedback round 1: «حاطين على الفيديو زي البلوري / طبقة بيضة أو شيء شفاف لمّاع صفرة / شيلها تخلي الفيديو ألوانه صحيحة أكثر»
- Adding decorative color bands (.band), white sheens (.lite), bottom shade gradients (SH.html), or film grain over car showroom A-roll.
- Why it failed: Luxury car finishes are meticulously color-graded in reality; synthetic digital overlays make the paint look muddy, hazy, or low-contrast.
- Better direction: Zero filters or overlays; present the pristine raw camera colors untouched.

### TV screen replacement / fake room mockup (Client A IMG_9856, 2026-11-18)
`#rejected #ui #place` · Ziad on board v2: «اللي على التليفزيون دي مش مظبوطة أوي، فشكلها رخيص ووحش»
- Placing footage/graphics inside a 3D-tracked television screen mockup inside an apartment.
- Why it failed: TV screen replacements look like low-budget templates / fake CGI; detracts from high-end real estate feel.
- Better direction: full-bleed real developer luxury renders, or editorial typography integrated directly over the camera footage with clean negative space.

### Navy text strip boxes and busy navy cards (Client A IMG_9856, 2026-11-18)
`#rejected #typography` · Ziad on board v2: «مربعات الـ text الكحلي اللي في آخر الفيديو كتيرة وحشة»
- Boxing every price, CTA, and text phrase inside solid navy rectangular strips.
- Why it failed: looks crowded, rigid, and like an amateur ad; hides the footage and creates visual clutter.
- Better direction: editorial luxury typography—crisp white text with subtle scrim/shadow, thin sand accents, no enclosed boxes.

### Top text stack covering retail facade or showroom sign (Client C Hyundai Offers, 2026-11-18)
`#rejected #cta #place` · Client feedback round 1: «وهنا الكلام تحت افضل لانه غطى عالفرع»
- Anchoring CTA text stack at the top (y 350-690) over the building entrance / dealer sign.
- Why it failed: covers the hero brand location (Wallan Hyundai branch) and architectural facade that the video is driving foot traffic to.
- Better direction: shift CTA typography stack to the bottom third (y 1050-1380) with a localized bottom shade, keeping the branch signage clear and prominent.

### Separate end-credits proof screen (Client C IMG_9716, 2026-11-18)
`#rejected` · Ziad on preview notes: "شيل اخر لقطة و خلي الاثبات يطلع لما كل فايز يطلع"
- Clustered WhatsApp screenshots / delivery proofs delayed to an outro screen after the speaker finished talking.
- Why it failed: viewers drop off at the outro before seeing proof; holding proofs until the end separates the credibility from the announcement moment.
- Better direction: deal the proof screenshot into the winner's reveal scene directly alongside their name and prize.

### Stock icons as the hero (Client G 2026-10-12)
`#rejected` · Ziad on the whole reel, 2026-10-14: "افكار الموشن جرافكس وحشة"
- Folder + phone icons for «متخصص في استراتيجية المنتجات ... استقطبه»; a magnifier icon for «يشوفها»; a document icon for «PDF»; a dashed empty box for «شي محسوس»; two small pills for «يتركب على العرض الأساسي»; a "scale" of two pills «القيمة / المبلغ» (white pill on a white thobe).
- Why it failed: each spoken noun became a stock icon, small, on an empty navy frame; no material, no world; the brand asked for collage and editorial and got none of it. `build.py` now warns `STOCK ICONS`, `size_check.py` `NO HERO`.
- Better direction: the client's real screens and products cut out (collage), the speaker's own frame (an object acts on him), editorial type that does the action (a sentence squeezed into "one line" that bursts into chaos), real-looking app UI for the wheel of offers.

### The rule scene and the summary scene (Client G 2026-10-12)
`#rejected` · Ziad on the storyboard: "مشهد الموشن كامل وحش" (S8) / "الشمهد وحش" (S16)
- Both first versions were rejected on the board; the redos (a lined notebook sheet with the rule and a «معقد» stamp; an invoice with check marks for «وضوح تام») shipped in the reel Ziad then called weak overall.
- Why they failed: a white card in the middle of a dark frame, small text, the sentence restated instead of shown. A redo of a rejected scene needs a new IDEA, not a new prop.
- Client C Hilux Hydrogen 2026-11-25: yellow box behind every read text («template AI»); strike-through line over a word; click sound on a map pin; son-impact-5 / swish on key words; static still behind a ledger (all Ziad's words)

### Portfolio shown small beside the speaker (Client F 2026-11-27/28)
- 3D ring of website cards round his head (Ziad: «تظهر بشكل احسن فول الشاشة كاملة»); 4 photo prints dropping on a small stack beside him (client: «الصور صغيرة جدا انها تبين جودة التصوير»). Show a client's work big / full screen.

### Scarcity cold open: hands take the product off the tree
`#hook #claim #product #object #original` · Client F Gateaux ريل 1 نسخة 2, 2026-11-29 (final passed QA, not yet rated by the client)
- Said: «Don't wait until daily slots sell out»
- Shown: frame 1 = hands pulling a choux off the profiterole tree (the tree is being emptied = slots selling out); a LIMITED / DAILY BATCHES plaque stamps on «wait»; cut to her close on «sell out»
- Why: scarcity first, the brand claim second; the picture says the sentence before the caption does
- Build: take 6 moved to the front, B-roll `in: cut` (no speaker frame before it), plaque exit on the cut frame, sub hit on the stamp

### Warm light-leak sweep as the section turn, one white flash on the reveal
`#transformation #product-shot #typography` · Client F Gateaux ريل 1 نسخة 2, 2026-11-29
- Said: «Dubai's number one ... is back» / «iconic Christmas profiterole tree»
- Shown: leak sweep carries the tree in under the #1 which flies into the plaque; tightest punch on «iconic» then a true white flash into the whole tree
- Why: the root used hard cuts + a soft glow; the sweep joins the shots, the flash is saved for the one reveal
- Build: transitions leak x2 + flash x1, speaker returns at a NEW frame size each time (close left / right / tightest / wide)

### Wide -> close B-roll rhythm with match cuts, she opens and closes
`#product #product-shot #transformation #original` · Client F Gateaux ريل 1, 2026-11-30 (FINAL approved «اعتمد البريفيو (الريل خلص)»)
- Said: «...Dubai's number one ... Christmas profiterole tree ... Don't wait until daily slots sell out»
- Shown: she on camera 0-3.0 (hook words under her chin); then B-roll only 3.0-15.78 at 0.6x stabilised: whole tree -> MERRY CHRISTMAS sign (flash) -> tilt from the sign to the whole tree (match cut) -> base -> choux pulled -> bite (match cut on the choux) -> glaze -> whole tree set down (leak); she returns on «until», one eased push on «now», end card on a flash
- Why: Ziad + client: «كله b-roll» felt like she reads, the whole tree must show, macros only as short appetite shots between wides
- Build: smooth_broll.py (vidstab + 0.6x) + grade_broll.py; snow overlay; ثيم 2 titles (only her words) + captions in the same type language

- Round 3 add-on (2026-11-30): the whole-tree wides are cut only on the STILL moment (tree just set, no hand, no camera move, zoom 0), ~0.3x, so the product reads complete.

### Rejected: two hooks A/B, B-roll for the whole reel, macro-only B-roll (Gateaux ريل 1, 2026-11-29)
`#rejected` · Ziad / client: «الهوك معجبوش»، «الفيديو كله كدا بقي b-roll»، «المنتج مقصوص في معظم الأوقات»
- Hook A (whole tree + stars + DUBAI'S #1) and hook B (hands pull a choux + bite) both dropped: the reel must open on HER; B-roll only inside the middle stretch; cropped macros as the carrying shots; a teal / navy plate behind every text; a bare-caption stretch beside titled ones.

### Title words fly out and become the sorting rails
`#list #object #ai #original` · Client A 2026-12-01 628 «الثري والشخص العادي» (board + preview approved, main session for Ziad; delivered)
- Said: the habits that separate the rich from the average person, one by one
- Shown: the hook title words fly out and become the two rail headers (ثري | عادي); 12 AI miniatures act out each habit and land in their rail (6 | 6); verdict word in sand; CTA on the held last frame
- Why: the title IS the board's structure, so the sorting reads without a label; ✓ board + preview approved
- Build: two 3D rails, flights on arcs ending on the click, objects ~300 px at hero moment, captions «clean» (client r1)

### Rejected: highlight captions with a dark glow cloud + grey top shade (Client A 628, client r1, 2026-12-02)
`#rejected` · client: «شكل الكابنشز و الشادو مش حلو ممكني بقي احسن»
- Radial cloud behind the said word, blurry navy text glow, grey shade over the warm wall read muddy; use crisp short drop shadows only
