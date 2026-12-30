"""Shared Mongo handle — import `client`/`db` from here (server.py, routers, seed.py)."""

import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import ASCENDING, DESCENDING, IndexModel

load_dotenv(Path(__file__).parent.parent / ".env")

mongo_url = os.environ["MONGO_URL"]
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ["DB_NAME"]]

logger = logging.getLogger(__name__)

# One entry per collection: every field a route filters, sorts, or dedupes on. Applied by ensure_indexes() at startup.
INDEXES: dict[str, list[IndexModel]] = {
    "blue_dragon_entries": [IndexModel([("account", ASCENDING), ("version", DESCENDING)], name="account_history")],
    "status_checks": [IndexModel([("timestamp", DESCENDING)], name="timestamp_desc")],
    "users": [
        IndexModel([("user_id", ASCENDING)], name="user_id", unique=True),
        IndexModel([("referral_code", ASCENDING)], name="referral_code", unique=True, sparse=True),
        IndexModel([("env", ASCENDING), ("created_at", DESCENDING)], name="env_created"),
    ],
    "deposits": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("status", ASCENDING), ("created_at", DESCENDING)], name="status_created"),
        IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_created"),
        IndexModel([("provider_id", ASCENDING)], name="provider_id", sparse=True),
    ],
    "withdrawals": [
        IndexModel([("user_id", ASCENDING), ("game", ASCENDING)], unique=True,
                   name="one_pending_game_redeem",
                   partialFilterExpression={"method": "main-wallet", "status": "pending"}),
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("status", ASCENDING), ("created_at", DESCENDING)], name="status_created"),
        IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_created"),
    ],
    "wallet_cashouts": [
        IndexModel([("user_id", ASCENDING)], name="wallet_cashout_one_active", unique=True,
                   partialFilterExpression={"active_lock": True}),
        IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="cashout_user_created"),
        IndexModel([("status", ASCENDING), ("created_at", DESCENDING)], name="cashout_status_created"),
    ],
    "credit_txns": [
        IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_created"),
        IndexModel([("game", ASCENDING), ("created_at", DESCENDING)], name="game_created"),
        IndexModel([("kind", ASCENDING)], name="kind"),
        IndexModel([("ref", ASCENDING)], name="ref_unique", unique=True,
                   partialFilterExpression={"ref": {"$type": "string"}}),
    ],
    "messages": [
        IndexModel([("user_id", ASCENDING), ("created_at", ASCENDING)], name="user_created"),
        IndexModel([("sender", ASCENDING), ("read_by_admin", ASCENDING)], name="sender_unread"),
        IndexModel([("support_notify", ASCENDING), ("support_next_at", ASCENDING)],
                   partialFilterExpression={"support_notify": True}, name="support_delivery_queue"),
    ],
    "referrals": [
        IndexModel([("referred_id", ASCENDING)], name="referred_id", unique=True),
        IndexModel([("created_at", DESCENDING)], name="created_desc"),
    ],
    "settings": [IndexModel([("key", ASCENDING)], name="key", unique=True)],
    "juwa_recharges": [
        IndexModel([("deposit_id", ASCENDING)], name="deposit_id_unique", unique=True),
        IndexModel([("order_id", ASCENDING)], name="order_id_unique", unique=True),
        IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_created"),
    ],
    "gamevault_recharges": [
        IndexModel([("deposit_id", ASCENDING)], name="deposit_id_unique", unique=True),
        IndexModel([("order_id", ASCENDING)], name="order_id_unique", unique=True),
        IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_created"),
    ],
    "gamevault_withdrawals": [
        IndexModel([("withdrawal_id", ASCENDING)], name="withdrawal_id_unique", unique=True),
        IndexModel([("order_id", ASCENDING)], name="order_id_unique", unique=True),
        IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_created"),
    ],
    "mafia_accounts": [
        IndexModel([("import_source", ASCENDING)], unique=True, sparse=True,
                   name="mafia_import_source_unique"),
        IndexModel([("user_id", ASCENDING)], unique=True, name="mafia_user_unique"),
        IndexModel([("username_hash", ASCENDING)], unique=True, name="mafia_username_unique"),
        IndexModel([("game_user_id_hash", ASCENDING)], unique=True, sparse=True,
                   name="mafia_provider_player_unique"),
        IndexModel([("status", ASCENDING), ("updated_at", ASCENDING)], name="mafia_status_updated"),
    ],
    "cashmachine_transfers": [
        IndexModel([("id", ASCENDING)], unique=True, name="cashmachine_transfer_id_unique"),
        IndexModel([("user_id", ASCENDING), ("request_id", ASCENDING)], unique=True,
                   name="cashmachine_transfer_request_unique"),
        IndexModel([("provider_reference", ASCENDING)], unique=True,
                   name="cashmachine_transfer_provider_reference_unique"),
        IndexModel([("user_id", ASCENDING), ("active_lock", ASCENDING)], unique=True,
                   partialFilterExpression={"active_lock": True},
                   name="cashmachine_one_active_redeem"),
        IndexModel([("status", ASCENDING), ("created_at", DESCENDING)],
                   name="cashmachine_transfer_status_created"),
    ],
    "cashmachine_accounts": [
        IndexModel([("user_id", ASCENDING)], unique=True,
                   name="cashmachine_user_unique"),
        IndexModel([("username_hash", ASCENDING)], unique=True,
                   name="cashmachine_username_unique"),
        IndexModel([("game_user_id_hash", ASCENDING)], unique=True,
                   sparse=True, name="cashmachine_provider_player_unique"),
        IndexModel([("status", ASCENDING), ("updated_at", ASCENDING)],
                   name="cashmachine_status_updated"),
    ],
    "game_accounts": [
        IndexModel(
            [("user_id", ASCENDING), ("game", ASCENDING)],
            name="user_game_unique",
            unique=True,
        ),
        IndexModel(
            [("game_user_id", ASCENDING)],
            name="game_user_id_unique_v2",
            unique=True,
            partialFilterExpression={"game_user_id": {"$type": "string"}},
        ),
    ],

    "wallet_transactions": [
        IndexModel([("reference", ASCENDING)], unique=True, name="wallet_reference_unique"),
    ],
    "wallet_allocations": [
        IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="allocation_history"),
    ],
    "mafia_transfer_events": [
        IndexModel([("transfer_id", ASCENDING), ("sequence", ASCENDING)],
                   unique=True, name="mafia_event_unique"),
    ],
    "mafia_notification_outbox": [
        IndexModel([("state", ASCENDING), ("next_attempt", ASCENDING)], name="mafia_delivery_queue"),
    ],
    "vegas_sweeps_wallet_transfers": [
        IndexModel([("order_id", ASCENDING)], unique=True, name="vs_wallet_order"),
        IndexModel([("provider_tx", ASCENDING)], unique=True, sparse=True, name="vs_wallet_receipt"),
    ],
    "vegas_sweeps_accounts": [
        IndexModel([("username_hash", ASCENDING)], unique=True, name="vs_username"),
        IndexModel([("player_hash", ASCENDING)], unique=True, sparse=True, name="vs_player"),
    ],
    "firekirin_accounts": [
        IndexModel([("canonical", ASCENDING)], unique=True, name="fk_account"),
        IndexModel([("staff_event", ASCENDING)], sparse=True, name="fk_notification_events"),
    ],
    "firekirin_notification_outbox": [
        IndexModel([("state", ASCENDING), ("next_attempt", ASCENDING)], name="fk_delivery_queue"),
    ],
    "wallet_transfers": [
        IndexModel([("fk_reference", ASCENDING)], unique=True, sparse=True, name="fk_reference"),
        IndexModel([("fk_receipt", ASCENDING)], unique=True, sparse=True, name="fk_receipt"),
        IndexModel([("mafia_reference", ASCENDING)], unique=True, sparse=True, name="mafia_reference_unique"),
        IndexModel([("mafia_receipt_hash", ASCENDING)], unique=True, sparse=True, name="mafia_receipt_unique"),
        IndexModel([("user_id", ASCENDING), ("game", ASCENDING), ("created_at", DESCENDING),
                    ("id", DESCENDING)], name="mafia_history"),
        IndexModel(
            [("id", ASCENDING)],
            name="wallet_transfer_id",
            unique=True
        ),
        IndexModel(
            [("user_id", ASCENDING), ("request_id", ASCENDING)],
            name="wallet_load_request_unique",
            unique=True
        ),
        IndexModel(
            [("user_id", ASCENDING), ("game", ASCENDING), ("active_lock", ASCENDING)],
            name="wallet_one_active_game_load",
            unique=True,
            partialFilterExpression={"active_lock": True}
        ),
        IndexModel(
            [("status", ASCENDING), ("created_at", DESCENDING)],
            name="wallet_transfer_status_created"
        ),
        IndexModel(
            [("user_id", ASCENDING), ("created_at", DESCENDING)],
            name="wallet_transfer_user_created"
        ),
    ],
}


