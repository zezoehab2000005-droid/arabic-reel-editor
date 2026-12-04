#!/usr/bin/env python3
"""Step 7 in one command (after the 'preview' gate): final render + QA [+ Premiere overlay + XML] + the cover photo (step 9).

    python finish.py <reel> [--premiere]
    python finish.py <reel> --handover-done | --handover-skip     # after the Handover (SKILL.md step 8) / Ziad said not now

Prints qa.md at the end. No delivery with an open P0/P1.
Patch 129 (the learning loop): a final that passed QA leaves a Handover REMINDER in 03_plan/handover.json ("state": "pending"); the
app shows it in tab 7 and can queue the Handover message to the reel's chat. It never blocks the render or the delivery. The chat
writes "done" with --handover-done at the end of the Handover; a client round after that (a newer client_changes.md) asks again.
"""
import argparse
import os
import subprocess
import sys
import time

from _common import SKILL_DIR, load, proj_paths, save
from locanda import find

HERE = os.path.join(SKILL_DIR, "scripts")


def run(name, args):
    print(f"\n######## {name}", flush=True)
    code = subprocess.call([sys.executable, os.path.join(HERE, args[0]), *args[1:]])
    if code:
        sys.exit(f"STOPPED at {name} (exit {code})")


def cover(p):
    """The cover photo comes with every final render (Ziad 2026-10-27). A cover that fails never fails the render."""
    print("\n######## cover", flush=True)
    code = subprocess.call([sys.executable, os.path.join(HERE, "cover.py"), p])
    if code:
        print(f"cover: NOT made (exit {code}); the video is fine. Run `cover.py <reel>` again (or the app's 'اعمل الكافر تاني').")


def handover_file(p):
    return os.path.join(p, "03_plan", "handover.json")


def handover_state(p):
    f = handover_file(p)
    try:
        return load(f) if os.path.exists(f) else {}
    except Exception:  # noqa: BLE001 (a broken file = no reminder yet)
        return {}


def mark_handover(p, state, **extra):
    """03_plan/handover.json: pending (final made, Handover not done) / queued / sent (the app) / done / skipped (the chat)."""
    h = {**handover_state(p), **extra, "state": state, f"{state}_at": time.strftime("%Y-%m-%d %H:%M")}
    save(h, handover_file(p))
    return h


