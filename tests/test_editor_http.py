"""In-process HTTP tests for «دخول المونتيرز» (patch 193): a real app server on 127.0.0.1:<free port> over a temp workspace.
"Remote" requests look like tailscale serve (Host = the PC's Tailscale name, X-Forwarded-For). Nothing real is touched."""
import json
import os
import secrets
import subprocess
import sys
import time
import unittest
from unittest import mock

import editor_fixture as F

EA, CH, AU, server, admin = F.EA, F.CH, F.AU, F.server, F.admin
req, q = F.req, F.q
OWN = q(c=F.CLIENT, r=F.R_MARWAN)
TAM = q(c=F.CLIENT, r=F.R_TAMER)


def ok_run(*a, **k):
    return subprocess.CompletedProcess(a[0] if a else [], 0, "", "")


class Base(unittest.TestCase):
    def setUp(self):
        F.reset()


class FlagOff(Base):
    def test_flag_off_unchanged(self):
        F.set_flag(False)
        r = req("GET", "/api/settings")                         # the phone today: full owner rights, no sign-in
        self.assertEqual(r.status, 200)
        self.assertIn("remote_hosts", r.json)
        self.assertEqual(req("GET", "/api/state").status, 200)
        self.assertEqual(req("GET", f"/media?{q(c=F.CLIENT, r=F.R_TAMER, f='06_render/preview.mp4')}").status, 200)
        auth0 = dict(server.AUTH)
        try:
            r = req("POST", "/api/auth/login", {"email": F.MARWAN, "password": F.PW})   # the old path: AU.login (app-wide)
            self.assertEqual(r.status, 200)
            self.assertEqual(r.json, {"ok": True})
            self.assertFalse([c for c in r.header("Set-Cookie") if c.startswith("lr_s=")])
            self.assertTrue(os.path.exists(AU.STATE))
        finally:
            server.AUTH.clear()
            server.AUTH.update(auth0)
            if os.path.exists(AU.STATE):
                os.remove(AU.STATE)
        self.assertEqual(req("GET", "/api/settings", headers={"Tailscale-Funnel-Request": "?1"}).status, 403)   # hardening, switch off too
        self.assertEqual(F.log_lines(), [])                     # nothing is logged with the switch off


