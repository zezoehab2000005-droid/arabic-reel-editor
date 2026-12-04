"""Patch 194: the editors' link through the studio VPS (edit.locandaprod.com -> Caddy -> the VPS's tagged Tailscale node ->
`tailscale serve` on this PC -> the app). A VPS request here looks like what tailscale serve forwards: peer 127.0.0.1,
Host edit.locandaprod.com, X-Forwarded-For = the VPS's Tailscale address, X-Forwarded-Proto https, no Tailscale-User-* headers,
plus X-Locanda-Client-IP (the editor's own address, set by the VPS's Caddy). Same in-process server and temp workspace as the
other editor tests (tests/editor_fixture.py); nothing real is touched."""
import json
import os
import unittest

import editor_fixture as F

EA, server = F.EA, F.server
req, q = F.req, F.q
VPS = "edit.locandaprod.com"
VPS_IP, VPS_IP6 = "100.100.1.2", "fd7a:115c:a1e0::1234"
CLIENT_A, CLIENT_B = "203.0.113.7", "198.51.100.23"
OWN = q(c=F.CLIENT, r=F.R_MARWAN)
TAM = q(c=F.CLIENT, r=F.R_TAMER)


def vreq(method, path, body=None, cookie="", headers=None, client=CLIENT_A, xff=VPS_IP, host=VPS, origin=True):
    """A request as tailscale serve hands it over from the VPS."""
    h = {"Host": host, "X-Forwarded-For": xff, "X-Forwarded-Host": host, "X-Forwarded-Proto": "https",
         "X-Locanda-Client-IP": client, "Sec-Fetch-Site": "same-origin", "User-Agent": "Mozilla/5.0 test"}
    if method == "POST" and origin:
        h["Origin"] = f"https://{VPS}"
    h.update(headers or {})
    return req(method, path, body, kind="program", cookie=cookie, headers=h)


def vlogin(email, pw=F.PW, client=CLIENT_A):
    r = vreq("POST", "/api/auth/login", {"email": email, "password": pw}, client=client)
    assert r.status == 200, (r.status, r.json)
    return [c for c in r.header("Set-Cookie") if c.startswith("lr_s=")][0].split(";")[0]


def set_vps(host=VPS, ips=(VPS_IP, VPS_IP6)):
    EA.save_conf({"vps_host": host, "vps_ips": list(ips)})


class Base(unittest.TestCase):
    def setUp(self):
        F.reset()
        set_vps()
        self.calls = []
        real_get, real_post = server.H._get, server.H._post
        test = self

        def get(h):
            test.calls.append(("GET", h.path))
            return real_get(h)

        def post(h):
            test.calls.append(("POST", h.path))
            return real_post(h)
        server.H._get, server.H._post = get, post
        self.addCleanup(setattr, server.H, "_get", real_get)
        self.addCleanup(setattr, server.H, "_post", real_post)

    def tearDown(self):
        EA._C.update(v=None)
        set_vps("", ())

    def last_log(self, n):
        return F.log_lines(n)[-1]


class Editor(Base):
    def test_editor_signs_in_and_sees_only_his_reels(self):
        r = vreq("POST", "/api/auth/login", {"email": F.MARWAN, "password": F.PW})
        self.assertEqual(r.status, 200, r.json)
        self.assertEqual(r.json["role"], "editor")
        sc = [c for c in r.header("Set-Cookie") if c.startswith("lr_s=")][0]
        self.assertIn("Secure", sc)
        ck = sc.split(";")[0]
        rec = EA._sessions()[EA._key(ck.split("=", 1)[1].rsplit(".", 1)[0])]
        self.assertEqual((rec["ts"], rec["ip"], rec["role"]), ("@vps", CLIENT_A, "editor"))
        reels = vreq("GET", "/api/editor/reels", cookie=ck).json["reels"]
        self.assertEqual([x["reel"] for x in reels], [F.R_MARWAN])
        self.assertEqual(vreq("GET", f"/api/reel?{OWN}", cookie=ck).status, 200)
        r = vreq("GET", f"/api/reel?{TAM}", cookie=ck)
        self.assertEqual(r.status, 403)
        line = [x for x in F.log_lines(4) if x["r"] == F.R_TAMER][-1]
        self.assertEqual((line["via"], line["ip"], line["who"], line["code"], line["why"]), ("vps", CLIENT_A, F.MARWAN, 403, "not your reel"))
        self.assertEqual(line["ts"], "")
        self.assertEqual(vreq("GET", "/api/settings", cookie=ck).status, 403)          # the allowlist still applies

    def test_phase0_bound_editor_signs_in_through_vps(self):
        EA.ts_bind(F.MARWAN, "marwan@github")
        before = EA.ts_binds()
        ck = vlogin(F.MARWAN)
        self.assertEqual(vreq("GET", "/api/editor/reels", cookie=ck).status, 200)
        self.assertEqual(EA.ts_binds(), before)
        # the tailnet path keeps the Phase 0 tie
        self.assertEqual(req("POST", "/api/auth/login", {"email": F.MARWAN, "password": F.PW}, ts="tamer@github").status, 403)
        # and a VPS sign-in never makes a tie
        os.remove(EA._binds_file())
        vlogin(F.TAMER)
        self.assertEqual(EA.ts_binds(), {})


