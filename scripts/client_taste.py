#!/usr/bin/env python3
"""What Ziad said and approved on this client's reels since the last digest -> Claude turns it into the client's taste (notes.md).

    python client_taste.py <reel folder | client folder>          print the NEW feedback (not digested yet), oldest first
    python client_taste.py <reel folder | client folder> --done   mark everything printed so far as digested

The app logs every feedback event by itself in <client>/_learn/feedback.jsonl (no Claude needed):
  message   every message Ziad sends to Claude from the reel page (typed, storyboard edits, preview notes, AI scenes ...)
  answers   his answers in the questions card
  approved  a gate he approved, with a short summary of the reel at that moment (style, mode, captions, transitions, scenes)
Claude runs this at the start of EVERY chat of a reel (SKILL.md "Client taste"), writes the lessons into the client's notes.md
(## Likes / ## Rejects / ## Client rules / ## Signature, short lines, merged, with the reel name), then runs it again with --done.
"""
import argparse
import json
import os
import sys

from _common import load, save


def client_dir(p):
    p = os.path.abspath(p)
    if os.path.isdir(os.path.join(p, "03_plan")):          # a reel: <client>/reels/<reel>
        return os.path.dirname(os.path.dirname(p))
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("where")
    ap.add_argument("--done", action="store_true")
    ap.add_argument("--max", type=int, default=60, help="print at most N events (the newest ones)")
    a = ap.parse_args()
    cd = client_dir(a.where)
    from _common import learn_files      # patch 166: this PC's own feedback + digest state (each PC digests its own once)
    lf, sf = learn_files(cd)
    st = load(sf) if os.path.exists(sf) else {}
    if not os.path.exists(lf):
        print(f"no feedback logged yet for {os.path.basename(cd)} ({lf})")
        return
    with open(lf, encoding="utf-8") as f:
        lines = f.readlines()
    start = int(st.get("digested", 0))
    if a.done:
        st["digested"] = len(lines)
        save(st, sf)
        print(f"digested {len(lines)} event(s) of {os.path.basename(cd)}")
        return
    new = lines[start:]
    if not new:
        print(f"{os.path.basename(cd)}: nothing new since the last digest ({len(lines)} events in total)")
        return
    print(f"# NEW FEEDBACK for client {os.path.basename(cd)}: {len(new)} event(s) since the last digest"
          + (f" (showing the newest {a.max})" if len(new) > a.max else ""))
    print(f"# notes.md: {os.path.join(cd, 'notes.md')}\n")
    for ln in new[-a.max:]:
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        head = f"[{e.get('t', '')}] {e.get('reel', '')} · {e.get('stage', '')} · {e.get('kind', '')}"
        if e.get("role") == "editor":      # patch 193: a remote editor said it, not Ziad: never the client's taste
            head += f" · {e.get('who') or 'editor'} (مونتير، مش زياد: اعتبره رأي المونتير مش ذوق العميل)"
        body = (e.get("text") or "").strip().replace("\r", "")
        if len(body) > 900:
            body = body[:900] + " ..."
        print(head + ("\n  " + body.replace("\n", "\n  ") if body else ""))
        if e.get("summary"):
            print("  reel at that moment: " + e["summary"])
    print("\nNow: write what this says about the CLIENT's taste into notes.md (likes, rejects, rules, signature), 1 line each, merged with what is "
          "there, then run this again with --done. General craft lessons (any client) go to memory/lessons.md as usual.")


if __name__ == "__main__":
    sys.exit(main())
