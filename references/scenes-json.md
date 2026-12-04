# scenes.json and scene_feedback.json: the scene plan inside the app

In the `plan` and `auto` workflows Claude does NOT paste the scene table into the chat. It writes `03_plan/scenes.json` (and the readable `reel_map.md`), and the app (reel page, section "المشاهد والبدايل") shows it: Ziad picks the main idea or an alternative per scene, comments, deletes, and presses "ابعت لكلود". Claude reads `scene_feedback.json`, applies everything in ONE pass, rebuilds the storyboard, and Ziad reviews the frames in the same page. The chat only carries a two-line pointer ("الخطة جاهزة في البرنامج: افتح الريل ← المشاهد والبدايل").

## scenes.json (Claude writes it, UTF-8)
```json
{
  "version": 1,
  "hook": {"pick": "the hook you chose, one line", "alts": ["alternative 1", "alternative 2"]},
  "style": {"preset": "A", "mode": "mix", "why": "one short reason (footage / content)"},
  "scenes": [
    {"id": "S1", "t": "0.0-3.2", "line": "the spoken words", "idea": "the idea you chose and how it plays (what moves)",
     "type": "kinetic | card | overlay | full | broll | ai ...", "sound": "one line",
     "in": "wipe: the map wipes in from her card", "out": "cut",
     "alts": [{"id": "B", "idea": "a real alternative"}, {"id": "C", "idea": "..."}],
     "ai": {"frame": "04_assets/refs/B01_start.png", "prompt": "Omni Flash prompt (English, motion only when a first frame is attached)",
            "settings": "9:16 · 1080p · 4 s", "save_as": "04_assets/ai_broll/B01.mp4"}}
  ]
}
```
- `id` is stable (S1, S2...). Never renumber an existing scene; new scenes get new ids, removed ones are marked `"removed": true` (not deleted) so comments still match.
- `alts`: 1-2 REAL contenders per scene (not filler). `ai` only for scenes the engine cannot make or that are generated from a video frame; cut the frame first with `scripts/frame.py`.
- Times are EDIT seconds when the rough cut exists, otherwise raw seconds; say which in the first scene's `t` note if unsure.
- `in` / `out` (patch 126): how the scene enters from the speaker and how it returns, so Ziad approves the transitions WITH the scenes (before, they were first seen in the preview). The value starts with a kind, the same words a reel.json beat takes (`reel-json.md` "Scene transitions"): in = `iris` / `wipe` / `push` / `zoom` / `flash` / `fade` / `custom` (its own motion brings it in) / `cut`; out = `iris` / `wipe` / `push` / `slide` / `zoom` / `fade` / `custom` / `cut`; an optional note after it (`"custom: she shrinks into the pin"`). A full scene (type says `full` / `full screen` / `فول`, not `not full` / `مش فول`, or `"full": true`) needs both: `gate.py` prints `! NO IN/OUT` for every full scene without them and `! IN/OUT KIND UNKNOWN` for a value that does not start with a kind (advisory, never blocks). The scene card in the app shows them as two pickers ("الدخول" / "الخروج") on a FULL scene only (a full scene without them gets an amber line; a scene over the speaker shows the plan's words read only, no pickers); Ziad's change comes back in scene_feedback.json. **One source of truth:** `build.py` copies the plan's kind onto the reel.json beat with the same `id` (exact, `S3` = `S3`) when that beat is FULL (custom `"full"` / `"solid"`, a scene beat with a background) and sets none itself (`# PLAN IN/OUT` line); on a beat over the speaker it is NOT copied (`! PLAN IN/OUT on a non-full beat ignored`: a push / zoom there would move him); a planned `cut` / `none` whose beat js still fades it in warns `PLAN SAYS CUT BUT THE JS FADES IN` and the scene before stays held under it; a beat with its own different value keeps it and warns `PLAN IN/OUT DIFFERS` (update scenes.json when the change is meant). reel.json `"plan_inout": false` turns the copy off. So give the beat of a planned scene the scene's id.

## scene_feedback.json (the app writes it)
```json
{"hook": {"choice": "pick | alt1 | alt2", "comment": ""},
 "scenes": {"S1": {"choice": "keep | B | C", "comment": "", "delete": false, "in": "iris", "out": "fade"}},
 "general": "", "sent_at": "2026-10-04T23:20:13", "handled": false}
```

## What Claude does when the line says to read the feedback
1. Read `03_plan/scene_feedback.json`. If `handled` is true and nothing changed, say so and stop.
2. Per scene: `choice` != `keep` -> that alternative becomes the main idea (the old main idea moves to `alts`); `comment` = an instruction to apply (if it is vague, apply your best reading and note the assumption in `reel_map.md`); `delete: true` -> mark `removed`; `in` / `out` present (only written when Ziad changed the picker; `""` = he cleared it) -> that kind replaces the scene's `in` / `out` (keep your note after it when it still fits) and the beat in reel.json follows. Hook and `general` the same way.
3. Apply ALL of it in one pass: update `scenes.json`, `reel_map.md`, then (if the `scenes` gate is open, or in auto mode where it is pre-approved) `build.py` + `storyboard.py` via `bg.py`.
4. Set `"handled": true` and `"handled_at"` in `scene_feedback.json`. Never delete Ziad's comments.
5. Tell Ziad in two lines: "اتنفّذت تعديلاتك، الستوري بورد جاهز في البرنامج (الريل ← الستوري بورد)". The `scenes` and `board` gates are approved by his buttons in the app (the app's `--said` is "اعتمد (Ziad, from the app)"), or in chat as before.
6. A new scenes.json written after feedback replaces the plan; the app redraws it and keeps Ziad's unsent drafts.
