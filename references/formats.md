# Reel formats: one playbook per kind of talk (2026-11-02)

Ziad: «ريلز ابو بكر طلع حلوه جدا، اي ريل بعملها تانية بتطلع وحشة». The diagnosis: the skill's taste, idea bank and style A were
built on Abu Bakr's reels, and his talk is the one kind the number-card engine fits (prices, %, payment plans, maps, the client's real
photos). Client E (a podcast story), Client H (a handheld vox-pop in a mall) and Client G (abstract advice) were planned the same way and
came out as text cards and built scenes on an empty stage. So: **decide the format first, then plan with its playbook.**

**How:** `gate.py` prints `REEL FORMAT` at the ideas stage. Run `python $S/scripts/reel_format.py $P` (numbers / narrative /
questions per 100 words, face size and movement, material count), LOOK at `02_analysis/sheet_raw.jpg`, then
`reel_format.py $P --set <format> --why "<what you saw>"` (`--second <format>` when one section is another kind, e.g. a story with one
price comparison) BEFORE the first scene idea. Write the format in the first line of `reel_map.md`. Ziad's `vision.md` and the
client's approved look still win; the pace (calm / balanced / motion) still sets how MUCH motion. The format decides what KIND.

| Format | Signals | What carries the reel | Scenes are made of |
|---|---|---|---|
| `data` | numbers >= 8 / 100 words, one seated speaker | the numbers, shown | built visuals on real material |
| `story` | narrative words >= 4 / 100 (كنت، قالي، حسبت، مرة...) | his face, timing and the edit | real photos / clips of who and where; typography on him |
| `street` | small face (< 0.2 of the height) that moves; many questions | the place and the people | things ON the footage: freeze, pin, cut-out |
| `talk` | none of the above (advice, opinion, review, pitch) | the claim and its proof | material asked for first; typography; the viewer's world |

Full-motion reels (`meta.json` kind vo / ai / music) have no format: `modes-and-styles.md`.

## data (Abu Bakr: metro P1, IMG_6374, IMG_6862; the benchmark)
- **Hook:** the number or the promise in the first second (390,000 on a real apartment photo).
- **Scenes:** every number said is visualised; two numbers are always a comparison (bars, tubes, a table). Full scenes about half the
  runtime, each built on REAL material: the client's photos and recordings, a desaturated satellite map with the project pinned, the
  floor plan, the payment plan as a building that fills. Speaker card over full scenes while he talks (client rule).
- **Ask before the plan:** project photos (no people), floor plans, the payment plan, location coordinates, renders. No pictures = say
  so in `questions.json`, the scenes will be thinner.
- **Fails when:** a number is plain text on a dark frame, two numbers are not compared, a stock icon is the hero.

## story (Client E Trial 2026-11-02: what Ziad kept and what he threw out)
- **Hook:** the twist or the punchline itself, cold open (Client E v2: «الستوديو عندي في البدروم» first, the end loops back to it). Never
  a title card that explains the story.
- **The speaker carries it:** he is on screen 70-85% of the time. The edit does the work: jump cuts that keep the rhythm of his telling,
  the beat of silence BEFORE a punchline kept (never cut every pause), a hold on his reaction, a punch-in on the turn of the story
  (at most ~4 a minute in calm / balanced, ~6 in motion: eight read as an AI tell; `"steady_punch": true` = a slow 0.6 s push held to the next cut, patch 134), a two-camera feel (wide / close alternating) instead of zoom pumping.
- **Scenes, in this order of preference:**
  1. **Real material of what is named:** the person (S5: Ziad asked for a real photo of the minister in a good card instead of typography only), the episode
     thumbnail, the place, a news headline. Ask the client for them, or find them (public photos, the episode on YouTube).
  2. **Typography on him for the punchlines:** the big word flips in place on his chest, the wrong guess dims
     and steps back, then the right one swaps in («وكيل الوزارة» -> «الوزير بنفسه»; no strike line over a word: ziad-rules 7). S8, after three rejected scenes: «خليه من غير مشهد لعب تيكست بس».
  3. **At most one or two full scenes**, only when the scene is a PICTURE of a story beat (the phone call that came, the room), never
     a metaphor.
- **Rejected on Client E (do not repeat):** an incoming-call screen drawn in motion (AI look), card + stamp + check chips («cheap»), an
  elevator metaphor, two photo cards side by side (reads as a slide), a black stage closing to a window around him.
- **Captions:** the punchline word is the accent; on a white thobe / light shirt the pill is dark (Client E: the glass pill vanished).
- **Sound:** SFX light, one hit on the punchline, silence before it; music only if Ziad asks.
- **Fails when:** the reel becomes cards about the story instead of him telling it; a scene covers his best reaction.

## street (Client H Trial 2026-11-02: «الفيديو كله وحش», then «زحمة ونص فوق الوش، الكابشن، الفكرة والترتيب»)
- **Hook:** the promise of the list or the funniest answer, with the place visible (the store sign, the crowd).
- **Structure:** a list talk («5 معلومات») gets a numbered spine: a counter that ticks 1/5, 2/5... in ONE fixed slot, so the viewer
  always knows where he is. Questions and answers read as a quiz (the question, a beat, the answer).
- **Text:** never on ANY face (the host, the guest, people behind). One text slot at the bottom (a card replaces the caption there, not
  both), big things only ABOVE the heads. No `behind: true` text on handheld footage with several people (Client H board: FACE x4, the
  cut-out cannot follow).
- **Scenes live on the footage:** a freeze on the answer + a cut-out of the person, a pin on the real store / product in the frame,
  a label that tracks the object, a zoom into the shelf. **No flat full-screen colour cards** (Client H's pink globe and «2017» read as
  slides): a number that needs a stage gets the place blurred or frozen behind it.
- **Edit:** cut dead air hard (Client H had a 13 s gap), keep reactions, short takes. Captions styled per speaker (host / guest).
- **Ask before the plan:** close-ups of the product, the logo, the outside of the place, the names of the people asked.
- **Fails when:** the frame is crowded (text + card + caption + the crowd), a face is covered, the energy of the place is replaced by a
  stage.

## talk (Client G, Locanda CUTS, فاطمة IMG_1515: advice, opinion, a review, a pitch)
- **Ask for material FIRST** (`intake_check.py` prints `material` / `abstract`): the client's screens, the product in hand, before /
  after, real results. A review (فاطمة: hair care) = the product itself is the hero: a freeze on it in her hand + a clean cut-out
  packshot, the texture, the result.
- **Hook:** the strongest claim or the viewer's pain as a question, said by him, in the first second.
- **Scenes:** typography as the image (the word does what it means), the viewer's own world (the app, the comment, the receipt), a
  physical demonstration, the speaker big inside a scene (`creative-room.md` "Beyond the literal icon"). Never a spoken noun as its icon.
- **Fails when:** stock icons on an empty navy frame (Client G 2026-10-12), the same card move for every point.

## Every format: the board is never shown with open warnings
Client H's board went to Ziad with FACE x4, 14 READING TIME, a clipped hook and captions on top of each other: he saw the mistakes before
the ideas. Before sending a storyboard: zero open `FACE`, `READING TIME`, `SAFE`, `OVERLAP`, `CLIPPED` and `CROWDED` rows (build_all exits 4 while one is open, patch 120);
a row left on purpose goes in reel.json `accept_warnings` with its reason, and Ziad sees it listed on the board (never a pass).
