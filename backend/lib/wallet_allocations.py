"""Wallet components in integer cents. Never assume an opening balance was cash."""
from dataclasses import dataclass


class AllocationError(ValueError):
    pass


@dataclass(frozen=True)
class Split:
    cash: int = 0
    bonus: int = 0
    unknown: int = 0

    def __post_init__(self):
        if any(type(n) is not int or n < 0 for n in (self.cash, self.bonus, self.unknown)):
            raise AllocationError("Invalid wallet breakdown")

    @property
    def total(self):
        return self.cash + self.bonus + self.unknown

    def fields(self):
        return dict(cash_cents=self.cash, bonus_cents=self.bonus, unclassified_cents=self.unknown)

    def increments(self, sign=1):
        return {"wallet_balance_cents": sign * self.total,
                "wallet_cash_cents": sign * self.cash, "wallet_bonus_cents": sign * self.bonus}

    @classmethod
    def from_user(cls, user):
        cash = user.get("wallet_cash_cents", 0)
        bonus = user.get("wallet_bonus_cents", 0)
        return cls(cash, bonus, user.get("wallet_balance_cents", 0) - cash - bonus)

    @classmethod
    def restore(cls, row):
        amount = row["amount_cents"]
        split = cls(row.get("cash_cents", 0), row.get("bonus_cents", 0),
                    row.get("unclassified_cents", amount))
        if split.total != amount:
            raise AllocationError("Transfer allocation mismatch")
        return split

    def take(self, amount, *, allow_bonus=False, legacy=False):
        if type(amount) is not int or not 0 < amount <= self.total:
            raise AllocationError("Insufficient funds")
        if self.unknown and not legacy:
            raise AllocationError("Wallet breakdown needs review")
        # Existing games retain their full spending capacity. Debit known cash
        # first so ambiguous or restricted funds cannot become eligible cash.
        cash = min(amount, self.cash)
        bonus = min(amount - cash, self.bonus) if legacy or allow_bonus else 0
        rest = amount - cash - bonus
        if rest and not legacy:
            raise AllocationError("Insufficient eligible funds")
        return Split(cash, bonus, rest)


def classify_credit(kind, amount):
    if kind in ("deposit", "cash_machine_redeem", "game_redeem"):
        return Split(cash=amount)
    if kind in ("first_deposit_bonus", "referral_bonus"):
        return Split(bonus=amount)
    return Split(unknown=amount)


def reconstruct(entries, expected):
    """Offline verification only. Do not apply an ambiguous migration."""
    cash = bonus = 0
    seen = set()
    for item in entries:
        ref = item["reference"]
        if not ref or ref in seen or item["direction"] not in ("credit", "debit"):
            raise AllocationError("Ambiguous ledger")
        seen.add(ref)
        part = (Split.restore(item) if "cash_cents" in item else
                classify_credit(item["kind"], item["amount_cents"]))
        if part.unknown:
            raise AllocationError("Unclassified ledger entry")
        sign = 1 if item["direction"] == "credit" else -1
        cash += sign * part.cash
        bonus += sign * part.bonus
        Split(cash, bonus)
    result = Split(cash, bonus)
    if result.total != expected:
        raise AllocationError("Ledger does not match wallet")
    return result
