"""Milky Way / Orion Stars agent portal client (both run the same ASP.NET site).

A staff member reads the CAPTCHA and types it in; this module never solves it.
Calls block, so run them in a worker thread from async code.

Errors tell the caller what is safe to do with a player's money:
  PortalError     nothing was changed on the portal
  OutcomeUnknown  the portal may have applied the change; a person must check
"""
import html
import re
import threading
from decimal import Decimal, InvalidOperation

import requests

LOGIN_PATH = "/"
CAPTCHA_PATH = "/Tools/VerifyImagePage.aspx"
LIST_PATH = "/Module/AccountManager/AccountsList.aspx"
RECHARGE, REDEEM, RESET_PASSWORD, CREATE = "0", "1", "2", "6"

LOGIN_ERRORS = {
    "errorNamePassowrd": "Wrong username or password",  # portal's own spelling
    "errorVerifyCode": "Wrong CAPTCHA code",
    "verifycode": "Wrong CAPTCHA code",
    "errorBindIP": "This account is bound to a different IP address",
    "errorBlockIPErr": "This IP address is temporarily blocked",
    "errorNullity": "This agent account is disabled",
    "errorUserRole": "This account is not an agent account",
}
REFUSED = re.compile(
    r"fail|error|invalid|insufficient|not enough|unsuccess|cannot|can't|not |exist|already|wrong", re.I)
SUCCEEDED = re.compile(r"\bsuccess(?:ful|fully)?\b|\badded\b", re.I)


class PortalError(Exception):
    """The request did not go through. Nothing changed on the portal."""


class LoginRequired(PortalError):
    """A staff member has to log in to the portal."""


class OutcomeUnknown(Exception):
    """The change was sent but not confirmed. Check the portal; never retry blindly."""


def _attr(tag, name):
    m = re.search(rf"""\b{name}\s*=\s*(?:"([^"]*)"|'([^']*)')""", tag, re.I)
    return html.unescape(m.group(1) if m.group(1) is not None else m.group(2)) if m else None


def _inputs(page):
    return re.findall(r"<input\b[^>]*>", page, re.I)


def _hidden(page):
    fields = {"__EVENTTARGET": "", "__EVENTARGUMENT": ""}
    for tag in _inputs(page):
        name = _attr(tag, "name")
        if name in ("__VIEWSTATE", "__VIEWSTATEGENERATOR", "__EVENTVALIDATION"):
            fields[name] = _attr(tag, "value") or ""
    return fields


def _messages(page):
    found = []
    for pattern in (r'testAlter\("([^"]+)"\)', r"alert\('([^']+)'\)",
                    r"""myAlert\([^,]+,\s*["']([^"']+)["']""", r'showAlter\("([^"]+)"\)'):
        found += re.findall(pattern, page)
    return found


def _text(cell):
    return html.unescape(re.sub(r"<[^>]+>", "", cell)).replace("\xa0", " ").strip()


def _is_login_page(response):
    return "txtLoginName" in response.text or "errtype=" in response.url


