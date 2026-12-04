"""The owner's control dashboard (patch 166, page #/admin «لوحة التحكم», Locanda's PC only).

People = sign-in accounts (scripts/accounts.py: public GitHub JSON with hashes only) + what only this PC knows about them
(memory/team_people.json: {email: {name, role, note, created, device, clients_off}}) + their team-sync device (app/team.py):
online / last seen and the clients shared with them.

    overview(st, clients)  -> {"people": [...], "devices": [unlinked team devices], "pending": [...], "clients": [...]}
    op(st, root, body)     -> {"ok": True, ...}   ops: add, password, renew, active, remove, edit, link, share

Disabling a person also stops sharing every client with their device (and remembers which, so enabling gives them back);
their app signs them out at its next start (auth.py re-checks the accounts file once per start, 7 days offline grace).
"""
import datetime
import json
import os
import re
import sys
import threading
import time
import urllib.parse

APP = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(APP)
sys.path.insert(0, os.path.join(SKILL, "scripts"))
import accounts as A  # noqa: E402
import team as TM  # noqa: E402

PEOPLE = os.environ.get("LOCANDA_TEAM_PEOPLE") or os.path.join(SKILL, "memory", "team_people.json")   # env: test servers only (patch 178)
ROLES = ("editor", "admin")
_CACHE = {"t": 0.0, "accs": None}
_LOCK = threading.Lock()


def people():
    try:
        return json.load(open(PEOPLE, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_people(p):
    os.makedirs(os.path.dirname(PEOPLE), exist_ok=True)
    tmp = PEOPLE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False, indent=1)
    os.replace(tmp, PEOPLE)


def _accounts(force=False):
    """The accounts file through gh (1-2 s): cached 60 s, refreshed after every change."""
    if force or _CACHE["accs"] is None or time.time() - _CACHE["t"] > 60:
        _CACHE.update(accs=A.list_accounts(), t=time.time())
    return _CACHE["accs"]


def _iso_age(s):
    """Syncthing's lastSeen ("2026-11-17T03:04:05.123+02:00", or the 1970 zero time) -> unix seconds or None."""
    m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d+)?(Z|[+-]\d\d:\d\d)?", s or "")
    if not m:
        return None
    try:
        t = datetime.datetime.fromisoformat(m.group(1) + (m.group(2) if m.group(2) and m.group(2) != "Z" else "+00:00")).timestamp()
        return int(t) if t > 86400 * 365 else None
    except ValueError:
        return None


def _team(st):
    """Team-sync facts per device: {id: {name, email, online, last_seen, clients}} + pending requests. Empty when sync is off."""
    if not (st and st.running()):
        return {}, []
    devs = st.devices()
    conns = st.connections()
    try:
        stats = st.device_stats()
    except Exception:  # noqa: BLE001
        stats = {}
    fol = [f for f in st.folders() if f["id"] != TM.GLOBAL_ID]     # patch 167: Locanda's rules folder is not a client
    out = {}
    for d in devs:
        name, email = TM.parse_device_name(d.get("name") or "")
        out[d["deviceID"]] = {"id": d["deviceID"], "name": name or d["deviceID"][:7], "email": email,
                              "online": bool((conns.get(d["deviceID"]) or {}).get("connected")),
                              "last_seen": _iso_age((stats.get(d["deviceID"]) or {}).get("lastSeen")),
                              "clients": sorted(f.get("label") or f["id"] for f in fol
                                                if any(x["deviceID"] == d["deviceID"] for x in f.get("devices", [])))}
    pend = []
    for k, v in (st.pending_devices() or {}).items():
        name, email = TM.parse_device_name(v.get("name") or "")
        pend.append({"id": k, "name": name, "email": email, "address": v.get("address") or ""})
    return out, pend