class Sessions(Base):
    def test_remote_without_session_401(self):
        for path in ("/api/state", f"/api/reel?{OWN}", f"/media?{OWN}&f=06_render/preview.mp4", "/api/settings"):
            r = req("GET", path)
            self.assertEqual(r.status, 401, path)
            self.assertTrue(r.json.get("login"))
        self.assertEqual(req("POST", "/api/chat/send", {"c": F.CLIENT, "r": F.R_MARWAN, "text": "x"}).status, 401)
        self.assertEqual(req("GET", "/").status, 200)
        self.assertEqual(req("GET", "/brand/locanda-lockup-horizontal-dark-transparent.svg").status, 200)
        r = req("GET", "/api/auth/status")
        self.assertEqual(r.status, 200)
        self.assertFalse(r.json["ok"])

    def test_login_cookie_and_no_app_auth(self):
        auth0 = dict(server.AUTH)
        r = req("POST", "/api/auth/login", {"email": F.MARWAN.upper(), "password": F.PW})
        self.assertEqual(r.status, 200, r.json)
        self.assertEqual(r.json["role"], "editor")
        sc = [c for c in r.header("Set-Cookie") if c.startswith("lr_s=")][0]
        for part in ("HttpOnly", "SameSite=Strict", "Max-Age=43200", "Path=/", "Secure"):
            self.assertIn(part, sc)
        self.assertEqual(server.AUTH, auth0)
        self.assertFalse(os.path.exists(AU.STATE))
        st = req("GET", "/api/auth/status", cookie=sc.split(";")[0]).json
        self.assertEqual((st["ok"], st["role"], st["name"], st["owner"]), (True, "editor", "Marwan", False))
        r = req("POST", "/api/auth/logout", cookie=sc.split(";")[0])
        self.assertIn("Max-Age=0", r.header("Set-Cookie")[0])
        self.assertEqual(req("GET", "/api/editor/reels", cookie=sc.split(";")[0]).status, 401)

    def test_owner_session_is_owner(self):
        ck = F.login(F.ZIAD)
        Z = F.ZIAD_TS
        st = req("GET", "/api/auth/status", cookie=ck, ts=Z).json
        self.assertEqual((st["role"], st["owner"]), ("owner", True))
        self.assertEqual(req("GET", "/api/state", cookie=ck, ts=Z).status, 200)       # Ziad's phone keeps today's rights
        self.assertIn("Max-Age=2592000", [c for c in req("POST", "/api/auth/login", {"email": F.ZIAD, "password": F.PW}, ts=Z).header("Set-Cookie")][0])
        r = req("POST", "/api/phone", {"on": True}, cookie=ck, ts=Z)                  # remote-only guards still apply
        self.assertEqual(r.status, 400)

    def test_login_refusals(self):
        self.assertEqual(req("POST", "/api/auth/login", {"email": F.MARWAN, "password": "nope"}).status, 400)
        r = req("POST", "/api/auth/login", {"email": F.CUSTOMER, "password": F.PW})
        self.assertEqual((r.status, r.json["error"]), (403, "الحساب ده مش من فريق Locanda"))
        self.assertEqual(req("POST", "/api/auth/login", {"email": F.DISABLED, "password": F.PW}).status, 400)
        self.assertEqual(req("POST", "/api/auth/login", {"email": F.EXPIRED, "password": F.PW}).status, 400)
        for _ in range(4):
            self.assertEqual(req("POST", "/api/auth/login", {"email": F.MARWAN, "password": "nope"}).status, 400)
        r = req("POST", "/api/auth/login", {"email": F.MARWAN, "password": F.PW})       # the 6th try in 15 min, even the right one
        self.assertEqual(r.status, 429)
        self.assertEqual(req("POST", "/api/auth/login", {"email": F.TAMER, "password": "nope"}).status, 429)   # same source
        self.assertEqual(req("POST", "/api/auth/login", {"email": F.TAMER, "password": F.PW}, xff="100.64.0.99").status, 200)

    def test_forged_and_expired_cookie(self):
        ck = F.login(F.MARWAN)
        sid = ck.split("=", 1)[1].rsplit(".", 1)[0]
        self.assertEqual(req("GET", "/api/editor/reels", cookie=ck).status, 200)
        r = req("GET", "/api/editor/reels", cookie=f"lr_s={sid}.{'0' * 32}")
        self.assertEqual(r.status, 401)
        self.assertIn("Max-Age=0", r.header("Set-Cookie")[0])
        u = secrets.token_urlsafe(32)
        self.assertEqual(req("GET", "/api/editor/reels", cookie=f"lr_s={u}.{EA._sign(u)}").status, 401)     # well signed, unknown
        EA._sessions()[EA._key(sid)]["exp"] = time.time() - 1
        self.assertEqual(req("GET", "/api/editor/reels", cookie=ck).status, 401)
        ck2 = F.login(F.MARWAN, ts="marwan@github")
        self.assertEqual(req("GET", "/api/editor/reels", cookie=ck2, headers={"Tailscale-User-Login": "marwan@github"}).status, 200)
        self.assertEqual(req("GET", "/api/editor/reels", cookie=ck2, headers={"Tailscale-User-Login": "tamer@github"}).status, 401)
        self.assertEqual(req("GET", "/api/editor/reels", cookie=ck2, headers={"Tailscale-User-Login": "marwan@github"}).status, 401)

    def test_recheck_revokes(self):
        ck = F.login(F.MARWAN)
        sid = ck.split("=", 1)[1].rsplit(".", 1)[0]
        F.ACCOUNTS[F.MARWAN]["active"] = False
        EA._ACC.update(v=None, t=0.0)
        self.assertEqual(req("GET", "/api/editor/reels", cookie=ck).status, 200)        # checked < 10 min ago: still on
        EA._sessions()[EA._key(sid)]["checked"] = 0
        self.assertEqual(req("GET", "/api/editor/reels", cookie=ck).status, 401)
        F.ACCOUNTS[F.MARWAN]["active"] = True
        ck = F.login(F.MARWAN)
        sid = ck.split("=", 1)[1].rsplit(".", 1)[0]
        old = F.ACCOUNTS[F.MARWAN]
        F.ACCOUNTS[F.MARWAN] = F.acct(F.MARWAN, pw="a-new-password")                  # password changed elsewhere
        try:
            EA._ACC.update(v=None, t=0.0)
            EA._sessions()[EA._key(sid)]["checked"] = 0
            self.assertEqual(req("GET", "/api/editor/reels", cookie=ck).status, 401)
        finally:
            F.ACCOUNTS[F.MARWAN] = old
        ppl = open(admin.PEOPLE, encoding="utf-8").read()
        try:
            with mock.patch.object(admin.A, "set_active"), mock.patch.object(admin.A, "set_password", return_value="x"), \
                    mock.patch.object(admin.A, "remove"), mock.patch.object(admin, "_accounts"):
                for body in ({"op": "active", "email": F.MARWAN, "on": False}, {"op": "password", "email": F.MARWAN},
                             {"op": "remove", "email": F.MARWAN}):
                    ck = F.login(F.MARWAN)
                    self.assertEqual(req("GET", "/api/editor/reels", cookie=ck).status, 200)
                    admin.op(None, F.WS, body)                                           # at once, no re-check wait
                    self.assertEqual(req("GET", "/api/editor/reels", cookie=ck).status, 401, body)
        finally:
            with open(admin.PEOPLE, "w", encoding="utf-8") as f:
                f.write(ppl)

    def test_owner_window_cookie(self):
        key = EA.owner_key()
        r = req("GET", f"/owner?k={key}", kind="program")
        self.assertEqual(r.status, 302)
        self.assertEqual(r.header("Location"), ["/"])
        sc = r.header("Set-Cookie")[0]
        self.assertTrue(sc.startswith(f"lr_owner={EA.owner_cookie()};"))
        for part in ("HttpOnly", "SameSite=Strict", "Max-Age=34560000"):
            self.assertIn(part, sc)
        r = req("GET", "/api/settings", kind="program", cookie=sc.split(";")[0], headers={"Sec-Fetch-Site": "same-origin"})
        self.assertEqual(r.status, 200)
        self.assertIn("editor_access", r.json)
        self.assertEqual(req("GET", f"/owner?k={key}", kind="program", headers={"X-Forwarded-For": "100.64.0.8"}).status, 403)
        self.assertEqual(req("GET", f"/owner?k={key}").status, 403)                       # through tailscale serve: never
        self.assertEqual(req("GET", "/owner?k=wrong", kind="program").status, 403)
        F.set_flag(False)
        self.assertEqual(req("GET", f"/owner?k={key}", kind="program").status, 302)       # works with the switch off too

    def test_spoofed_local_is_remote(self):
        P = f"127.0.0.1:{F.PORT}"
        self.assertEqual(req("GET", "/api/settings", kind="program", headers={"X-Forwarded-For": "100.64.0.9"}).status, 401)
        self.assertEqual(req("GET", "/api/settings", kind="window", headers={"X-Forwarded-For": "100.64.0.9"}).status, 401)
        self.assertEqual(req("GET", "/api/settings", headers={"Host": P}).status, 401)       # Host 127.0.0.1 sent through serve
        self.assertEqual(req("GET", "/api/settings", kind="program", headers={"Origin": f"http://{P}", "Sec-Fetch-Site": "same-origin"}).status, 401)
        self.assertEqual(req("GET", "/api/settings", kind="window").status, 200)
        self.assertEqual(req("GET", "/api/settings", kind="program", headers={"Tailscale-Funnel-Request": "?1"}).status, 403)
        self.assertEqual(req("GET", "/", headers={"Tailscale-Funnel-Request": "?1"}).status, 403)

    def test_local_program_and_panel_are_owner(self):
        self.assertEqual(req("GET", "/api/settings", kind="program").status, 200)
        self.assertEqual(req("GET", "/api/state", kind="program").status, 200)
        r = req("POST", "/api/premiere/result", {"id": "p0", "ok": True}, kind="program", headers={"X-Locanda-Panel": "1", "Origin": "uxp://panel"})
        self.assertEqual(r.status, 200)
        self.assertEqual(req("GET", "/api/premiere/reels", kind="program", headers={"Origin": "uxp://panel"}).status, 200)
        self.assertEqual(F.log_lines(), [])                     # local requests are never in the remote log


