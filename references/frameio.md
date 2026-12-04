# Frame.io: the client's old review notes + Ziad's vision before work

Ziad 2026-10-18: "احط لينك فريم io كريفرنس ... ياخد التعديلات من الفيديوهات للعملاء وينفذها" and "ابعتله طلباتي كلها قبل ما يبدا
يشتغل او اقول مخيلتي في الفيديو ومونتاجه". Two inputs, both read BEFORE the first idea:

1. **Vision** (`03_plan/vision.md`): what Ziad wants in THIS video.
2. **Frame.io notes** (`<client>/_learn/frameio/`): what the client asked to change on EARLIER videos. Apply them from the first cut,
   so the same notes never come back.

## 1. Vision (every reel)
- Ziad's first message ("طلباتي: ...", "متخيل الفيديو كدا ...", a voice note written out) is copied into `03_plan/vision.md` in his own
  words, one line per request (template: `references/workflow-gates.md`). Do not rewrite it into your words, do not drop a line.
- No vision yet: `gate.py` / `intake_check.py` print `[vision]` in ASK ZIAD FIRST. Ask ONE question before any idea: his requests,
  how he imagines the video and its edit, must / never, and a Frame.io link if the client has old reviews. "مفيش" = write `- مفيش طلبات`
  and go on.
- Binding: `gate.py` prints ZIAD'S VISION in every Chat 1 status. Every line lands in the plan: `reel_map.md` gets a column `Vision`
  (the line number it serves) or one line saying why a request was not used (it fights a client rule, no material ...). A request beats
  your taste, never a Client rule (say the conflict in one line and ask).
- Chat 2 / Chat 3 copy the vision lines into `NEXT_CHAT.md` / `FIX_CHAT.md`; preflight checks each line against the build.

## 2. Frame.io notes (per client, read once per link)
Frame.io V4 (next.frame.io) has no login-free link reading. Three ways; try C first when it is set up:

**C. Official API (first choice once set up).** Ziad pastes a project / folder / video link from next.frame.io.
1. `python $S/scripts/frameio_notes.py status`: "logged in" (or legacy token) = go on. "not logged in" / config missing = Ziad has not
   set it up: offer the setup guide `_setup/اقرأني - فريم io API.md` once, and read this link with A meanwhile.
2. `python $S/scripts/frameio_notes.py pull <client|$P> "<url>" --note "<what it is>"`. It reads every file under the link (folders
   recursively, every version of a version stack as "i of n"), every comment with timecode, author, replies and done, writes
   `<client>/_learn/frameio/raw_api_<date>.json`, marks the link read and runs `add` (same records, so `report` / `done` as below).
   Read-only GET calls; ~1 call per file and folder at <= 90 calls a minute (a 30-file project takes about a minute).
   Share links (`f.io/...`, `next.frame.io/share/...`) work too when Ziad's account owns the share's project: they are turned
   into the project links of the shared files first.
3. Exit 3 = it could not (a share from another team, not logged in, no access, Frame.io changed): the message says why;
   go on with A. Never ask Ziad for his password or client secret, never print or open `%USERPROFILE%\.locanda\frameio\`.
- Setup (Ziad, once): Adobe Developer Console project + Frame.io API + User Authentication "OAuth Web App", redirect URI
  `https://localhost:8765/frameio/callback`; `frameio_notes.py setup` writes the private config `%USERPROFILE%\.locanda\frameio\config.json` (not AppData: Claude Desktop is an MSIX app and Windows virtualizes AppData writes of anything started from it; an empty copy there hid the real config on 2026-10-18)
  (he pastes client id + secret); `frameio_notes.py login` opens Adobe's sign-in, he clicks Allow, copies the localhost address
  (the page "can't be reached": expected) back into the prompt, or Claude runs `login --url "<address>"` if he pastes it in chat.
  Tokens are cached there (token.json, refreshed by itself). Accounts not on the Adobe Admin Console may use a legacy developer token
  (`legacy_token` in the same file). Full Arabic steps + troubleshooting: `_setup/اقرأني - فريم io API.md`.
- Code: `scripts/frameio_api.py` (auth, URL -> project / folder / file, walk, comments). Docs used: next.developer.frame.io
  (V4 API reference: accounts, projects/show, folders/show + children, version_stacks/show + children, files/show,
  files/{id}/comments `include=owner,replies` `timestamp_as_timecode=true`), developer.adobe.com IMS (authorize/v2, token/v3).

**A. Claude reads the link in the browser (when C is not set up or failed).** Ziad pastes a project / folder / file link.
1. `python $S/scripts/frameio_notes.py link <client|$P> "<url>" --note "<what it is>"` (remembered; gate.py reminds until read).
2. Open the link in the in-app browser (`mcp__Claude_Browser__navigate`). Login page = ask Ziad to sign in there himself (never type a
   password). Then read only; never comment, resolve, move or download.
