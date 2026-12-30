import re, secrets
from pymongo.errors import DuplicateKeyError
from fastapi import HTTPException

def choices(profile):
    username = profile.get("registered_username")
    name = profile.get("name")

    username = username.strip() if isinstance(username,str) else ""
    name = name.strip() if isinstance(name,str) else ""

    raw = username
    if (not re.fullmatch(r"[A-Za-z]+[0-9]*",raw) or len(raw)>9) and name and "@" not in name:
        raw = name.split()[0]

    raw = raw.lower()
    seen = set()
    rng = secrets.SystemRandom()

    if re.fullmatch(r"[a-z]+[0-9]*",raw) and len(raw)<=9:
        minimum = max(1,7-len(raw))
        maximum = min(minimum+1,10-len(raw))

        for width in range(minimum,maximum+1):
            limit = 10**width
            for n in rng.sample(range(limit),min(limit,100)):
                candidate = raw+str(n).zfill(width)
                if candidate not in seen:
                    seen.add(candidate)
                    yield candidate

    for n in rng.sample(range(10000),100):
        candidate = f"player{n:04d}"
        if candidate not in seen:
            seen.add(candidate)
            yield candidate


async def reserve(database,uid,collection=None,vault=None):
    ids = database.common_game_ids
    await ids.create_index("login",unique=True,name="unique_login")
    profile = await database.users.find_one({"user_id":uid,"status":"active"},{"registered_username":1,"name":1})
    if not profile: raise HTTPException(409,"Active profile required")
    async def archived_login(login):
        pattern = re.compile("^"+re.escape(login)+"$",re.I)
        return bool(await database.game_account_store_archive.find_one(
            {"record.username":pattern},{"_id":1}
        ))


    async def encrypted_conflict(login, reuse=False):
        import os
        import importlib

        for game in ("mafia","cashmachine","gameroom","cash_frenzy"):
            module = importlib.import_module("lib."+game+"_accounts")
            checker = module.Vault(os.environ)
            digest = checker.fingerprint("username",login)

            for prefix in ("","legacy_dec22_"):
                key = prefix+game+"_accounts"
                query = {"username_hash":digest}

                if reuse and not prefix:
                    query["_id"] = {"$ne":uid}

                if await database[key].find_one(query,{"_id":1}):
                    return True

        return False


    async def juwa2_conflict(login, reuse=False):
        pattern = re.compile("^"+re.escape(login)+"$",re.I)
        query = {"username":pattern}

        if reuse:
            query["_id"] = {"$ne":str(uid)}

        return bool(await database.juwa2_accounts.find_one(
            query, {"_id":1}
        ))


    async def additional_conflict(login, reuse=False):
        import os
        from lib.firekirin_wallet import (
            derive_account_index_key, canonical_account
        )
        from lib.vegas_sweeps_accounts import Accounts

        fk_secret = os.getenv("FIREKIRIN_CREDENTIAL_ENCRYPTION_KEY")
        vs_secret = os.getenv("VEGAS_SWEEPS_CREDENTIAL_ENCRYPTION_KEY")

        if not fk_secret or not vs_secret:
            raise HTTPException(
                503,
                "Game registration temporarily unavailable."
            )

        try:
            fk_key = derive_account_index_key(fk_secret)
        except Exception:
            raise HTTPException(
                503,
                "Game registration temporarily unavailable."
            ) from None

        fk_query = {
            "canonical":{
                "$in":[login.lower(),canonical_account(login,fk_key)]
            }
        }

        if reuse:
            fk_query["_id"] = {"$ne":uid}

        if await database.firekirin_accounts.find_one(
            fk_query,{"_id":1}
        ):
            return True

        try:
            vegas = Accounts(
                database.vegas_sweeps_accounts,
                vs_secret,
                None
            )
        except Exception:
            raise HTTPException(
                503,
                "Game registration temporarily unavailable."
            ) from None

        vs_query = {
            "username_hash":vegas._hash("username",login)
        }

        if reuse:
            vs_query["_id"] = {"$ne":uid}

        if await database.vegas_sweeps_accounts.find_one(
            vs_query,{"_id":1}
        ):
            return True

        return False

    async def conflict(login):
        if await additional_conflict(login):
            return True
        if await juwa2_conflict(login):
            return True
        if await encrypted_conflict(login):
            return True
        if await archived_login(login):
            return True
        if await database.game_accounts.find_one({"username":re.compile("^"+re.escape(login)+"$",re.I)},{"_id":1}):
            return True
        if collection is not None:
            signature = vault.fingerprint("username",login)
            for key in (collection.name,"legacy_dec22_"+collection.name):
                if await database[key].find_one({"username_hash":signature},{"_id":1}):
                    return True
        return False
    async def reuse(row):
        login = row["login"]
        if await additional_conflict(login,reuse=True):
            raise HTTPException(409,"Additional Game ID conflict")
        if await juwa2_conflict(login,reuse=True):
            raise HTTPException(409,"Juwa 2 Game ID conflict")
        if await encrypted_conflict(login, reuse=True):
            raise HTTPException(409,"Encrypted Game ID conflict")
        if await archived_login(login):
            raise HTTPException(409,"Archived Game ID conflict")
        if not re.fullmatch("[a-z][a-z0-9]{0,8}[0-9]",login):
            raise HTTPException(409,"Stored ID needs review")
        # Other games may already own this login for the same player.
        if await database.game_accounts.find_one({"username":re.compile("^"+re.escape(login)+"$",re.I),"user_id":{"$ne":uid}},{"_id":1}):
            raise HTTPException(409,"Game ID conflict")
        if collection is not None:
            signature = vault.fingerprint("username",login)
            for key in (collection.name,"legacy_dec22_"+collection.name):
                query = {"username_hash":signature}
                if key == collection.name:
                    query["_id"] = {"$ne":uid}
                if await database[key].find_one(query,{"_id":1}):
                    raise HTTPException(409,"Game ID conflict")
        return login
    row = await ids.find_one({"_id":uid})
    if row: return await reuse(row)
    for login in choices(profile):
        if await conflict(login): continue
        try:
            await ids.insert_one({"_id":uid,"login":login})
            return login
        except DuplicateKeyError:
            row = await ids.find_one({"_id":uid})
            if row: return await reuse(row)
    raise HTTPException(409,"Game ID unavailable; contact support")
