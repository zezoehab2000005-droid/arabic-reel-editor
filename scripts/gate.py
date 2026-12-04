#!/usr/bin/env python3
"""Hard approval gates. The build/render scripts refuse to run until Ziad approved the step before.

    python gate.py <project>                                   # show the gates and what comes next
    python gate.py <project> approve <gate> --said "<Ziad's exact words>"

Gates, in order (each needs the one before):
  scenes     all scenes agreed in chat (03_plan/reel_map.md)        -> unlocks build.py, storyboard.py
  board      Ziad approved the storyboard (Chat 1 ends here)       -> write NEXT_CHAT.md, tell Ziad to open Chat 2
  treatment  Ziad approved the treatment in Chat 2                 -> unlocks render.py --check / --preview
  preview    Ziad's final fixes done in Chat 3 (Gate 3)          -> unlocks the final render.py
--said must quote Ziad's own approval message from THIS chat ("اعتمد", "تمام كده", "approved"...).
Never approve a gate yourself, never on silence or on a question.
ONE exception, `--auto`: when Ziad chose the FULLY AUTO workflow for this reel (SKILL.md "Workflow mode"), that choice is his
advance approval of the `scenes` and `treatment` gates only: `approve scenes --auto --said "<his words choosing fully auto>"`.
`board` (the storyboard review) and `preview` always need his explicit approval after he has seen the work.
"""
import argparse
import datetime
import os
import re
import sys

from _common import load, proj_paths, save

GATES = ["scenes", "board", "treatment", "preview"]
NEEDS = {"scenes": ["03_plan/reel_map.md"], "board": ["05_build/storyboard/storyboard.html"],
         "treatment": ["03_plan/NEXT_CHAT.md", "03_plan/treatment.md"], "preview": ["03_plan/FIX_CHAT.md"]}
WORDS = ("اعتمد", "اعتمدت", "معتمد", "اعتمدها", "اعتمده", "تمام", "ماشي", "موافق", "ابدأ", "ابدا", "نفذ", "approved", "approve", "ok", "okay", "go", "yes")


def approves(said):
    """True when Ziad's quoted words contain an approval WORD (whole words, not substrings), and are not just the chat's resume line."""
    import re
    if "كمل ريل" in said or said.strip().startswith("/locanda-reel-editor"):
        return False
    toks = re.findall(r"[\w\u0600-\u06FF]+", said.lower())
    return any(w in toks for w in WORDS) or "تمام كده" in said or "تمام كدا" in said
NEXT = {
    None: "settle the workflow mode (SKILL.md 'Workflow mode': discuss | plan | auto), then: DISCUSS = every scene with Ziad in text; "
          "PLAN = one full scene plan with alternatives, Ziad edits once; AUTO = decide everything, approve scenes with --auto and go "
          "straight to the storyboard. Keep 03_plan/reel_map.md; the 'scenes' gate needs Ziad's approval (or --auto in fully auto)",
    "scenes": "build.py + storyboard.py, send storyboard.html, edit it until Ziad approves the board",
    "board": "CHAT 1 IS DONE. Write 03_plan/NEXT_CHAT.md now, then tell Ziad in two lines: close this chat, open a new one in the "
             "client's folder, paste the line `locanda.py status <project>` prints (/locanda-reel-editor كمل ريل <client> / <reel>)",
    "treatment": "assets, sound, build, render.py --check, critic once, render.py --preview, Studio open. Then CHAT 2 IS DONE: "
                 "send the preview, write 03_plan/FIX_CHAT.md, tell Ziad in two lines: close this chat, open a new one in the "
                 "client's folder (in the app: press 'كمّل الخطوة الجاية'), paste the line `locanda.py status <project>` prints + all his notes in one message",
    "preview": "final render.py, QA, handover",
}


def path(P):
    return os.path.join(P["plan"], "approvals.json")


def state(P):
    p = path(P)
    return load(p) if os.path.exists(p) else {}


def last(P):
    s = state(P)
    done = [g for g in GATES if g in s]
    return done[-1] if done else None