MAFIA_INDEX_COLLECTIONS = {
    "mafia_accounts", "wallet_allocations", "mafia_transfer_events",
    "mafia_notification_outbox",
}
MAFIA_INDEX_NAMES = {
    "wallet_reference_unique", "mafia_reference_unique",
    "mafia_receipt_unique", "mafia_history",
}


def _is_mafia_index(collection: str, model: IndexModel) -> bool:
    return (collection in MAFIA_INDEX_COLLECTIONS
            or model.document.get("name") in MAFIA_INDEX_NAMES)


async def ensure_indexes() -> None:
    from lib.vegas_sweeps import registration_approved, wallet_approved
    mafia_enabled = os.environ.get("MAFIA_ENABLED") == "true"
    for collection, models in INDEXES.items():
        if collection == "vegas_sweeps_wallet_transfers" and not wallet_approved():
            continue
        if collection == "vegas_sweeps_accounts" and not registration_approved():
            continue
        for model in models:  # one at a time so a bad spec skips only itself
            if not mafia_enabled and _is_mafia_index(collection, model):
                continue
            try:
                await db[collection].create_indexes([model])
            except Exception as exc:  # never block boot on an index; the log line names what to fix
                logger.error("ensure_indexes(%s.%s): %s", collection, model.document["name"], exc)
