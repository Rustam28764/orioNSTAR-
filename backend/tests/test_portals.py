"""Offline tests against a small fake portal. No real site, account or database is used."""
import asyncio
import os
import sys
import threading
import types
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib.agent_portal import AgentPortal, LoginRequired, OutcomeUnknown, PortalError  # noqa: E402

LOGIN = '<input name="__VIEWSTATE" value="v&amp;1"><input name="txtLoginName">'
LIST = '<input name="__VIEWSTATE" value="v"><input name="txtSearch">'


def row(uid, name, balance):
    return (f"<tr onclick=\"updateSelect('{uid},9{uid}')\"><td>{uid}</td>"
            f"<td>{name}</td><td>{balance}</td></tr>")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body, code=200):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        s = self.server
        if "VerifyImage" in self.path:
            self.reply("IMAGE")
        elif self.path == "/" or not s.logged_in:
            self.reply(LOGIN)
        elif "AccountsList" in self.path:
            self.reply(LIST)
        else:
            self.reply(f"<script>alert('Invalid amount')</script><input name='txtAccount'>"
                       f"<input name=\"textAccounts\" value=\"{s.form_player}\">"
                       "<a href=\"javascript:__doPostBack('ctl07','')\">")

    def do_POST(self):
        s = self.server
        raw = self.rfile.read(int(self.headers["Content-Length"])).decode()
        form = {k: v[0] for k, v in parse_qs(raw).items()}
        if self.path == "/":
            assert form["__VIEWSTATE"] == "v&1"
            s.logged_in = form["txtVerifyCode"] == "1234"
            self.reply("ok" if s.logged_in else "errtype=errorVerifyCode")
        elif "tourl" in form:
            self.reply("Module/Form.aspx?x=1|300")
        elif "AccountsList" in self.path:
            self.reply(LIST + "<table>" + s.rows + "</table>")
        else:
            s.submitted.append(form)
            self.reply(s.answer, s.code)


class PortalTest(unittest.TestCase):
    def setUp(self):
        s = self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        s.logged_in, s.submitted, s.form_player, s.code = False, [], "kiran1", 200
        s.rows = row(10, "kiran10", "900") + row(11, "kiran1", "1,050.50")
        s.answer = "<script>alert('Invalid amount')</script>showAlter(\"Successful\")"
        threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.portal = AgentPortal(f"http://127.0.0.1:{s.server_port}", "agent", "pw", timeout=5)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def login(self):
        self.assertEqual(self.portal.start_login(), b"IMAGE")
        self.portal.finish_login("1234")

    def test_wrong_code_then_login(self):
        self.portal.start_login()
        with self.assertRaisesRegex(PortalError, "CAPTCHA"):
            self.portal.finish_login("0000")
        with self.assertRaises(PortalError):
            self.portal.finish_login("1234")  # image already used
        self.login()

    def test_login_required_and_expiry(self):
        with self.assertRaises(LoginRequired):
            self.portal.balance("kiran1")
        self.login()
        self.server.logged_in = False
        with self.assertRaises(LoginRequired):
            self.portal.recharge("kiran1", 1000)
        self.assertEqual(self.server.submitted, [])

    def test_exact_player_only(self):
        self.login()
        self.assertEqual(str(self.portal.balance("kiran1")), "1050.50")
        self.portal.recharge("kiran1", 1000)
        self.assertEqual(self.server.submitted[0]["textGameID"], "911")
        self.assertEqual(self.server.submitted[0]["txtAddGold"], "10")
        with self.assertRaisesRegex(PortalError, "not found"):
            self.portal.recharge("kiran", 1000)
        self.assertEqual(len(self.server.submitted), 1)

    def test_nothing_sent_when_unsafe(self):
        self.login()
        for amount in (1250, 0, -100, 10.0):
            with self.assertRaisesRegex(PortalError, "whole dollars"):
                self.portal.recharge("kiran1", amount)
        with self.assertRaisesRegex(PortalError, "too low"):
            self.portal.redeem("kiran1", 200000)
        self.server.form_player = "someone"
        with self.assertRaisesRegex(PortalError, "not for"):
            self.portal.recharge("kiran1", 1000)
        self.assertEqual(self.server.submitted, [])

    def test_refused_and_unknown(self):
        self.login()
        self.server.answer = 'showAlter("Unsuccessful: insufficient balance")'
        with self.assertRaises(PortalError):
            self.portal.recharge("kiran1", 1000)
        for answer, code in (("blank", 200), ("oops", 500), (LOGIN, 200)):
            self.server.answer, self.server.code = answer, code
            with self.assertRaises(OutcomeUnknown):
                self.portal.recharge("kiran1", 1000)
            self.server.code = 200
            if answer == LOGIN:
                self.login()
        self.assertEqual(len(self.server.submitted), 4)  # never sent twice

    def test_redeem_create_reset(self):
        self.login()
        self.portal.redeem("kiran1", 5000)
        self.portal.create_player("newplayer", "secret1")
        self.portal.reset_password("kiran1", "secret2")
        redeem, create, reset = self.server.submitted
        self.assertEqual(redeem["txtAddGold"], "50")
        self.assertEqual((create["__EVENTTARGET"], create["txtAccount"]), ("ctl07", "newplayer"))
        self.assertEqual(reset["txtSureConfirmPass"], "secret2")


