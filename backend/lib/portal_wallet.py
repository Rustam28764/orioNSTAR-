"""Load Eliza wallet money into Milky Way and Orion Stars.

Off by default. Set <PREFIX>_LIVE_TRANSFERS=true for a game only after staging checks.
The agent session lives in this process, so use one worker for these games.
"""
import asyncio
import os

from lib.agent_portal import AgentPortal, PortalError
from lib.db import db
from lib.wallet_transfers import (
    mark_wallet_load_submitting, refund_wallet_load, reserve_wallet_load, update_wallet_load,
)

GAMES = {
    "milky-way": ("MILKY_WAY", "https://milkywayapp.xyz:8781"),
    "orion-stars": ("ORION_STARS", "https://orionstars.vip:8781"),
}
_portals = {}


def live_enabled(game):
    return os.environ.get(GAMES[game][0] + "_LIVE_TRANSFERS") == "true"


def portal(game):
    """The shared portal client. Admin routes use it for start_login / finish_login."""
    if game not in _portals:
        prefix, default_url = GAMES[game]
        username = os.environ.get(prefix + "_AGENT_USERNAME")
        password = os.environ.get(prefix + "_AGENT_PASSWORD")
        if not username or not password:
            raise PortalError(f"{prefix} agent login is not configured")
        _portals[game] = AgentPortal(os.environ.get(prefix + "_BASE_URL") or default_url,
                                     username, password)
    return _portals[game]


async def load_game(user_id, game, amount_cents, request_id):
    """Move wallet money into a game. Returns succeeded, rejected or needs_review.

    A repeated request_id returns the first request's status and sends nothing.
    """
    if game not in GAMES:
        raise ValueError("Unsupported game")
    if not live_enabled(game):
        raise PortalError("Live transfers are turned off for this game")
    if type(amount_cents) is not int or amount_cents <= 0 or amount_cents % 100:
        raise PortalError("Amount must be whole dollars")
    account = await db.game_accounts.find_one(
        {"user_id": user_id, "game": game, "status": "active"}, {"_id": 0, "username": 1})
    if not account or not account.get("username"):
        raise PortalError("Player has no active account for this game")

    client = portal(game)
    await asyncio.to_thread(client.check_session)  # before any money is reserved

    transfer, created = await reserve_wallet_load(user_id, game, amount_cents, request_id)
    if not created:
        return transfer["status"]
    if not await mark_wallet_load_submitting(transfer["id"]):
        return "needs_review"
    try:
        await asyncio.to_thread(client.recharge, account["username"], amount_cents)
    except PortalError as exc:
        await refund_wallet_load(transfer["id"], str(exc))
        return "rejected"
    except Exception as exc:
        # The credits may have arrived: keep the money reserved and the lock on.
        await update_wallet_load(transfer["id"], "submitting",
                                 {"needs_review": True, "error": str(exc)[:300]})
        return "needs_review"
    await update_wallet_load(transfer["id"], "succeeded")
    return "succeeded"
