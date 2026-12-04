"""Patch 193b (2026-12-02): the fixes after the attack review of «دخول المونتيرز». One class per finding; every test failed on the
193 build and passes now. Same fixture as test_editor_http (temp workspace, in-process server, nothing real touched).
Run: python -m unittest discover -s tests -v (from the skill folder)."""
import json
import os
import re
import socket
import threading
import time
import unittest
from unittest import mock

import editor_fixture as F

EA, CH, AU, server, admin = F.EA, F.CH, F.AU, F.server, F.admin
req, q = F.req, F.q
OWN = q(c=F.CLIENT, r=F.R_MARWAN)
PAGE = os.path.join(F.SKILL, "app", "index.html")
XSS = 'body"><img src=x onerror="fetch(\'/api/settings\')"><i class="'


def ok_run(*a, **k):
    import subprocess
    return subprocess.CompletedProcess(a[0] if a else [], 0, "", "")


def page():
    with open(PAGE, encoding="utf-8") as f:
        return f.read()


def raw_post(path, length, body=b"0123456789", cookie="", timeout=6.0):
    """A remote POST that claims `length` bytes and sends only `body`. (status or None, seconds): None = the server closed it."""
    s = socket.create_connection(("127.0.0.1", F.PORT), timeout=timeout)
    t0 = time.time()
    try:
        hd = [f"POST {path} HTTP/1.1", f"Host: {F.REMOTE_HOST}", "X-Forwarded-For: 100.64.0.7", "X-Forwarded-Proto: https",
              f"Origin: https://{F.REMOTE_HOST}", "Content-Type: application/json", f"Content-Length: {length}"]
        if cookie:
            hd.append(f"Cookie: {cookie}")
        s.sendall(("\r\n".join(hd) + "\r\n\r\n").encode() + body)
        try:
            data = s.recv(4096)
        except ConnectionResetError:
            return None, time.time() - t0
        m = re.match(rb"HTTP/1\.[01] (\d{3})", data or b"")
        return (int(m.group(1)) if m else None), time.time() - t0
    finally:
        s.close()


class Base(unittest.TestCase):
    def setUp(self):
        F.reset()


# ---------------- 1 (critical): stored XSS through the cuts plan ----------------
class F01CutsXss(Base):
    def _plan(self, role):
        slot = {"role": role, "pick": 0, "drop": False, "options": [{"text": "x", "ranges": [{"src": "s1", "in": 0, "out": 2}]}]}
        return {"sources": [{"id": "s1", "file": "raw.mov", "analysed": True}], "reels": [{"title": "1", "slots": [slot]}]}

    def test_editor_cannot_store_a_crafted_role(self):
        pf = os.path.join(F.P_MARWAN, "03_plan", "cuts_plan.json")
        with open(pf, "w", encoding="utf-8") as f:
            json.dump(self._plan("hook"), f)                                       # waiting for a human (no "decided")
        try:
            ck = F.login(F.MARWAN)
            r = req("POST", "/api/reel/cuts", {"c": F.CLIENT, "r": F.R_MARWAN, "plan": self._plan(XSS)}, cookie=ck)
            self.assertEqual(r.status, 200, r.json)
            with open(pf, encoding="utf-8") as f:
                saved = json.load(f)
            self.assertEqual(saved["reels"][0]["slots"][0]["role"], "body")
            self.assertNotIn("onerror", json.dumps(saved))
            r = req("POST", "/api/reel/cuts", {"c": F.CLIENT, "r": F.R_MARWAN, "plan": self._plan("cta")}, cookie=ck)
            with open(pf, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["reels"][0]["slots"][0]["role"], "cta")   # a real role is kept
        finally:
            os.remove(pf)

    def test_page_never_puts_raw_ai_or_editor_values_in_html(self):
        src = page()
        blk = [ln for ln in src.splitlines() if 'class="cuts-blk' in ln][0]
        self.assertNotIn(': sl.role}', blk)                                     # the role is whitelisted before the class attribute
        self.assertIn("Object.hasOwn(ROLES, sl.role)", blk)
        self.assertNotIn("${x.label}", src)                                     # scenes.json alt ids (AI-written)
        self.assertNotIn("${row.n}", src)                                       # storyboard rows (AI-written)
        self.assertNotIn("${pg.i}", src)