class Allowlist(Base):
    def test_every_denied_route_403_and_logged(self):
        ck = F.login(F.MARWAN)
        before = len(F.log_lines(1))
        n = 0
        targets = [(m, p.replace("*", "request")) for (m, p), rule in EA.ROUTES.items() if rule == "deny"]
        targets += [("GET", "/api/unknown"), ("POST", "/api/unknown"), ("GET", "/favicon.ico")]
        for m, p in targets:
            if m == "GET":
                r = req("GET", f"{p}?{q(c=F.CLIENT, r=F.R_MARWAN, f='06_render/preview.mp4', id='x', path=F.P_MARWAN)}", cookie=ck)
            else:
                r = req("POST", p, {"c": F.CLIENT, "r": F.R_MARWAN, "client": F.CLIENT, "op": "job", "on": True}, cookie=ck)
            n += 1
            self.assertEqual(r.status, 403, (m, p, r.json))
            if p != "/owner":
                self.assertTrue(r.json.get("editor"), (m, p))
        lines = F.log_lines(before + n)[before:]
        self.assertEqual(len(lines), n)
        self.assertEqual(sorted((x["m"], x["path"], x["code"]) for x in lines), sorted((m, p, 403) for m, p in targets))
        for ln in lines:
            self.assertTrue(ln["why"], ln)
            self.assertEqual(ln["who"], F.MARWAN if ln["path"] != "/owner" else "")
        self.assertGreater(n, 100)
        # the five abuse checks of the trial, by name
        for m, p, b in (("GET", f"/api/reel?{TAM}", None), ("GET", "/api/settings", None), ("POST", "/api/client/new", {"name": "X"}),
                        ("POST", "/api/frameio/up", {"c": F.CLIENT, "r": F.R_MARWAN, "go": True}),
                        ("POST", "/api/reel/video", {"c": F.CLIENT, "r": F.R_MARWAN, "video": "C:/Windows/win.ini"})):
            self.assertEqual(req(m, p, b, cookie=ck).status, 403, p)

    def test_reel_ownership(self):
        ck = F.login(F.MARWAN)
        self.assertEqual(req("GET", f"/api/reel?{OWN}", cookie=ck).status, 200)
        for m, p, b in (("GET", f"/api/reel?{TAM}", None), ("GET", f"/api/chat?{TAM}", None),
                        ("POST", "/api/chat/send", {"c": F.CLIENT, "r": F.R_TAMER, "text": "x"}),
                        ("GET", f"/media?{TAM}&f=06_render/preview.mp4", None),
                        ("GET", f"/api/reel?{q(c=F.CLIENT, r=F.R_HOLDER_ONLY)}", None),
                        ("GET", f"/api/reel?{q(c=F.CLIENT, r=F.R_REG_ONLY)}", None),
                        ("GET", f"/api/reel?{q(c=F.OTHER, r='2026-12-02 other')}", None),
                        ("GET", f"/api/reel?{q(c=F.CLIENT, r='../' + F.R_TAMER)}", None),
                        ("GET", "/api/reel", None)):
            r = req(m, p, b, cookie=ck)
            self.assertEqual(r.status, 403, p)
            self.assertEqual(r.json["error"], EA.MSG_REEL)
        job = {"action": "build", "cmd": ["x"], "label": "", "state": "done", "queued": time.time(), "start": None, "end": time.time(),
               "code": 0, "proc": None}
        server.Q.jobs["jtamer193"] = dict(job, folder=F.P_TAMER, log=os.path.join(F.P_TAMER, "00_logs", "x.log"))
        server.Q.jobs["jmarwan193"] = dict(job, folder=F.P_MARWAN, log=os.path.join(F.P_MARWAN, "00_logs", "x.log"))
        try:
            self.assertEqual(req("GET", "/api/job?id=jtamer193", cookie=ck).status, 403)
            self.assertEqual(req("POST", "/api/queue/cancel", {"id": "jtamer193"}, cookie=ck).status, 403)
            self.assertEqual(req("POST", "/api/job/retry", {"id": "jtamer193", "c": F.CLIENT, "r": F.R_MARWAN}, cookie=ck).status, 403)
            self.assertEqual(req("GET", "/api/job?id=jmarwan193", cookie=ck).status, 200)
            self.assertEqual(req("GET", "/api/job?id=nope", cookie=ck).status, 403)
        finally:
            server.Q.jobs.pop("jtamer193", None)
            server.Q.jobs.pop("jmarwan193", None)

    def test_media_rules(self):
        ck = F.login(F.MARWAN)
        for f in ("../" + F.R_TAMER + "/06_render/preview.mp4", "..\\..\\x.mp4", "C:/Windows/win.ini", "01_raw/raw.mov", "00_logs/chat.jsonl",
                  "03_plan/reel.json", "05_build/x.html"):
            self.assertEqual(req("GET", f"/media?{OWN}&{q(f=f)}", cookie=ck).status, 403, f)
        r = req("GET", f"/media?{OWN}&f=06_render/preview.mp4", cookie=ck)
        self.assertEqual(r.status, 200)
        r = req("GET", f"/media?{OWN}&f=06_render/preview.mp4", cookie=ck, headers={"Range": "bytes=0-9"})
        self.assertEqual((r.status, len(r.raw)), (206, 10))
        r = req("GET", f"/media?{OWN}&f=05_build/x.html", kind="window")       # the owner still gets it, sandboxed
        self.assertEqual(r.status, 200)
        self.assertEqual(r.header("Content-Security-Policy"), ["sandbox"])

    def test_gate_and_actions(self):
        ck = F.login(F.MARWAN)
        with mock.patch.object(server.subprocess, "run", side_effect=ok_run):
            for g in ("scenes", "board", "treatment"):
                self.assertEqual(req("POST", "/api/gate", {"c": F.CLIENT, "r": F.R_MARWAN, "gate": g}, cookie=ck).status, 200, g)
            r = req("POST", "/api/gate", {"c": F.CLIENT, "r": F.R_MARWAN, "gate": "preview"}, cookie=ck)
            self.assertEqual((r.status, r.json["error"]), (403, EA.MSG_GATE))
        for a in ("analyze", "storyboard", "critic", "build", "final", "board_clips", "qa_fix", "cover"):
            self.assertEqual(req("POST", "/api/run", {"c": F.CLIENT, "r": F.R_MARWAN, "action": a}, cookie=ck).status, 200, a)
        self.assertEqual([a for _, a in F.STARTED], ["analyze", "storyboard", "critic", "build", "final", "board_clips", "qa_fix", "cover"])
        for a in ("premiere", "premiere_only", "premiere_auto", "premiere_place", "studio", "ae_text", "grade", "voices", "build_first", None):
            self.assertEqual(req("POST", "/api/run", {"c": F.CLIENT, "r": F.R_MARWAN, "action": a}, cookie=ck).status, 403, a)

    def test_notes_sanitized(self):
        ck = F.login(F.MARWAN)
        for v in ("../../x.mp4", "C:/Users/x.mp4", "../" + F.R_TAMER + "/06_render/preview.mp4"):
            r = req("POST", "/api/reel/notes", {"c": F.CLIENT, "r": F.R_MARWAN, "notes": [{"t": "0:00", "sec": 0.2, "text": "x", "video": v}]}, cookie=ck)
            self.assertEqual(r.status, 403, v)
        r = req("POST", "/api/reel/notes", {"c": F.CLIENT, "r": F.R_MARWAN, "notes": [{"t": "0:00", "sec": 0.2, "text": "أقصر", "video": "preview.mp4",
                                                                                       "rule": True}]}, cookie=ck)
        self.assertEqual(r.status, 200, r.json)
        n = r.json["notes"][0]
        self.assertFalse(n["rule"])
        if F.FFMPEG:
            self.assertTrue(n.get("frame", "").startswith("03_plan/notes_frames/"))
            self.assertTrue(os.path.exists(os.path.join(F.P_MARWAN, n["frame"])))

    def test_retry_editor_uses_action(self):
        ck = F.login(F.MARWAN)
        lj = os.path.join(F.P_MARWAN, "00_logs", "_last_job.json")
        try:
            with open(lj, "w", encoding="utf-8") as f:
                json.dump({"action": "analyze", "cmd": ["calc.exe"], "state": "done"}, f)
            with mock.patch.object(server.Q, "retry", side_effect=AssertionError("Q.retry must never run for an editor")):
                r = req("POST", "/api/job/retry", {"c": F.CLIENT, "r": F.R_MARWAN}, cookie=ck)
            self.assertEqual(r.status, 200, r.json)
            self.assertEqual(F.STARTED, [(F.P_MARWAN, "analyze")])
            with open(lj, "w", encoding="utf-8") as f:
                json.dump({"action": "premiere_only", "cmd": ["calc.exe"], "state": "done"}, f)
            self.assertEqual(req("POST", "/api/job/retry", {"c": F.CLIENT, "r": F.R_MARWAN}, cookie=ck).status, 403)
        finally:
            os.remove(lj)

    def test_cuts_split_denied(self):
        ck = F.login(F.MARWAN)
        pf = os.path.join(F.P_MARWAN, "03_plan", "cuts_plan.json")
        slot = lambda a: {"role": "hook", "pick": 0, "options": [{"text": "x", "ranges": [{"src": "s1", "in": a, "out": a + 2}]}]}
        two = {"sources": [{"id": "s1", "file": "raw.mov", "analysed": True}], "reels": [{"title": "1", "slots": [slot(0)]}, {"title": "2", "slots": [slot(3)]}]}
        one = {"sources": [{"id": "s1", "file": "raw.mov", "analysed": True}], "reels": [{"title": "1", "slots": [slot(0)]}]}
        with open(pf, "w", encoding="utf-8") as f:
            json.dump(two, f)
        got = []
        try:
            with mock.patch.object(server.CU, "approve", side_effect=lambda p, plan, by="": got.append(by) or {"mode": "here", "children": []}):
                r = req("POST", "/api/reel/cuts/approve", {"c": F.CLIENT, "r": F.R_MARWAN, "plan": two}, cookie=ck)
                self.assertEqual((r.status, r.json["error"]), (403, "التقسيم لريلز بيعمله زياد"))
                r = req("POST", "/api/reel/cuts/approve", {"c": F.CLIENT, "r": F.R_MARWAN, "plan": one}, cookie=ck)
                self.assertEqual(r.status, 200, r.json)
                t0 = time.time()
                while not got and time.time() - t0 < 5:
                    time.sleep(0.05)
            self.assertEqual(got, ["Marwan"])
        finally:
            os.remove(pf)
            server.CUTS_RUN.pop(F.P_MARWAN, None)

    def test_ping_not_keepalive(self):
        ck = F.login(F.MARWAN)
        server.LAST_PING[0] = 123.0
        self.assertEqual(req("GET", "/api/ping", cookie=ck).status, 200)
        self.assertEqual(req("GET", "/api/ping").status, 200)                    # signed out remote page
        self.assertEqual(server.LAST_PING[0], 123.0)
        self.assertEqual(req("GET", "/api/ping", kind="window").status, 200)
        self.assertGreater(server.LAST_PING[0], 123.0)

    def test_editor_reels_and_redaction(self):
        ck = F.login(F.MARWAN)
        self.assertEqual(req("GET", "/api/state", cookie=ck).status, 403)
        r = req("GET", "/api/editor/reels", cookie=ck)
        self.assertEqual([(x["client"], x["reel"]) for x in r.json["reels"]], [(F.CLIENT, F.R_MARWAN)])
        d = req("GET", f"/api/reel?{OWN}", cookie=ck).json
        for k in ("path", "client_path", "deliv", "cc_fio", "has_fio_rec", "inbox", "client_changes", "variants", "cstat"):
            self.assertNotIn(k, d)
        self.assertIn("gates", d)
        self.assertIn("path", req("GET", f"/api/reel?{OWN}", kind="window").json)     # the owner still has everything
        a = req("GET", "/api/chat/auth", cookie=ck).json
        self.assertNotIn("email", a)
        self.assertNotIn("name", a)
        self.assertTrue(a["loggedIn"])
        self.assertEqual(req("GET", "/api/editor/reels", kind="window").json["reels"], [])


