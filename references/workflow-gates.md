# Workflow gates: templates

## brief.md (Intake)
```
# Brief: <client> / <reel name>
- Goal (one sentence): e.g. more DMs for the Ramadan offer
- Platform: Instagram Reels / TikTok / Shorts        - Target length: 30-45 s
- CTA: follow / DM / call / link                       - Deadline:
- Must-say lines / must-show items:
- Client kit: C:\Locanda\Clients\<client>\brand.json  (exists? y/n)
- Reference reels (if any):
- Notes from the client:
```

## vision.md (Intake step 0: Ziad's own words, before any idea; references/frameio.md)
```
# Vision: <client> / <reel>      (from Ziad, <date>; copied verbatim, one request per line)
- <request 1, his words>
- <how he imagines the opening / a moment / the mood>
- never: <...>
- Frame.io: <link or "مفيش">
```
Every line is binding: reel_map.md column `Vision` = the line(s) a moment serves; a request not used gets one line why.

## direction.md (`scenes` gate: Ziad picks the hook and confirms the style)
```
# Creative direction
## Hooks (first 1.5 s)
| # | Said | Shown | Written on screen | Why it stops the scroll |
|---|------|-------|-------------------|-------------------------|
| 1 | ...  | ...   | ...               | ...                     |
| 2 |      |       |                   |                         |
| 3 |      |       |                   |                         |
## Style: A / B / C / D, and why (speaker energy + goal)
## Structure
| Section | Seconds | Purpose |
## Length: xx s     ## New move for this reel: ...
## Risks: e.g. weak take for sentence 4, no B-roll for the factory part
```

## treatment.md (`treatment` gate: approve before the build)
```
# Treatment: <reel>   (edit seconds, after cut.py)
| Time | Line (spoken) | Anchor words | A-roll / speaker (cut, zoom, window) | B-roll (real / AI ID) | Text / motion scene | Sound |
|------|---------------|--------------|--------------------------------------|-----------------------|---------------------|-------|
| 0.0  | ...           | @إعلان @فاشل | snap 1.1 on seam                     | —                     | title hook          | impact + sub |
...
## Reel mode: talk | mix | motion   ## Sound: density rich/normal/minimal, bed, music mood
## AI B-roll list -> flow_prompts.md (IDs, durations)
## Music mood: ...   ## CTA: ...
```

## Choosing takes (from the take table)
Adapted from mariagorskikh/talking-head-reel via kurbaitaev/ghost-editor (MIT).
1. Reconstruct the script from the fullest take and number its sentences.
2. Tag every line of `transcript.txt` with its sentence number, or `x` for restarts, mutters and abandoned starts. Watch for `*` markers.
   In Egyptian, bare "تاني" often means "second", not "again".
3. For each sentence pick the take that is:
   - fluent and complete
   - later rather than earlier (people warm up)
   - kept whole when several sentences come in one breath: one cut is better than four
4. Cut points use WORD times: `a` = first word − 0.10…0.15 s, and `b` = last word + 0.20…0.30 s, never past the next word.
5. Pauses under 0.5 s stay, because they are the speaker's rhythm. Pauses over 1 s get cut, and the snap zoom hides the cut.
6. A line the speaker never said never appears. If the script had one, say so in the handover.
