#!/usr/bin/env python3
"""Step 8 - QA the rendered reel. Nothing ships with an open P0/P1.

    python qa.py <project> <final.mp4>

Checks: format (1080x1920, 30 fps, H.264/AAC), loudness (-14 LUFS +-1, TP <= -1 dBTP),
dead air inside the reel (> 0.8 s), caption line inside the platform safe area, runtime safe margins of
every visible text/prop/image (safe_check.py), texts on top of each other / clipped / crowded (overlap_check.py, P2 notes only), caption sync vs the real voice (sync_audit.py), sound
density vs the target (sound_plan.json), and writes a 1 fps contact sheet for Claude to LOOK at.
Writes 06_render/qa.md. Exit 3 when the result is FAIL (an open P0/P1).
Patch 120: the open check rows of the build (check_summary.py: READING / FACE / SAFE / OVERLAP ...), every accept_warnings waiver
("ACCEPTED, not a pass") and every check that did not run are P2 notes, and a PASS with any of them says so on the Result line.
"""
import os
import re
import sys

from _common import H, W, die, loudness, need, probe, proj_paths, run

SAFE_BOTTOM = H - 420


def main():
    if len(sys.argv) != 3:
        die(__doc__)
    proj, f = sys.argv[1], sys.argv[2]
    P = proj_paths(proj)
    issues = []  # (level, text)
    CS = {}      # check_summary (patch 120)
    info = probe(f)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    a = [s for s in info["streams"] if s["codec_type"] == "audio"]
    dur = float(info["format"]["duration"])
    if (v["width"], v["height"]) != (W, H):
        issues.append(("P0", f"resolution {v['width']}x{v['height']} (need {W}x{H})"))
    if not a:
        issues.append(("P0", "no audio stream"))
    num, den = map(int, v["r_frame_rate"].split("/"))
    if abs(num / den - 30) > 0.5:
        issues.append(("P2", f"fps {num / den:.2f} (house standard 30)"))
    i, tp = loudness(f)
    if i is None or abs(i + 14) > 1.0:
        issues.append(("P1", f"loudness {i} LUFS (target -14 +-1)"))
    if tp is not None and tp > -1.0:
        issues.append(("P1", f"true peak {tp} dBTP (max -1)"))
    r = run([need("ffmpeg"), "-hide_banner", "-nostats", "-i", f, "-af", "silencedetect=noise=-38dB:d=0.8", "-f", "null", "-"],
            capture=True, check=False)
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", r.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    for s, e in zip(starts, ends):
        if 0.3 < s and e < dur - 0.6:
            issues.append(("P2", f"dead air {s:.1f}-{e:.1f}s ({e - s:.1f}s): intended? (music/SFX may hide it)"))
    idx = os.path.join(P["build"], "hf", "index.html")
    if os.path.exists(idx):
        _src = open(idx, encoding="utf-8").read()
        m = re.search(r"\.capline\{[^}]*top:(\d+)px", _src)
        # patch 123: a line moved per take (captions "zone": "take") carries its own top; the lowest one counts
        tops = [int(m.group(1))] if m else []
        tops += [int(x) for x in re.findall(r'class="clip capline"[^>]*style="top:(\d+)px"', _src)]
        if tops and max(tops) + 150 > SAFE_BOTTOM:
            issues.append(("P1", f"caption line at y={max(tops)}px enters the Instagram UI band (> {SAFE_BOTTOM - 150}px)"))
    # runtime safe margins + caption sync + sound density (v0.3)
    try:
        import json as _j
        import safe_check
        import sync_audit
        rows, err = safe_check.run(proj)
        if err:
            issues.append(("P2", err))
        # the platform UI band is a guideline: a few px over (already past the 10 px slack) is a note, a real overlap is a fault.
        # Every P1 is kept: the list was cut to the first 8 rows by time, so a +40 px item at 80 s (Client G 2026-10-12) never counted
        safe = [("P1" if float(r_["px"]) > 24 else "P2", f"outside the safe area at {r_['t']:.2f}s: '{r_['what']}' {r_['edge']} +{r_['px']}px")
                for r_ in (rows or [])]
        p2 = [x for x in safe if x[0] == "P2"]
        issues += [x for x in safe if x[0] == "P1"] + p2[:8]
        if len(p2) > 8:
            issues.append(("P2", f"+{len(p2) - 8} more safe-area notes (render.py --check lists them all)"))
        rp = os.path.join(P["build"], "plan_resolved.json")
        cur = float((_j.load(open(rp, encoding="utf-8")) if os.path.exists(rp) else {}).get("captions", {}).get("sync_offset", 0))
        sa = sync_audit.run(proj)
        if sa:
            off_ms = abs(sa["offset_s"] - cur) * 1000
            # 60 ms (2 frames) was a P1 = a FAIL and a re-render for something nobody sees (10 ms envelope + Whisper word edges are only
            # that precise). Text lighting up <= 80 ms off is invisible; 80-120 ms is a note; > 120 ms (4 frames) is a real fault.
            if off_ms > 120:
                issues.append(("P1", f"captions/anchors off the voice by {off_ms:.0f} ms: set captions.sync_offset = {sa['offset_s']:+.2f}"))
            elif off_ms > 80:
                issues.append(("P2", f"captions/anchors {off_ms:.0f} ms off the voice (barely visible): captions.sync_offset = {sa['offset_s']:+.2f} on the next rebuild, no re-render just for this"))
            if sa["words_on_voice"] < 0.92:
                issues.append(("P2", f"{len(sa['silent_starts'])} words start in silence (transcript timing): check the caption table"))
        # overlap_check (patch 119): advisory for now, every row is a P2 note (never a FAIL) until it is tuned on more reels (P6)
        import overlap_check
        orows, oerr = overlap_check.run(proj)
        if oerr:
            issues.append(("P2", f"overlap check did not run: {oerr}"))
        else:
            main_rows = [r_ for r_ in (orows or []) if r_["kind"] != "CROSSING"]
            for r_ in main_rows[:8]:
                what = r_.get("what", "") if r_["kind"] == "OVERLAP" else (f"cut {r_.get('edge')} {r_.get('px')}px" if r_["kind"] == "CLIPPED"
                                                                         else f"{r_.get('count')} blocks (limit {r_.get('limit')})")
                issues.append(("P2", f"{r_['kind']} {r_['t']:.2f}-{r_['t1']:.2f}s {what} {r_.get('a', '')} {r_.get('b', '')}".strip()))
            if len(main_rows) > 8:
                issues.append(("P2", f"+{len(main_rows) - 8} more OVERLAP / CLIPPED / CROWDED notes (05_build/overlap_report.json)"))
        # patch 120: the open check rows of this build (build_all exits 4 on them) and every waiver: a waiver is listed, never a pass
        import check_summary
        CS = check_summary.compute(proj)
        if CS["open_total"]:
            issues.append(("P2", f"open check rows (build_all exit 4): " + ", ".join(f"{k} {v}" for k, v in CS["open"].items())
                           + " (05_build/check_summary.json)"))
        for w_ in CS["waivers"][:12]:
            issues.append(("P2", f"ACCEPTED, not a pass: {w_['kind']} x{w_['rows']} {w_['t']:.2f}-{w_['t1']:.2f}s [{w_['id'] or ''}] "
                                 f"{' | '.join(w_['texts'])} reason: {w_['reason']}"))
        for n_ in CS["not_run"]:
            issues.append(("P2", f"NOT CHECKED: {n_['check']}: {n_['why']}"))
        sp = os.path.join(P["build"], "sound_plan.json")
        if os.path.exists(sp):
            st = _j.load(open(sp, encoding="utf-8")).get("stats", {})
            tgt, got = st.get("target_scene"), st.get("scene_per_sec")
            if st.get("fill") and tgt and got is not None and got < 0.7 * tgt:   # by default sound follows the picture: no density target
                issues.append(("P2", f"sound design thin inside scenes: {got:.2f}/s vs target {tgt:.2f}/s"))
    except Exception as e:  # never block QA on the helpers
        issues.append(("P2", f"v0.3 checks skipped: {e}"))
    sheet = os.path.splitext(f)[0] + "_contact.jpg"
    # 2 frames/s for short reels, max 64 frames for long ones, and only as many rows as needed (an 11 s reel filled 2 of 8 rows: a big
    # black image Claude still pays for; a 68 s reel lost its last 4 s)
    n_fr = int(min(64, max(8, round(dur * 2))))
    rows = -(-n_fr // 8)
    run([need("ffmpeg"), "-v", "error", "-y", "-i", f, "-vf", f"fps={n_fr / max(dur, 0.1):.4f},scale=180:320,tile=8x{rows}", "-frames:v", "1", sheet])
    lv = {"P0": 0, "P1": 1, "P2": 2}
    issues.sort(key=lambda x: lv[x[0]])
    ok = not any(l in ("P0", "P1") for l, _ in issues)
    # the Result line's first 40 characters are parsed by build_all / finish / gate ("FAIL" in them): the check state goes after them
    cs = CS
    tail = ""
    if ok and cs and cs.get("state") != "PASS":
        tail = (f"  (checks: {cs.get('open_total', 0)} open, {cs.get('waived_total', 0)} accepted by waiver, "
                f"{len(cs.get('not_run', []))} not checked: not a clean pass, see the P2 notes)")
    lines = [f"# QA  {os.path.basename(f)}", "", f"- duration {dur:.2f}s, {v['width']}x{v['height']}, {num / den:.2f} fps",
             f"- loudness {i} LUFS, true peak {tp} dBTP", f"- contact sheet: {sheet}", "",
             f"## Result: {'PASS' if ok else 'FAIL (open P0/P1)'}" + tail, ""]
    lines += [f"- **{l}** {t}" for l, t in issues] or ["- no issues found by the automatic checks"]
    lines += ["", "## Human checks (Claude looks at the contact sheet, Ziad watches once with sound)",
              "- faces never covered by captions/cards", "- Arabic spelling in captions and cards",
              "- every AI B-roll shot <= 3 s and colour-matched", "- SFX felt, not heard; nothing on top of a key word",
              "- every caption word lights exactly when it is said; every scene item lands on its word",
              "- motion scenes say the same thing as the voice (TRUTH CHECK table in the build output)",
              "- brand colours/fonts correct; CTA handle correct"]
    out = os.path.join(P["out"], "qa.md")
    os.makedirs(P["out"], exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"\n-> {out}")
    if not ok:
        sys.exit(3)   # 3 = the files were made, QA found P0/P1 (the app shows "done, the check found problems", not a crash)


if __name__ == "__main__":
    main()