def require(P, gate, what):
    """Called by build/render/storyboard: stop unless `gate` is approved."""
    if os.environ.get("REEL_GATES", "").lower() == "off":
        return
    if gate in state(P):
        return
    sys.exit(f"GATE CLOSED: {what} needs the '{gate}' gate (Ziad's approval). Current step: {NEXT[last(P)]}\n"
             f"Do NOT work around this. Ask Ziad, then: python gate.py <project> approve {gate} --said \"<his words>\"")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("cmd", nargs="?", choices=["approve", "status"], default="status")
    ap.add_argument("gate", nargs="?", choices=GATES)
    ap.add_argument("--said", default="")
    ap.add_argument("--auto", action="store_true", help="fully-auto workflow: Ziad's choice of it is the advance approval (scenes and treatment only)")
    a = ap.parse_args()
    P = proj_paths(a.project)
    s = state(P)
    if a.cmd == "approve":
        if not a.gate:
            sys.exit("which gate? " + " | ".join(GATES))
        i = GATES.index(a.gate)
        if i and GATES[i - 1] not in s:
            sys.exit(f"the '{GATES[i - 1]}' gate comes first")
        if a.auto:
            if a.gate not in ("scenes", "treatment"):
                sys.exit("--auto only pre-approves 'scenes' and 'treatment'. The storyboard ('board') and 'preview' need Ziad after he has seen them.")
            if len(a.said.strip()) < 3:
                sys.exit("--auto still needs --said: quote Ziad's words that chose the fully-auto workflow.")
        elif not approves(a.said):
            sys.exit("--said must quote Ziad's own approval (e.g. \"اعتمد\"). No approval in his words = no gate.")
        try:      # patch 187 «الكاتات»: no gate while the human has not approved the cuts / on a folder that was split into reels
            import cuts as _cuts
            cb = _cuts.chat_block(P["root"])
        except Exception:  # noqa: BLE001
            cb = None
        if cb == "wait":
            sys.exit("cannot approve: the CUTS are not approved yet (03_plan/cuts_plan.json): Ziad / the editor picks the takes and reels in the app first")
        if cb == "split":
            sys.exit("cannot approve: this shoot was split into reels (03_plan/cuts_plan.json 'children'): work in those reels")
        miss = [f for f in NEEDS[a.gate] if not os.path.exists(os.path.join(P["root"], f))]
        if miss:
            sys.exit(f"cannot approve '{a.gate}': missing {', '.join(miss)}")
        s[a.gate] = {"said": a.said, "at": datetime.datetime.now().isoformat(timespec="seconds")}
        if a.auto:
            s[a.gate]["auto"] = True
        os.makedirs(P["plan"], exist_ok=True)
        save(s, path(P))
        print(f"[OK] gate '{a.gate}' approved")
    for g in GATES:
        print(f"  [{'x' if g in s else ' '}] {g:<10} {s[g]['said'] if g in s else ''}")
    qa_line = qa_failed(P)
    if qa_line:
        print(qa_line)
    ck = checks_open(P)
    if ck:
        print(ck)
    refs = client_refs(P)
    if refs and last(P) in (None, "scenes"):
        use, locked = refs_policy(P)
        if use == "signature":
            print("CLIENT REFS (Refs use: signature = the client's own reels define its Signature; keep their look): " + " | ".join(refs[:8]))
        else:
            print("CLIENT REFS (Refs use: spirit = take the feeling, rhythm and kind of hook ONLY; every execution is new and current, "
                  "never rebuild a shot, layout, caption look or transition from them): " + " | ".join(refs[:8]))
            if locked:
                print("LOCKED FROM OLD WORK (Ziad picked these, keep them in every reel; everything else is upgraded): " + " | ".join(locked))
            else:
                print("LOCKED FROM OLD WORK: none yet: after the study show Ziad a keep / upgrade table (identity: colours, logo, fonts, tone, "
                      "CTA, intro/outro, what the client approved or rejected), he picks; write his picks under '## Locked from old work' in notes.md")
    if last(P) in (None, "scenes"):
        try:      # patch 187 «الكاتات»: the human's takes / reels (or WAITING / SPLIT)
            import cuts as _cuts
            cp = _cuts.read(P["root"])
            if cp and not cp.get("auto_skipped"):
                print(_cuts.summary(cp))
        except Exception as e:  # noqa: BLE001
            print(f"(cuts check skipped: {e})")
        try:      # patch 126: every full scene's in / out is in the plan Ziad approves (FINDINGS #16), advisory, never blocks
            for ln in inout_plan(P):
                print(ln)
        except Exception as e:  # noqa: BLE001
            print(f"(in/out check skipped: {e})")
        look, used = client_look(P), used_ideas(P)
        if look:
            print("CLIENT LOOK (approved general style: keep it, do not re-pitch it; the ideas and scenes are new): " + look)
        else:
            print("CLIENT LOOK: none approved yet: propose one general style for this client (style.json 'look') and ask Ziad to approve it once")
        if used:
            print("USED IN EARLIER REELS (never the same scene again; a move may come back only reworked into a new idea):")
            for r_, ideas in used:
                print(f"  {r_}: " + " | ".join(ideas))
        hc = hook_line(P)
        if hc:
            print(hc)
        vis = vision_lines(P)
        if vis:
            print("ZIAD'S VISION (03_plan/vision.md: binding; every line must land in the plan - reel_map.md column 'Vision' or "
                  "say in one line why not):")
            for ln in vis[:25]:
                print("  " + ln)
        try:      # the client's WhatsApp chat from the app: brief, voice notes as text, links, references, assets (wa_chat.py)
            import wa_chat
            wl = wa_chat.summary(P)
            if wl:
                print(wl)
        except Exception as e:  # noqa: BLE001
            print(f"(client chat check skipped: {e})")
        try:      # the client's old review notes on Frame.io (references/frameio.md)
            import frameio_notes
            fl = frameio_notes.summary(frameio_notes.client_dir(P["root"]) if os.path.isdir(os.path.join(P["root"], "03_plan")) else None)
            if fl:
                print(fl)
        except SystemExit:
            pass
        except Exception as e:  # noqa: BLE001
            print(f"(frame.io check skipped: {e})")
        try:      # patch 173: the client's direction: what is not set up yet, what the client said that notes.md lacks
            import client_direction
            cl = client_direction.line(P["root"])
            if cl:
                print(cl)
        except Exception as e:  # noqa: BLE001
            print(f"(client direction skipped: {e})")
        try:      # what is missing / unsure (raw, identity, the identity's links, material): asked BEFORE the scene plan
            import intake_check
            ask = intake_check.report(P)
            if ask:
                print("\n".join(ask))
        except Exception as e:  # noqa: BLE001  (a check must never block the chat start)
            print(f"(intake check skipped: {e})")
        try:      # what kind of talk this is (data / story / street / talk) -> its playbook (references/formats.md, patch 110)
            import reel_format
            fl = reel_format.summary(P)
            if fl:
                print(fl)
        except Exception as e:  # noqa: BLE001
            print(f"(format check skipped: {e})")
        try:      # approved ideas for this kind of talk + what Ziad rejected (references/idea-bank.md, grows every reel)
            import idea_bank
            ib = idea_bank.summary(P)
            if ib:
                print(ib)
        except Exception as e:  # noqa: BLE001
            print(f"(idea bank skipped: {e})")
    try:      # AI edit (patch 104): Ziad picked AI transitions for this reel in the app, or the client's default
        import locanda
        ae = locanda.ai_edit(P["root"])
        if ae != "off":
            print(f"AI EDIT: {ae} ({'2-4 AI transition clips at the main turns' if ae == 'transitions' else 'every section turn goes through an AI clip + 1-2 AI hero scenes'}): "
                  "plan them in reel_map.md (column 'AI tx': from > to + move), prompts by references/ai-transitions.md (Seedance / Omni Flash, "
                  "first + last frame), card frames with frame.py --end-src build after the first board build; prompt_check.py")
    except Exception as e:  # noqa: BLE001
        print(f"(ai edit check skipped: {e})")
    print(f"\nNEXT: {NEXT[last(P)]}")
    print(app_line(P))


