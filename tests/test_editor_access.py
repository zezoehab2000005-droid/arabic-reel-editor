"""Unit tests for app/editor_access.py (patch 193, «دخول المونتيرز»): classify, the owner cookie, the route table, /media rules,
the registry, the chat guard and the daily cap. Run: python -m unittest discover -s tests -v (from the skill folder)."""
import email.message
import json
import os
import re
import subprocess
import sys
import time
import types
import unittest
from unittest import mock

import editor_fixture as F

EA, CH, server = F.EA, F.CH, F.server


class FakeH:
    """Just enough of a request handler for classify / set_conf."""

    def __init__(self, headers=None, peer="127.0.0.1", port=8765, path="/"):
        self.headers = email.message.Message()
        for k, v in (headers or {}).items():
            self.headers[k] = v
        self.client_address = (peer, 50000)
        self.server = types.SimpleNamespace(server_address=("127.0.0.1", port))
        self.path = path


def H(**kw):
    port = kw.pop("port", 8765)
    peer = kw.pop("peer", "127.0.0.1")
    hd = {"Host": f"127.0.0.1:{port}"}
    hd.update({k.replace("_", "-"): v for k, v in kw.items()})
    return FakeH({k: v for k, v in hd.items() if v is not None}, peer=peer, port=port)


class Classify(unittest.TestCase):
    def test_local_program(self):
        self.assertEqual(EA.classify(H()), "local")                                     # bg.py / app_job.py / port_owner

    def test_owner_window_cookie(self):
        ck = f"lr_owner={EA.owner_cookie()}"
        self.assertEqual(EA.classify(H(Cookie=ck, Sec_Fetch_Site="same-origin")), "local")
        self.assertEqual(EA.classify(H(Cookie=ck, Origin="http://127.0.0.1:8765")), "local")
        self.assertEqual(EA.classify(H(Cookie=ck, Origin="https://evil.example")), "remote")
        self.assertEqual(EA.classify(H(Cookie="lr_owner=" + "0" * 64, Sec_Fetch_Site="same-origin")), "remote")

    def test_browser_without_cookie_is_remote(self):
        self.assertEqual(EA.classify(H(Sec_Fetch_Site="same-origin")), "remote")
        self.assertEqual(EA.classify(H(Origin="http://127.0.0.1:8765")), "remote")
        self.assertEqual(EA.classify(H(Referer="http://127.0.0.1:8765/")), "remote")

    def test_proxy_and_peer_and_host(self):
        ck = f"lr_owner={EA.owner_cookie()}"
        self.assertEqual(EA.classify(H(X_Forwarded_For="100.64.0.2")), "remote")       # tailscale serve, whatever Host it claims
        self.assertEqual(EA.classify(H(X_Forwarded_For="100.64.0.2", Cookie=ck)), "remote")
        self.assertEqual(EA.classify(H(Tailscale_User_Login="x@y")), "remote")
        self.assertEqual(EA.classify(H(Via="1.1 proxy")), "remote")
        self.assertEqual(EA.classify(H(peer="100.64.0.2")), "remote")
        self.assertEqual(EA.classify(FakeH({"Host": "pc.tail.ts.net"})), "remote")
        self.assertEqual(EA.classify(FakeH({"Host": "127.0.0.1:9999"}, port=8765)), "remote")

    def test_panel_and_funnel(self):
        self.assertEqual(EA.classify(H(X_Locanda_Panel="1", Origin="uxp://locanda")), "local")
        self.assertEqual(EA.classify(H(Origin="uxp://locanda")), "local")                 # the panel's GETs (non-http origin)
        self.assertEqual(EA.classify(H(X_Locanda_Panel="1", X_Forwarded_For="1.2.3.4")), "remote")
        self.assertEqual(EA.classify(H(Tailscale_Funnel_Request="?1")), "funnel")

    def test_bootstrap_url_and_key_kept(self):
        k = EA.owner_key()
        self.assertEqual(len(k), 64)
        self.assertEqual(EA.owner_key(), k)
        self.assertEqual(EA.bootstrap_url("http://127.0.0.1:8765/"), f"http://127.0.0.1:8765/owner?k={k}")
        with open(os.environ["LOCANDA_OWNER_KEY_FILE"], encoding="utf-8") as f:
            self.assertEqual(f.read().strip(), k)


