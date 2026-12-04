#!/usr/bin/env python3
"""A clean copy of Locanda Reels for ANOTHER person: their own Claude account, their own clients, none of the owner's data.

    python make_package.py <destination folder> [--zip]

Writes <destination>\\LOCANDA REELS SKILL (and a .zip next to it with --zip). Left out: the app's window profiles and logs
(app/.window, app/.webview, app/app.log), every backup (*.bak*, _bak*), __pycache__, _original, LOCAL_PATCHES.md (the owner's
patch diary) and the memory folder's private part: it keeps the fixed rules, lessons and skill backlog (what improves the reels,
client names scrubbed) and starts the edits log, client notes and workspace path EMPTY.
Clients and reels live in the workspace folder (AI EDIT), outside this folder, so they are never in the copy.
START_HERE.md (Arabic) is written at the root of the copy: install, sign in with your own Claude account, first client.
"""
import argparse
import fnmatch
import os
import re
import shutil
import sys

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {".window", ".webview", "__pycache__", "_original", ".git", "memory", "_audit"}
TOP_SKIP = {"_update", "_research", "00_logs", ".claude", ".claude-sessions"}   # .claude-sessions = Ziad's exported chat transcripts (private; found in the 0.9.68 build, 2026-11-22)
# .claude = this PC's test-server configs (scratch paths); the updater's log + backups, the owner's research videos (1.8 GB) and logs;
                                                 # top level only (node_modules/@swc/helpers/_/_update is code)
SKIP_FILES = ("*.bak*", "*.retag.mp4", "*.pyc", "app.log", "LOCAL_PATCHES.md", "*.sig", ".owner", ".auth.json")
SKIP_DIR_PATTERNS = ("_bak*",)

START_HERE = """# Locanda Reels: ابدأ من هنا

برنامج بيحوّل فيديو talking-head خام لريل 9:16 عربي، بيشتغل مع Claude. **كل شخص بيستخدمه بحساب Claude بتاعه هو.**

## المطلوب
- ويندوز 10 أو 11 (كارت NVIDIA أحسن للسرعة، ومش لازم).
- تطبيق **Claude Desktop** (من claude.ai/download) مسجّل دخول **بحسابك أنت**، بخطة فيها Claude Code. اتأكد من خطتك قبل ما تبدأ.
- نت أول مرة، إلا لو معاك فولدر `offline-kit` جنب البرنامج (التسطيب بيشتغل منه من غير نت).

## 1) التسطيب (مرة واحدة)
1. حط فولدر `LOCANDA REELS SKILL` في أي مكان (مثلاً `D:\\LOCANDA PRODUCTION\\`). لو معاك `offline-kit` حطه **جنبه** في نفس الفولدر.
2. شغّل `LOCANDA REELS SKILL\\_setup\\SETUP_LAPTOP.bat`. بيسطّب Python وNode وffmpeg ومكتباتهم، ويربط الـ skill بـ Claude، ويعمل فولدر `AI EDIT` (ده فولدر شغلك أنت)، وأيقونة **Locanda Reels** على الديسكتوب.
3. لو قالك "close this window and run again" اقفله وشغّله تاني. لازم يخلّص بـ `ALL GOOD`.

## 2) سجّل دخول كلود جوه البرنامج (مرة واحدة)
1. افتح **Locanda Reels** من الأيقونة.
2. افتح أي ريل (أو اعمل عميل جديد وريل جديد). هتلاقي كارد **"كلّم كلود من هنا"**.
3. دوس **"سجّل دخول كلود"**: بيفتح متصفح، سجّل بحساب Claude **بتاعك**، وارجع دوس **"تحقق"**.
بعدها كل الأزرار بتبعت لكلود من جوه البرنامج. الدخول بيتخزّن على جهازك أنت بس (مش جوه الفولدر ده)، فمفيش حد بيشوف حسابك.

## 3) أول شغل
- من الصفحة الرئيسية: **عميل جديد** (لوجو وألوان وفونتات)، وبعدها ريل جديد بفيديو خام.
- البرنامج بيحلّل الفيديو، وبعدها كلّم كلود من الكارد، وراجع الخطة والستوري بورد والتلوين من أقسام الصفحة.
- اختار **طريقة الشغل** (نناقش كل مشهد / خطة كاملة / Fully auto) من تاب "الستايل والمونتاج" في صفحة العميل.

## ملاحظات
- الفولدر ده **فاضي من بيانات أي عميل**. في `memory\\` القواعد والدروس اللي حسّنت الريلز لحد دلوقتي، وقواعدك ودروسك أنت هتتضاف عليها عندك.
- شغلك (العملاء والريلز) في `AI EDIT`، برّه فولدر البرنامج. خد منه نسخة احتياطية.
- لو حاجة وقفت: `LOCANDA REELS SKILL\\app\\app.log` فيه السبب.
- الـ skill بيكلّمك باسم "Ziad" في بعض الرسائل لأنه اتعمل أصلًا لـ Locanda، وده طبيعي.
"""


