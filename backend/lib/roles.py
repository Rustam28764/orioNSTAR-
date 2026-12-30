"""App roles on top of Emergent-managed Clerk. The role list is code; each person's role is data in db.users."""

import os
import secrets
import string
from datetime import datetime, timedelta, timezone

import requests
from fastapi import Depends, HTTPException
from pymongo import ReturnDocument
from starlette.concurrency import run_in_threadpool

from clerk_auth import require_user
from lib.db import db

ROLES = ["admin", "member"]
DEFAULT_ROLE = "member"
PROFILE_TTL = timedelta(minutes=5)  # re-read verified emails/name from Clerk this often
RETIRED_ROLES: dict[str, str] = {}
RANK = {r: len(ROLES) - i for i, r in enumerate(ROLES)}

ENV = "live" if os.environ.get("CLERK_PUBLISHABLE_KEY", "").startswith("pk_live_") else "preview"
IN_ENV = {"env": {"$in": [ENV, None]}}


def effective_role(role) -> str:
    role = RETIRED_ROLES.get(role, role)
    return role if role in ROLES else DEFAULT_ROLE


async def move_retired_roles() -> None:
    for old, new in RETIRED_ROLES.items():
        await db.users.update_many({"role": old}, {"$set": {"role": new}})


def _clerk_user(user_id: str) -> dict:
    r = requests.get(
        f"https://api.clerk.com/v1/users/{user_id}",
        timeout=10,
        headers={"Authorization": f"Bearer {os.environ['CLERK_SECRET_KEY']}", "User-Agent": "emergent-app"},
    )
    r.raise_for_status()
    return r.json()


# Preview-only test admin (Clerk dev instance). Never honoured on Live.
PREVIEW_TEST_ADMINS = {"eliza.admin+clerk_test@example.com"} if ENV == "preview" else set()


def admin_emails() -> set[str]:
    listed = {e.strip().lower() for e in os.environ.get("ADMIN_EMAIL", "").split(",") if e.strip()}
    return listed | PREVIEW_TEST_ADMINS


def _profile(data: dict) -> tuple[str, str, list[str]]:
    emails = data.get("email_addresses") or []
    primary = next((e for e in emails if e.get("id") == data.get("primary_email_address_id")), emails[0] if emails else {})
    email = (primary.get("email_address") or "").lower()
    name = " ".join(p for p in [data.get("first_name"), data.get("last_name")] if p) or (data.get("username") or "").strip() or email.split("@")[0]
    verified = [e["email_address"].lower() for e in emails if (e.get("verification") or {}).get("status") == "verified"]
    return email, name, verified


def role_for(member: dict) -> str:
    """Admin access comes ONLY from the ADMIN_EMAIL list, re-checked on every request."""
    if member.get("status") == "suspended":
        return DEFAULT_ROLE  # a suspended admin loses the dashboard immediately
    return "admin" if set(member.get("verified_emails") or []) & admin_emails() else DEFAULT_ROLE


def _referral_code() -> str:
    return "ELZ" + "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(5))


async def current_member(user: dict = Depends(require_user)) -> dict:
    uid = user["user_id"]
    member = await db.users.find_one({"user_id": uid}, {"_id": 0})
    checked = member.get("profile_checked_at") if member else None
    if checked is not None and checked.tzinfo is None:
        checked = checked.replace(tzinfo=timezone.utc)
    stale = checked is None or datetime.now(timezone.utc) - checked > PROFILE_TTL
    if member is None or not member.get("email") or "verified_emails" not in member or "registered_username" not in member or stale:
        try:
            data = await run_in_threadpool(_clerk_user, uid)
            email, name, verified = _profile(data)
            raw_username = data.get("username")
            registered_username = raw_username.strip() if isinstance(raw_username, str) else ""
        except Exception:
            if member and member.get("email") and "verified_emails" in member:
                # Clerk unreachable: players keep working, but admin access waits for a fresh check.
                return {**member, "role": DEFAULT_ROLE}
            raise HTTPException(status_code=503, detail="Sign-in service is busy, please try again")
        await db.users.update_one(
            {"user_id": uid},
            {
                "$set": {"email": email, "name": name, "registered_username": registered_username, "verified_emails": verified,
                         "profile_checked_at": datetime.now(timezone.utc)},
                "$setOnInsert": {
                    "user_id": uid,
                    "status": "active",
                    "credits": {},
                    "referral_code": _referral_code(),
                    "referred_by": None,
                    "created_at": datetime.now(timezone.utc),
                },
            },
            upsert=True,
        )
        member = await db.users.find_one({"user_id": uid}, {"_id": 0})
    role = role_for(member)
    if member.get("env") != ENV or member.get("role") != role:
        member = await db.users.find_one_and_update(
            {"user_id": uid}, {"$set": {"env": ENV, "role": role}}, projection={"_id": 0}, return_document=ReturnDocument.AFTER
        )
    return {**member, "role": role}


def require_role(*roles: str):
    async def check(member: dict = Depends(current_member)) -> dict:
        if member.get("status") == "suspended" and "admin" in roles:
            raise HTTPException(status_code=403, detail="This account is suspended")
        if member["role"] not in roles:
            raise HTTPException(status_code=403, detail="Not allowed")
        return member

    return check