FULL_RE = re.compile(r"\bfull(?:[\s_-]?screen)?\b|فول", re.I)   # review fix: "fullscreen" / "full-screen" count too
NOT_FULL_RE = re.compile(r"(?:\b(?:not|no|non)|مش|غير)[\s_-]*$", re.I)   # ... but "not full (over speaker)" / "مش فول" do not


def full_text(x):
    """A scene type that says it is full: full / full screen / فول, not preceded by not / no / non / مش / غير."""
    x = str(x or "")
    return any(not NOT_FULL_RE.search(x[:m.start()]) for m in FULL_RE.finditer(x))
INOUT_HELP = ("in: iris / wipe / push / zoom / flash / fade / custom: <how its own motion brings it in> / cut; out: iris / wipe / push / "
              "slide / zoom / fade / custom / cut (references/scenes-json.md)")


def _is_full(s):
    return s.get("full") is True or full_text(s.get("type"))


def inout_plan(P):
    """Patch 126 (FINDINGS #16, MGV-6): the transitions are approved WITH the scenes, not first seen in the preview. A full scene in
    03_plan/scenes.json needs "in" and "out" (the same words a reel.json beat takes; build.py copies them onto the beat with the same
    "id"). Without scenes.json (the discuss workflow) the reel_map.md table needs an "in / out" column. Returns warning lines."""
    from scene import inout_kind
    sj = os.path.join(P["plan"], "scenes.json")
    out = []
    if os.path.exists(sj):
        try:
            scs = [s for s in (load(sj).get("scenes") or []) if isinstance(s, dict) and not s.get("removed")]
        except Exception as e:  # noqa: BLE001
            return [f"(in/out check: scenes.json unreadable: {e})"]
        miss, bad = [], []
        for s in scs:
            sid = str(s.get("id") or "?")
            for side in ("in", "out"):
                k, ok = inout_kind(s.get(side), side)
                if k and not ok:
                    bad.append(f"{sid} {side} {str(s.get(side))[:24]!r}")
            if _is_full(s) and (not inout_kind(s.get("in"), "in")[0] or not inout_kind(s.get("out"), "out")[0]):
                miss.append(sid + ("" if inout_kind(s.get("in"), "in")[0] else " in") + ("" if inout_kind(s.get("out"), "out")[0] else " out"))
        if miss:
            out.append(f"! NO IN/OUT (03_plan/scenes.json, patch 126): {len(miss)} full scene(s) with no planned entrance / exit: "
                       + ", ".join(miss[:14]) + ". Write how each one enters from the speaker and how it returns, so Ziad approves the "
                       "transitions with the scenes (" + INOUT_HELP + ")")
        if bad:
            out.append("! IN/OUT KIND UNKNOWN (scenes.json): " + ", ".join(bad[:10]) + ": start the value with a known kind (" + INOUT_HELP + ")")
        return out
    rm = os.path.join(P["plan"], "reel_map.md")
    if not os.path.exists(rm):
        return out
    tables, cur = [], []
    for ln in open(rm, encoding="utf-8").read().splitlines() + [""]:
        t = ln.strip()
        if t.startswith("|"):
            cur.append([c.strip() for c in t.strip("|").split("|")])
        elif cur:
            tables.append(cur)
            cur = []
    # the reel map = the first table with a "type" column
    tab = next((tb for tb in tables if any("type" in c.lower() or "نوع" in c for c in tb[0])), None)
    if not tab:
        return out
    head = [c.lower() for c in tab[0]]
    rows = [r for r in tab[1:] if not all(set(c) <= set("-: ") for c in r)]
    ti = next((i for i, c in enumerate(head) if "type" in c or "نوع" in c), None)
    ii = next((i for i, c in enumerate(head) if re.search(r"\bin\s*/\s*out\b|in-out|دخول", c)), None)
    full = [r for r in rows if ti is not None and ti < len(r) and full_text(r[ti])]
    if not full:
        return out
    if ii is None:
        return [f"! NO IN/OUT (03_plan/reel_map.md, patch 126): the map has no 'in / out' column and {len(full)} full scene(s) "
                f"({', '.join(r[0][:8] for r in full[:10])}): add the column (creative-room.md) so Ziad approves the transitions with the scenes"]
    miss = [r[0][:8] for r in full if ii >= len(r) or r[ii].strip(" -–—") == ""]
    if miss:
        out.append(f"! NO IN/OUT (03_plan/reel_map.md, patch 126): full scene(s) {', '.join(miss[:14])} have an empty 'in / out' cell: "
                   "write how each enters and returns (" + INOUT_HELP + ")")
    return out


