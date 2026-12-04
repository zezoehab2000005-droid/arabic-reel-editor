#!/usr/bin/env python3
"""Bring Ziad's Premiere edits back into the reel (the Premiere panel's "زامن تعديلاتي").

    python premiere_sync.py <reel> <timeline.json> [--apply]

<timeline.json> = what the panel read from the open sequence:
  {"sequence": "<name>", "video": [[{"name","start","end","in","out","disabled"}...] per track], "audio": [[...]]}   (seconds)
It is compared with 06_render/premiere/<name>_map.json (the timeline as the reel exported it). No Claude, no credits.

What comes back into 03_plan/reel.json (with --apply; a backup reel.json.bak_premiere_<time> is kept):
  takes   "take N" clips on the video tracks: trims, splits (razor), deletes and order -> plan "takes" (raw seconds)
  scenes  "scene bNN" clips: moved / trimmed -> the beat gets numeric t / dur; deleted or disabled -> the beat is removed
What is only RECORDED (03_plan/premiere_edits.json + the client's _learn/feedback.jsonl, so Claude learns the taste):
  sound effects / music moved, trimmed or deleted, and every clip added in Premiere (B-roll, titles, adjustment layers):
  they stay in Premiere; the reel's sound is re-planned on the next build.
Rule: after the handoff Premiere is the master. Sync back only when the engine must redo something (a new final, new layers).
"""
import datetime
import json
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import load, proj_paths, save  # noqa: E402

TOL = 1.5 / 30          # 1.5 frames


def _sig(b):
    return json.dumps({k: v for k, v in b.items() if k not in ("t", "until", "dur", "at")}, sort_keys=True, ensure_ascii=False)


def flat(tracks, kind):
    out = []
    for ti, tr in enumerate(tracks or []):
        for it in tr or []:
            out.append({**it, "track": ti, "media": kind})
    return out


def compare(P, tl):
    out_dir = os.path.join(P["out"], "premiere")
    name = tl.get("sequence") or os.path.basename(P["root"].rstrip("/\\"))
    mp = os.path.join(out_dir, f"{name}_map.json")
    if not os.path.exists(mp):
        cands = [f for f in os.listdir(out_dir) if f.endswith("_map.json")] if os.path.isdir(out_dir) else []
        if not cands:
            raise SystemExit("no _map.json: export the reel to Premiere again (finish.py --premiere-only), then sync")
        mp = os.path.join(out_dir, cands[0])
    m = load(mp)
    fps = float(m.get("fps", 30))
    sec = lambda f: round(f / fps, 3)  # noqa: E731
    vid, aud = flat(tl.get("video"), "video"), flat(tl.get("audio"), "audio")
    rep = {"sequence": name, "takes": None, "scenes": [], "sound": [], "added": [], "notes": []}

    # --- takes (V1 "take N"): the order on the timeline is the new edit
    exp_takes = sorted([i for i in m["items"] if i["id"].startswith("v1-")], key=lambda i: i["start"])
    now = sorted([v for v in vid if re.fullmatch(r"take \d+", v.get("name", "")) and not v.get("disabled")], key=lambda v: v["start"])
    old = [(sec(i["in"]), sec(i["out"])) for i in exp_takes]
    new = [(round(v["in"], 3), round(v["out"], 3)) for v in now]
    if len(old) != len(new) or any(abs(a - c) > TOL or abs(b - d) > TOL for (a, b), (c, d) in zip(old, new)):
        rep["takes"] = {"old": old, "new": new}
    # --- scenes (V2 "scene bNN")
    exp_sc = {i["name"].split()[1]: i for i in m["items"] if i["kind"] == "scene"}
    now_sc = {}
    for v in vid:
        mm = re.fullmatch(r"scene (b\d+)", v.get("name", ""))
        if mm:
            now_sc.setdefault(mm.group(1), []).append(v)
    for bid, e in sorted(exp_sc.items()):
        vs = [v for v in now_sc.get(bid, []) if not v.get("disabled")]
        if not vs:
            rep["scenes"].append({"bid": bid, "change": "deleted", "was": [sec(e["start"]), sec(e["end"])]})
            continue
        st, en = min(v["start"] for v in vs), max(v["end"] for v in vs)
        if abs(st - sec(e["start"])) > TOL or abs(en - sec(e["end"])) > TOL:
            rep["scenes"].append({"bid": bid, "change": "moved", "was": [sec(e["start"]), sec(e["end"])], "now": [round(st, 3), round(en, 3)]})
        if len(vs) > 1:
            rep["notes"].append(f"{bid}: cut into {len(vs)} pieces in Premiere; the reel keeps one scene from {st:.2f}s to {en:.2f}s")
    # --- sound: recorded only
    exp_snd = [i for i in m["items"] if i["kind"] in ("sfx", "music")]
    pool = [a for a in aud if not re.fullmatch(r"take \d+", a.get("name", ""))]
    used = set()
    for e in exp_snd:
        best = None
        for k, a in enumerate(pool):
            if k in used or a.get("name") != e["name"]:
                continue
            dist = abs(a["start"] - sec(e["start"]))
            if best is None or dist < best[0]:
                best = (dist, k)
        if best is None or best[0] > 1.0:
            rep["sound"].append({"name": e["name"], "change": "deleted", "at": sec(e["start"])})
            continue
        used.add(best[1])
        a = pool[best[1]]
        if best[0] > TOL or abs((a["end"] - a["start"]) - sec(e["end"] - e["start"])) > TOL:
            rep["sound"].append({"name": e["name"], "change": "moved", "at": sec(e["start"]), "now": round(a["start"], 3)})
        if a.get("disabled"):
            rep["sound"].append({"name": e["name"], "change": "muted", "at": sec(e["start"])})
    # --- anything that was not in the export
    known = {i["name"] for i in m["items"]} | {f"scene {b} (no text)" for b in exp_sc}
    for k, a in enumerate(pool):
        if k not in used and a.get("name") not in known:
            rep["added"].append({"media": "audio", "name": a.get("name"), "at": round(a["start"], 3)})
    for v in vid:
        if v.get("name") not in known and not re.fullmatch(r"(take \d+|scene b\d+( \(no text\))?)", v.get("name", "")):
            rep["added"].append({"media": "video", "name": v.get("name"), "at": round(v["start"], 3), "track": v["track"] + 1})
    return rep