class Refusals(Base):
    def test_other_tailnet_ip_with_edit_host_is_spoof(self):
        for method, path, body in (("GET", "/api/state", None), ("GET", "/", None),
                                   ("POST", "/api/auth/login", {"email": F.MARWAN, "password": F.PW})):
            r = vreq(method, path, body, xff="100.64.0.7")
            self.assertEqual(r.status, 403, path)
            self.assertFalse([c for c in r.header("Set-Cookie") if c.startswith("lr_s=")])
        lines = F.log_lines(3)
        self.assertEqual([x["why"] for x in lines], ["vps spoof"] * 3)
        self.assertEqual({x["via"] for x in lines}, {""})
        self.assertEqual(self.calls, [])

    def test_vps_ip_with_pc_host_is_spoof(self):
        r = vreq("GET", "/api/state", host=F.REMOTE_HOST)
        self.assertEqual(r.status, 403)
        self.assertEqual(self.last_log(1)["why"], "vps spoof")
        self.assertEqual(self.calls, [])

    def test_vps_host_not_set(self):
        set_vps("", ())
        r = vreq("GET", "/api/state")
        self.assertEqual((r.status, r.json), (403, {"error": "forbidden host"}))
        set_vps("", (VPS_IP,))
        self.assertEqual(vreq("GET", "/api/state", xff="100.64.0.9").json, {"error": "forbidden host"})
        self.assertEqual(vreq("GET", "/api/state").status, 403)                       # the VPS address alone is a claim
        self.assertEqual(self.calls, [])

    def test_untagged_vps_node_refused(self):
        r = vreq("POST", "/api/auth/login", {"email": F.MARWAN, "password": F.PW}, headers={"Tailscale-User-Login": "ziad@github"})
        self.assertEqual(r.status, 403)
        r = vreq("GET", "/api/state", headers={"Tailscale-User-Login": "ziad@github"})
        self.assertEqual(r.status, 403)
        self.assertEqual({x["why"] for x in F.log_lines(2)}, {"vps spoof"})

    def test_switch_never_on_off_armed_and_broken_config(self):
        F.set_flag(False)                                                       # never on: the old no-sign-in path for the phone
        set_vps()
        self.assertEqual(req("GET", "/api/settings").status, 200)                # the phone (tailnet) path is unchanged
        self.calls.clear()
        for path in ("/api/settings", "/api/state", "/", f"/media?{OWN}&f=06_render/preview.mp4"):
            r = vreq("GET", path)
            self.assertEqual(r.status, 403, path)
            self.assertNotIn("remote_hosts", r.json or {})
        self.assertEqual(vreq("POST", "/api/settings", {"remote_owners": "evil@x.com"}).status, 403)
        self.assertEqual(self.calls, [])                                         # the app's handler was never called
        self.assertEqual({x["why"] for x in F.log_lines(5)}, {"vps off"})
        F.set_flag(False, armed=True)                                            # off after it was on
        set_vps()
        self.assertEqual(vreq("GET", "/api/state").status, 403)
        self.assertEqual(vreq("POST", "/api/auth/login", {"email": F.MARWAN, "password": F.PW}).status, 403)
        self.assertEqual(self.calls, [])
        F.set_flag(True)
        set_vps()
        self.assertEqual(vreq("GET", "/").status, 200)                           # on again: the sign-in page loads
        with open(os.path.join(EA.conf_dir(), "config.json"), "w", encoding="utf-8") as f:
            f.write("{broken")
        os.utime(os.path.join(EA.conf_dir(), "config.json"), (1, 1))
        self.calls.clear()
        self.assertEqual(vreq("GET", "/").status, 403)                           # broken config: closed (even with the last good ON)
        EA._C.update(v=None)                                                     # a fresh start with the file broken
        self.assertEqual(vreq("GET", "/").status, 403)
        self.assertEqual(self.calls, [])

    def test_owner_never_through_vps(self):
        bad = vreq("POST", "/api/auth/login", {"email": F.ZIAD, "password": "wrong"})
        good = vreq("POST", "/api/auth/login", {"email": F.ZIAD, "password": F.PW})
        self.assertEqual((bad.status, good.status), (403, 403))
        self.assertEqual(bad.json, good.json)                                    # no password oracle
        self.assertEqual(good.json["error"], EA.MSG_VPS_OWNER)
        self.assertFalse([c for c in good.header("Set-Cookie") if c.startswith("lr_s=")])
        self.assertFalse([s for s in EA._sessions().values() if s.get("role") == "owner"])
        for _ in range(3):
            self.assertEqual(vreq("POST", "/api/auth/login", {"email": F.ZIAD, "password": F.PW}).status, 403)
        self.assertEqual(vreq("POST", "/api/auth/login", {"email": F.ZIAD, "password": F.PW}).status, 429)   # counted
        self.assertIn("owner via vps", {x["why"] for x in F.log_lines(6)})
        # the owner's window is unchanged
        self.assertEqual(req("GET", "/api/settings", kind="window").status, 200)

    def test_sessions_never_cross_paths(self):
        own = F.login(F.ZIAD)                                                    # Ziad's phone on the tailnet
        self.assertEqual(req("GET", "/api/state", cookie=own, ts=F.ZIAD_TS).status, 200)
        self.assertEqual(vreq("GET", "/api/state", cookie=own).status, 401)      # used through the VPS: out (and dropped)
        self.assertEqual(req("GET", "/api/state", cookie=own, ts=F.ZIAD_TS).status, 401)
        ck = vlogin(F.MARWAN)
        self.assertEqual(vreq("GET", "/api/editor/reels", cookie=ck).status, 200)
        self.assertEqual(req("GET", "/api/editor/reels", cookie=ck).status, 401)                     # VPS session from the tailnet
        ck = vlogin(F.MARWAN)
        self.assertEqual(req("GET", "/api/editor/reels", cookie=ck, ts="@vps").status, 401)          # a forged "@vps" login
        tn = F.login(F.TAMER, ts="tamer@github")                                 # a tailnet editor session
        self.assertEqual(vreq("GET", "/api/editor/reels", cookie=tn).status, 401)                    # ... through the VPS

    def test_rate_limit_per_editor_ip(self):
        for _ in range(5):
            self.assertEqual(vreq("POST", "/api/auth/login", {"email": F.MARWAN, "password": "nope"}).status, 400)
        self.assertEqual(vreq("POST", "/api/auth/login", {"email": F.TAMER, "password": F.PW}).status, 429)         # IP A is limited
        self.assertEqual(vreq("POST", "/api/auth/login", {"email": F.TAMER, "password": F.PW}, client=CLIENT_B).status, 200)
        self.assertIn("s:vps:" + CLIENT_A, EA._FAILS)
        self.assertEqual(vreq("POST", "/api/auth/login", {"email": F.TAMER, "password": "nope"}, client="not-an-ip").status, 400)
        self.assertIn("s:vps:?", EA._FAILS)
        ck = vlogin(F.TAMER, client="999.1.1.1")
        self.assertEqual(EA._sessions()[EA._key(ck.split("=", 1)[1].rsplit(".", 1)[0])]["ip"], "vps:?")

    def test_origins(self):
        ck = vlogin(F.MARWAN)
        body = {"c": F.CLIENT, "r": F.R_MARWAN, "answers": {}}
        r = vreq("POST", "/api/questions/answer", body, cookie=ck, origin=False, headers={"Origin": "https://evil.example"})
        self.assertEqual((r.status, r.json), (403, {"error": "forbidden origin"}))
        r = vreq("POST", "/api/questions/answer", body, cookie=ck, origin=False,
                 headers={"Origin": "https://evil.example", "X-Locanda-Panel": "1"})
        self.assertEqual((r.status, r.json), (403, {"error": "forbidden origin"}))
        self.assertEqual(vreq("POST", "/api/auth/logout", {}, cookie=ck).status, 200)                  # Origin https://edit... is fine

    def test_head_and_other_methods(self):
        self.assertEqual(vreq("HEAD", "/").status, 405)
        self.assertEqual(vreq("HEAD", "/", xff="100.64.0.7").status, 403)
        self.assertEqual(vreq("OPTIONS", "/api/state").status, 405)
        lines = F.log_lines(3)
        self.assertEqual([(x["m"], x["code"], x["via"]) for x in lines], [("HEAD", 405, "vps"), ("HEAD", 403, ""), ("OPTIONS", 405, "vps")])
        self.assertEqual(lines[0]["ip"], CLIENT_A)