class WalletTest(unittest.TestCase):
    """The order of wallet steps, with the wallet and database replaced by fakes."""

    def run_load(self, recharge=None, session=None, created=True, live="true", amount=1000):
        w = types.ModuleType("lib.wallet_transfers")
        w.reserve_wallet_load = mock.AsyncMock(return_value=({"id": "t1", "status": "succeeded"}, created))
        w.mark_wallet_load_submitting = mock.AsyncMock(return_value=True)
        w.update_wallet_load = mock.AsyncMock()
        w.refund_wallet_load = mock.AsyncMock()
        d = types.ModuleType("lib.db")
        d.db = mock.MagicMock()
        d.db.game_accounts.find_one = mock.AsyncMock(return_value={"username": "kiran1"})
        self.wallet, self.client = w, mock.MagicMock()
        self.client.recharge.side_effect = recharge
        self.client.check_session.side_effect = session
        sys.modules.pop("lib.portal_wallet", None)
        with mock.patch.dict(sys.modules, {"lib.wallet_transfers": w, "lib.db": d}), \
                mock.patch.dict(os.environ, {"ORION_STARS_LIVE_TRANSFERS": live}):
            import lib.portal_wallet as pw
            pw._portals["orion-stars"] = self.client
            try:
                return asyncio.run(pw.load_game("u", "orion-stars", amount, "r" * 16))
            finally:
                sys.modules.pop("lib.portal_wallet", None)

    def test_success(self):
        self.assertEqual(self.run_load(), "succeeded")
        self.client.recharge.assert_called_once_with("kiran1", 1000)
        self.wallet.update_wallet_load.assert_awaited_once_with("t1", "succeeded")

    def test_refusal_refunds(self):
        self.assertEqual(self.run_load(PortalError("no")), "rejected")
        self.wallet.refund_wallet_load.assert_awaited_once()

    def test_unknown_is_never_refunded(self):
        for error in (OutcomeUnknown("?"), RuntimeError("bug")):
            self.assertEqual(self.run_load(error), "needs_review")
            self.wallet.refund_wallet_load.assert_not_awaited()

    def test_repeat_request_sends_nothing(self):
        self.assertEqual(self.run_load(created=False), "succeeded")
        self.client.recharge.assert_not_called()

    def test_blocked_before_money_is_reserved(self):
        for kwargs in ({"live": ""}, {"session": LoginRequired("x")}, {"amount": 1250}):
            with self.assertRaises(PortalError):
                self.run_load(**kwargs)
            self.wallet.reserve_wallet_load.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