class Identity(Base):
    def test_identity_logs(self):
        ck = F.login(F.MARWAN)
        t0 = int(time.time())
        self.assertEqual(req("POST", "/api/scenes/feedback", {"c": F.CLIENT, "r": F.R_MARWAN, "feedback": {"1": "غيّر المشهد"}}, cookie=ck).status, 200)
        self.assertEqual(req("POST", "/api/chat/send", {"c": F.CLIENT, "r": F.R_MARWAN, "text": "خلي الهوك أسرع"}, cookie=ck).status, 200)
        evs = server.TM.read_jsonl([p for _, p in server.TM.activity_files(F.WS, [F.CLIENT])])
        mine = [e for e in evs if e.get("reel") == F.R_MARWAN and e.get("what") in ("scenes_feedback", "chat") and int(e.get("t") or 0) >= t0]
        self.assertEqual({e["what"] for e in mine}, {"scenes_feedback", "chat"})
        for e in mine:
            self.assertEqual((e["who"], e["email"]), ("Marwan", F.MARWAN))
        from _common import learn_files
        with open(learn_files(os.path.join(F.WS, F.CLIENT))[0], encoding="utf-8") as f:
            ls = [json.loads(x) for x in f if x.strip()]
        e = [x for x in ls if x.get("text") == "خلي الهوك أسرع"][-1]
        self.assertEqual((e["who"], e["email"], e["role"]), ("Marwan", F.MARWAN, "editor"))
        self.assertEqual(F.SENT[-1]["who"]["email"], F.MARWAN)
        out = subprocess.run([sys.executable, os.path.join(F.SKILL, "scripts", "client_taste.py"), F.P_MARWAN], capture_output=True, text=True,
                             encoding="utf-8", env=dict(os.environ, PYTHONIOENCODING="utf-8")).stdout
        self.assertIn("Marwan (مونتير، مش زياد", out)
        req("POST", "/api/scenes/feedback", {"c": F.CLIENT, "r": F.R_FREE, "feedback": {"1": "x"}}, kind="window")
        evs = server.TM.read_jsonl([p for _, p in server.TM.activity_files(F.WS, [F.CLIENT])])
        e = [x for x in evs if x.get("reel") == F.R_FREE and x.get("what") == "scenes_feedback"][-1]
        self.assertNotEqual(e["who"], "Marwan")                                   # the owner's own action is not the editor's

    def test_gate_said_name(self):
        ck = F.login(F.MARWAN)
        calls = []
        with mock.patch.object(server.subprocess, "run", side_effect=lambda *a, **k: calls.append(a[0]) or ok_run(a[0])):
            self.assertEqual(req("POST", "/api/gate", {"c": F.CLIENT, "r": F.R_MARWAN, "gate": "scenes"}, cookie=ck).status, 200)
            self.assertEqual(req("POST", "/api/gate", {"c": F.CLIENT, "r": F.R_FREE, "gate": "scenes"}, kind="window").status, 200)
        g = [c for c in calls if any(str(x).endswith("gate.py") for x in c)]
        self.assertEqual(g[0][g[0].index("--said") + 1], "اعتمد (Marwan, from the app)")
        self.assertEqual(g[1][g[1].index("--said") + 1], "اعتمد (Ziad, from the app)")

    def test_remote_log_one_line_per_request(self):
        F.set_flag(True, chat_cap=1)
        codes = [req("GET", "/").status, req("GET", "/api/state").status]
        r = req("POST", "/api/auth/login", {"email": F.MARWAN, "password": F.PW}, headers={"Tailscale-User-Login": "marwan@github"})
        ck = [c for c in r.header("Set-Cookie") if c.startswith("lr_s=")][0].split(";")[0]
        codes.append(r.status)
        H = {"Tailscale-User-Login": "marwan@github"}
        codes.append(req("GET", "/api/settings", cookie=ck, headers=H).status)
        codes.append(req("POST", "/api/chat/send", {"c": F.CLIENT, "r": F.R_MARWAN, "text": "1"}, cookie=ck, headers=H).status)
        codes.append(req("POST", "/api/chat/send", {"c": F.CLIENT, "r": F.R_MARWAN, "text": "2"}, cookie=ck, headers=H).status)
        self.assertEqual(codes, [200, 401, 200, 403, 200, 429])
        lines = F.log_lines(6)
        self.assertEqual(len(lines), 6)
        self.assertEqual([x["code"] for x in lines], codes)
        for x in lines:
            for k in ("t", "who", "name", "role", "ts", "ip", "m", "path", "c", "r", "f", "act", "code", "why", "ms"):
                self.assertIn(k, x)
        self.assertEqual((lines[2]["who"], lines[2]["role"], lines[2]["ts"], lines[2]["ip"]), (F.MARWAN, "editor", "marwan@github", "100.64.0.7"))
        self.assertEqual((lines[4]["c"], lines[4]["r"], lines[5]["why"]), (F.CLIENT, F.R_MARWAN, "cap"))
        self.assertEqual((lines[0]["role"], lines[1]["why"]), ("anon", "no session"))
        raw = "".join(open(f, encoding="utf-8").read() for f in F.log_files())
        self.assertNotIn(F.PW, raw)
        self.assertNotIn(ck.split("=", 1)[1], raw)
        self.assertNotIn(ck.split("=", 1)[1].rsplit(".", 1)[0], raw)


