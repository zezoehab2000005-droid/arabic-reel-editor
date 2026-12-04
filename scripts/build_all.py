#!/usr/bin/env python3
"""Step 5/6 in one command: cut (only when the takes changed) -> build -> render --check -> render --preview.
The previous preview is kept in 06_render/versions/ (the app compares versions).

    python build_all.py <reel> [--verbose] [--no-preview] [--review]

Claude runs it through bg.py in the background and reads ONE report (every table of every step, minus noise).
It stops at the first failing step. --review also runs review.py (evidence for the critic, step 5b).
Exit 3 = the preview was rendered but its QA (06_render/qa.md) FAILED: fix the P0/P1 first, that preview is not for Ziad.
Exit 4 = everything was made, but check rows are OPEN (READING / FACE / SAFE > 24 px / OVERLAP / CLIPPED / CROWDED; patch 120,
check_summary.py, 05_build/check_summary.json): fix them all in ONE pass and run again (ONE automatic fix pass, patch 124, then Ziad sees the rows
listed). Exit 3 wins over 4. A row meant by design: reel.json accept_warnings (listed to Ziad, never a pass). REEL_CHECKS=advisory = old exit 0.
Gates still apply: build needs 'scenes', check/preview need 'board' + 'treatment'.
The board also runs contrast_check.py (patch 132, advisory, REEL_CONTRAST=0 skips it): text that does not stand out from the
footage behind it, listed on the storyboard; never an exit 4.
Text behind the speaker (patch 128): the board shows it behind him from still mattes (build.py, 3 frames a beat); after the board
gate the check / critic / preview path runs cutout.py by itself for any behind beat without a fresh cut-out and builds again.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

from _common import SKILL_DIR, load, proj_paths
from locanda import find

HERE = os.path.join(SKILL_DIR, "scripts")


def run(name, args):
    t0 = time.time()
    print(f"\n######## {name}", flush=True)
    code = subprocess.call([sys.executable, os.path.join(HERE, args[0]), *args[1:]])
    print(f"######## {name}: exit {code} in {time.time() - t0:.0f}s", flush=True)
    if code:
        sys.exit(f"STOPPED at {name} (exit {code}): fix it, then run build_all.py again")


def archive_preview(P):
    """Keep the previous preview as 06_render/versions/<time>_preview.mp4 so the app can compare versions."""
    if not os.path.isdir(P["out"]):
        return
    for f in os.listdir(P["out"]):
        if f.endswith("_preview.mp4"):
            src = os.path.join(P["out"], f)
            vd = os.path.join(P["out"], "versions")
            os.makedirs(vd, exist_ok=True)
            shutil.copy2(src, os.path.join(vd, time.strftime("%Y%m%d-%H%M", time.localtime(os.path.getmtime(src))) + "_preview.mp4"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("reel")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--no-preview", action="store_true")
    ap.add_argument("--review", action="store_true")
    ap.add_argument("--critic", action="store_true", help="build + check + an internal draft + review.py evidence, NO preview: the critic runs before Ziad sees anything")
    ap.add_argument("--board", action="store_true", help="build + storyboard + the board checks (reading, face, size, safe, overlap, prompts; before the board gate: no render check, no preview)")
    a = ap.parse_args()
    p = find(a.reel)
    P = proj_paths(p)
    rj = load(os.path.join(P["plan"], "reel.json"))
    mt = lambda f: int(os.path.getmtime(f)) if os.path.exists(f) else 0    # noqa: E731
    # the cut depends on the takes AND on the analysis it cuts (a re-prep / re-transcribe left a stale talk_cut.mp4) AND the cut options
    takes = json.dumps([rj.get("takes"), rj.get("cut"), mt(os.path.join(P["analysis"], "talk.mp4")), mt(os.path.join(P["analysis"], "words.json"))],
                       sort_keys=True)
    h = hashlib.md5(takes.encode()).hexdigest()
    stamp = os.path.join(P["build"], ".takes_hash")
    old = open(stamp).read().strip() if os.path.exists(stamp) else ""
    if h != old or not os.path.exists(os.path.join(P["build"], "talk_cut.mp4")):
        run("cut", ["cut.py", p])
        os.makedirs(P["build"], exist_ok=True)
        with open(stamp, "w") as f:
            f.write(h)
    else:
        print("cut: takes unchanged, talk_cut.mp4 reused")
    # colour check FIRST: a re-tag makes talk_cut.mp4 newer than talk_graded.mp4, and the grade below must see that (else an ungraded preview)
    run("color check", ["color_check.py", p, "--fix"])     # SDR pixels with HDR tags are re-tagged (seconds); HDR pixels stop here
    # patch 150: reel.json "hires": the hi-res twin of the cut (02_analysis/talk_hi.mp4 -> 05_build/talk_cut_hi.mp4) when it is
    # missing or older than the cut (cut.py writes it with the cut; this covers "hires" switched on later / a re-tagged cut)
    import cut as cut_mod
    thi, chi = os.path.join(P["analysis"], "talk_hi.mp4"), os.path.join(P["build"], "talk_cut_hi.mp4")
    hires = cut_mod.wants_hires(P, rj) and os.path.exists(thi)
    if hires and (not os.path.exists(chi) or os.path.getmtime(chi) < os.path.getmtime(os.path.join(P["build"], "talk_cut.mp4"))):
        run("cut (hi-res)", ["cut.py", p, "--hires-only"])
    # colour grade: re-apply only when the grade or the cut changed; an empty grade removes talk_graded.mp4
    from grade import active, read_grade
    g = read_grade(P)
    gsig = json.dumps(g, sort_keys=True)
    gstamp = os.path.join(P["build"], ".grade_hash")
    tg, tc = os.path.join(P["build"], "talk_graded.mp4"), os.path.join(P["build"], "talk_cut.mp4")
    gold = open(gstamp).read() if os.path.exists(gstamp) else ""
    ghi = os.path.join(P["build"], "talk_graded_hi.mp4")
    hi_due = hires and os.path.exists(chi) and (not os.path.exists(ghi) or os.path.getmtime(ghi) < os.path.getmtime(chi))   # patch 150
    if active(g) and (not os.path.exists(tg) or os.path.getmtime(tg) < os.path.getmtime(tc) or gold != gsig or hi_due):
        run("grade", ["grade.py", p, "--apply"])
        with open(gstamp, "w") as f:
            f.write(gsig)
    elif not active(g) and os.path.exists(tg):
        os.remove(tg)
        print("grade: empty, talk_graded.mp4 removed")
    run("build", ["build.py", p] + (["--verbose"] if a.verbose else []))
    if a.board:
        run("storyboard", ["storyboard.py", p])
        run("reading time", ["read_check.py", p])
        run("face", ["face_check.py", p])   # Ziad: "no time to read the words": fix it before he sees the board
        run("size", ["size_check.py", p])   # Client G 2026-10-12: moments of small pills / icons only, glued caption words
        run("safe", ["safe_check.py", p])   # patch 119: the board was shown without the safe-area check (it ran only from --check on)
        run("overlap", ["overlap_check.py", p])   # patch 119: texts on top of each other, clipped text, crowded moments (advisory)
        if os.environ.get("REEL_DIP", "1") != "0":   # patch 125: fades through black / a grow on black / a dark end (advisory, ~1 min)
            run("luma dips", ["dip_check.py", p])
        if os.environ.get("REEL_MOTION", "1") != "0":   # patch 130: jumps, bouncy text, one-frame exits, the speaker layer at rest, black edges, judder (advisory)
            run("motion", ["motion_check.py", p])
        if os.environ.get("REEL_CONTRAST", "1") != "0":   # patch 132: text that does not stand out from what is behind it (advisory, ~2-4 min)
            run("contrast", ["contrast_check.py", p])
        if rj.get("board_clips", True) is not False and os.environ.get("REEL_BOARD_CLIPS", "1") != "0":   # patch 126, ON by default since 134 (Ziad): ~1.2 s clip per scene boundary
            run("board clips", ["storyboard.py", p, "--clips-only"])
        # AI prompts (nano-banana-prompts.md / omni-flash-prompts.md): reported, never blocks the board
        subprocess.call([sys.executable, os.path.join(HERE, "prompt_check.py"), p])
        S = checks_verdict(P, "board", board=True)
        print("\nbuild_all: build + storyboard OK (the board gate comes next)")
        checks_exit(P, S, "board", "build_all.py --board (in the app: app_job.py storyboard)")
        return
    ensure_cutout(P, p, a.verbose)   # patch 128: behind text needs the full speaker cut-out before the check / critic / preview
    dip_later = not a.no_preview and not a.critic     # patch 184: the luma-dip check runs on the preview video (seconds), not here
    if dip_later:
        os.environ["REEL_DIP_AFTER_PREVIEW"] = "1"
    run("check", ["render.py", p, "--check"])
    os.environ.pop("REEL_DIP_AFTER_PREVIEW", None)
    if a.critic:
        run("draft", ["render.py", p, "--draft"])
        run("review", ["review.py", p, "--round", "1", "--video", os.path.join(P["build"], "review_draft.mp4")])
        S = checks_verdict(P, "critic", brief=True)      # render.py --check just printed the table
        print("\nbuild_all: evidence ready for the ONE critic round (06_render/review/r1). Fix everything it finds, then the preview.")
        checks_exit(P, S, "critic", "the critic fixes (fix these rows in the same pass as the critic's notes), then the preview")
        return
    if not a.no_preview:
        archive_preview(P)
        run("preview", ["render.py", p, "--preview"])
        if dip_later:
            pv = [os.path.join(P["out"], f) for f in os.listdir(P["out"]) if f.endswith("_preview.mp4")] if os.path.isdir(P["out"]) else []
            if pv:
                run("luma dips", ["dip_check.py", p, "--video", max(pv, key=os.path.getmtime)])
    if a.review:
        run("review", ["review.py", p, "--round", "1"])
    if not a.no_preview:
        qa_verdict(P)
    S = checks_verdict(P, "build", brief=a.no_preview)   # after a preview, qa.py re-ran safe + overlap: the full table again
    if not a.no_preview:
        carry_rows(P, S)   # patch 135 (Ziad): the preview is made ONCE; its open rows wait for his notes, no rebuild now
    checks_exit(P, S, "build", "build_all.py (in the app: app_job.py build)", preview=not a.no_preview)
    print("\nbuild_all: ALL STEPS OK")


def ensure_cutout(P, p, verbose):
    """Patch 128 (review 2026-11-04, finding 6): after the board gate, a behind beat without its full speaker cut-out gets it here
    (cutout.py, only those windows, cached by cut_bNN.sig), then the page is built again with it. The board itself only needs the
    still mattes build.py makes. render.py refuses a preview / final while one is missing, so this is the one-command way there."""
    import cutout
    pend = cutout.pending(P)
    if not pend:
        return
    from gate import state
    if os.environ.get("REEL_GATES", "").lower() != "off" and not {"board", "treatment"} <= set(state(P)):
        print(f"cut-out: not made yet ({cutout.pending_text(pend)}): the board / treatment gate comes first (render.py stops there)")
        return
    print(f"\ncut-out (patch 128): {cutout.pending_text(pend)}", flush=True)
    if any(w != "rebuild" for *_, w in pend):
        run("cut-out", ["cutout.py", p])
    run("build (with the cut-out)", ["build.py", p] + (["--verbose"] if verbose else []))


def checks_verdict(P, mode, board=False, brief=False):
    """Patch 120: one verdict from the check reports of THIS build (check_summary.py), printed as one table; on the board it is also
    written into storyboard.html (Ziad sees the open rows and every accept_warnings waiver with its reason)."""
    import check_summary
    print("\n# CHECKS VERDICT (patch 120: READING / FACE / SAFE / OVERLAP rows of this build)", flush=True)
    S = check_summary.compute(P["root"])
    lines = check_summary.report(S)
    print("\n".join(lines[:1] if brief else lines))
    if board:
        check_summary.inject_board(P, S)
    return S


def carry_rows(P, S):
    """Patch 135 (Ziad 2026-11-05: «البرفيو يتعمل مرة ... لما اعدل هو بقي يعمل تعديلاتي مع الفحص»): the open check rows of a
    preview go into 03_plan/edits.md as a marked block, so the next round fixes them TOGETHER with Ziad's notes; no rebuild before he
    sees the preview. A clean preview removes the block."""
    import re
    em = os.path.join(P["plan"], "edits.md")
    try:
        old = open(em, encoding="utf-8").read() if os.path.exists(em) else ""
    except OSError:
        return
    new = re.sub(r"\n?<!-- carry -->.*?<!-- /carry -->\n?", "\n", old, flags=re.S).rstrip()
    if S.get("open_total"):
        rows = [f"- {r.get('kind', '')} {float(r.get('t') or 0):.2f}s {str(r.get('text', ''))[:80]}" for r in (S.get("rows") or [])[:40]]
        block = (["<!-- carry -->",
                  f"## Check rows of the last preview: fix them WITH Ziad's next notes, same pass (patch 135, {time.strftime('%Y-%m-%d %H:%M')})",
                  f"{S['open_total']} open ({', '.join(f'{k} {v}' for k, v in S['open'].items())}); full list: 05_build/check_summary.json"]
                 + rows + ["<!-- /carry -->"])
        new = ((new + "\n\n") if new else "# Edits\n\n") + "\n".join(block)
    if new.strip() != old.strip():
        with open(em, "w", encoding="utf-8") as f:
            f.write(new + "\n")


def checks_exit(P, S, mode, rerun, preview=False):
    """preview=True (patch 135): a preview was rendered: no fix pass now, the rows wait in edits.md for Ziad's notes."""
    import check_summary
    if preview:
        if S["open_total"]:
            print(f"\nbuild_all: PREVIEW DONE with {S['open_total']} open check row(s) "
                  f"({', '.join(f'{k} {v}' for k, v in S['open'].items())}). Do NOT rebuild now (Ziad: the preview is made once). "
                  "Send Ziad the preview and name these rows to him in one or two lines; they wait in 03_plan/edits.md (carry block) "
                  "and are fixed in the SAME pass as his notes.")
            if not check_summary.advisory():
                sys.exit(4)
        return
    return _checks_exit(P, S, mode, rerun)