def vision_lines(P):
    """Ziad's requests / imagination for this video, written before work starts (03_plan/vision.md), as bullet lines."""
    f = os.path.join(P["plan"], "vision.md")
    if not os.path.exists(f):
        return []
    out = []
    for ln in open(f, encoding="utf-8").read().splitlines():
        t = ln.strip()
        if t and not t.startswith("#") and t.strip("-* ") and not t.startswith(">"):
            out.append(t if t.startswith(("-", "*")) else "- " + t)
    return out


def hook_line(P):
    """Patch 132 (GEN-11): the hook challenger (patch 89) saves its answer to 03_plan/hook_challenger.md. In discuss / plan, once the
    reel map exists, a missing file is said here. A warning only, never a block: a failed sub-agent must not stop Chat 1."""
    if os.path.exists(os.path.join(P["plan"], "hook_challenger.md")):
        return ""
    wf = ""
    for f in (os.path.join(P["plan"], "reel.json"), os.path.join(P["plan"], "style.json"), os.path.join(_client_dir(P) or P["plan"], "style.json")):
        try:      # the workflow mode lives in the reel's 03_plan/style.json (or the client's style.json)
            wf = str(load(f).get("workflow") or "").lower() if os.path.exists(f) else ""
        except Exception:  # noqa: BLE001
            wf = ""
        if wf:
            break
    if wf not in ("discuss", "plan") or (state(P).get("scenes") or {}).get("auto"):
        return ""
    if not os.path.exists(os.path.join(P["plan"], "reel_map.md")):
        return ""
    return ("HOOK CHALLENGER: not run (no 03_plan/hook_challenger.md): in " + wf + " the blind second writer runs before your hook list "
            "(references/hook-challenger.md); save its answer there. Warning only: if the agent failed, say so to Ziad and go on")


