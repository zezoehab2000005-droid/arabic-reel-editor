"""Patch 194b (fixes after the attack review of patch 194):
- F4: sign-in failures through the VPS have their own buckets, so nobody on the internet can lock Ziad's phone sign-in or an
  editor's tailnet sign-in (the owner refused through the VPS counts only against the caller's IP);
- F2: a config.json value of the wrong type (e.g. "remote_owners": 1, hand-edited) never makes conf() raise, so Ziad's own window
  keeps working while the VPS path stays closed; and vps_claim() never refuses a clean local request when it cannot decide.
Same in-process server and temp workspace as the other editor tests (tests/editor_fixture.py); nothing real is touched."""
import json
import os
import unittest

import editor_fixture as F
from test_editor_vps import VPS, VPS_IP, Base, set_vps, vreq

EA = F.EA
req = F.req


class LockoutFromTheInternet(Base):
    def setUp(self):
        super().setUp()
        EA._VPS_KNOWN.clear()
        self.addCleanup(EA._VPS_KNOWN.clear)

    def test_vps_flood_with_ziads_email_never_locks_his_phone(self):
        for i in range(1, 6):
            r = vreq("POST", "/api/auth/login", {"email": F.ZIAD, "password": "x"}, client=f"203.0.113.{i}")
            self.assertEqual(r.status, 403)
        self.assertNotIn("e:" + F.ZIAD, EA._FAILS)                               # Ziad's e-mail bucket was never touched
        ck = F.login(F.ZIAD)                                                     # the phone on the tailnet, right password
        self.assertEqual(req("GET", "/api/state", cookie=ck, ts=F.ZIAD_TS).status, 200)

    def test_owner_via_vps_still_limits_the_caller_ip(self):
        for _ in range(5):
            self.assertEqual(vreq("POST", "/api/auth/login", {"email": F.ZIAD, "password": "x"}).status, 403)
        self.assertEqual(vreq("POST", "/api/auth/login", {"email": F.MARWAN, "password": F.PW}).status, 429)   # this IP is out
        self.assertEqual(vreq("POST", "/api/auth/login", {"email": F.MARWAN, "password": F.PW}, client="198.51.100.9").status, 200)

    def test_wrong_editor_passwords_through_vps_never_lock_the_tailnet_or_a_fresh_ip(self):
        for i in range(1, 6):
            self.assertEqual(vreq("POST", "/api/auth/login", {"email": F.MARWAN, "password": "nope"},
                                  client=f"203.0.113.{i}").status, 400)
        self.assertNotIn("e:" + F.MARWAN, EA._FAILS)
        F.login(F.MARWAN)                                                        # the tailnet path: fine
        self.assertEqual(vreq("POST", "/api/auth/login", {"email": F.MARWAN, "password": F.PW},
                              client="198.51.100.77").status, 200)               # his own new IP through the VPS: fine
        # the same IP + e-mail is limited after 5 wrong tries
        for _ in range(5):
            vreq("POST", "/api/auth/login", {"email": F.TAMER, "password": "nope"}, client="198.51.100.5")
        self.assertEqual(vreq("POST", "/api/auth/login", {"email": F.TAMER, "password": F.PW}, client="198.51.100.5").status, 429)

    def test_vps_soft_limit_per_email_over_all_ips_stays_on_the_vps_path(self):
        for i in range(EA.VPS_EMAIL_MAX):
            self.assertEqual(vreq("POST", "/api/auth/login", {"email": F.TAMER, "password": "nope"},
                                  client=f"192.0.2.{i + 1}").status, 400)
        r = vreq("POST", "/api/auth/login", {"email": F.TAMER, "password": F.PW}, client="198.51.100.200")
        self.assertEqual(r.status, 429)                                          # rotating IPs cannot guess forever
        F.login(F.TAMER, ts="tamer@github")                                      # ... but his tailnet sign-in still works

    def test_vps_flood_from_many_ips_never_locks_an_editor_at_his_known_ip(self):
        home = "198.51.100.44"
        self.assertEqual(vreq("POST", "/api/auth/login", {"email": F.TAMER, "password": F.PW}, client=home).status, 200)
        for i in range(EA.VPS_EMAIL_MAX + 5):                                    # an attacker rotates IPs with his e-mail
            vreq("POST", "/api/auth/login", {"email": F.TAMER, "password": "nope"}, client=f"192.0.2.{i + 1}")
        self.assertEqual(vreq("POST", "/api/auth/login", {"email": F.TAMER, "password": "nope"},
                              client="192.0.2.250").status, 429)                 # unknown IPs: held by the all-IP limit
        self.assertEqual(vreq("POST", "/api/auth/login", {"email": F.TAMER, "password": F.PW}, client=home).status, 200)


class ConfigTypeErrors(Base):
    def write_conf(self, **kw):
        c = {"on": True, "armed": True, "remote_owners": [F.ZIAD], "owner_ts": [F.ZIAD_TS], "chat_cap": 40,
             "vps_host": VPS, "vps_ips": [VPS_IP]}
        c.update(kw)
        p = os.path.join(EA.conf_dir(), "config.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(c, f)
        os.utime(p, (2, 2))

    def test_wrong_type_keeps_the_window_and_closes_the_vps(self):
        self.assertEqual(vreq("GET", "/").status, 200)                           # good config: the VPS path is open
        F.log_lines(1)                                                           # its log line is written (it reads the config)
        self.write_conf(remote_owners=1)
        c = EA.conf()                                                            # never raises
        self.assertTrue(c["broken"])
        self.assertEqual(c["remote_owners"], [F.ZIAD])                           # the last good value
        self.assertEqual(req("GET", "/api/settings", kind="window").status, 200)
        self.assertEqual(req("GET", "/api/auth/status", kind="program").status, 200)   # the studio-agent's probe
        self.calls.clear()
        self.assertEqual(vreq("GET", "/").status, 403)                           # broken = the VPS path is closed
        self.assertEqual(self.calls, [])
        EA._C.update(v=None)                                                     # a fresh start with the bad file
        c = EA.conf()
        self.assertTrue(c["broken"] and c["armed"])
        self.assertEqual(req("GET", "/api/settings", kind="window").status, 200)
        self.assertEqual(vreq("GET", "/").status, 403)
        self.write_conf(owner_ts="ziad@github")                                  # a string where a list belongs
        self.assertTrue(EA.conf()["broken"])
        self.assertEqual(req("GET", "/api/settings", kind="window").status, 200)

    def test_vps_claim_cannot_decide_local_still_works(self):
        real = EA.vps_conf

        def boom():
            raise RuntimeError("cannot read")
        EA.vps_conf = boom
        self.addCleanup(setattr, EA, "vps_conf", real)
        self.assertEqual(req("GET", "/api/settings", kind="window").status, 200)
        self.assertEqual(req("GET", "/api/auth/status", kind="program").status, 200)
        self.calls.clear()
        self.assertEqual(vreq("GET", "/api/state").status, 403)                  # anything proxied: still closed
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