# ---------------- 2 (high): the switch off / a broken config.json gave every tailnet peer owner rights ----------------
class F02FailClosed(Base):
    def test_switch_off_keeps_remote_behind_sign_in(self):
        ckm = F.login(F.MARWAN)
        ckz = F.login(F.ZIAD)
        r = req("POST", "/api/settings", {"editor_access": False}, kind="window")
        self.assertEqual(r.status, 200, r.json)
        self.assertEqual(req("GET", "/api/state").status, 401)                 # was 200 (the old phone path) on the 193 build
        self.assertEqual(req("GET", "/api/settings").status, 401)
        self.assertEqual((r.json["editor_access"], r.json["editor_armed"]), (False, True))
        self.assertEqual(req("GET", "/api/editor/reels", cookie=ckm).status, 401)   # his session ended with the switch
        r = req("POST", "/api/auth/login", {"email": F.MARWAN, "password": F.PW})
        self.assertEqual((r.status, r.json["error"]), (403, EA.MSG_OFF))
        self.assertEqual(req("GET", "/api/state", cookie=ckz, ts=F.ZIAD_TS).status, 200)   # Ziad's phone keeps working
        self.assertEqual(req("GET", "/api/state", kind="window").status, 200)
        # back to the old path only from the owner's window, and only with the switch off
        self.assertEqual(req("POST", "/api/settings", {"editor_access_disarm": True}, kind="program").status, 403)
        self.assertEqual(req("POST", "/api/settings", {"editor_access_disarm": True}, cookie=ckz, ts=F.ZIAD_TS).status, 403)
        self.assertEqual(req("GET", "/api/state").status, 401)
        r = req("POST", "/api/settings", {"editor_access_disarm": True}, kind="window")
        self.assertEqual(r.status, 200, r.json)
        self.assertFalse(r.json["editor_armed"])
        self.assertEqual(req("GET", "/api/state").status, 200)                 # the old, never-turned-on behaviour
        F.set_flag(True)
        self.assertEqual(req("POST", "/api/settings", {"editor_access_disarm": True}, kind="window").status, 400)   # on: refused

    def test_broken_config_fails_closed(self):
        cf = EA._conf_file()
        with open(cf, encoding="utf-8") as f:
            good = f.read()
        try:
            with open(cf, "w", encoding="utf-8") as f:
                f.write(good[:-3])                                            # truncated
            self.assertEqual(req("GET", "/api/state").status, 401)            # the last good value (on) is kept
            self.assertEqual(req("GET", "/api/settings").status, 401)
            EA._C.update(v=None, f=None, mt=None)                             # a fresh start with the broken file: no last good value
            self.assertEqual(req("GET", "/api/state").status, 401)            # the 193 build: 200 (defaults = off = old path)
            self.assertTrue(EA.guarded())
            self.assertFalse(EA.enabled())                                     # editors out, remote still signed in
            self.assertTrue(EA.public_conf()["editor_conf_broken"])
            with mock.patch.object(EA, "conf", side_effect=RuntimeError("x")):
                self.assertTrue(EA.guarded())
                self.assertFalse(EA.enabled())
        finally:
            with open(cf, "w", encoding="utf-8") as f:
                f.write(good)
            EA._C.update(v=None)
        self.assertEqual(req("GET", "/api/state").status, 401)

    def test_missing_config_is_the_old_path(self):
        """A guard, not a 193 failure: never set up (no config.json) must stay today's behaviour."""
        F.set_flag(False)
        os.remove(EA._conf_file())
        EA._C.update(v=None)
        try:
            self.assertEqual(req("GET", "/api/state").status, 200)            # never set up = today's behaviour, untouched
            self.assertEqual(req("GET", "/api/settings").status, 200)
        finally:
            F.set_flag(True)


# ---------------- 3 (high) / 16: the editor's reel chat as the owner ----------------
class F03ChatAndProgram(Base):
    def test_editor_held_run_has_no_chrome_or_mcp(self):
        W = {"name": "Marwan", "email": F.MARWAN, "role": "editor"}
        with mock.patch.object(CH, "CHROME", True):
            cmd = CH.claude_cmd(F.P_MARWAN, [F.SKILL], "claude-opus-5-5", "high", "", full_access=False, who=W, cli="claude")
            self.assertNotIn("--chrome", cmd)
            self.assertFalse([x for x in cmd if x.startswith("mcp__")])
            self.assertIn("Bash(python:*)", cmd)                              # the skill's scripts still run (known limit)
            own = CH.claude_cmd(F.P_FREE, [F.SKILL], "claude-opus-5-5", "high", "", full_access=False, cli="claude")
            self.assertIn("--chrome", own)                                    # Ziad's own reels: unchanged
            self.assertIn("mcp__claude-in-chrome", own)

    def test_program_on_this_pc_cannot_flip_the_switch(self):
        r = req("POST", "/api/settings", {"editor_access": False}, kind="program")      # a reel chat's python one-liner
        self.assertEqual(r.status, 403)
        self.assertTrue(EA.conf()["on"])
        r = req("POST", "/api/settings", {"remote_owners": "marwan@test.locanda"}, kind="program")
        self.assertEqual(r.status, 403)
        self.assertEqual(EA.conf()["remote_owners"], [F.ZIAD])