class ChatGuardHttp(Base):
    def test_chat_model_forced_and_engine(self):
        ck = F.login(F.MARWAN)
        eng = CH.ENGINE
        r = req("POST", "/api/chat/send", {"c": F.CLIENT, "r": F.R_MARWAN, "text": "x", "model": "claude-fable-5-1", "effort": "max"}, cookie=ck)
        self.assertEqual(r.status, 200, r.json)
        stage = server.reel_info(F.CLIENT, F.R_MARWAN)["stage"]
        rec = CH.recommended(stage)
        s = F.SENT[-1]
        self.assertEqual((s["model"], s["effort"], s["auto_model"], s["auto_effort"]), (rec["model"], rec["effort"], True, True))
        self.assertEqual(req("POST", "/api/settings", {"engine": "antigravity"}, cookie=ck).status, 403)
        self.assertEqual(req("POST", "/api/settings", {"full_access": True}, cookie=ck).status, 403)
        self.assertEqual(CH.ENGINE, eng)
        r = req("POST", "/api/chat/send", {"c": F.CLIENT, "r": F.R_MARWAN, "text": "y", "model": "claude-fable-5-1"}, kind="window")
        self.assertEqual(F.SENT[-1]["model"], "claude-fable-5-1")                  # Ziad still picks his own
        self.assertTrue(F.SENT[-1]["who"]["by_owner"])                              # ... and the chat knows it is him on Marwan's reel

    def test_daily_cap(self):
        F.set_flag(True, chat_cap=2)
        ck = F.login(F.MARWAN)
        send = lambda c, r, t: req("POST", "/api/chat/send", {"c": F.CLIENT, "r": r, "text": t}, cookie=c)
        F.SEND_RAISE.append(RuntimeError("Claude لسه بيشغل الرسالة اللي فاتت"))
        self.assertEqual(send(ck, F.R_MARWAN, "busy").status, 400)                # not counted
        self.assertEqual(send(ck, F.R_MARWAN, "1").status, 200)
        self.assertEqual(send(ck, F.R_MARWAN, "2").status, 200)
        r = send(ck, F.R_MARWAN, "3")
        self.assertEqual(r.status, 429)
        self.assertIn("(2)", r.json["error"])
        ckt = F.login(F.TAMER)
        self.assertEqual(send(ckt, F.R_TAMER, "t1").status, 200)                  # his own count
        y = time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400))
        with open(EA._caps_file(), encoding="utf-8") as f:
            d = json.load(f)
        with open(EA._caps_file(), "w", encoding="utf-8") as f:
            json.dump({y: d[time.strftime("%Y-%m-%d")]}, f)
        self.assertEqual(send(ck, F.R_MARWAN, "next day").status, 200)


