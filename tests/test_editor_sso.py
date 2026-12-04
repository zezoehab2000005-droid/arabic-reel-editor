"""Patch 197: editors sign in once, through the studio portal (edit link SSO).

A VPS request (as tailscale serve hands it over, see test_editor_vps.py) now also carries the identity that the studio-edit-auth Edge
Function signed behind Caddy forward_auth: X-Locanda-Editor / -Uid / -Ts / -Nonce / -Sig, HMAC-SHA256 with a key derived from the
secret only the VPS and this PC hold (<editor dir>/sso_secret). The signature is made here by an independent implementation of the
same rule (studio repo supabase/functions/studio-edit-auth/logic.ts). Same in-process server and temp workspace as the other editor
tests; nothing real is touched."""
import hashlib
import hmac
import os
import secrets
import time
import unittest
import urllib.parse

import editor_fixture as F
import test_editor_vps as V

EA, server = F.EA, F.server
q = F.q
SECRET = "0123456789abcdef" * 4
UID = "00000000-0000-4000-8000-000000000003"
OWN, TAM = V.OWN, V.TAM


def hdr_key(secret=SECRET):
    return hmac.new(bytes.fromhex(secret), b"lle-edit-hdr-v1", hashlib.sha256).digest()


def ident(email, method, path, ts=None, nonce=None, secret=SECRET, uid=UID):
    """The five headers the VPS adds, signed for THIS method + path (the path before '?', percent-decoded)."""
    ts = int(time.time()) if ts is None else ts
    nonce = nonce or secrets.token_hex(16)
    p = urllib.parse.unquote(path.split("?", 1)[0])
    msg = "\n".join(["lle-edit-v1", email, uid, str(ts), nonce, method.upper(), p])
    sig = hmac.new(hdr_key(secret), msg.encode("utf-8"), hashlib.sha256).hexdigest()
    return {"X-Locanda-Editor": email, "X-Locanda-Uid": uid, "X-Locanda-Ts": str(ts), "X-Locanda-Nonce": nonce, "X-Locanda-Sig": sig}


def sreq(method, path, body=None, email=F.MARWAN, headers=None, **kw):
    """A VPS request signed for email (email=None: no identity at all)."""
    h = ident(email, method, path) if email else {}
    h.update(headers or {})
    return V.vreq(method, path, body, headers=h, **kw)


def write_secret(value=SECRET):
    os.makedirs(EA.conf_dir(), exist_ok=True)
    with open(EA.sso_secret_file(), "w", encoding="ascii") as f:
        f.write(value + "\n")
    t = time.time() + 1                           # a new mtime even inside the same second (the key is re-read on change)
    os.utime(EA.sso_secret_file(), (t, t))


class Base(V.Base):
    def setUp(self):
        super().setUp()
        write_secret()
        EA.save_conf({"vps_sso": True})
        EA._NONCES.clear()

    def tearDown(self):
        EA.save_conf({"vps_sso": False})
        try:
            os.remove(EA.sso_secret_file())
        except OSError:
            pass
        super().tearDown()

    def assertRefused(self, r, why, n_lines=1):
        self.assertEqual(r.status, 403, r.json)
        self.assertEqual(self.calls, [], "the app's handler must never run")
        line = F.log_lines(n_lines)[-1]
        self.assertEqual((line["why"], line["code"], line["via"]), (why, 403, "vps"))
        self.assertFalse([c for c in r.header("Set-Cookie") if c.startswith("lr_s=") and "Max-Age=0" not in c])
        return line