class RouteTable(unittest.TestCase):
    def _routes(self, s):
        out = set(re.findall(r'u\.path == "([^"]+)"', s))
        for grp in re.findall(r'u\.path in \(([^)]*)\)', s):
            out |= set(re.findall(r'"([^"]+)"', grp))
        out |= {p + "*" for p in re.findall(r'u\.path\.startswith\("([^"]+)"\)', s)}
        return out

    def test_route_table_covers_server(self):
        src = open(os.path.join(F.SKILL, "app", "server.py"), encoding="utf-8").read()
        get_src = src[src.index("    def _get(self):"):src.index("    def _post(self):")]
        post_src = src[src.index("    def _post(self):"):src.index("class Server(")]
        seen = set()
        for m, s in (("GET", get_src), ("POST", post_src)):
            for p in self._routes(s):
                seen.add((m, p))
                self.assertIn((m, p), EA.ROUTES, f"{m} {p} is a server route missing from editor_access.ROUTES (classify it)")
        self.assertGreater(len(seen), 120)
        for key in EA.ROUTES:              # and no typo in the table: every entry is a real route (/owner lives in editor_access)
            if key != ("GET", "/owner"):
                self.assertIn(key, seen, f"{key} is in ROUTES but not in server.py")

    def test_default_deny(self):
        self.assertEqual(EA.route_rule("GET", "/api/whatever"), "deny")
        self.assertEqual(EA.route_rule("POST", "/api/ba/request"), "deny")
        self.assertEqual(EA.route_rule("GET", "/fonts/x.ttf"), "allow")
        self.assertEqual(EA.route_rule("GET", "/api/reel"), "reel")
        self.assertEqual(EA.route_rule("PUT", "/api/reel"), "deny")


class Media(unittest.TestCase):
    def test_media_rules(self):
        p = F.P_MARWAN
        for bad in ("../" + F.R_TAMER + "/06_render/preview.mp4", "..\\..\\x.mp4", "C:/Windows/win.ini", "/etc/x.png", "\\\\srv\\x.mp4",
                    "01_raw/raw.mov", "01_raw/x.mp4", "01_RAW./x.mp4", "./01_raw/x.mp4", "00_logs/chat.jsonl", "03_plan/reel.json",
                    "05_build/x.html", "06_render/preview.mp4::$DATA", "06_render/../01_raw/x.mp4", "", "06_render\x00.mp4"):
            self.assertFalse(EA.media_ok(bad, p), bad)
        for good in ("06_render/preview.mp4", "06_render/versions/20261202-1405_preview.mp4", "05_build/storyboard/s1-1.png",
                     "03_plan/notes_frames/01_0001.00s.jpg", "06_render/cover/x_cover.png"):
            self.assertTrue(EA.media_ok(good, p), good)


class Registry(unittest.TestCase):
    def setUp(self):
        F.reset()

    def test_can_reel_needs_both_files(self):
        self.assertTrue(EA.can_reel(F.MARWAN, F.CLIENT, F.R_MARWAN))
        self.assertFalse(EA.can_reel(F.TAMER, F.CLIENT, F.R_MARWAN))
        self.assertFalse(EA.can_reel(F.MARWAN, F.CLIENT, F.R_HOLDER_ONLY))    # holder.json says Marwan, no registry entry
        self.assertFalse(EA.can_reel(F.MARWAN, F.CLIENT, F.R_REG_ONLY))       # registry says Marwan, holder.json was rewritten
        self.assertFalse(EA.can_reel(F.MARWAN, F.CLIENT, "../" + F.R_MARWAN))
        self.assertFalse(EA.can_reel(F.MARWAN, F.CLIENT, "no such reel"))

    def test_reel_policy(self):
        pol = EA.reel_policy(F.P_MARWAN)
        self.assertEqual(pol["editor"]["email"], F.MARWAN)
        self.assertIsNone(EA.reel_policy(F.P_FREE))
        F.set_flag(False)
        self.assertIsNone(EA.reel_policy(F.P_MARWAN))                      # the switch off: the old behaviour

    def test_editor_reels(self):
        self.assertEqual([r for _, r, _ in EA.editor_reels(F.MARWAN)], [F.R_MARWAN])
        EA.unassign(F.WS, F.CLIENT, F.R_MARWAN)
        self.assertEqual(EA.editor_reels(F.MARWAN), [])