# ---------------- 4 (medium): the password alone made an owner ----------------
class F04OwnerTailscale(Base):
    def test_owner_session_needs_an_owner_tailscale_login(self):
        r = req("POST", "/api/auth/login", {"email": F.ZIAD, "password": F.PW})           # no Tailscale identity
        self.assertEqual(r.status, 403)
        r = req("POST", "/api/auth/login", {"email": F.ZIAD, "password": F.PW}, ts="marwan@github")   # a cracked password, his own device
        self.assertEqual(r.status, 403)
        self.assertIn("marwan@github", r.json["error"])
        self.assertEqual(req("POST", "/api/auth/login", {"email": F.ZIAD, "password": F.PW}, ts=F.ZIAD_TS).status, 200)
        with mock.patch.dict(EA._H, {"ts_login": lambda: "user-pc@example.com"}):                 # this PC's own login counts by itself
            self.assertEqual(req("POST", "/api/auth/login", {"email": F.ZIAD, "password": F.PW}, ts="user-pc@example.com").status, 200)
            self.assertEqual(EA.public_conf()["owner_ts_auto"], "user-pc@example.com")

    def test_editor_tied_to_his_first_tailscale_login(self):
        F.login(F.MARWAN, ts="marwan@github")
        r = req("POST", "/api/auth/login", {"email": F.MARWAN, "password": F.PW}, ts="tamer@github")
        self.assertEqual(r.status, 403)
        self.assertEqual(req("POST", "/api/auth/login", {"email": F.MARWAN, "password": F.PW}).status, 403)   # no identity either
        F.login(F.MARWAN, ts="marwan@github")
        ppl = open(admin.PEOPLE, encoding="utf-8").read()
        try:
            with mock.patch.object(admin.A, "set_password", return_value="x"), mock.patch.object(admin, "_accounts"):
                admin.op(None, F.WS, {"op": "password", "email": F.MARWAN})           # Ziad's «باسورد جديد» frees the tie
        finally:
            with open(admin.PEOPLE, "w", encoding="utf-8") as f:
                f.write(ppl)
        F.login(F.MARWAN, ts="marwan-new@github")


# ---------------- 5 (medium): /media followed a junction to another client ----------------
class F05MediaJunction(Base):
    def test_junction_inside_the_reel_is_refused(self):
        try:
            import _winapi
            make = _winapi.CreateJunction
        except (ImportError, AttributeError):
            self.skipTest("no junctions here")
        jx = os.path.join(F.P_MARWAN, "06_render", "jx")
        make(os.path.join(F.P_OTHER, "06_render"), jx)
        try:
            ck = F.login(F.MARWAN)
            r = req("GET", f"/media?{OWN}&{q(f='06_render/jx/preview.mp4')}", cookie=ck)
            self.assertEqual(r.status, 403)
            self.assertFalse(EA.media_ok("06_render/jx/preview.mp4", F.P_MARWAN))
            self.assertTrue(EA.media_ok("06_render/preview.mp4", F.P_MARWAN))
        finally:
            os.rmdir(jx)                                                       # the link only, never the other client's folder
        self.assertTrue(os.path.isfile(os.path.join(F.P_OTHER, "06_render", "preview.mp4")))


# ---------------- 6 (low): a body read before the session, no size cap, no timeout ----------------
class F06PreAuthBody(Base):
    def test_anonymous_huge_body_is_refused_at_once(self):
        code, secs = raw_post("/api/reel/notes", 50_000_000)
        self.assertLess(secs, 4.0)                                             # the 193 build waited for 50 MB first
        self.assertIn(code, (401, None))

    def test_editor_and_sign_in_bodies_are_capped(self):
        ck = F.login(F.MARWAN)
        code, secs = raw_post("/api/reel/notes", 10_000_000, cookie=ck)
        self.assertLess(secs, 4.0)
        self.assertIn(code, (413, None))
        code, secs = raw_post("/api/auth/login", 1_000_000)
        self.assertLess(secs, 4.0)
        self.assertIn(code, (413, None))
        self.assertEqual(req("GET", "/api/editor/reels", cookie=ck).status, 200)   # the server is fine afterwards


