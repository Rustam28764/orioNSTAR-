"""Atomic ElizaGaming wallet-to-game transfer accounting."""

from datetime import datetime, timezone
from uuid import uuid4

from pymongo.errors import DuplicateKeyError
from lib.db import db, client
from lib.wallet_allocations import Split


def utcnow():
    return datetime.now(timezone.utc)


class InsufficientWalletFunds(Exception):
    pass


class ActiveWalletTransferExists(Exception):
    pass


async def reserve_wallet_load(user_id, game, amount_cents, request_id):
    if game not in ("juwa", "game-vault", "cash-machine", "milky-way", "orion-stars"):
        raise ValueError("Unsupported game")

    if type(amount_cents) is not int or amount_cents <= 0:
        raise ValueError("Invalid amount")

    if not request_id or len(request_id) < 16 or len(request_id) > 100:
        raise ValueError("Invalid request ID")

    transfer_id = str(uuid4())
    reference = f"game-load:{user_id}:{request_id}"

    transfer = {
        "id": transfer_id,
        "user_id": user_id,
        "game": game,
        "request_id": request_id,
        "order_id": f"ELIZA-LOAD-{transfer_id}",
        "amount_cents": amount_cents,
        "active_lock": True,
        "status": "reserved",
        "created_at": utcnow(),
        "updated_at": utcnow()
    }

    async def operation(session):
        existing = await db.wallet_transfers.find_one(
            {"user_id": user_id, "request_id": request_id},
            {"_id": 0},
            session=session
        )

        if existing:
            return existing, False

        # Cash Machine loads and redeems must never run concurrently.
        if game == "cash-machine":
            active_redeem = await db.cashmachine_transfers.find_one(
                {"user_id": user_id, "active_lock": True},
                {"_id": 1}, session=session
            )
            if active_redeem:
                raise ActiveWalletTransferExists()
            # Shared account lock serializes loads and redeems across collections.
            lock = await db.cashmachine_accounts.update_one(
                {
                    "_id": user_id,
                    "status": "active",
                    "security_state": {"$ne": "shared_unfunded"},
                    "password_reset": {"$exists": False},
                    "$or": [
                        {"active_transfer_lock": {"$exists": False}},
                        {"active_transfer_lock": None},
                    ],
                },
                {"$set": {"active_transfer_lock": {
                    "id": transfer_id, "direction": "load", "created_at": utcnow()
                }}},
                session=session,
            )
            if lock.matched_count != 1:
                raise ActiveWalletTransferExists()

        if game in ("juwa", "game-vault", "milky-way", "orion-stars"):
            secured_account = await db.game_accounts.find_one({
                "user_id": user_id, "game": game, "status": "active",
                "security_state": {"$ne": "shared_unfunded"},
                "password_reset": {"$exists": False},
            }, {"_id": 1}, session=session)
            if not secured_account:
                raise ActiveWalletTransferExists()

        owner = await db.users.find_one({"user_id": user_id}, {
            "wallet_balance_cents": 1, "wallet_cash_cents": 1, "wallet_bonus_cents": 1
        }, session=session)
        if not owner or owner.get("wallet_balance_cents", 0) < amount_cents:
            raise InsufficientWalletFunds()
        split = Split.from_user(owner).take(
            amount_cents,
            legacy=(game != "cash-machine")
        )
        transfer.update(split.fields())
        await db.wallet_transfers.insert_one(
            dict(transfer), session=session
        )

        result = await db.users.update_one(
            {
                "user_id": user_id,
                "wallet_balance_cents": {"$gte": amount_cents}
            },
            {"$inc": split.increments(-1)},
            session=session
        )

        if result.matched_count != 1:
            raise InsufficientWalletFunds()

        await db.wallet_transactions.insert_one(
            {
                "id": str(uuid4()),
                "user_id": user_id,
                **split.fields(),
                "direction": "debit",
                "amount_cents": amount_cents,
                "reference": reference,
                "kind": "game_load",
                "note": f"Load to {game}",
                "metadata": {
                    "game": game,
                    "transfer_id": transfer_id
                },
                "created_at": utcnow()
            },
            session=session
        )

        return transfer, True

    try:
        async with await client.start_session() as session:
            return await session.with_transaction(operation)
    except DuplicateKeyError:
        existing = await db.wallet_transfers.find_one(
            {"user_id": user_id, "request_id": request_id},
            {"_id": 0}
        )
        if existing:
            return existing, False

        active = await db.wallet_transfers.find_one(
            {
                "user_id": user_id,
                "game": game,
                "active_lock": True
            },
            {"_id": 0}
        )

        if active:
            raise ActiveWalletTransferExists()

        raise