def overview(st, clients, force=False, root=None):
    with _LOCK:
        accs = _accounts(force)
    ppl = people()
    devs, pend = _team(st)
    linked = set()
    out = []
    today = datetime.date.today().isoformat()
    for a in accs:
        email = a["email"]
        p = ppl.get(email or "", {})
        dev_id = p.get("device") if p.get("device") in devs else None   # the link saved at accept / by hand (never re-read from names:
        d = devs.get(dev_id) if dev_id else None                         # an editor can rename their device)
        if dev_id:
            linked.add(dev_id)
        out.append({"email": email, "id": a["id"], "known": bool(email), "name": p.get("name") or (d or {}).get("name") or (email or "").split("@")[0],
                    "role": p.get("role") or "editor", "note": p.get("note") or "", "created": p.get("created"),
                    "active": a["active"], "expires": a["expires"], "expired": bool(a["expires"] and a["expires"] < today),
                    "device": d, "clients_off": p.get("clients_off") or []})
    out.sort(key=lambda x: (not x["active"], not x["known"], (x["name"] or "").lower()))
    if root:
        try:
            last = last_actions(st, root, clients)
        except Exception:  # noqa: BLE001
            last = {}
        for p in out:
            p["last"] = last.get(p["email"]) or (last.get(p["device"]["id"][:7]) if p["device"] else None)
    return {"people": out, "devices": [d for k, d in devs.items() if k not in linked], "pending": pend, "clients": clients,
            "sync": bool(st and st.running()), "checked": int(_CACHE["t"])}


def activity(st, root, clients, who="", client="", reel="", kind="", days=31, limit=400):
    """The timeline: what every person did (their apps' logs, synced from the client folders) + which files changed by which
    device (this PC's own Syncthing log, can't be edited from an editor's PC). Newest first."""
    since = int(time.time()) - int(days) * 86400
    devs, _ = _team(st) if st else ({}, [])
    by7 = {k[:7]: d for k, d in devs.items()}
    ppl = people()
    email_of_dev = {v.get("device", "")[:7]: e for e, v in ppl.items() if v.get("device")}

    def person(email, dev7, fallback):
        email = email or email_of_dev.get(dev7) or (by7.get(dev7) or {}).get("email")
        if dev7 == "me" or (not email and dev7 == "local" and fallback == "Locanda"):
            return "me", "Locanda (انت)"
        name = (ppl.get(email or "", {}).get("name")) or (by7.get(dev7) or {}).get("name") or fallback or dev7
        return email or dev7, name

    items = []
    for c, path in TM.activity_files(root, [x for x in clients if not client or x == client]):
        for e in TM.read_jsonl([path], since):
            key, name = person(e.get("email"), str(e.get("dev") or ""), e.get("who") or "")
            items.append({"t": e["t"], "kind": "action", "key": key, "name": name, "client": c, "reel": e.get("reel") or "",
                          "what": e.get("what") or "", "detail": e.get("detail") or ""})
    cd = TM.changes_dir(root)
    try:
        ch = [os.path.join(cd, n) for n in os.listdir(cd) if n.startswith("changes-") and n.endswith(".jsonl")]
    except OSError:
        ch = []
    for e in TM.read_jsonl(sorted(ch)[-2:], since):
        if client and e.get("client") != client:
            continue
        key, name = person(None, str(e.get("dev") or ""), "")
        items.append({"t": e["t"], "kind": "files", "key": key, "name": name, "client": e.get("client") or "", "reel": e.get("reel") or "",
                      "what": e.get("area") or "", "detail": "، ".join(e.get("sample") or []), "n": e.get("n", 0), "del": e.get("del", 0)})
    people_seen = sorted({(i["key"], i["name"]) for i in items}, key=lambda x: x[1].lower())
    if who:
        items = [i for i in items if i["key"] == who]
    if reel:
        items = [i for i in items if reel.lower() in i["reel"].lower()]
    if kind in ("action", "files"):
        items = [i for i in items if i["kind"] == kind]
    items.sort(key=lambda i: -i["t"])
    return {"items": items[:limit], "total": len(items), "people": [{"key": k, "name": n} for k, n in people_seen], "clients": clients}


def last_actions(st, root, clients):
    """{person key: newest action} for the people cards ("last: chat in Client C › reel, 5 min ago")."""
    out = {}
    for i in activity(st, root, clients, kind="action", days=14, limit=5000)["items"]:
        out.setdefault(i["key"], i)
    return out


HOLDER = os.path.join("03_plan", "holder.json")     # written ONLY by Locanda's PC (one writer): who the reel is with now


def holder(reel):
    try:
        return json.load(open(os.path.join(reel, HOLDER), encoding="utf-8"))
    except (OSError, ValueError):
        return None


