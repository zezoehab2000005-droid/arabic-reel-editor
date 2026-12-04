#!/usr/bin/env python3
"""Links inside the client's identity files (<client>/assets/brand_files/): reference videos, logo / font folders, sound sites.
Client G 2026-10-12: the identity PDF linked 12 reference videos and 2 Drive folders (the logo, the black layer). Claude read the
pages as pictures, never saw the links, and the reel was planned without the references the client itself picked.

    python brand_links.py <client folder | reel folder>

Reads PDF link annotations (also the ones inside compressed object streams), .pptx / .docx / .xlsx relationships and plain URLs in
.html / .txt / .md / .json / .csv files. Cached in <client>/_learn/brand_links.json (the PDF is parsed again only when it changes).
Claude cannot open Google Drive / Instagram / TikTok links: Ziad downloads them, videos into <client>/refs/, logo and fonts into
<client>/assets/. gate.py prints the count at the planning stage while refs/ has fewer videos than the identity links files.
Exit 0 always.
"""
import json
import os
import re
import sys
import zipfile
import zlib

URL_RE = re.compile(r"https?://[^\s\"'<>)\]\\]+", re.I)
PDF_URI = re.compile(rb"/URI\s*(\((?:\\.|[^\\)])*\)|<[0-9A-Fa-f\s]*>)")
STREAM = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.S)
TEXT_EXT = (".html", ".htm", ".txt", ".md", ".json", ".csv")
ZIP_EXT = (".pptx", ".docx", ".xlsx")
VIDEO = (".mp4", ".mov", ".m4v", ".webm", ".mkv")


def client_dir(p):
    p = os.path.abspath(p)
    if os.path.isdir(os.path.join(p, "03_plan")):          # a reel: <client>/reels/<reel>
        return os.path.dirname(os.path.dirname(p))
    return p


def _pdf_string(tok):
    if tok.startswith(b"<"):
        h = re.sub(rb"\s", b"", tok[1:-1])
        return bytes.fromhex(h.decode() + ("0" if len(h) % 2 else "")).decode("latin-1")
    s, out, i = tok[1:-1], bytearray(), 0
    while i < len(s):
        c = s[i]
        if c == 0x5C and i + 1 < len(s):                     # backslash escape: \( \) \\ \n or \ddd
            n = s[i + 1]
            if 0x30 <= n <= 0x37:
                m = re.match(rb"[0-7]{1,3}", s[i + 1:i + 4]).group(0)
                out.append(int(m, 8) & 0xFF)
                i += 1 + len(m)
                continue
            out.append({0x6E: 10, 0x72: 13, 0x74: 9}.get(n, n))
            i += 2
            continue
        out.append(c)
        i += 1
    return out.decode("latin-1")


def _pdf(path):
    data = open(path, "rb").read()
    found = [_pdf_string(m.group(1)) for m in PDF_URI.finditer(data)]
    for m in STREAM.finditer(data):               # link annotations often sit in compressed object streams
        try:
            d = zlib.decompress(m.group(1))
        except zlib.error:
            continue
        if b"/URI" in d:
            found += [_pdf_string(x.group(1)) for x in PDF_URI.finditer(d)]
    return found


def _zip(path):
    out = []
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if n.endswith(".rels"):
                out += re.findall(r'Target="(https?://[^"]+)"', z.read(n).decode("utf-8", "replace"))
    return out


def kind(u):
    ul = u.lower()
    if "drive.google.com" in ul:
        return "drive-folder" if "/folders/" in ul else "drive-file"
    for k, keys in (("google-doc", ("docs.google.com",)), ("youtube", ("youtube.com", "youtu.be")), ("instagram", ("instagram.com",)),
                    ("tiktok", ("tiktok.com",)), ("vimeo", ("vimeo.com",)), ("dropbox", ("dropbox.com",)), ("behance", ("behance.net",)),
                    ("pinterest", ("pinterest.", "pin.it"))):
        if any(x in ul for x in keys):
            return k
    return "other"


def links(cdir):
    """Every link in the client's identity files: [{"url", "kind", "file"}], cached per file (size + mtime)."""
    bd = os.path.join(cdir, "assets", "brand_files")
    if not os.path.isdir(bd):
        return []
    cf = os.path.join(cdir, "_learn", "brand_links.json")
    try:
        cache = json.load(open(cf, encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    out, fresh = [], {}
    for dp, _, fn in os.walk(bd):
        for f in sorted(fn):
            fp = os.path.join(dp, f)
            rel = os.path.relpath(fp, bd)
            sig = f"{os.path.getsize(fp)}:{int(os.path.getmtime(fp))}"
            if cache.get(rel, {}).get("sig") == sig:
                urls = cache[rel]["urls"]
            else:
                ext = os.path.splitext(f)[1].lower()
                try:
                    if ext == ".pdf":
                        urls = _pdf(fp)
                    elif ext in ZIP_EXT:
                        urls = _zip(fp)
                    elif ext in TEXT_EXT:
                        urls = URL_RE.findall(open(fp, encoding="utf-8", errors="replace").read())
                    else:
                        urls = []
                except Exception:  # noqa: BLE001  (a damaged file must not stop the chat start)
                    urls = []
            fresh[rel] = {"sig": sig, "urls": urls}
            seen = set()
            for u in urls:
                u = u.strip().rstrip(".,;")
                if u.lower().startswith(("http://", "https://")) and u not in seen:
                    seen.add(u)
                    out.append({"url": u, "kind": kind(u), "file": rel})
    if fresh != cache:
        try:
            os.makedirs(os.path.dirname(cf), exist_ok=True)
            json.dump(fresh, open(cf, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except OSError:
            pass
    return out


def ref_videos(cdir):
    out = []
    for dp, dn, fn in os.walk(cdir):
        dn[:] = [d for d in dn if d not in ("reels", "_study", "_learn", "assets") and not d.startswith((".", "_"))]
        out += [f for f in fn if f.lower().endswith(VIDEO)]
    return out


def summary(cdir):
    """One line for gate.py while the identity's links are not downloaded yet ("" when there are none or refs/ caught up)."""
    ls = links(cdir)
    files = [x for x in ls if x["kind"] not in ("drive-folder", "other")]
    folders = [x for x in ls if x["kind"] == "drive-folder"]
    have = len(ref_videos(cdir))
    if not ls or (have >= len(files) and not folders):
        return ""
    parts = [f"{len(files)} file link(s) (reference videos / pictures)" if files else "",
             f"{len(folders)} folder link(s) (logo, fonts, layers?)" if folders else "",
             f"{len(ls) - len(files) - len(folders)} other" if len(ls) > len(files) + len(folders) else ""]
    return (f"BRAND FILE LINKS: the client's identity files link {', '.join(p for p in parts if p)}; the client folder has {have} reference "
            f"video(s). You cannot open Drive / Instagram links: ASK Ziad (questions.json) to download the videos into "
            f"{os.path.join(cdir, 'refs')} and the logo / fonts into {os.path.join(cdir, 'assets')}, then study the refs before the scene plan. "
            f"List: python $S/scripts/brand_links.py \"{cdir}\"")


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cdir = client_dir(sys.argv[1])
    ls = links(cdir)
    if not ls:
        print(f"no links in {os.path.join(cdir, 'assets', 'brand_files')}")
        return
    print(f"# {len(ls)} link(s) in the identity files of {os.path.basename(cdir)}")
    for x in ls:
        print(f"  {x['kind']:<13} {x['url']}   ({x['file']})")
    s = summary(cdir)
    print("\n" + (s or f"refs: {len(ref_videos(cdir))} video(s) already in the client folder"))


if __name__ == "__main__":
    main()