class Accepted(Base):
    def test_signed_identity_is_the_session(self):
        r = sreq("GET", "/api/auth/status")
        self.assertEqual(r.status, 200)
        self.assertEqual((r.json["ok"], r.json["role"], r.json["email"], r.json["name"], r.json.get("sso")),
                         (True, "editor", F.MARWAN, "Marwan", True))
        self.assertEqual([x["reel"] for x in sreq("GET", "/api/editor/reels").json["reels"]], [F.R_MARWAN])
        self.assertEqual(sreq("GET", f"/api/reel?{OWN}").status, 200)
        line = [x for x in F.log_lines(3) if x["path"] == "/api/reel"][-1]
        self.assertEqual((line["who"], line["via"], line["ip"], line["sso"], line["role"]), (F.MARWAN, "vps", V.CLIENT_A, True, "editor"))
        self.assertEqual(sreq("GET", "/").status, 200)                      # the page itself

    def test_editor_still_only_reaches_his_reels(self):
        r = sreq("GET", f"/api/reel?{TAM}")
        self.assertEqual((r.status, r.json["error"]), (403, EA.MSG_REEL))
        self.assertEqual(sreq("GET", f"/api/reel?{q(c=F.CLIENT, r=F.R_HOLDER_ONLY)}").status, 403)
        self.assertEqual(sreq("GET", f"/api/reel?{q(c=F.OTHER, r='2026-12-02 other')}").status, 403)
        self.assertEqual(sreq("GET", "/api/settings").status, 403)                     # the allowlist still applies
        self.assertEqual(sreq("POST", "/api/admin", {"op": "requests"}).status, 403)
        self.assertEqual(sreq("GET", f"/media?{q(c=F.CLIENT, r=F.R_MARWAN, f='01_raw/raw.mov')}").status, 403)
        self.assertEqual([x["reel"] for x in sreq("GET", "/api/editor/reels", email=F.TAMER).json["reels"]], [F.R_TAMER])

    def test_post_with_signed_identity_acts_as_him(self):
        r = sreq("POST", "/api/chat/send", {"c": F.CLIENT, "r": F.R_MARWAN, "text": "خلي الهوك أسرع"})
        self.assertEqual(r.status, 200, r.json)
        self.assertEqual(F.SENT[-1]["who"]["email"], F.MARWAN)
        self.assertEqual(sreq("POST", "/api/chat/send", {"c": F.CLIENT, "r": F.R_TAMER, "text": "x"}).status, 403)

    def test_logout_points_to_the_portal(self):
        r = sreq("POST", "/api/auth/logout", {})
        self.assertEqual((r.status, r.json.get("sso_logout")), (200, "/__logout"))

    def test_percent_encoded_path_matches(self):
        r = sreq("GET", "/fonts/does%20not%20exist.woff2")
        self.assertNotEqual(r.status, 403)                                  # signed on the decoded path, like the VPS