# ---------------- 7 (low): the daily cap raced, and treatment approvals were free ----------------
class F07Cap(Base):
    def test_parallel_sends_cannot_pass_the_cap(self):
        F.set_flag(True, chat_cap=1)
        ck = F.login(F.TAMER)
        out = []
        ths = [threading.Thread(target=lambda: out.append(req("POST", "/api/chat/send", {"c": F.CLIENT, "r": F.R_TAMER, "text": "x"},
                                                                 cookie=ck).status)) for _ in range(10)]
        with mock.patch.object(CH, "send", side_effect=lambda *a, **k: time.sleep(0.3)):   # a real start takes a moment: the race window
            for t in ths:
                t.start()
            for t in ths:
                t.join()
        self.assertEqual(sorted(out), [200] + [429] * 9)
        self.assertEqual(EA.cap_left(F.TAMER)[0], 0)
        with open(EA._caps_file(), encoding="utf-8") as f:
            self.assertEqual(json.load(f)[time.strftime("%Y-%m-%d")][F.TAMER], 1)

    def test_treatment_approval_takes_a_slot_and_refusals_give_it_back(self):
        F.set_flag(True, chat_cap=1)
        ck = F.login(F.MARWAN)
        gate = lambda g: req("POST", "/api/gate", {"c": F.CLIENT, "r": F.R_MARWAN, "gate": g}, cookie=ck).status
        bad = lambda *a, **k: __import__("subprocess").CompletedProcess(a[0], 1, "", "gate refused")
        with mock.patch.object(server.subprocess, "run", side_effect=bad):
            self.assertEqual(gate("treatment"), 400)                           # refused: the slot comes back
        self.assertEqual(EA.cap_left(F.MARWAN)[0], 1)
        with mock.patch.object(server.subprocess, "run", side_effect=ok_run):
            self.assertEqual(gate("scenes"), 200)                              # no AI run behind it: free
            self.assertEqual(gate("treatment"), 200)
            self.assertEqual(gate("treatment"), 429)
        self.assertEqual(req("POST", "/api/chat/send", {"c": F.CLIENT, "r": F.R_MARWAN, "text": "x"}, cookie=ck).status, 429)


# ---------------- 8 (low): a session made without a Tailscale login was not tied to any ----------------
class F08Unbound(Base):
    def test_session_without_ts_not_usable_from_a_ts(self):
        ck = F.login(F.MARWAN)                                                 # no Tailscale-User-Login at sign-in
        self.assertEqual(req("GET", "/api/editor/reels", cookie=ck).status, 200)
        self.assertEqual(req("GET", "/api/editor/reels", cookie=ck, ts="evil@ts").status, 401)


# ---------------- 9 (low): local paths in errors, padded names ----------------
class F09Errors(Base):
    def test_padded_name_refused_without_a_path(self):
        ck = F.login(F.MARWAN)
        for c, r in ((F.CLIENT + " ", F.R_MARWAN), (F.CLIENT, F.R_MARWAN + "\u00a0"), ("\u3000" + F.CLIENT, F.R_MARWAN)):
            res = req("GET", f"/api/reel?{q(c=c, r=r)}", cookie=ck)
            self.assertEqual(res.status, 403, (c, r))
            self.assertNotIn(F.TMP, json.dumps(res.json, ensure_ascii=False))

    def test_safe_error(self):
        msg = "[WinError 3] The system cannot find the path: 'D:\\Temp\\x\\AI EDIT\\TRIAL test \\reels'"
        EA._TL.actor = {"email": F.MARWAN, "name": "Marwan", "role": "editor"}
        try:
            self.assertEqual(EA.safe_error(msg), EA.MSG_ERROR)
            self.assertEqual(EA.safe_error("بيتجهّز بالفعل"), "بيتجهّز بالفعل")
        finally:
            EA._TL.actor = None
        self.assertEqual(EA.safe_error(msg), msg)                             # Ziad still sees the real error