class Assign(Base):
    def _src(self, name="clip 629.mp4"):
        d = os.path.join(F.TMP, "src")
        return F.make_video(os.path.join(d, name))

    def test_assign_local(self):
        v = self._src()
        server.TEAM["st"] = None
        r = req("POST", "/api/admin", {"op": "job", "mode": "local", "email": F.MARWAN, "client": F.CLIENT, "videos": [v], "title": "TRIAL Marwan 629",
                                       "note": "brief قصير"}, kind="window")
        self.assertEqual(r.status, 200, r.json)
        rp = os.path.join(F.WS, F.CLIENT, "reels", r.json["reel"])
        self.assertTrue(os.path.isfile(os.path.join(rp, "01_raw", os.path.basename(v))))
        self.assertTrue(os.path.isfile(v))                                           # a COPY: the source stays
        h = EA.holder(rp)
        self.assertEqual((h["mode"], h["email"], h["name"], h["device"]), ("local", F.MARWAN, "Marwan", "remote"))
        self.assertEqual(h["job"]["note"], "brief قصير")
        self.assertEqual(EA.registry()[f"{F.CLIENT}/{r.json['reel']}"]["email"], F.MARWAN)
        self.assertFalse(os.path.exists(os.path.join(F.WS, F.CLIENT, "_team", "material")))
        self.assertTrue(EA.can_reel(F.MARWAN, F.CLIENT, r.json["reel"]))
        ck = F.login(F.MARWAN)
        self.assertIn(r.json["reel"], [x["reel"] for x in req("GET", "/api/editor/reels", cookie=ck).json["reels"]])
        s = req("POST", "/api/admin", {"op": "job_people", "mode": "local"}, kind="window").json
        self.assertEqual({p["email"] for p in s["people"]}, set(F.PEOPLE))
        self.assertIn("local", [x["mode"] for x in s["sent"]])
        r2 = req("POST", "/api/admin", {"op": "job_end", "client": F.CLIENT, "reel": r.json["reel"]}, kind="window")
        self.assertEqual(r2.status, 200, r2.json)
        self.assertFalse(EA.can_reel(F.MARWAN, F.CLIENT, r.json["reel"]))
        self.assertEqual(req("GET", f"/api/reel?{q(c=F.CLIENT, r=r.json['reel'])}", cookie=ck).status, 403)

    def test_assign_local_refusals(self):
        before = sorted(os.listdir(os.path.join(F.WS, F.CLIENT, "reels")))
        folder = os.path.dirname(self._src())
        bodies = [{"videos": [folder]}, {"videos": [os.path.join(folder, "missing.mp4")]}, {"videos": [self._src()], "email": F.CUSTOMER},
                  {"videos": [os.path.join(F.TMP, "notes.txt")]}, {"reel": F.R_FREE, "videos": []}]
        with open(os.path.join(F.TMP, "notes.txt"), "w") as f:
            f.write("x")
        raw = os.path.join(F.P_FREE, "01_raw", "raw.mov")
        os.rename(raw, raw + ".away")               # an existing reel without raw video
        try:
            for b in bodies:
                body = {"op": "job", "mode": "local", "email": F.MARWAN, "client": F.CLIENT, "title": "should not exist", **b}
                r = req("POST", "/api/admin", body, kind="window")
                self.assertEqual(r.status, 400, (b, r.json))
        finally:
            os.rename(raw + ".away", raw)
        self.assertEqual(sorted(os.listdir(os.path.join(F.WS, F.CLIENT, "reels"))), before)
        self.assertIsNone(EA.holder(F.P_FREE))
        self.assertEqual(req("POST", "/api/admin", {"op": "job", "mode": "local", "email": F.MARWAN, "client": F.CLIENT, "videos": [self._src()]}).status,
                         401)                                                     # never from far away (no session)