3. The pane is often hidden and Frame.io draws nothing while hidden: take a tiny screenshot (`scale 0.1`) before each step.
4. Folders: the grid cards are `[data-testid="asset-panel-grid-asset-card"]`, the name is in `aria-label="Select asset <name>"`, a
   folder card says "N Items". Open a card with a double click (or dispatch mousedown/mouseup/click/dblclick on it).
5. In the player (`/view/<id>`): run `scripts/frameio_extract.js` with the javascript tool (paste the file's body). It returns
   `{asset, version, folder_path, url, comments:[{n, author, tc, text, replies, done}]}` and adds comments the virtual list did not draw
   from the timeline markers (`tc ""`). Next version / file in the folder: `a[aria-label="Next asset"]` until "N of N".
6. Back to a folder without a reload: `next.router.push('<folder path>')` (a full navigate drops everything collected in the page).
7. Keep the results in a page array, then return them once as JSON, write it to `<client>/_learn/frameio/raw_<date>.json` and run
   `frameio_notes.py add <client> <that file>`; when the whole link is read: `frameio_notes.py link <client> "<url>" --read`.

**B. Ziad exports.** In the player: comments panel `⋯` -> Export Comments -> Comma Separated (CSV) or Plain Text (TXT), per file.
He drops the files in `<client>/frameio/`; `frameio_notes.py add <client> <files>`.

## 3. Turn notes into the client's taste
`python $S/scripts/frameio_notes.py report <client>` groups the new comments by kind (captions, cut, music, sound, motion, color, brand,
footage, approval, other) and marks a kind asked on 2+ videos as REPEATED = a client rule. Then write into the client's `notes.md`:
- **Client rules**: repeated asks and anything said as a rule ("الموسيقى ... غيروها" on two videos = music rule). One short line each,
  with the video names: `- (Frame.io: 4, 7) music: serious / warm, never playful-cheap`.
- **Captions / language**: how this client writes its dialect. A comment that is ONLY a word with `*` / `**` / `***` ("منكون***")
  = "the caption is wrong here, write it exactly like this": collect them into a spelling list in notes.md (`## Caption spelling`)
  and read it before every caption pass. Words said in another language (Hebrew, English) are written in that language and script.
- **Likes**: approvals ("هذا الفيديو ممتاز", 👍) with what that version did.
- **Rejects**: what they asked to remove.
Skip one-off notes tied to one moment of an old video unless they show a habit. Then `frameio_notes.py done <client>`.
A note answered by the team ("مش مقشوطة هي قالتها كدا") is not a rule: read the replies.

## 3b. The videos the client liked = the client's references (and its identity when there is no brand file)
`frameio_notes.py refs <client> <url> [--max 6]` (app: Frame.io tab, "اسحب الكومنتات + الفيديوهات اللي عجبت العميل") = pull +
group the versions of each video (folder + name stem: "client-b 2 v4" = "client-b 2_1" = "client-b 2") + pick ONE version per video:
an approval comment on it (short "ممتاز" / 👍) > a file named "بعد التعديل" / final > the newest version after the client's notes >
the newest. The picks are downloaded (small "efficient" copies) into `<client>/refs/` as `FIO <video> - <file>.mp4` and
`refs/_frameio/picked.md` lists each pick, why, and the edits the client asked for on its earlier versions. The app then runs the
reference study (`refs/_study/`). In the client refs study (SKILL.md "Client references") read `picked.md` together with the sheets:
the liked version is the look to keep (Refs use), the edits are what the client fixed: they also become Client rules (section 3).
**Identity from the videos** (no brand file, or Ziad asks): `identity_from_refs.py <client>` (app: Identity tab, "استخرج من
الريفرنسات") writes `refs/_identity/` (palette.jpg, shared_static.jpg = what every reel carries, `<video>_frames.jpg`, `_static.jpg`,
IDENTITY_FROM_REFS.md). LOOK at them, propose colours / fonts (closest Google font) / caption look / corners / logo (crop with
`--logo <video> --at <s> --box x,y,w,h`) / handle / tone as questions.json items, back up client.json in `_history/`, write it only
after Ziad answers. Fonts and the real logo file the videos cannot give: ask for them.

## 4. Apply
Client rules from Frame.io are binding like any Client rule (gate.py prints notes.md via the usual memory step). The caption spelling
list is checked in the caption pass and in preflight. In the Handover say in one line which old Frame.io notes this reel already
respected ("Frame.io: 6 rules applied").

## Example (Client B / Agency Q, September 2026: 54 comments, 16 videos)
- 39 caption notes: Levantine 1st-person plural "من + verb" (منكون، منحكي، منبلش، منخطط، منراجع) not Egyptian "بنـ"; Hebrew terms in
  Hebrew (ליווי מנטלי، חשיפה، מדעי התנהגות); English in English (anti); grammar (تُطوِّر, أكثر فاعلية).
- Music "تافهة ومش ملائمة" (2 videos) -> serious bed. Sound at the end must match the picture.
- "الفيديو ناشف" -> more zoom in / out with whoosh SFX (2 videos).
- The speaker moves her legs: punch in so the feet stay out, captions lower (2 notes).
- Cut the "اييي" fillers; long phrases are cut shorter.