def qa_failed(P):
    """The last render's QA said FAIL (build_all / finish exit 3, amber in the app): the next chat fixes that before anything else.
    Client G 2026-10-12: the preview with 'Result: FAIL' went to Ziad and nobody came back to it."""
    qa = os.path.join(P["out"], "qa.md")
    if not os.path.exists(qa):
        return ""
    vids = [os.path.join(P["out"], f) for f in os.listdir(P["out"]) if f.endswith(".mp4") and not f.endswith("_raw.mp4")]
    if os.path.getmtime(qa) < max([os.path.getmtime(f) for f in vids] or [0]) - 5:
        return ""      # a newer render has no QA yet
    with open(qa, encoding="utf-8") as f:
        txt = f.read()
    if "FAIL" not in txt.split("## Result:")[-1][:40]:
        return ""
    bad = [ln[2:] for ln in txt.splitlines() if ln.startswith(("- **P0**", "- **P1**"))]
    return ("! QA FAILED on the last render (06_render/qa.md): fix these in reel.json BEFORE anything else, rebuild, and show Ziad only "
            "a PASS: " + " | ".join(bad[:6]))


def checks_open(P):
    """Patch 120: the last build's check verdict (05_build/check_summary.json, written by build_all / render --check). Open rows, waivers
    and checks that did not run are said here, so the next chat (and Ziad's approval) never treats them as a pass. Never blocks a gate:
    the board and the preview stay Ziad's call."""
    f = os.path.join(P["build"], "check_summary.json")
    if not os.path.exists(f):
        return ""
    try:
        S = load(f)
    except Exception:  # noqa: BLE001
        return ""
    idx = os.path.join(P["build"], "hf", "index.html")
    if os.path.exists(idx) and os.path.getmtime(f) < os.path.getmtime(idx) - 2:
        return "! CHECKS: the page was rebuilt after the last check verdict: run build_all.py (or render.py --check) before showing Ziad"
    out = []
    if S.get("open_total"):
        out.append(f"! CHECKS OPEN on the last build (05_build/check_summary.json): " + ", ".join(f"{k} {v}" for k, v in S.get("open", {}).items())
                   + ": fix them in ONE pass before Ziad sees the board / preview (at most 2 fix passes, then show him the rows)")
    if S.get("waivers"):
        out.append(f"ACCEPTED BY WAIVER (not a pass; say each one to Ziad with its reason): "
                   + " | ".join(f"{w['kind']} x{w['rows']} {w['t']:.1f}s {' / '.join(w.get('texts', []))[:30]}: {w['reason']}"
                                for w in S["waivers"][:8]))
    if S.get("not_run"):
        out.append("NOT CHECKED on the last build (look by eye): " + ", ".join(f"{n['check']} ({n['why'][:60]})" for n in S["not_run"]))
    return "\n".join(out)


def _client_dir(P):
    reels = os.path.dirname(P["root"].rstrip("/\\"))
    return os.path.dirname(reels) if os.path.basename(reels) == "reels" else None


def client_look(P):
    """The client's general style, approved once (style.json "look"). Ziad 2026-10-07: "a style per client, approved as a general style
    only, with new ideas and scenes every reel"."""
    c = _client_dir(P)
    f = os.path.join(c, "style.json") if c else ""
    if not f or not os.path.exists(f):
        return ""
    lk = load(f).get("look") or {}
    if isinstance(lk, str):      # a plain look line written by hand
        return lk.strip()
    if not isinstance(lk, dict) or not lk.get("approved"):
        return ""
    return "; ".join(f"{k}: {v}" for k, v in lk.items() if k not in ("approved", "_about") and v)