class Refused(Base):
    def test_unsigned(self):
        for method, path, body in (("GET", "/", None), ("GET", "/api/auth/status", None), ("GET", f"/api/reel?{OWN}", None),
                                   ("POST", "/api/auth/login", {"email": F.MARWAN, "password": F.PW})):
            self.calls.clear()
            r = sreq(method, path, body, email=None)
            self.assertEqual(r.status, 403, path)
            self.assertEqual(self.calls, [])
        self.assertEqual({x["why"] for x in F.log_lines(4)}, {"sso missing"})

    def test_forged_with_another_secret(self):
        h = ident(F.MARWAN, "GET", "/api/editor/reels", secret="fe" * 32)
        self.assertRefused(V.vreq("GET", "/api/editor/reels", headers=h), "sso sig")

    def test_tampered_email_or_uid(self):
        h = ident(F.MARWAN, "GET", "/api/editor/reels")
        h["X-Locanda-Editor"] = F.TAMER
        self.assertRefused(V.vreq("GET", "/api/editor/reels", headers=h), "sso sig")
        h = ident(F.MARWAN, "GET", "/api/editor/reels")
        h["X-Locanda-Uid"] = "00000000-0000-4000-8000-000000000004"
        self.assertRefused(V.vreq("GET", "/api/editor/reels", headers=h), "sso sig", 2)

    def test_signature_is_bound_to_method_and_path(self):
        h = ident(F.MARWAN, "GET", "/api/editor/reels")
        self.assertRefused(V.vreq("GET", "/api/state", headers=h), "sso sig")
        h = ident(F.MARWAN, "GET", "/api/chat/send")
        r = V.vreq("POST", "/api/chat/send", {"c": F.CLIENT, "r": F.R_MARWAN, "text": "x"}, headers=h)
        self.assertRefused(r, "sso sig", 2)
        self.assertEqual(F.SENT, [])

    def test_expired_and_future(self):
        old = ident(F.MARWAN, "GET", "/api/editor/reels", ts=int(time.time()) - EA.SSO_SKEW - 5)
        self.assertRefused(V.vreq("GET", "/api/editor/reels", headers=old), "sso time")
        new = ident(F.MARWAN, "GET", "/api/editor/reels", ts=int(time.time()) + EA.SSO_SKEW + 5)
        self.assertRefused(V.vreq("GET", "/api/editor/reels", headers=new), "sso time", 2)
        ok = ident(F.MARWAN, "GET", "/api/editor/reels", ts=int(time.time()) - EA.SSO_SKEW + 10)
        self.assertEqual(V.vreq("GET", "/api/editor/reels", headers=ok).status, 200)

    def test_replayed(self):
        h = ident(F.MARWAN, "GET", "/api/editor/reels")
        self.assertEqual(V.vreq("GET", "/api/editor/reels", headers=h).status, 200)
        self.calls.clear()
        self.assertRefused(V.vreq("GET", "/api/editor/reels", headers=h), "sso replay", 2)

    def test_garbage_and_duplicates(self):
        for k, v in (("X-Locanda-Ts", "soon"), ("X-Locanda-Nonce", "x" * 32), ("X-Locanda-Sig", "A" * 64),
                     ("X-Locanda-Editor", "Marwan@Test.Locanda"), ("X-Locanda-Uid", "not-a-uuid")):
            h = ident(F.MARWAN, "GET", "/api/editor/reels")
            h[k] = v
            r = V.vreq("GET", "/api/editor/reels", headers=h)
            self.assertEqual(r.status, 403, k)
        self.assertEqual({x["why"] for x in F.log_lines(5)}, {"sso bad"})
        # two copies of a header (a client copy that slipped past the VPS next to the real one): refused
        import http.client
        h = ident(F.MARWAN, "GET", "/api/editor/reels")
        conn = http.client.HTTPConnection("127.0.0.1", F.PORT, timeout=30)
        try:
            conn.putrequest("GET", "/api/editor/reels", skip_host=True)
            for k, v in {"Host": V.VPS, "X-Forwarded-For": V.VPS_IP, "X-Forwarded-Proto": "https", "X-Locanda-Client-IP": V.CLIENT_A, **h}.items():
                conn.putheader(k, v)
            conn.putheader("X-Locanda-Sig", "0" * 64)
            conn.endheaders()
            self.assertEqual(conn.getresponse().status, 403)
        finally:
            conn.close()
        self.assertEqual(F.log_lines(6)[-1]["why"], "sso missing")

    def test_owner_refused_even_when_signed(self):
        r = sreq("GET", "/api/auth/status", email=F.ZIAD)
        self.assertEqual(r.json["error"], EA.MSG_VPS_OWNER)
        self.assertRefused(r, "owner via vps")

    def test_non_editor_app_email_refused(self):
        self.assertRefused(sreq("GET", "/api/editor/reels", email=F.CUSTOMER), "not team")         # an app user, not Locanda's team
        self.assertRefused(sreq("GET", "/api/editor/reels", email="nobody@test.locanda"), "not team", 2)
        self.assertRefused(sreq("GET", "/api/editor/reels", email=F.DISABLED), "sso account", 3)    # on the team, account switched off
        self.assertRefused(sreq("GET", "/api/editor/reels", email=F.EXPIRED), "sso account", 4)

    def test_password_sign_in_is_off_on_the_vps_path(self):
        r = sreq("POST", "/api/auth/login", {"email": F.MARWAN, "password": F.PW})
        self.assertEqual((r.status, r.json["error"]), (403, EA.MSG_SSO_LOGIN))
        self.assertFalse([c for c in r.header("Set-Cookie") if c.startswith("lr_s=")])
        self.assertEqual(F.log_lines(1)[-1]["why"], "sso login")

    def test_old_password_session_does_not_count(self):
        EA.save_conf({"vps_sso": False})
        ck = V.vlogin(F.MARWAN)                                              # made while SSO was off
        self.assertEqual(V.vreq("GET", "/api/editor/reels", cookie=ck).status, 200)
        EA.save_conf({"vps_sso": True})
        self.calls.clear()
        self.assertEqual(V.vreq("GET", "/api/editor/reels", cookie=ck).status, 403)            # no identity: refused
        r = sreq("GET", "/api/auth/status", email=F.TAMER, cookie=ck)                          # identity wins over the cookie
        self.assertEqual(r.json["email"], F.TAMER)

    def test_no_secret_file_closes_the_vps_path(self):
        os.remove(EA.sso_secret_file())
        self.assertRefused(sreq("GET", "/api/editor/reels"), "sso no key")
        write_secret("12345")                                                # too short
        self.assertRefused(sreq("GET", "/api/editor/reels"), "sso no key", 2)

    def test_switch_off_still_closes(self):
        F.set_flag(False, armed=True, vps_host=V.VPS, vps_ips=[V.VPS_IP, V.VPS_IP6], vps_sso=True)
        r = sreq("GET", "/api/editor/reels")
        self.assertEqual((r.status, r.json["error"]), (403, EA.MSG_OFF))