def reels_board(st, root, clients, days=60):
    """Every client's recent reels: stage, who made it, who worked last and when, who holds it, pulled to this PC or light."""
    import locanda as L
    since = int(time.time()) - days * 86400
    ppl = people()
    out = []
    for c in clients:
        evs = TM.read_jsonl([p for _, p in TM.activity_files(root, [c], months=3)])
        by_reel = {}
        for e in sorted(evs, key=lambda e: e.get("t", 0)):
            by_reel.setdefault(e.get("reel") or "", []).append(e)
        try:
            reels = L.reels(c)
        except Exception:  # noqa: BLE001
            continue
        for r in reels:
            p = os.path.join(root, c, "reels", r)
            ev = by_reel.get(r) or []
            try:
                mt = int(os.path.getmtime(p))
            except OSError:
                mt = 0
            last_t = ev[-1]["t"] if ev else mt
            if last_t < since:
                continue
            made = next((e for e in ev if e.get("what") == "new"), ev[0] if ev else {})
            h = holder(p)
            try:
                stg = L.stage(p)
            except Exception:  # noqa: BLE001
                stg = ""
            pulled = None
            if st and st.running():
                try:
                    pulled = TM.is_pulled(st, c, r)
                except Exception:  # noqa: BLE001
                    pulled = None
            out.append({"client": c, "reel": r, "stage": stg, "t": last_t, "last": (ev[-1].get("who") if ev else ""),
                        "last_what": (ev[-1].get("what") if ev else ""), "made_by": made.get("who") or "",
                        "holder": h, "holder_name": (ppl.get((h or {}).get("email") or "", {}).get("name") or (h or {}).get("name") or ""),
                        "pulled": pulled})
    out.sort(key=lambda x: -x["t"])
    return out