def used_ideas(P, per=12):
    """The scene ideas of the client's earlier reels (reel.json beats' move / idea), so a new reel does not rebuild them."""
    c = _client_dir(P)
    rd = os.path.join(c, "reels") if c else ""
    if not rd or not os.path.isdir(rd):
        return []
    out, me = [], os.path.normcase(os.path.abspath(P["root"]))

    def created(d):     # 03_plan/meta.json "created" (ISO time); "" when unknown
        try:
            return str(load(os.path.join(d, "03_plan", "meta.json")).get("created") or "")
        except Exception:  # noqa: BLE001
            return ""
    my_name, my_t = os.path.basename(P["root"].rstrip("/\\")), created(P["root"])
    for r_ in sorted(os.listdir(rd)):
        f = os.path.join(rd, r_, "03_plan", "reel.json")
        if os.path.normcase(os.path.abspath(os.path.join(rd, r_))) == me or not os.path.exists(f):
            continue
        # EARLIER reels only (a later reel's ideas are not "used before" this one): by created date, else by folder name
        t_ = created(os.path.join(rd, r_))
        if (t_ >= my_t) if (t_ and my_t) else (r_.lower() >= my_name.lower()):
            continue
        try:
            beats = load(f).get("beats", [])
        except Exception:  # noqa: BLE001
            continue
        ideas = [str(b.get("move") or b.get("idea"))[:70] for b in beats
                 if isinstance(b, dict) and (b.get("move") or isinstance(b.get("idea"), str))]
        if ideas:
            out.append((r_, ideas[:per]))
    return out


def client_refs(P):
    """Every video under the client folder that is not a reel's own output (refs/, REFRENCE/, loose files): the 2026-10-07 audit found
    the client's references never opened (Locanda) or outside refs/ and never studied (QUIS/1/REFRENCE)."""
    reels = os.path.dirname(P["root"].rstrip("/\\"))
    if os.path.basename(reels) != "reels":
        return []
    cdir = os.path.dirname(reels)
    out = []
    for dp, dn, fn in os.walk(cdir):
        dn[:] = [d for d in dn if d not in ("reels", "_study", "_learn", "assets") and not d.startswith((".", "_"))]
        out += [os.path.relpath(os.path.join(dp, f), cdir) for f in fn if f.lower().endswith((".mp4", ".mov", ".m4v", ".webm"))]
    return sorted(out)


def refs_policy(P):
    """notes.md 'Refs use: spirit|signature' (default spirit) and the '## Locked from old work' bullets. Ziad 2026-10-12: old client
    work is weak craft; take the client's identity (colours ...) and the spirit, he picks what is kept and locks it, the rest is new."""
    c = _client_dir(P)
    f = os.path.join(c, "notes.md") if c else ""
    if not f or not os.path.exists(f):
        return "spirit", []
    use, locked, sec = "spirit", [], None
    for ln in open(f, encoding="utf-8"):
        t = ln.strip()
        if t.lower().startswith("refs use:"):
            use = "signature" if "signature" in t.lower() else "spirit"
        elif t.startswith("## "):
            sec = "locked" if t.lower().startswith("## locked from old work") else None
        elif sec == "locked" and t.startswith(("-", "*")) and t.lstrip("-* ").strip():
            locked.append(t.lstrip("-* ").strip())
    return use, locked


def app_line(P):
    """Is the Locanda app open? Then Ziad can do everything on the reel page (scenes, storyboard, colour, preview notes, chat)."""
    import urllib.parse
    import urllib.request
    from _common import app_port, port_owner
    port = app_port()    # patch 159: the app moves off 8765 when another program holds it
    if port_owner(port) != "locanda":
        return "APP: not running (Ziad can open 'Locanda Reels' from the desktop shortcut for the visual panels)."
    root = P["root"]
    reel, reels = os.path.basename(root), os.path.dirname(root)
    link = ""
    if os.path.basename(reels) == "reels":
        link = f" Reel page: http://127.0.0.1:{port}/#/r/" + urllib.parse.quote(os.path.basename(os.path.dirname(reels))) + "/" + urllib.parse.quote(reel)
    return ("APP: the Locanda app is OPEN." + link + " Point Ziad to its panels instead of pasting tables or file paths: 'المشاهد والبدايل' (scenes + alternatives), "
            "'الستوري بورد: مشهد بمشهد' (flip scenes, edit under each, ONE prompt back to you), 'تلوين الفيديو', the preview player with timed notes, "
            "and the chat box 'كلّم كلود من هنا'. When a deliverable is ready (scenes.json, storyboard, preview), say which panel to open.")


if __name__ == "__main__":
    main()
