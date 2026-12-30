# Eliza Gaming — Orion Stars staging integration

> **Status: staging. The Milky Way and Orion Stars portal code is tested only against a fake portal, and live transfers are off by default.**

This is a GitHub-ready source snapshot assembled from the user's stored `orion-integration-source.zip` and earlier read-only Orion browser test files. It preserves the original Node.js/Playwright scripts and Python modules. The Milky Way / Orion Stars portal client was added later and is based on the `milkyway-orionstars-login` project.

## Structure

- `scripts/orion-web-login.js`: opens the admin login page for **manual** sign-in and exposes a localhost-only, read-only status API (`127.0.0.1:8766/status`). Does not prove server session validity.
- `scripts/orion-telegram-alert.js`: alerts for login required/dashboard visible/unavailable. Does **not** solve or forward CAPTCHAs, persist sessions, or submit transfers.
- `scripts/orion-form-check.js`: a manual, test-account-only Recharge and Redeem form field inspector. Does **not** click submit or move credit.
- `backend/lib/`: seven original shared Eliza Gaming backend modules from the ZIP, placed at their expected relative import location (`lib.*`). The full backend entrypoint, database setup, auth provider implementation and live OS API adapter were **not** included in that ZIP.

## Requirements

Node.js 20+; Python 3.11+ for the supplied backend modules; Playwright Chromium; a graphical or securely managed browser environment. Python backend modules have additional imports (FastAPI/Pydantic, motor/PyMongo, dotenv, requests, and project-specific `clerk_auth`), so they **cannot** be started independently without the rest of the Eliza Gaming backend.

## Test and local run

```bash
npm install
npx playwright install chromium
npm run test:login
npm run test:alerts
npm run login:status
# In the opened Chromium browser, manually log in.
# From the same host: curl http://127.0.0.1:8766/status
```

To receive Telegram status notifications, set `ORION_TELEGRAM_BOT_TOKEN` and `ORION_TELEGRAM_CHAT_ID` in your process environment (the scripts do not automatically load `.env`), then run `npm run alerts`. For a dry test without credentials, `npm run test:alerts` makes no network call. To test delivery explicitly, `npm run test:telegram` uses the configured token. Never share bot tokens or account credentials.

For a manual staging form inspection, use `npm run forms:inspect` with the dedicated test account configured locally via `ORION_TEST_ACCOUNT`. Verify account identity first; **do not** submit transactions in this staging workflow.

## Milky Way and Orion Stars

- `backend/lib/agent_portal.py`: portal client for both games. A staff member types the CAPTCHA code.
- `backend/lib/portal_wallet.py`: loads wallet money into a game with `load_game(...)`.
- `scripts/portal-login-check.py`: read-only login check.
- `backend/tests/test_portals.py`: offline tests.

```bash
pip install requests
python backend/tests/test_portals.py
python scripts/portal-login-check.py
```

To connect it to the backend:

1. Set the `MILKY_WAY_*` and `ORION_STARS_*` values from `.env.example`.
2. Add two admin-only routes per game: one returns the image from `portal(game).start_login()`, the other passes the typed code to `portal(game).finish_login(code)`. Run both in a worker thread.
3. Store each player's game account in `game_accounts` with `user_id`, `game`, `username` and `status: "active"`.
4. Run one backend worker for these games, because the login session is kept in memory.
5. Test on staging with a test player before setting `*_LIVE_TRANSFERS=true`.

Only whole-dollar amounts are accepted. If the portal does not clearly confirm a load, `load_game` returns `needs_review` and keeps the money reserved. Check the portal by hand before refunding or completing it; do not retry it.

## Integration status

| Component | Reality |
| --- | --- |
| Admin webpage navigation and visible login detection | Local diagnostic logic; offline tests pass |
| Browser session / server session verification | Not implemented |
| Telegram alerts | Notification logic self-tested; real delivery must be verified separately |
| Milky Way / Orion Stars login, player creation, recharge, redeem, password reset | In `agent_portal.py`; offline tests pass, not proven on the live sites |
| Wallet to game loading | In `portal_wallet.py`; off by default, not tested with a real database |
| Game to wallet redeem | Portal call only; not connected to the wallet |
| Eliza Gaming wallet helpers | Source present; cannot run without broader backend dependencies |
| 24/7 unattended production operation | Not verified |
| Age / location eligibility and financial compliance | Not covered by this module; enforce where legally applicable before live service |

## Security and deployment notes

1. This is a public, sanitized staging source snapshot. Keep production configuration, deployment details, and proprietary changes private.
2. Never commit `.env`, secrets, cookies, session storage, user data, transaction histories, or screenshots.
3. Use only accounts and browser automation permitted by Orion Stars terms; no CAPTCHA bypass.
4. Do not enable live credits based solely on a visible dashboard. Add authenticated server-side verification, idempotency, reconciliation, transaction confirmation and operational auditing.
5. Treat these tools as staging tools; do not enable financial transfers or automate account provisioning until the separately reviewed authorization and compliance paths are complete.
6. Test on a staging VPS with manual authentication, then review logs and permissions before installing any service for monitoring. Existing scripts use `headless:false`, so a regular headless VPS alone cannot run them without a secured display server.

## Provenance

- `backend/lib/` modules: user-owned snapshot `orion-integration-source.zip`.
- `scripts/`: previously supplied read-only staging diagnostics.
- This package contains **no** admin password, token or session archive. The test account identifier is supplied locally through an environment variable.