class Settings(Base):
    def test_vps_keys_window_only_and_checked(self):
        set_vps("", ())
        r = req("POST", "/api/settings", {"editor_vps_host": VPS, "editor_vps_ips": VPS_IP}, kind="program")
        self.assertEqual(r.status, 403)                                          # a program on this PC (a reel chat) cannot
        self.assertEqual(EA.conf()["vps_host"], "")
        ck = F.login(F.ZIAD)
        self.assertEqual(req("POST", "/api/settings", {"editor_vps_host": VPS}, cookie=ck, ts=F.ZIAD_TS).status, 403)   # nor the phone
        r = req("POST", "/api/settings", {"editor_vps_host": "EDIT.locandaprod.com", "editor_vps_ips": f"{VPS_IP}, {VPS_IP6}"},
                kind="window")
        self.assertEqual(r.status, 200, r.json)
        self.assertEqual((EA.conf()["vps_host"], EA.conf()["vps_ips"]), (VPS, [VPS_IP, VPS_IP6]))
        for bad in ("8.8.8.8", "100.200.1.1", "fd00::1", "nope", "100.100.1.2, 1.2.3.4"):
            r = req("POST", "/api/settings", {"editor_vps_ips": bad}, kind="window")
            self.assertEqual(r.status, 400, bad)
            self.assertIn("ده مش عنوان Tailscale", r.json["error"])
        for bad in ("https://edit.locandaprod.com/", "edit", "edit.locandaprod.com:443", "a b.com"):
            self.assertEqual(req("POST", "/api/settings", {"editor_vps_host": bad}, kind="window").status, 400, bad)
        self.assertEqual((EA.conf()["vps_host"], EA.conf()["vps_ips"]), (VPS, [VPS_IP, VPS_IP6]))
        st = req("GET", "/api/settings", kind="window").json
        self.assertEqual((st["vps_host"], st["vps_ips"], st["editor_url"]), (VPS, [VPS_IP, VPS_IP6], f"https://{VPS}/"))
        self.assertEqual(vreq("GET", "/", xff=VPS_IP6).status, 200)                       # the IPv6 address works too
        r = req("POST", "/api/settings", {"editor_vps_host": "", "editor_vps_ips": ""}, kind="window")
        self.assertEqual(r.status, 200)
        self.assertEqual(vreq("GET", "/").status, 403)                                    # cleared = the VPS path is closed

    def test_bad_values_on_disk_are_dropped(self):
        EA.save_conf({"vps_host": "x", "vps_ips": ["8.8.8.8", VPS_IP, "junk"]})
        self.assertEqual((EA.conf()["vps_host"], EA.conf()["vps_ips"]), ("", [VPS_IP]))