# ---------------- 10 (low): HEAD / PUT / OPTIONS skipped the gate and the log ----------------
class F10Methods(Base):
    def _raw(self, method, path, kind="remote"):
        import http.client
        h = {"Host": F.REMOTE_HOST, "X-Forwarded-For": "100.64.0.7"} if kind == "remote" else {"Host": f"127.0.0.1:{F.PORT}"}
        c = http.client.HTTPConnection("127.0.0.1", F.PORT, timeout=10)
        try:
            c.request(method, path, headers=h)
            return c.getresponse().status
        finally:
            c.close()

    def test_other_methods(self):
        self.assertEqual(self._raw("HEAD", "/api/state"), 405)
        self.assertEqual(self._raw("PUT", "/api/settings"), 405)
        self.assertEqual(self._raw("OPTIONS", "/api/reel"), 405)
        lines = F.log_lines(3)
        self.assertEqual(sorted((x["m"], x["code"]) for x in lines), [("HEAD", 405), ("OPTIONS", 405), ("PUT", 405)])
        self.assertEqual(self._raw("HEAD", "/api/state", kind="program"), 501)          # the owner's side: as before
        F.set_flag(False)
        self.assertEqual(self._raw("HEAD", "/api/state"), 501)                          # never turned on: as before
        self.assertEqual(len(F.log_lines()), 3)


# ---------------- 11 (high): every Claude reply rendered as a red error line ----------------
class F11ChatEvents(unittest.TestCase):
    def test_assistant_branch_is_code_not_comment(self):
        src = page()
        i = src.index("const chEv = ")
        stmt = src[i:src.index("`;\n", i) if "`;\n" in src[i:] else src.index("`;\r\n", i)]
        for ln in stmt.splitlines():
            for needle in ('e.role === "assistant"', 'class="cm a"', "md(e.text)", 'e.role === "tool"'):
                if needle in ln:
                    self.assertNotIn("//", ln[:ln.index(needle)], ln)
        self.assertIn('e.role === "assistant" ? `<div class="cm a" dir="auto">${md(e.text)}</div>`', stmt)


# ---------------- 13 (low): an editor's save cleared Ziad's rule notes ----------------
class F13NotesRule(Base):
    def test_ziad_rules_survive_an_editor_save(self):
        mine = {"t": "0:00", "sec": 0.2, "text": "قاعدة زياد", "video": "preview.mp4", "rule": True}
        r = req("POST", "/api/reel/notes", {"c": F.CLIENT, "r": F.R_MARWAN, "notes": [mine]}, kind="window")
        self.assertEqual(r.status, 200, r.json)
        ck = F.login(F.MARWAN)
        notes = r.json["notes"] + [{"t": "0:00", "sec": 0.4, "text": "ملاحظة مروان", "video": "preview.mp4", "rule": True}]
        r = req("POST", "/api/reel/notes", {"c": F.CLIENT, "r": F.R_MARWAN, "notes": notes}, cookie=ck)
        self.assertEqual(r.status, 200, r.json)
        got = {n["text"]: n["rule"] for n in r.json["notes"]}
        self.assertEqual(got, {"قاعدة زياد": True, "ملاحظة مروان": False})
        with open(os.path.join(F.P_MARWAN, "03_plan", "edits.md"), encoding="utf-8") as f:
            self.assertIn("[general] 0:00 قاعدة زياد", f.read())
        os.remove(os.path.join(F.P_MARWAN, "03_plan", "app_notes.json"))


# ---------------- 14 (low): every poll was a log line ----------------
class F14LogVolume(Base):
    def test_polls_sampled_refusals_and_posts_kept(self):
        ck = F.login(F.MARWAN)
        for _ in range(3):
            self.assertEqual(req("GET", f"/api/chat?{OWN}", cookie=ck).status, 200)
            self.assertEqual(req("GET", f"/api/reel?{OWN}", cookie=ck).status, 200)
            self.assertEqual(req("GET", "/api/state", cookie=ck).status, 403)
        lines = F.log_lines(6)
        by = {}
        for x in lines:
            by[(x["m"], x["path"])] = by.get((x["m"], x["path"]), 0) + 1
        self.assertEqual(by, {("POST", "/api/auth/login"): 1, ("GET", "/api/chat"): 1, ("GET", "/api/reel"): 1, ("GET", "/api/state"): 3})


# ---------------- 15 (low): the app did not open when the owner key could not be made ----------------
class F15OwnerUrl(unittest.TestCase):
    def test_owner_url_survives_a_key_error(self):
        u = "http://127.0.0.1:8765/"
        self.assertIn("/owner?k=", server.owner_url(u))
        with mock.patch.object(EA, "bootstrap_url", side_effect=PermissionError("locked")):
            self.assertEqual(server.owner_url(u), u)


if __name__ == "__main__":
    unittest.main()