class Settings(Base):
    def test_turn_on_needs_the_window_the_host_and_the_key(self):
        EA.save_conf({"vps_sso": False})
        self.assertEqual(V.vreq("POST", "/api/settings", {"editor_vps_sso": True}, cookie=V.vlogin(F.MARWAN)).status, 403)
        self.assertEqual(F.req("POST", "/api/settings", {"editor_vps_sso": True}, kind="program").status, 403)   # a script on this PC
        self.assertFalse(EA.conf()["vps_sso"])
        os.remove(EA.sso_secret_file())
        r = F.req("POST", "/api/settings", {"editor_vps_sso": True}, kind="window")
        self.assertEqual((r.status, r.json["error"]), (400, EA.MSG_SSO_NOKEY))
        write_secret()
        V.set_vps("", ())
        self.assertEqual(F.req("POST", "/api/settings", {"editor_vps_sso": True}, kind="window").status, 400)
        V.set_vps()
        ck = V.vlogin(F.MARWAN)                                              # a password session through the VPS
        r = F.req("POST", "/api/settings", {"editor_vps_sso": True}, kind="window")
        self.assertEqual(r.status, 200, r.json)
        self.assertTrue(EA.conf()["vps_sso"])
        self.assertFalse([v for v in EA._sessions().values() if v.get("ts") == "@vps"], "VPS password sessions end when SSO goes on")
        st = F.req("GET", "/api/settings", kind="window").json
        self.assertEqual((st["vps_sso"], st["vps_sso_key"], st["editor_url"]), (True, True, EA.SSO_PORTAL))
        self.assertEqual(V.vreq("GET", "/api/editor/reels", cookie=ck).status, 403)
        # off again: the password sign-in through the VPS is back
        self.assertEqual(F.req("POST", "/api/settings", {"editor_vps_sso": False}, kind="window").status, 200)
        V.vlogin(F.MARWAN)

    def test_a_rotated_secret_is_picked_up(self):
        self.assertEqual(sreq("GET", "/api/editor/reels").status, 200)
        new = "ab" * 32
        write_secret(new)
        h = ident(F.MARWAN, "GET", "/api/editor/reels")                     # still the old secret
        self.assertEqual(V.vreq("GET", "/api/editor/reels", headers=h).status, 403)
        h = ident(F.MARWAN, "GET", "/api/editor/reels", secret=new)
        self.assertEqual(V.vreq("GET", "/api/editor/reels", headers=h).status, 200)

    def test_tailnet_paths_unchanged(self):
        ck = F.login(F.MARWAN)                                               # Phase 0: an editor on the tailnet signs in with his password
        self.assertEqual(F.req("GET", "/api/editor/reels", cookie=ck).status, 200)
        ck = F.login(F.ZIAD)                                                 # Ziad's phone
        self.assertEqual(F.req("GET", "/api/settings", cookie=ck, ts=F.ZIAD_TS).status, 200)
        self.assertEqual(F.req("GET", "/api/settings", kind="window").status, 200)
        # identity headers on a non-VPS request mean nothing (and never make a session)
        h = ident(F.MARWAN, "GET", "/api/editor/reels")
        self.assertEqual(F.req("GET", "/api/editor/reels", headers=h).status, 401)


class Vector(unittest.TestCase):
    def test_same_bytes_as_the_edge_function(self):
        """studio repo supabase/functions/studio-edit-auth/logic.test.ts checks the same vector."""
        msg = EA.sso_message(F.MARWAN, UID, 1764720000, "a" * 32, "get", EA.sso_path("/media/%D8%B1%D9%8A%D9%84%201?f=x"))
        self.assertEqual(msg.split("\n")[-1], "/media/ريل 1")
        sig = hmac.new(hdr_key(), msg.encode("utf-8"), hashlib.sha256).hexdigest()
        self.assertEqual(sig, "e18906e1d30ab1c93f418dd2021ebc0e5d0b01d724582ac31f31719890ebacb5")

    def test_sso_path(self):
        self.assertEqual(EA.sso_path("/a%zz"), "/a%zz")
        self.assertEqual(EA.sso_path("/a%ff"), "/a%ff")
        self.assertEqual(EA.sso_path("/x?y=%20"), "/x")


if __name__ == "__main__":
    unittest.main()