class AgentProgram(Base):
    def test_agent_style_assign_on_existing_reel(self):
        """What the studio-agent sends: a plain program request (no Cookie / Origin / Referer / Sec-Fetch), op job mode local on an
        EXISTING reel with raw footage and no videos; then job_end."""
        body = {"op": "job", "mode": "local", "client": F.CLIENT, "reel": F.R_FREE, "email": F.TAMER, "note": "ملاحظة العميل: x"}
        r = req("POST", "/api/admin", body, kind="program")
        self.assertEqual(r.status, 200, r.json)
        h = EA.holder(F.P_FREE)
        self.assertEqual((h["email"], h["mode"], h["job"]["note"]), (F.TAMER, "local", "ملاحظة العميل: x"))
        self.assertEqual([x["name"] for x in h["job"]["files"]], ["raw.mov"])
        self.assertEqual(EA.registry()[f"{F.CLIENT}/{F.R_FREE}"]["email"], F.TAMER)
        r = req("POST", "/api/admin", {**body, "email": F.MARWAN}, kind="program")             # reassign
        self.assertEqual(r.status, 200, r.json)
        self.assertEqual((EA.holder(F.P_FREE)["email"], EA.registry()[f"{F.CLIENT}/{F.R_FREE}"]["email"]), (F.MARWAN, F.MARWAN))
        self.assertFalse(EA.can_reel(F.TAMER, F.CLIENT, F.R_FREE))
        r = req("POST", "/api/admin", {"op": "job_end", "client": F.CLIENT, "reel": F.R_FREE}, kind="program")
        self.assertEqual(r.status, 200, r.json)
        self.assertIsNone(EA.holder(F.P_FREE)["email"])
        self.assertNotIn(f"{F.CLIENT}/{F.R_FREE}", EA.registry())
        self.assertEqual(vreq("POST", "/api/admin", body).status, 401)                          # never through the VPS
        os.remove(os.path.join(F.P_FREE, "03_plan", "holder.json"))

    def test_log_has_no_secrets(self):
        vreq("POST", "/api/auth/login", {"email": F.MARWAN, "password": "secret-pw-123"})
        ck = vlogin(F.MARWAN)
        vreq("GET", f"/api/reel?{OWN}", cookie=ck)
        raw = json.dumps(F.log_lines(3))
        for s in ("secret-pw-123", F.PW, ck.split("=", 1)[1]):
            self.assertNotIn(s, raw)
        self.assertTrue(all(x["via"] == "vps" and x["ip"] == CLIENT_A for x in F.log_lines()))


if __name__ == "__main__":
    unittest.main()