def apply(P, rep):
    rj = os.path.join(P["plan"], "reel.json")
    plan = load(rj)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    shutil.copy2(rj, rj + f".bak_premiere_{stamp}")
    done = []
    if rep["takes"]:
        plan["takes"] = [{"a": a, "b": b, "note": "premiere"} for a, b in rep["takes"]["new"]]
        done.append(f"takes: {len(rep['takes']['old'])} -> {len(rep['takes']['new'])}")
    if rep["scenes"]:
        rp = load(os.path.join(P["build"], "plan_resolved.json"))
        by_bid = {f"b{i:02d}": b for i, b in enumerate(sorted(rp.get("beats", []), key=lambda x: x["t"]))}
        drop = []
        for sc in rep["scenes"]:
            rb = by_bid.get(sc["bid"])
            hit = [b for b in plan.get("beats", []) if rb is not None and _sig(b) == _sig(rb)]
            if len(hit) != 1:
                rep["notes"].append(f"{sc['bid']}: could not find this scene in reel.json ({len(hit)} matches): left as it was")
                continue
            b = hit[0]
            if sc["change"] == "deleted":
                drop.append(id(b))
                done.append(f"{sc['bid']} removed")
            else:
                b["t"], b["dur"] = sc["now"][0], round(sc["now"][1] - sc["now"][0], 3)
                b.pop("until", None)
                done.append(f"{sc['bid']} -> {sc['now'][0]:.2f}-{sc['now'][1]:.2f}s")
        plan["beats"] = [b for b in plan.get("beats", []) if id(b) not in drop]
    save(plan, rj)
    return done


def record(P, rep, applied):
    hist = os.path.join(P["plan"], "premiere_edits.json")
    h = load(hist) if os.path.exists(hist) else []
    h.append({"at": datetime.datetime.now().isoformat(timespec="seconds"), "applied": applied, **rep})
    save(h, hist)
    reels = os.path.dirname(P["root"].rstrip("/\\"))
    if os.path.basename(reels) == "reels":
        ld = os.path.join(os.path.dirname(reels), "_learn")
        os.makedirs(ld, exist_ok=True)
        from _common import learn_files      # patch 166: one feedback file per PC
        with open(learn_files(os.path.dirname(reels))[0], "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": datetime.datetime.now().isoformat(timespec="seconds"), "reel": os.path.basename(P["root"].rstrip("/\\")),
                                "kind": "premiere_edits", "takes": bool(rep["takes"]), "scenes": rep["scenes"], "sound": rep["sound"],
                                "added": rep["added"]}, ensure_ascii=False) + "\n")


def summary(rep):
    """Arabic lines for the panel."""
    L = []
    if rep["takes"]:
        L.append(f"القص: {len(rep['takes']['old'])} مقطع ← {len(rep['takes']['new'])} مقطع")
    for s in rep["scenes"]:
        L.append(f"مشهد {s['bid']}: " + ("اتشال" if s["change"] == "deleted" else f"اتحرك/اتقص ({s['now'][0]:.2f}-{s['now'][1]:.2f} ث)"))
    if rep["sound"]:
        L.append(f"الصوت: {len(rep['sound'])} تعديل (اتسجلوا علشان كلود يتعلم؛ الصوت بيتعمل من جديد في البيلد)")
    if rep["added"]:
        L.append(f"حاجات ضفتها في بريمير: {len(rep['added'])} (بتفضل في بريمير)")
    L += [f"ملاحظة: {n}" for n in rep["notes"]]
    return L or ["مفيش تعديلات عن اللي اتصدّر"]


def run(project, tl, do_apply=False):
    P = proj_paths(project)
    rep = compare(P, tl)
    applied = apply(P, rep) if do_apply and (rep["takes"] or rep["scenes"]) else []
    record(P, rep, applied)
    return {"report": rep, "applied": applied, "lines": summary(rep),
            "next": "build" if applied else None}


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    res = run(sys.argv[1], load(sys.argv[2]), "--apply" in sys.argv)
    print("\n".join(res["lines"]))
    if res["applied"]:
        print("applied: " + "; ".join(res["applied"]) + "\nNEXT: build_all.py (the takes / scenes changed)")


if __name__ == "__main__":
    main()
