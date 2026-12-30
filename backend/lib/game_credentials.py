"""Shared new-account username and independent password generation."""
import re
import secrets
import string
import unicodedata


def profile_username(profile_name, *, preserve_case=False, fallback=False):
    if not isinstance(profile_name, str):
        raise ValueError("Profile first name required")
    name = profile_name.strip().split(maxsplit=1)
    token = name[0] if name else ""
    if "@" in token:
        if not fallback:
            raise ValueError("Profile first name required")
        token = ""
    prefix = re.sub("[^A-Za-z]", "", unicodedata.normalize("NFKD", token))
    if not prefix:
        if not fallback:
            raise ValueError("Profile first name requires supported letters")
        prefix = "player"
    prefix = prefix[:6]
    if not preserve_case:
        prefix = prefix.lower()
    digits = 10 - len(prefix)
    return prefix + str(secrets.randbelow(10 ** digits)).zfill(digits)


def random_username(game):
    """Generate a new provider login independent of member profile names."""
    prefixes = {
        "juwa": "ju",
        "game-vault": "gv",
        "gameroom": "gr",
        "mafia": "mf",
        "cash-machine": "cm",
        "fire-kirin": "fk",
        "vegas-sweeps": "vs",
        "milky-way": "mw",
        "orion-stars": "os",
    }
    prefix = prefixes.get(game)
    if prefix is None:
        raise ValueError("Unsupported login generator")
    # Same 10-character letters/digits shape as the existing profile generator.
    return prefix + str(secrets.randbelow(100_000_000)).zfill(8)


def readable_password(length, mixed_case=True, special_count=0, both_symbols=False):
    """Generate grouped, independent random letters, then digits, then symbols."""
    lower = "abcdefghjkmnpqrstuvwxyz"
    upper = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    digits = "23456789"
    letters = lower + upper if mixed_case else lower
    available = length - special_count
    min_digits, max_digits = (2, 3) if available <= 12 else (3, 5)
    while True:
        digit_count = min_digits + secrets.randbelow(max_digits - min_digits + 1)
        first = "".join(secrets.choice(letters) for _ in range(available - digit_count))
        if mixed_case and (not any(c.isupper() for c in first) or not any(c.islower() for c in first)):
            continue
        number = "".join(secrets.choice(digits) for _ in range(digit_count))
        if both_symbols:
            special = secrets.choice(("*$", "$*"))
        else:
            special = "".join(secrets.choice("*$") for _ in range(special_count))
        return first + number + special


def generated_password(game, username=""):
    while True:
        if game == "game-vault":
            value = "".join(secrets.choice(string.digits) for _ in range(8))
        elif game == "cash-machine":
            value = readable_password(14, mixed_case=False)
        elif game in ("fire-kirin", "milky-way", "orion-stars"):
            value = readable_password(10, mixed_case=False)
        elif game == "juwa":
            value = readable_password(14)
        elif game == "mafia":
            value = readable_password(16)
        elif game == "gameroom":
            value = readable_password(12, special_count=1)
        else:
            raise ValueError("Unsupported password generator")
        if value.casefold() != username.casefold():
            return value