class ChatGuard(unittest.TestCase):
    def setUp(self):
        F.reset()
        self.fa = CH.FULL_ACCESS
        CH.FULL_ACCESS = True

    def tearDown(self):
        CH.FULL_ACCESS = self.fa
        for p in (F.P_MARWAN, F.P_FREE):
            CH._RUN.pop(p, None)
            CH._LAST.pop(p, None)

    def test_claude_cmd_and_prompt(self):
        W = {"name": "Marwan", "email": F.MARWAN, "role": "editor"}
        cmd = CH.claude_cmd(F.P_MARWAN, [F.SKILL], "claude-opus-5-5", "high", "", full_access=False, who=W, cli="claude")
        self.assertIn("acceptEdits", cmd)
        self.assertNotIn("bypassPermissions", cmd)
        prompt = cmd[cmd.index("--append-system-prompt") + 1]
        self.assertIn("Marwan", prompt)
        self.assertIn("not Ziad", prompt)
        self.assertNotIn("FULL ACCESS is on", prompt)
        cmd2 = CH.claude_cmd(F.P_FREE, [], "", "", "", cli="claude")           # no who: today's FULL_ACCESS (on here)
        self.assertIn("bypassPermissions", cmd2)
        self.assertNotIn("WHO IS TALKING", cmd2[cmd2.index("--append-system-prompt") + 1])

    def _send(self, p, **kw):
        rec = []

        class T:
            def __init__(self, target=None, args=(), kwargs=None, daemon=None):
                rec.append({"target": target, "args": args, "kwargs": kwargs or {}})

            def start(self):
                pass
        with mock.patch.object(CH, "threading", types.SimpleNamespace(Thread=T)), mock.patch.object(CH, "find_cli", return_value="claude"), \
                mock.patch.object(CH, "ENGINE", "claude"):
            F.REAL_SEND(p, os.path.dirname(os.path.dirname(p)), "hi", add_dirs=[], model="claude-opus-5-5", effort="high", tag="t", **kw)
        CH._RUN.pop(p, None)
        return rec[-1]["kwargs"]

    def _send_last(self, p):
        """What chat._watch does after a usage limit: send(p, text=CONTINUE_TEXT, **_LAST[p])."""
        rec = []

        class T:
            def __init__(self, target=None, args=(), kwargs=None, daemon=None):
                rec.append({"target": target, "args": args, "kwargs": kwargs or {}})

            def start(self):
                pass
        with mock.patch.object(CH, "threading", types.SimpleNamespace(Thread=T)), mock.patch.object(CH, "find_cli", return_value="claude"), \
                mock.patch.object(CH, "ENGINE", "claude"):
            F.REAL_SEND(p, text=CH.CONTINUE_TEXT, **CH._LAST[p])
        CH._RUN.pop(p, None)
        return rec[-1]["kwargs"]

    def test_send_on_editor_reel_forces_full_access_off(self):
        kw = self._send(F.P_MARWAN)                       # an app-made message (no who) on Marwan's reel
        self.assertIs(kw["full_access"], False)
        self.assertEqual(kw["who"]["email"], F.MARWAN)
        kw = self._send(F.P_FREE)                         # a reel nobody holds: Ziad's setting
        self.assertIs(kw["full_access"], True)
        self.assertIsNone(kw["who"])
        kw = self._send(F.P_MARWAN, who={"name": "Marwan", "email": F.MARWAN, "role": "editor"})
        self.assertIs(kw["full_access"], False)
        evs = CH.events(F.P_MARWAN)["events"]
        self.assertEqual([e for e in evs if e.get("role") == "user"][-1].get("who"), "Marwan")
        # 193b: the limit auto-continue («كمّل», _watch -> send(**_LAST)) is the app's message: never stamped as Marwan's, still guarded
        self.assertIsNone(CH._LAST[F.P_MARWAN].get("who"))
        kw = self._send_last(F.P_MARWAN)
        self.assertIs(kw["full_access"], False)
        self.assertEqual(kw["who"]["email"], F.MARWAN)                       # the WHO block (REEL_POLICY) stays
        u = [e for e in CH.events(F.P_MARWAN)["events"] if e.get("role") == "user"][-1]
        self.assertEqual(u["text"].splitlines()[-1], CH.CONTINUE_TEXT)
        self.assertNotIn("who", u)
        self.assertNotIn("email", u)
        F.set_flag(False)
        kw = self._send(F.P_MARWAN)                       # switch off: exactly the old run
        self.assertIs(kw["full_access"], True)