class AgentPortal:
    def __init__(self, base_url, username, password, timeout=20):
        self.base_url = base_url.rstrip("/")
        self._username, self._password = username, password
        self._timeout = timeout
        self._session = None      # logged-in session
        self._pending = None      # (session, login page) waiting for a CAPTCHA code
        self._lock = threading.RLock()

    # -- HTTP ---------------------------------------------------------------

    def _request(self, session, method, path, **kwargs):
        try:
            response = session.request(method, self.base_url + path, timeout=self._timeout,
                                       headers={"Referer": self.base_url + LIST_PATH}, **kwargs)
            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            # Only the error type: messages can contain URLs with account details.
            raise PortalError(f"Portal request failed ({type(exc).__name__})") from None

    def _call(self, method, path, **kwargs):
        """A request that changes nothing on the portal."""
        if self._session is None:
            raise LoginRequired("Agent login required")
        response = self._request(self._session, method, path, **kwargs)
        if _is_login_page(response):
            self._session = None
            raise LoginRequired("Agent session expired")
        return response

    # -- Login --------------------------------------------------------------

    def start_login(self):
        """Return the CAPTCHA image bytes for a staff member to read."""
        with self._lock:
            session = requests.Session()
            page = self._request(session, "GET", LOGIN_PATH)
            if "txtLoginName" not in page.text:
                raise PortalError("Login page not recognised")
            image = self._request(session, "GET", CAPTCHA_PATH).content
            self._pending = (session, page.text)
            return image

    def finish_login(self, code):
        """Log in with the code the staff member typed. Each image works once."""
        with self._lock:
            if self._pending is None:
                raise PortalError("Start the login first")
            (session, page), self._pending = self._pending, None
            fields = _hidden(page)
            fields.update({"__LASTFOCUS": "", "ddlRole": "0", "txtLoginName": self._username,
                           "txtLoginPass": self._password, "txtVerifyCode": code.strip(),
                           "btnLogin": "Login in"})
            response = self._request(session, "POST", LOGIN_PATH, data=fields)
            error = re.search(r"errtype=(\w+)", response.url + " " + response.text)
            if error:
                raise PortalError(LOGIN_ERRORS.get(error.group(1), "Login refused"))
            self._session = session
            self.check_session()

    def check_session(self):
        """Raise LoginRequired unless the portal still accepts this session."""
        with self._lock:
            if "txtSearch" not in self._call("GET", LIST_PATH).text:
                self._session = None
                raise LoginRequired("Account list not available")

    # -- Players ------------------------------------------------------------

    def _find(self, username):
        page = self._call("GET", LIST_PATH).text
        fields = _hidden(page)
        fields.update({"__EVENTTARGET": "ctl16", "txtSearch": username, "ShowHideAccount": "1"})
        page = self._call("POST", LIST_PATH, data=fields).text
        matches = {}
        for row in re.findall(r"<tr\b(?:(?!<tr\b).)*?</tr>", page, re.I | re.S):
            ids = set(re.findall(r"updateSelect\(\s*['\"](\d+),(\d+)['\"]", row))
            cells = [_text(c) for c in re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.I | re.S)]
            names = [c.lower() for c in cells]
            # The search also returns partial matches, so require the exact name.
            if len(ids) == 1 and username.lower() in names:
                matches[ids.pop()] = cells[names.index(username.lower()) + 1:]
        if len(matches) != 1:
            raise PortalError("Player not found" if not matches else "More than one player matched")
        (uid, gid), after = matches.popitem()
        balance = None
        for cell in after:
            if re.fullmatch(r"[\d,]+(?:\.\d+)?", cell):
                try:
                    balance = Decimal(cell.replace(",", ""))
                except InvalidOperation:
                    pass
                break
        return uid, gid, balance

    def balance(self, username):
        with self._lock:
            value = self._find(username)[2]
            if value is None:
                raise PortalError("Balance not shown")
            return value

    def _open_form(self, action, uid="", gid=""):
        data = {"tourl": action, "getpassuid": uid, "getpassgid": gid}
        if action == CREATE:
            data["param"] = "1"
        path = self._call("POST", LIST_PATH, data=data).text.split("|")[0].strip()
        if not re.fullmatch(r"/?[\w./-]+\.aspx(?:\?\S*)?", path, re.I) or path.startswith("//"):
            raise PortalError("Portal did not open the form")
        path = "/" + path.lstrip("/")
        return path, self._call("GET", path).text

    def _submit(self, path, page, fields):
        """Send a change exactly once. Only a clear refusal counts as 'not applied'."""
        data = _hidden(page)
        data.update(fields)
        try:
            response = self._request(self._session, "POST", path, data=data)
        except PortalError:
            raise OutcomeUnknown("No answer after sending the change") from None
        if _is_login_page(response):
            self._session = None
            raise OutcomeUnknown("Session ended while sending the change")
        # Ignore alerts that are just part of the form's own script.
        before = set(_messages(page))
        messages = [m for m in _messages(response.text) if m not in before]
        if any(REFUSED.search(m) for m in messages):
            raise PortalError("Portal refused: " + "; ".join(messages)[:200])
        if not any(SUCCEEDED.search(m) for m in messages):
            raise OutcomeUnknown("Portal gave no clear confirmation")

    def _change_player(self, action, username, fields, minimum=None):
        with self._lock:
            uid, gid, balance = self._find(username)
            if minimum is not None and (balance is None or balance < minimum):
                raise PortalError("Player balance is too low or not shown")
            path, page = self._open_form(action, uid, gid)
            shown = [(_attr(t, "value") or "").lower() for t in _inputs(page)]
            if username.lower() not in shown:
                raise PortalError("Form is not for the requested player")
            self._submit(path, page, {"__EVENTTARGET": "Button1", "textGameID": gid,
                                      "textAccounts": username, **fields})

    @staticmethod
    def _dollars(amount_cents):
        if type(amount_cents) is not int or amount_cents <= 0 or amount_cents % 100:
            raise PortalError("Amount must be whole dollars")
        return amount_cents // 100

    def recharge(self, username, amount_cents):
        self._change_player(RECHARGE, username, {"txtAddGold": str(self._dollars(amount_cents))})

    def redeem(self, username, amount_cents):
        dollars = self._dollars(amount_cents)
        self._change_player(REDEEM, username, {"txtAddGold": str(dollars)}, minimum=dollars)

    def reset_password(self, username, password):
        self._change_player(RESET_PASSWORD, username,
                            {"txtConfirmPass": password, "txtSureConfirmPass": password})

    def create_player(self, username, password):
        with self._lock:
            path, page = self._open_form(CREATE)
            target = re.search(r"__doPostBack\((?:'|&#39;)([^'&]+)", page)
            if not target or "txtAccount" not in page:
                raise PortalError("Create-player form not recognised")
            self._submit(path, page, {"__EVENTTARGET": target.group(1), "txtAccount": username,
                                      "txtNickName": username, "txtLogonPass": password,
                                      "txtLogonPass2": password})