def handover_reminder(p, final):
    """After a final that passed QA: a reminder, never a stop. Done before and no client round since = nothing to ask."""
    h = handover_state(p)
    cc = os.path.join(p, "03_plan", "client_changes.md")
    done_t = os.path.getmtime(handover_file(p)) if h.get("state") in ("done", "skipped") else 0
    if done_t and not (os.path.exists(cc) and os.path.getmtime(cc) > done_t):
        print(f"handover: {h['state']} ({h.get(h['state'] + '_at', '')})")
        return
    mark_handover(p, "pending", final=os.path.basename(final) if final else "")
    print("\nHANDOVER PENDING (a reminder, it never blocks the delivery): SKILL.md step 8 / references/handover-memory.md "
          "(edits.md -> lessons / rules, `python mistakes.py` for mistakes seen in 2+ reels, idea bank, Signature, skill doctor), "
          "then `python finish.py <reel> --handover-done`. The app shows it in tab 7 and can send it to the chat.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("reel")
    ap.add_argument("--premiere", action="store_true")
    ap.add_argument("--premiere-only", action="store_true", help="only the Premiere project (no final render, no QA)")
    ap.add_argument("--premiere-layers", action="store_true",
                    help="with --premiere-only: the full project (every layer rendered as transparent ProRes + native texts, 10-40 min) "
                         "instead of the fast one (patch 185: the version video cut on V2 over the raw takes, seconds)")
    ap.add_argument("--no-place", action="store_true",
                    help="with --premiere-only (the app's automatic Premiere mode after a build): make the project + scene MOGRTs but do "
                         "not drive Premiere; a project that is open in Premiere right now is left alone")
    ap.add_argument("--mogrt-scenes", action="store_true",
                    help="with --premiere-only: the scenes as MOGRTs (Essential Graphics) instead of After Effects comps by Dynamic Link")
    ap.add_argument("--handover-done", action="store_true", help="the Handover of this reel is written (clears the app's reminder)")
    ap.add_argument("--handover-skip", action="store_true", help="Ziad said no Handover for this reel (clears the reminder)")
    a = ap.parse_args()
    p = find(a.reel)
    P = proj_paths(p)
    if a.handover_done or a.handover_skip:
        h = mark_handover(p, "done" if a.handover_done else "skipped")
        print(f"handover: {h['state']} ({h[h['state'] + '_at']}) -> {handover_file(p)}")
        return
    if a.premiere_only:
        run("overlay build", ["build.py", p, "--overlay"])
        if a.premiere_layers:
            run("premiere layers", ["premiere.py", p])
        else:
            # Ziad 2026-11-25 «يفتح على طول ... والمشاهد تتعمل script لـ After Effects ويلينكهم»: Premiere opens at once on the fast
            # project (the version video on V2, seconds); meanwhile every scene becomes its own After Effects comp (ae_mogrt.py --link,
            # no MOGRT export) and the project is made again with the scenes by Dynamic Link, then opened again.
            # --mogrt-scenes = the older way (scene MOGRTs for Essential Graphics). Fallback: the fast project stays.
            import premiere as _pr
            nm_ = os.path.basename(p.rstrip('/' + chr(92)))
            pp_ = os.path.join(P["out"], "premiere", f"{nm_}.prproj")
            place = not a.no_place
            pm = [sys.executable, os.path.join(HERE, "premiere_mogrt.py"), p]
            if _pr.fresh(pp_, P):
                print("finish: the Premiere project is already made from this version (your edits in it stay): opening it", flush=True)
                if place:
                    subprocess.call(pm + ["--open"])
                print("finish: Premiere project ready in 06_render/premiere/")
                return
            if a.no_place and subprocess.call(pm + ["--is-open"]) == 0:
                print("finish: this reel's project is open in Premiere now: not made again (press «افتح في بريمير» for the new version)")
                return
            if a.mogrt_scenes:
                print("\n######## premiere project (scenes as MOGRT)", flush=True)
                if place:
                    subprocess.call(pm + ["--close"])
                if subprocess.call([sys.executable, os.path.join(HERE, "premiere.py"), p, "--mogrt"]) == 0:
                    if place and subprocess.call(pm):
                        print("finish: the scene MOGRTs are made but not all were put on the timeline: press again with Premiere open", flush=True)
                else:
                    run("premiere project (fast)", ["premiere.py", p, "--fast"])
                print("finish: Premiere project ready in 06_render/premiere/")
                return
            t_ = time.time()
            link_p = os.path.join(P["out"], "after_effects_text", "scenes_link.json")
            if place:
                subprocess.call(pm + ["--close"])
            opened_fast = False
            if not _pr.fresh(link_p, P):
                # the After Effects scenes need minutes: open the fast project first so Ziad starts at once
                print("\n######## premiere: the fast project first (opens now)", flush=True)
                if subprocess.call([sys.executable, os.path.join(HERE, "premiere.py"), p, "--fast"]) == 0 and place:
                    opened_fast = subprocess.call(pm + ["--open"]) == 0
                    if opened_fast:
                        print(f"finish: Premiere is open on the fast project ({time.time() - t_:.0f} s). The scenes as After Effects comps "
                              "come next: it opens again by itself when they are linked (your changes meanwhile are kept as «تعديلاتك»)", flush=True)
            print("\n######## premiere project (scenes as After Effects comps, Dynamic Link)", flush=True)
            if subprocess.call([sys.executable, os.path.join(HERE, "premiere.py"), p, "--link"]) == 0:
                if place:
                    if opened_fast:
                        subprocess.call(pm + ["--close"])
                    subprocess.call(pm + ["--open"])
                _pr.mark(pp_, P)
                print(f"finish: scenes linked from After Effects ({time.time() - t_:.0f} s): double-click a scene in Premiere to edit it "
                      "in After Effects", flush=True)
            else:
                print("finish: the After Effects scenes were not made: the fast project stays (the version video on V2)", flush=True)
                if not opened_fast:
                    run("premiere project (fast)", ["premiere.py", p, "--fast"])
                    if place:
                        subprocess.call(pm + ["--open"])
        print("finish: Premiere project ready in 06_render/premiere/")
        return
    run("final render + QA", ["render.py", p])
    if a.premiere:
        run("overlay build", ["build.py", p, "--overlay"])
        run("premiere layers", ["premiere.py", p])   # renders graphics / fx / captions as separate alpha layers + SFX clip by clip
    qa = os.path.join(P["out"], "qa.md")
    finals = [os.path.join(P["out"], f) for f in os.listdir(P["out"]) if f.endswith(".mp4") and not f.endswith(("_preview.mp4", "_raw.mp4"))]
    newest = max([os.path.getmtime(f) for f in finals] or [0])
    if not os.path.exists(qa) or os.path.getmtime(qa) < newest - 5:
        sys.exit("finish: QA did not run on this render (qa.md is missing or older than the video): run qa.py <reel> <final mp4>")
    cover(p)
    with open(qa, encoding="utf-8") as f:
        txt = f.read()
    print("\n######## qa.md\n" + txt)
    if "FAIL" in txt.split("## Result:")[-1][:40]:
        print("finish: QA FAILED (open P0/P1 above): fix them before delivery (the app's 'صلّح وأعد الريندر' fixes a caption sync offset)")
        sys.exit(3)   # 3 = every file was made, QA found problems (the app shows it as "done, QA found problems", not as a crash)
    handover_reminder(p, max(finals, key=os.path.getmtime) if finals else "")
    print("finish: DONE. Next: Handover (SKILL.md step 8), then `locanda.py learn` if Ziad agreed; LOOK at the cover (06_render/cover).")


if __name__ == "__main__":
    main()