def ignore(directory, names):
    out = set()
    for n in names:
        p = os.path.join(directory, n)
        if os.path.isdir(p) and (n in SKIP_DIRS or (n in TOP_SKIP and os.path.abspath(directory) == SRC) or any(fnmatch.fnmatch(n, pat) for pat in SKIP_DIR_PATTERNS)):
            out.add(n)
        elif os.path.isfile(p) and any(fnmatch.fnmatch(n, pat) for pat in SKIP_FILES):
            out.add(n)
    return out


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dest")
    ap.add_argument("--zip", action="store_true")
    a = ap.parse_args()
    dst = os.path.join(os.path.abspath(a.dest), "LOCANDA REELS SKILL")
    if os.path.exists(dst):
        sys.exit(f"ERROR: {dst} already exists: choose another destination (nothing was overwritten)")
    print("copying (the render engine is large, this takes a minute) ...")
    shutil.copytree(SRC, dst, ignore=ignore)

    # memory: recreated EMPTY
    m = os.path.join(dst, "memory")
    os.makedirs(os.path.join(m, "clients"), exist_ok=True)
    readme = os.path.join(SRC, "memory", "README.md")
    if os.path.exists(readme):
        shutil.copy2(readme, os.path.join(m, "README.md"))
    # what made the reels better ships too: the fixed rules, the craft lessons and the open skill fixes (client names scrubbed below);
    # client notes, the edits log and the workspace path stay with the owner
    for n in ("ziad-rules.md", "lessons.md", "skill-backlog.md"):
        if os.path.exists(os.path.join(SRC, "memory", n)):
            shutil.copy2(os.path.join(SRC, "memory", n), os.path.join(m, n))
    write(os.path.join(m, "edits-log.md"), "# Edits log (one block per reel)\n")
    write(os.path.join(m, "workspace.json"), "{}\n")
    write(os.path.join(dst, "START_HERE.md"), START_HERE)

    # client names in code comments / docs (they explain where a rule came from) -> neutral words in the shipped copy
    scrub = [("فاطمة IMG_1515", "a client reel"), ("Client A metro P1", "a client reel"), ("client-a IMG_6374", "a client reel"),
             ("Client C/Client C EXOBOT", "a client reel"), ("`memory/clients/client-a.md`", "the client's notes"),
             ("Client A", "a client"), ("client-a", "a client"), ("client-a", "a client"), ("فاطمة", "a client"), ("QUIS", "a client")]
    for root, _, names in os.walk(dst):
        if "vendor" in root or "_libs" in root:
            continue
        for n in names:
            if n.lower().endswith((".py", ".md", ".json", ".html", ".ps1")) and n != "make_package.py":
                p = os.path.join(root, n)
                try:
                    t = open(p, encoding="utf-8").read()
                except (OSError, UnicodeDecodeError):
                    continue
                t2 = t
                for a_, b_ in scrub:
                    t2 = t2.replace(a_, b_)
                if t2 != t:
                    open(p, "w", encoding="utf-8").write(t2)

    # report + a scan for the owner's names / email in text files
    files, size = 0, 0
    pat = re.compile(r"abubak|client-a|فاطمة|QUIS|zezo|ehab2000|E:\\\\ZIaD", re.I)
    hits = []
    for root, _, names in os.walk(dst):
        for n in names:
            p = os.path.join(root, n)
            files += 1
            size += os.path.getsize(p)
            if n.lower().endswith((".py", ".md", ".json", ".html", ".ps1", ".bat", ".txt")) and "vendor" not in p and os.path.getsize(p) < 3_000_000:
                try:
                    if pat.search(open(p, encoding="utf-8", errors="ignore").read()):
                        hits.append(os.path.relpath(p, dst))
                except OSError:
                    pass
    print(f"\n-> {dst}\n   {files} files, {size / 1e6:.0f} MB")
    if hits:
        print("   still mentions the owner's names (check them, they may be harmless examples):")
        for h in hits[:20]:
            print("    -", h)
    else:
        print("   no client names, email or personal paths found in the text files")
    if a.zip:
        z = shutil.make_archive(dst, "zip", os.path.dirname(dst), os.path.basename(dst))
        print(f"-> {z}")
    print("\nSend this folder (plus offline-kit if you want an offline install). Do NOT send AI EDIT (your clients).")


if __name__ == "__main__":
    main()