def _checks_exit(P, S, mode, rerun):
    """Exit 4 on open rows (the app shows it amber like exit 3); the fix-pass count is capped at check_summary.CAP."""
    import check_summary
    n = check_summary.rounds(P, mode, S)
    if not S["open_total"]:
        return
    print("\n" + check_summary.advice(S, n, rerun))
    if check_summary.advisory():
        print("(REEL_CHECKS=advisory: exit 0 as before patch 120)")
        return
    sys.exit(4)   # 4 = the files were made, open check rows (the app shows "done, the checks found problems", amber, like 3)


def qa_verdict(P):
    """render.py --preview ends with qa.py, which only WROTE its result: Client G 2026-10-12 got 'Result: FAIL' in qa.md and
    'ALL STEPS OK' here, and that preview went to Ziad. Same rule as finish.py: an open P0/P1 = exit 3 (the app shows
    'done, the check found problems'), never OK."""
    qa = os.path.join(P["out"], "qa.md")
    prev = [os.path.join(P["out"], f) for f in os.listdir(P["out"]) if f.endswith("_preview.mp4")] if os.path.isdir(P["out"]) else []
    newest = max([os.path.getmtime(f) for f in prev] or [0])
    if not os.path.exists(qa) or os.path.getmtime(qa) < newest - 5:
        sys.exit("build_all: QA did not run on this preview (06_render/qa.md is missing or older than the video): run qa.py <reel> <preview mp4>")
    with open(qa, encoding="utf-8") as f:
        txt = f.read()
    if "FAIL" not in txt.split("## Result:")[-1][:40]:
        return
    bad = [ln for ln in txt.splitlines() if ln.startswith(("- **P0**", "- **P1**"))]
    print("\nbuild_all: PREVIEW RENDERED, QA FAILED (06_render/qa.md):")
    print("\n".join(bad[:15]))
    print("Do NOT send this preview to Ziad. Fix every P0/P1 above in reel.json in ONE pass, then run build_all.py again. "
          "Only a PASS goes to Ziad.")
    sys.exit(3)   # 3 = the files were made, QA found problems (the app shows it as "done, the check found problems", not as a crash)


if __name__ == "__main__":
    main()