def handoff(st, root, client, reel, email):
    """Give a reel to another person: Locanda's PC takes the reel in full (pull), the client is shared with their device, and
    03_plan/holder.json says it is theirs now. Their app gets the whole reel from Locanda's PC (the first editor may be offline
    once Locanda has it). email "" = take it back to Locanda (holder = Locanda)."""
    p = os.path.join(root, client, "reels", reel)
    if not os.path.isdir(p):
        raise ValueError("مفيش ريل بالاسم ده")
    if not (st and st.running()):
        raise ValueError("شغّل التيم الأول (الإعدادات > التيم)")
    rec = {"since": int(time.time()), "by": "Locanda"}
    if email:
        email = A.norm(email)
        dev = _device_of(st, email)
        if not dev:
            raise ValueError("الشخص ده لسه ما اتصلش بالتيم من جهازه")
        TM.hub_share(st, root, client, dev, on=True)
        rec.update(email=email, name=people().get(email, {}).get("name") or email.split("@")[0], device=dev[:7])
    else:
        rec.update(email=None, name="Locanda", device="me")
    try:
        TM.hub_pull(st, client, reel, on=True)
    except ValueError:
        pass                                    # the client is not shared with anyone yet: the reel is already full here
    os.makedirs(os.path.dirname(os.path.join(p, HOLDER)), exist_ok=True)
    with open(os.path.join(p, HOLDER), "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=1)
    return rec


def job_people(st):
    """patch 178: who Locanda can send a video to: people linked to a team device (from this PC's own list, no accounts call)."""
    devs, _ = _team(st)
    out = []
    for email, p in people().items():
        d = devs.get(p.get("device") or "")
        if d:
            out.append({"email": email, "name": p.get("name") or email.split("@")[0], "online": d["online"], "clients": d["clients"]})
    return sorted(out, key=lambda x: x["name"].lower())


def job_people_local():
    """patch 193, «على جهازي»: who a reel can go to for remote work on this PC: the team's editors / admins (no team device needed).
    "active" comes from the accounts list when it is already loaded (no gh call here)."""
    accs = {a.get("email"): a for a in (_CACHE.get("accs") or []) if a.get("email")}
    out = []
    for email, p in people().items():
        if not isinstance(p, dict) or (p.get("role") or "editor") not in ROLES:
            continue
        a = accs.get(email)
        out.append({"email": email, "name": p.get("name") or email.split("@")[0], "online": False,
                    "active": None if a is None else bool(a.get("active")), "local": True})
    return sorted(out, key=lambda x: x["name"].lower())


def job_send_local(root, client, reel, email, note="", names=()):
    """patch 193, «على جهازي»: the reel stays on this PC and a remote editor works on it from his browser. holder.json says it is his
    (mode "local"); nothing is shared, copied to _team/material or synced. names = the raw files the reel got for him."""
    p = os.path.join(root, client, "reels", reel)
    if not os.path.isdir(p):
        raise ValueError("مفيش ريل بالاسم ده")
    email = A.norm(email or "")
    raw = os.path.join(p, "01_raw")
    files = [{"name": n, "size": os.path.getsize(os.path.join(raw, n))} for n in names if os.path.isfile(os.path.join(raw, n))]
    rec = {"since": int(time.time()), "by": "Locanda", "email": email,
           "name": (people().get(email) or {}).get("name") or email.split("@")[0], "device": "remote", "mode": "local",
           "job": {"t": int(time.time()), "note": (note or "").strip()[:2000], "files": files, "bytes": sum(f["size"] for f in files)}}
    os.makedirs(os.path.join(p, "03_plan"), exist_ok=True)
    with open(os.path.join(p, HOLDER), "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=1)
    return rec


def job_end_local(root, client, reel):
    """patch 193: take a «على جهازي» reel back (holder = Locanda): the editor's access ends at once."""
    p = os.path.join(root, client, "reels", reel)
    if not os.path.isdir(p):
        raise ValueError("مفيش ريل بالاسم ده")
    rec = {"since": int(time.time()), "by": "Locanda", "email": None, "name": "Locanda", "device": "me"}
    with open(os.path.join(p, HOLDER), "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=1)
    return rec


def job_send(st, root, client, reel, email, note="", files=(), move=False):
    """patch 178: give a reel + its raw video to an editor. The video(s) go to <client>/_team/material/<reel>/ (only the hub writes
    there) and are hard-linked into the hub's own reel 01_raw (no 2nd copy). files empty = the reel's own 01_raw videos (linked the
    other way). The client is shared with the editor's device; holder.json says whose it is + what to download. Nothing heavy moves
    until the editor presses «تحميل الماتريال» on their PC (their app holds _team/material)."""
    import shutil
    p = os.path.join(root, client, "reels", reel)
    if not os.path.isdir(p):
        raise ValueError("مفيش ريل بالاسم ده")
    if not (st and st.running()):
        raise ValueError("شغّل التيم الأول (الإعدادات > التيم)")
    email = A.norm(email or "")
    dev = _device_of(st, email) if email else None
    if not dev:
        raise ValueError("الشخص ده لسه ما اتصلش بالتيم من جهازه")
    cd = os.path.join(root, client)
    md = TM.material_dir(cd, reel)
    raw = os.path.join(p, "01_raw")
    os.makedirs(md, exist_ok=True)
    os.makedirs(raw, exist_ok=True)

    def link(src, dst):
        try:
            os.link(src, dst)
        except OSError:
            shutil.copy2(src, dst)

    names = []
    for v in files or []:
        if not os.path.isfile(v):
            raise ValueError(f"الملف مش موجود: {v}")
    for v in files or []:
        n = os.path.basename(v)
        dst = os.path.join(md, n)
        if not os.path.exists(dst):
            (shutil.move if move else shutil.copy2)(v, dst)
        if not os.path.exists(os.path.join(raw, n)):
            link(dst, os.path.join(raw, n))
        names.append(n)
    if not files:                                   # an existing reel: its own raw becomes the material
        for n in sorted(os.listdir(raw)):
            if n.lower().endswith(TM.VIDEO + (".wav", ".mp3", ".m4a")) and os.path.isfile(os.path.join(raw, n)):
                if not os.path.exists(os.path.join(md, n)):
                    link(os.path.join(raw, n), os.path.join(md, n))
                names.append(n)
    if not names:
        raise ValueError("مفيش فيديو في الريل ده: اختار الفيديو اللي هيتبعت")
    job_files = [{"name": n, "size": os.path.getsize(os.path.join(md, n))} for n in names]
    TM.hub_share(st, root, client, dev, on=True)
    TM.hub_refresh(st, client)                      # older folders: add the material line to the hub's ignores
    rec = {"since": int(time.time()), "by": "Locanda", "email": email,
           "name": people().get(email, {}).get("name") or email.split("@")[0], "device": dev[:7],
           "job": {"t": int(time.time()), "note": (note or "").strip()[:2000], "files": job_files,
                   "bytes": sum(f["size"] for f in job_files)}}
    os.makedirs(os.path.join(p, "03_plan"), exist_ok=True)
    with open(os.path.join(p, HOLDER), "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=1)
    st.scan(TM.slug(client))
    return rec


JOB_STEPS = ("job_seen", "material_start", "material_done")


def jobs_sent(root, clients, limit=12):
    """patch 178: the videos Locanda sent, newest first, with how far the editor got (their app's log lines: seen / downloading / done)."""
    out = []
    for c in clients:
        rd = os.path.join(root, c, "reels")
        try:
            names = os.listdir(rd)
        except OSError:
            continue
        evs = None
        for r in names:
            h = holder(os.path.join(rd, r))
            if not (h and h.get("job")):
                continue
            if evs is None:
                evs = TM.read_jsonl([p for _, p in TM.activity_files(root, [c], months=2)])
            seen = {}
            for e in sorted(evs, key=lambda e: int(e.get("t") or 0)):     # 178b: the latest of start / pause wins
                if e.get("reel") == r and e.get("what") in JOB_STEPS + ("material_pause",) and int(e.get("t") or 0) >= int(h["job"].get("t") or 0):
                    seen[e["what"]] = int(e.get("t") or 0)
            run = max(("material_start", "material_pause"), key=lambda k: seen.get(k, -1))
            step = ("material_done" if "material_done" in seen else run if run in seen else "job_seen" if "job_seen" in seen else "")
            out.append({"client": c, "reel": r, "name": h.get("name"), "email": h.get("email"), "t": h["job"].get("t"),
                        "note": h["job"].get("note") or "", "bytes": h["job"].get("bytes") or 0, "files": len(h["job"].get("files") or []),
                        "step": step, "mode": h.get("mode") or ""})      # patch 193: "local" = «على جهازي»
    out.sort(key=lambda x: -int(x["t"] or 0))
    return out[:limit]


def _seen_file(root):
    return os.path.join(TM.changes_dir(root), "requests_seen.json")      # hub-only (never synced)


def requests(root, clients):
    """Editors' open requests (light copy / whole reel) that Locanda has not approved or turned down yet, newest first."""
    seen = TM._jload(_seen_file(root), {})
    out = []
    for c in clients:
        cd = os.path.join(root, c)
        ok = TM.approved(cd)
        for q in TM.requests_of(cd):
            a = (ok.get(q["reel"]) or {}).get(q["kind"]) or {}
            if int(a.get("t") or 0) >= q["t"] or seen.get(f"{c}|{q['reel']}|{q['dev']}|{q['t']}"):
                continue
            out.append({**q, "client": c})
    out.sort(key=lambda x: -x["t"])
    return out


def make_light_now(reel):
    """Right after approving: the tiny renders + compressed board of one reel (renders made on THIS PC), in the background."""
    def run():
        for f in TM.lite_todo(reel, max_age_days=3650):
            try:
                TM.make_lite(reel, f, TM.ffmpeg_path())
            except Exception as e:  # noqa: BLE001
                print("light copy:", f, repr(e), flush=True)
        for n in TM.board_lite_todo(reel):
            try:
                TM.make_board_lite(reel, n)
            except Exception as e:  # noqa: BLE001
                print("light copy:", n, repr(e), flush=True)
    threading.Thread(target=run, daemon=True).start()


def approve(st, root, client, reel, kind, dev=None):
    """kind "light": the reel's tiny renders + compressed storyboard are offered to the client's editors; "full": the whole reel."""
    if not (st and st.running()):
        raise ValueError("شغّل التيم الأول (الإعدادات > التيم)")
    p = os.path.join(root, client, "reels", reel)
    if not os.path.isdir(p):
        raise ValueError("مفيش ريل بالاسم ده")
    if kind == "full":
        TM.hub_pull(st, client, reel, on=True)
    else:
        kind = "light"
        make_light_now(p)
        TM.hub_light(st, client, reel, on=True)
    TM.set_approved(os.path.join(root, client), reel, kind, dev)
    return {"ok": True, "kind": kind}


def dismiss(root, client, reel, dev, t):
    s = TM._jload(_seen_file(root), {})
    s[f"{client}|{reel}|{dev}|{t}"] = int(time.time())
    TM._jsave(_seen_file(root), s)


# ---------------- the hub's editable copy of editors' reels (patch 167, app/team.py EDIT_SKIP) ----------------
def _edit_file(root):
    return os.path.join(TM.changes_dir(root), "editable.json")      # hub-only (never synced): who made each reel


def _heavy_here(p):
    """This PC has heavy files of the reel of its own (raw / a built page / a full render): it was made (or pulled) here."""
    try:
        if any(f.lower().endswith(TM.VIDEO) for f in os.listdir(os.path.join(p, "01_raw"))):
            return True
    except OSError:
        pass
    if os.path.exists(os.path.join(p, "05_build", "hf", "index.html")):
        return True
    try:
        return any(f.lower().endswith(".mp4") for f in os.listdir(os.path.join(p, "06_render")))
    except OSError:
        return False


def reel_origin(st, root, client, reel, evs, state):
    """"editor" (made on an editor's PC: may get an editable copy), "hub" (made here: its heavy files must never be offered to the
    editors) or None (not sure yet). Decided once and remembered (the hub's own files can't fool it later)."""
    k = f"{client}|{reel}"
    o = state.setdefault("origin", {}).get(k)
    if o:
        return o
    me7 = st.my_id()[:7]
    new = next((e for e in evs if e.get("what") == "new"), None)
    if new:
        dev = str(new.get("dev") or "")
        o = "hub" if dev in (me7, "me") else ("editor" if dev not in ("", "local") else None)
    p = os.path.join(root, client, "reels", reel)
    if not o and _heavy_here(p):
        o = "hub"
    if not o:
        for rel in ("03_plan/meta.json", "03_plan/reel.json", "02_analysis/transcript.txt"):
            try:
                r = st.api("GET", f"/rest/db/file?folder={urllib.parse.quote(TM.slug(client))}&file={urllib.parse.quote(f'reels/{reel}/{rel}')}")
            except Exception:  # noqa: BLE001  (not in the index)
                continue
            by = ((r or {}).get("global") or {}).get("modifiedBy") or ""
            if by:
                o = "editor" if by != me7 else None
                break
    if o:
        state["origin"][k] = o
    return o


def _need_by_reel(st, client):
    out = {}
    try:
        for n, s in st.need(TM.slug(client)):
            parts = n.replace("\\", "/").split("/")
            if len(parts) > 2 and parts[0] == "reels":
                x = out.setdefault(parts[1], [0, 0])
                x[0] += 1
                x[1] += s
    except Exception:  # noqa: BLE001
        pass
    return out


def editable_plan(st, root, cfg, details=False):
    """Which editors' reels the hub should hold an editable copy of, per the owner's setting cfg {mode, days, multi}.
    -> ({client: set(reels)}, rows). rows (details=True) also carry sizes (Syncthing's index) and what is here / still arriving."""
    import locanda as L
    mode = cfg.get("mode") if cfg.get("mode") in TM.EDIT_MODES else "off"
    days, multi = int(cfg.get("days") or 60), bool(cfg.get("multi"))
    state = TM._jload(_edit_file(root), {})
    me = st.my_id()
    now = time.time()
    plan, rows = {}, []
    for f in st.folders():
        if f["id"] == TM.GLOBAL_ID:
            continue
        client = f.get("label") or os.path.basename(f["path"])
        devs = [d["deviceID"] for d in f.get("devices", []) if d["deviceID"] != me]
        plan[client] = set()
        if not devs or not os.path.isdir(os.path.join(root, client, "reels")):
            continue
        evs = TM.read_jsonl([p for _, p in TM.activity_files(root, [client], months=6)])
        by_reel = {}
        for e in sorted(evs, key=lambda e: e.get("t", 0)):
            by_reel.setdefault(e.get("reel") or "", []).append(e)
        sizes = need = {}
        if details:
            try:
                sizes = TM.edit_sizes(st, client)
            except Exception:  # noqa: BLE001
                sizes = {}
            need = _need_by_reel(st, client)
        try:
            pulled = TM.pulled_of(st.get_ignores(f["id"]))
        except Exception:  # noqa: BLE001
            pulled = set()
        try:
            reels = L.reels(client)
        except Exception:  # noqa: BLE001
            reels = []
        for r in reels:
            ev = by_reel.get(r) or []
            if reel_origin(st, root, client, r, ev, state) != "editor":
                continue
            p = os.path.join(root, client, "reels", r)
            try:
                last = max([int(ev[-1]["t"]) if ev else 0] + [int(os.path.getmtime(os.path.join(p, "03_plan", x)))
                                                              for x in os.listdir(os.path.join(p, "03_plan"))])
            except (OSError, ValueError):
                last = 0
            try:
                stg = L.stage(p)
            except Exception:  # noqa: BLE001
                stg = ""
            recent = now - last <= days * 86400
            blocked = len(devs) > 1 and not multi
            on = mode != "off" and recent and not blocked and (mode == "all" or stg in TM.EDIT_STAGES)
            if on:
                plan[client].add(r)
            if details:
                made = next((e for e in ev if e.get("what") == "new"), ev[0] if ev else {})
                gs = TM.glob_safe(r)
                rows.append({"client": client, "reel": r, "stage": stg, "t": last, "made_by": made.get("who") or "", "recent": recent,
                             "fixes": stg in TM.EDIT_STAGES, "multi": len(devs) > 1, "on": on, "pulled": gs in pulled,
                             "size": (sizes.get(r) or [0, 0])[0], "all": (sizes.get(r) or [0, 0])[1],
                             "need": (need.get(r) or [0, 0])[1], "need_n": (need.get(r) or [0, 0])[0]})
    TM._jsave(_edit_file(root), state)
    rows.sort(key=lambda x: -x["t"])
    return plan, rows


def editable_apply(st, root, cfg):
    """Write each shared client folder's ignore lines for the setting. Returns the clients whose lines changed."""
    plan, _ = editable_plan(st, root, cfg)
    return [c for c, want in plan.items() if TM.hub_editable(st, c, want)]


def editable_state(st, root, cfg):
    import shutil
    _, rows = editable_plan(st, root, cfg, details=True)
    try:
        du = shutil.disk_usage(root)
        disk = {"free": du.free, "total": du.total}
    except OSError:
        disk = {}
    days = int(cfg.get("days") or 60)
    elig = [x for x in rows if x["recent"] and (not x["multi"] or cfg.get("multi"))]
    tot = {"fixes": sum(x["size"] for x in elig if x["fixes"]), "all": sum(x["size"] for x in elig),
           "on": sum(x["size"] for x in rows if x["on"]), "need": sum(x["need"] for x in rows if x["on"] or x["pulled"]),
           "n_fixes": sum(1 for x in elig if x["fixes"]), "n_all": len(elig), "n_on": sum(1 for x in rows if x["on"]),
           "multi_clients": sorted({x["client"] for x in rows if x["multi"]})}
    return {"cfg": {"mode": cfg.get("mode") or "off", "days": days, "multi": bool(cfg.get("multi"))}, "disk": disk, "totals": tot,
            "rows": rows[:200]}


# ---------------- a client made on an editor's PC (patch 167, app/team.py editor_offer_clients) ----------------
def _offers_file(root):
    return os.path.join(TM.changes_dir(root), "client_offers.json")    # hub-only: what Locanda decided per offer


def _dev_blocked(dev):
    """An editor Locanda stopped (dashboard «وقّفه»): his offers wait, and Locanda's rules folder is not shared with him."""
    for email, p in people().items():
        if p.get("device") == dev:
            if p.get("clients_off"):
                return True
            a = next((a for a in (_CACHE.get("accs") or []) if a.get("email") == email), None)
            return bool(a and not a.get("active"))
    return False


def offers_auto(st, root):
    """The hub: take every editor's new client by itself, unless the name is taken here (then it waits in the dashboard).
    Returns [(client, device)] taken now."""
    seen = TM._jload(_offers_file(root), {})
    known = {d["deviceID"] for d in st.devices()}
    took = []
    for o in TM.pending_folders(st):
        if o["id"] == TM.GLOBAL_ID or seen.get(f'{o["id"]}|{o["dev"]}') or o["dev"] not in known or _dev_blocked(o["dev"]):
            continue
        if TM.offer_clash(st, root, o["id"], o["label"]) is None:
            took.append((TM.hub_accept_offer(st, root, o["id"], o["label"], o["dev"]), o["dev"]))
    return took


def offers(st, root):
    """Editors' new clients waiting for Locanda (the name is taken here, or the editor is stopped)."""
    if not (st and st.running()):
        return []
    seen = TM._jload(_offers_file(root), {})
    names = {d["deviceID"]: TM.parse_device_name(d.get("name") or "")[0] for d in st.devices()}
    out = []
    for o in TM.pending_folders(st):
        if o["id"] == TM.GLOBAL_ID or seen.get(f'{o["id"]}|{o["dev"]}') or o["dev"] not in names:
            continue
        why = TM.offer_clash(st, root, o["id"], o["label"])
        if why is None and not _dev_blocked(o["dev"]):
            continue                              # the keeper takes it by itself in a moment
        out.append({**o, "who": names.get(o["dev"]) or o["dev"][:7], "why": why or "blocked"})
    return out


def offer_decide(st, root, fid, dev, label, do):
    """do "merge": the editor's client and Locanda's client of the same name are one client (shared, files merge); "take": take it
    as is (no clash any more / a stopped editor's client); "keep": leave it on the editor's PC (asked again only if he offers it anew)."""
    if do == "merge":
        name = TM.hub_merge_offer(st, root, fid, label, dev)
    elif do == "take":
        if TM.offer_clash(st, root, fid, label):
            raise ValueError("الاسم ده موجود عندك: اختار «نفس العميل» أو «سيبه عنده»")
        name = TM.hub_accept_offer(st, root, fid, label, dev)
    else:
        name = label
        try:
            TM.dismiss_folder(st, fid, dev)
        except Exception:  # noqa: BLE001
            pass
    s = TM._jload(_offers_file(root), {})
    s[f"{fid}|{dev}"] = {"do": do, "t": int(time.time()), "label": label}
    TM._jsave(_offers_file(root), s)
    return name


def _device_of(st, email):
    p = people().get(email, {})
    devs, _ = _team(st)
    return p["device"] if p.get("device") in devs else None


def _share_all(st, root, dev, clients, on):
    for c in clients:
        try:
            TM.hub_share(st, root, c, dev, on=on)
        except Exception:  # noqa: BLE001  (a client folder renamed / gone: skip it)
            pass


def op(st, root, b):
    o = b.get("op")
    email = A.norm(b["email"]) if b.get("email") else None
    ppl = people()
    res = {"ok": True}
    if o == "add":
        role = b.get("role") if b.get("role") in ROLES else "editor"
        res["password"] = A.add(email, int(b.get("days") or 0))
        ppl[email] = {**ppl.get(email, {}), "name": (b.get("name") or "").strip()[:40] or email.split("@")[0], "role": role,
                      "note": (b.get("note") or "").strip()[:200], "created": int(time.time())}
        _save_people(ppl)
    elif o == "password":
        res["password"] = A.set_password(email)
    elif o == "renew":
        res["expires"] = A.renew(email, int(b.get("days") or 0), b.get("until") or None)
    elif o == "active":
        on = bool(b.get("on"))
        dev = _device_of(st, email) if st and st.running() else None
        p = ppl.setdefault(email, {})
        if dev and not on:                             # HUB FIRST: stop sharing everything now (works while they're offline);
            devs, _ = _team(st)                         # remember what, to give it back. The accounts file comes second.
            p["clients_off"] = sorted(set(p.get("clients_off") or []) | set(devs[dev]["clients"]))
            _save_people(ppl)
            _share_all(st, root, dev, devs[dev]["clients"], False)
        A.set_active(email, on)
        if dev and on and p.get("clients_off"):
            _share_all(st, root, dev, p["clients_off"], True)
            p["clients_off"] = []
        _save_people(ppl)
    elif o == "remove":
        dev = _device_of(st, email) if st and st.running() else None
        if dev:                                        # hub first, then the accounts file
            devs, _ = _team(st)
            _share_all(st, root, dev, devs[dev]["clients"], False)
            st.remove_device(dev)
        A.remove(email)
        ppl.pop(email, None)
        _save_people(ppl)
    elif o == "edit":
        p = ppl.setdefault(email, {})
        if "name" in b:
            p["name"] = (b.get("name") or "").strip()[:40]
        if b.get("role") in ROLES:
            p["role"] = b["role"]
        if "note" in b:
            p["note"] = (b.get("note") or "").strip()[:200]
        _save_people(ppl)
    elif o == "link":                                  # this team device belongs to this account ("" = unlink)
        ppl.setdefault(email, {})["device"] = (b.get("device") or "").strip().upper() or None
        _save_people(ppl)
    elif o == "share":                                 # client <-> person (their linked device)
        dev = b.get("device") or (_device_of(st, email) if email else None)
        if not (st and st.running()):
            raise ValueError("شغّل التيم الأول (الإعدادات > التيم)")
        if not dev:
            raise ValueError("الشخص ده لسه ما اتصلش بالتيم من جهازه")
        TM.hub_share(st, root, b["client"], dev, on=bool(b.get("on")))
    else:
        raise ValueError("op?")
    if (o == "active" and not b.get("on")) or o in ("remove", "password"):
        try:                                           # patch 193: his browser sessions on this PC end now, not at the next re-check
            import editor_access as EA
            EA.revoke(email, unbind=o in ("remove", "password"))    # 193b: a new password / removal frees his Tailscale tie too
        except Exception as e:  # noqa: BLE001
            print("editor sessions:", repr(e), flush=True)
    if o in ("add", "password", "renew", "active", "remove"):
        with _LOCK:
            _accounts(force=True)
    return res