class Caps(unittest.TestCase):
    def setUp(self):
        F.reset()

    def test_next_day_and_per_editor(self):
        F.set_flag(True, chat_cap=2)
        self.assertEqual(EA.cap_left(F.MARWAN), (2, 2))
        EA.cap_add(F.MARWAN)
        EA.cap_add(F.MARWAN)
        self.assertEqual(EA.cap_left(F.MARWAN)[0], 0)
        self.assertEqual(EA.cap_left(F.TAMER)[0], 2)
        y = time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400))
        with open(EA._caps_file(), encoding="utf-8") as f:
            d = json.load(f)
        with open(EA._caps_file(), "w", encoding="utf-8") as f:
            json.dump({y: d[time.strftime("%Y-%m-%d")]}, f)          # the same count, but yesterday
        self.assertEqual(EA.cap_left(F.MARWAN)[0], 2)


class SetConf(unittest.TestCase):
    def setUp(self):
        F.reset()

    def test_set_conf_local_only(self):
        F.set_flag(False)
        far = FakeH({"Host": F.REMOTE_HOST, "X-Forwarded-For": "100.64.0.3"})
        with self.assertRaises(EA.Denied):
            EA.set_conf(far, {"editor_access": True})
        with self.assertRaises(EA.Denied):
            EA.set_conf(H(Sec_Fetch_Site="same-origin"), {"editor_access": True})     # a browser tab without the owner cookie
        self.assertFalse(EA.conf()["on"])
        out = EA.set_conf(H(Cookie=f"lr_owner={EA.owner_cookie()}", Sec_Fetch_Site="same-origin"),
                          {"editor_access": True, "remote_owners": "A@x.com, b@y.com", "editor_chat_cap": 7})
        self.assertTrue(out["editor_access"])
        self.assertEqual(out["remote_owners"], ["a@x.com", "b@y.com"])
        self.assertEqual(out["editor_chat_cap"], 7)


class TcpForward(unittest.TestCase):
    def test_tcp_forward_refuses_to_turn_on(self):
        F.reset()
        F.set_flag(False)
        st = {"TCP": {"443": {"TCPForward": "127.0.0.1:8765"}}}
        fake = lambda *a, **k: subprocess.CompletedProcess(a[0], 0, json.dumps(st), "")
        win = H(Cookie=f"lr_owner={EA.owner_cookie()}", Sec_Fetch_Site="same-origin")
        with mock.patch.dict(EA._H, {"tailscale": lambda: "tailscale.exe"}), mock.patch.object(EA.subprocess, "run", side_effect=fake):
            self.assertIn("TCP", EA.tcp_forward_warning(8765))
            self.assertEqual(EA.tcp_forward_warning(9999), "")
            with self.assertRaises(ValueError):
                EA.set_conf(win, {"editor_access": True})
            self.assertFalse(EA.conf()["on"])
            st["TCP"] = {"443": {"HTTPS": True}}
            st["Web"] = {"pc:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8765"}}}}
            self.assertTrue(EA.set_conf(win, {"editor_access": True})["editor_access"])     # the normal `tailscale serve` (HTTP proxy)


class ClientTaste(unittest.TestCase):
    def test_editor_lines_marked(self):
        cd = os.path.join(F.WS, F.OTHER)
        sys.path.insert(0, os.path.join(F.SKILL, "scripts"))
        from _common import learn_files
        lf = learn_files(cd)[0]
        os.makedirs(os.path.dirname(lf), exist_ok=True)
        with open(lf, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": "2026-12-02 10:00", "reel": "x", "stage": "ideas", "kind": "message", "text": "شيل المزيكا",
                                "who": "Marwan", "email": F.MARWAN, "role": "editor"}, ensure_ascii=False) + "\n")
            f.write(json.dumps({"t": "2026-12-02 10:01", "reel": "x", "stage": "ideas", "kind": "message", "text": "تمام"}, ensure_ascii=False) + "\n")
        out = subprocess.run([sys.executable, os.path.join(F.SKILL, "scripts", "client_taste.py"), cd], capture_output=True, text=True,
                             encoding="utf-8", env=dict(os.environ, PYTHONIOENCODING="utf-8")).stdout
        lines = [x for x in out.splitlines() if x.startswith("[")]
        self.assertIn("Marwan (مونتير، مش زياد", lines[0])
        self.assertNotIn("مش زياد", lines[1])


if __name__ == "__main__":
    unittest.main()