async def mark_wallet_load_submitting(transfer_id):
    result = await db.wallet_transfers.update_one(
        {"id": transfer_id, "status": "reserved"},
        {"$set": {
            "status": "submitting",
            "provider_started_at": utcnow(),
            "updated_at": utcnow()
        }}
    )
    return result.modified_count == 1


async def update_wallet_load(transfer_id, status, fields=None):
    update = {
        "$set": {
            "status": status,
            "updated_at": utcnow(),
            **(fields or {})
        }
    }

    if status == "succeeded":
        update["$unset"] = {"active_lock": ""}

    result = await db.wallet_transfers.update_one(
        {"id": transfer_id, "status": "submitting"},
        update
    )
    if result.matched_count == 1 and status == "succeeded":
        transfer = await db.wallet_transfers.find_one(
            {"id": transfer_id}, {"_id": 0, "game": 1, "user_id": 1}
        )
        if transfer and transfer.get("game") == "cash-machine":
            await db.cashmachine_accounts.update_one(
                {"_id": transfer["user_id"], "active_transfer_lock.id": transfer_id},
                {"$unset": {"active_transfer_lock": ""}},
            )
    return result


async def refund_wallet_load(transfer_id, reason):
    async def operation(session):
        transfer = await db.wallet_transfers.find_one(
            {
                "id": transfer_id,
                "status": {"$in": ["reserved", "submitting"]}
            },
            {"_id": 0},
            session=session
        )

        if not transfer:
            return False

        claim = await db.wallet_transfers.update_one(
            {
                "id": transfer_id,
                "status": transfer["status"]
            },
            {"$set": {"status": "refunding"}},
            session=session
        )

        if claim.matched_count != 1:
            return False

        user_id = transfer["user_id"]
        amount = transfer["amount_cents"]
        split = Split.restore(transfer)

        result = await db.users.update_one(
            {"user_id": user_id},
            {"$inc": split.increments()},
            session=session
        )

        if result.matched_count != 1:
            raise ValueError("Customer wallet missing")

        await db.wallet_transactions.insert_one(
            {
                "id": str(uuid4()),
                "user_id": user_id,
                **split.fields(),
                "direction": "credit",
                "amount_cents": amount,
                "reference": f"game-load-refund:{transfer_id}",
                "kind": "game_load_refund",
                "note": reason[:250],
                "metadata": {"transfer_id": transfer_id},
                "created_at": utcnow()
            },
            session=session
        )

        if transfer.get("game") == "cash-machine":
            await db.cashmachine_accounts.update_one(
                {"_id": user_id, "active_transfer_lock.id": transfer_id},
                {"$unset": {"active_transfer_lock": ""}},
                session=session,
            )

        await db.wallet_transfers.update_one(
            {"id": transfer_id, "status": "refunding"},
            {
                "$set": {
                    "status": "rejected",
                    "refunded": True,
                    "error": reason[:300],
                    "updated_at": utcnow()
                },
                "$unset": {"active_lock": ""}
            },
            session=session
        )

        return True

    async with await client.start_session() as session:
        return await session.with_transaction(operation)