class SettingsSwitch(Base):
    def test_set_conf_local_only(self):
        F.set_flag(True)
        ck = F.login(F.ZIAD)                                                       # Ziad's phone (owner session)
        r = req("POST", "/api/settings", {"editor_access": False}, cookie=ck, ts=F.ZIAD_TS)
        self.assertEqual(r.status, 403)
        r = req("POST", "/api/settings", {"remote_owners": "evil@x.com"}, cookie=ck, ts=F.ZIAD_TS)
        self.assertEqual(r.status, 403)
        self.assertEqual(EA.conf()["remote_owners"], [F.ZIAD])
        F.set_flag(False)
        self.assertEqual(req("POST", "/api/settings", {"editor_access": True}).status, 403)          # the phone with the switch off
        r = req("POST", "/api/settings", {"editor_access": True, "editor_chat_cap": 9}, kind="window")
        self.assertEqual(r.status, 200, r.json)
        self.assertTrue(r.json["editor_access"])
        with open(os.path.join(os.environ["LOCANDA_EDITOR_DIR"], "config.json"), encoding="utf-8") as f:
            self.assertEqual((json.load(f)["on"], EA.conf()["chat_cap"]), (True, 9))
        with open(os.environ["LOCANDA_SETTINGS_FILE"], encoding="utf-8") as f:
            st = json.load(f)
        self.assertNotIn("editor_access", st)
        self.assertNotIn("on", st)
        g = req("GET", "/api/settings", kind="window").json
        self.assertEqual((g["editor_access"], g["editor_chat_cap"]), (True, 9))


if __name__ == "__main__":
    unittest.main()
