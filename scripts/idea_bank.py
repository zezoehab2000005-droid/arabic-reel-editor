#!/usr/bin/env python3
"""The idea bank for THIS reel: tags what the speaker says (numbers, comparisons, myths, lists, products ...) and prints the entries of
references/idea-bank.md that served the same kind of sentence in reels Ziad approved, plus the rejected ones to avoid.
Ziad 2026-10-14: "I want the reels more creative and nicer: grow the reference library so Claude can invent". The bank existed since
v0.5 but stayed empty, so every plan started from zero and fell back on stock icons (Client G 2026-10-12).

    python idea_bank.py <reel>            the talk's tags + the matching entries (Chat 1, before the scene plan)
    python idea_bank.py --stats           how big the bank is, by tag

Entries are fuel to REWORK for the new words and client, never to rebuild; at least two scenes per reel are new (#original). Exit 0.
"""
import json
import os
import re
import sys

from _common import SKILL_DIR, proj_paths

BANK = os.path.join(SKILL_DIR, "references", "idea-bank.md")
# what is said -> content tag (Egyptian, Gulf and fusha forms; a few English words that appear in Arabic talk)
TALK = {
    "#number": r"[0-9٠-٩]|%|\b(?:ألف|الف|مليون|مية|مائة|نص|ربع)\b",
    "#comparison": r"مقابل|بدل|أكتر من|أكثر من|اقل من|أقل من|مقارنة|الفرق|عكس|بينما|\bvs\b|ولا ",
    "#myth": r"\b(?:مش|مو|ليس|مفيش|ما في|غلط|خرافة|الحقيقة|ما سبب|مش كفاية|فشل)\b",
    "#list": r"\b(?:أول|اول|أولا|تاني|ثاني|ثانيا|الثانية|التانية|تالت|ثالث|خطوات|نقاط|كمان)\b",
    "#question": r"؟|\b(?:ليه|ليش|ازاي|إزاي|كيف|ايش|إيش|هل)\b",
    "#money": r"فلوس|سعر|مبلغ|ريال|درهم|جنيه|دولار|خصم|ربح|أرباح|ارباح|إيجار|ايجار|قيمة|يدفع|بيدفع",
    "#product": r"منتج|منتجات|برودكت|شامبو|دورة|دورات|كورس|تطبيق|خدمة|سيرفس|ملف",
    "#process": r"خطوة|طريقة|نظام|بعدين|وبعد كده|بنعمل|يسوي|بيسوي|تسليم|آلية|الية",
    "#place": r"منطقة|مدينة|محطة|شارع|السعودية|دبي|مصر|السوق|الأسواق|الاسواق|المحلي",
    "#trust": r"خبرة|خبرته|عميل|عملاء|العميل|سنين|نتايج|نتائج|ضمان|ثقة",
    "#cta": r"تابع|تواصل|ابعت|اكتب|كومنت|لينك|احجز|اشترك|الصفحة",
    "#rule": r"القاعدة|قاعدة|مبدأ|دايما|دائما|لازم|ضروري|معناه",
    "#story": r"مرة|حصل|كنت|دخلت|جرب|جرّب|الفترة الماضية|نقاش",
    "#claim": r"أحسن|افضل|أفضل|الممتاز|يوقع|كثافة|بيحل|يحل",
}


def entries():
    """[(section, name, tags, body)] from idea-bank.md ('### name' + a backtick tag line)."""
    if not os.path.exists(BANK):
        return []
    out, sec, cur = [], "", None
    for ln in open(BANK, encoding="utf-8"):
        s = ln.rstrip("\n")
        if s.startswith("## "):
            sec = "rejected" if s.lower().startswith("## rejected") else "entries"
            cur = None
        elif s.startswith("### "):
            cur = [sec, s[4:].strip(), [], []]
            out.append(cur)
        elif cur is not None and not cur[2] and s.startswith("`#"):
            cur[2] = re.findall(r"#[\w-]+", s.split("`")[1])
            cur[3].append(s.split("·", 1)[1].strip() if "·" in s else "")
        elif cur is not None and s.strip():
            cur[3].append(s.strip())
    return [tuple(e) for e in out]


def talk_tags(P):
    wj = os.path.join(P["analysis"], "words_cut.json")
    wj = wj if os.path.exists(wj) else os.path.join(P["analysis"], "words.json")
    try:
        txt = " ".join(str(w.get("w", "")) for w in json.load(open(wj, encoding="utf-8")))
    except (OSError, ValueError):
        txt = ""
    found = {t: len(re.findall(rx, txt)) for t, rx in TALK.items()}
    return {t: n for t, n in sorted(found.items(), key=lambda kv: -kv[1]) if n}


def matches(P, top=10):
    tags = talk_tags(P)
    ranked = []
    for sec, name, et, body in entries():
        if sec != "entries":
            continue
        score = sum(min(tags.get(t, 0), 5) for t in et)
        if score:
            ranked.append((score, name, et, body))
    ranked.sort(key=lambda r: -r[0])
    return tags, ranked[:top]


def summary(P):
    """One line for gate.py at the planning stage."""
    es = [e for e in entries() if e[0] == "entries"]
    if not es:
        return ""
    tags, ranked = matches(P)
    t = " ".join(list(tags)[:6]) or "(no transcript yet)"
    return (f"IDEA BANK: {len(es)} approved ideas; this talk is {t}; {len(ranked)} match: python $S/scripts/idea_bank.py \"{P['root']}\" "
            "(rework, never rebuild; at least 2 scenes #original; the Rejected list is what Ziad said no to)")


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    if sys.argv[1] == "--stats":
        es = entries()
        by = {}
        for sec, _, et, _ in es:
            for t in et:
                by[t] = by.get(t, 0) + 1
        print(f"{sum(e[0] == 'entries' for e in es)} entries, {sum(e[0] == 'rejected' for e in es)} rejected; by tag: "
              + ", ".join(f"{k} {v}" for k, v in sorted(by.items(), key=lambda kv: -kv[1])))
        return
    P = proj_paths(sys.argv[1])
    tags, ranked = matches(P)
    print("# THIS TALK: " + (", ".join(f"{t} x{n}" for t, n in tags.items()) or "no transcript yet"))
    print(f"# {len(ranked)} matching idea(s) from reels Ziad approved (rework for these words and this client; never the same scene):")
    for score, name, et, body in ranked:
        shown = next((b for b in body if b.startswith("- Shown:")), body[1] if len(body) > 1 else "- ")
        src = body[0] if body else ""
        print(f"\n## {name}  {' '.join(et)}  ({src})\n  {shown[2:]}")
    rej = [e for e in entries() if e[0] == "rejected"]
    if rej:
        print("\n# REJECTED by Ziad (never rebuild): " + " | ".join(n for _, n, _, _ in rej))
    print("\nNow invent: for every moment write the literal idea first, then push past it (creative-room.md 'Beyond the literal icon'); "
          "at least 2 scenes in this reel are new ideas, tagged #original in reel_map.md.")


if __name__ == "__main__":
    main()
