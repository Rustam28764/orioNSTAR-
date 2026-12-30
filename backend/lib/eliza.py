import uuid
from datetime import datetime, timezone
from typing import Annotated, Literal, Optional

from pydantic import AfterValidator, BaseModel, Field, field_validator

GAMES = {
    "mafia": "Mafia",
    "juwa": "Juwa",
    "game-vault": "Game Vault",
    "cash-machine": "Cash Machine",
    "fire-kirin": "Fire Kirin",
    "ultra-panda": "Ultra Panda",
    "cash-frenzy": "Cash Frenzy",
    "milky-way": "Milky Way",
    "orion-stars": "Orion Stars",
}
PAYMENT_METHODS = {
    "cashapp": "Cash App",
    "chime": "Chime",
    "venmo": "Venmo",
    "google-pay": "Google Pay",
    "apple-pay": "Apple Pay",
}

# Automatic deposits through USPay: our method id -> (provider method id, label).
# Chime and Venmo intentionally remain manual payment methods.
INSTANT_METHODS = {
    "cashapp": ("ecashapp", "Cash App"),
    "apple-pay": ("applepay", "Apple Pay"),
    "google-pay": ("googlepay", "Google Pay"),
}
MANUAL_DEPOSIT_AMOUNTS = (5, 10, 15, 20, 25, 30, 35, 40, 50, 60, 100, 125, 150, 200, 300, 500)

Game = Literal["juwa", "game-vault", "cash-machine", "fire-kirin", "ultra-panda", "cash-frenzy", "milky-way", "orion-stars"]
Method = Literal["cashapp", "chime", "venmo", "google-pay", "apple-pay"]
WithdrawalMethod = Literal["chime", "venmo"]
ReviewStatus = Literal["pending", "approved", "rejected"]
DepositMethod = Literal["cashapp", "chime", "venmo", "google-pay", "apple-pay", "paypal"]
InstantMethod = Literal["cashapp", "google-pay", "apple-pay"]
DepositStatus = Literal["pending", "approved", "rejected", "expired"]


def _utc(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


UTCDateTime = Annotated[datetime, AfterValidator(_utc)]
Money = Annotated[float, Field(gt=0, le=100000)]


def new_id() -> str:
    return str(uuid.uuid4())


def now() -> datetime:
    return datetime.now(timezone.utc)


class Member(BaseModel):
    user_id: str
    email: str = ""
    name: str = ""
    role: str
    status: Literal["active", "suspended"] = "active"
    referral_code: str = ""
    referred_by: Optional[str] = None
    credits: dict[str, float] = {}
    wallet_balance_cents: int = Field(default=0, ge=0)
    phone_number: str = ""
    phone_verified: bool = False
    created_at: Optional[UTCDateTime] = None


class ReferralApply(BaseModel):
    code: str = Field(min_length=3, max_length=20)


class DepositCreate(BaseModel):
    method: Method
    game: Game | None = None
    amount: Money
    reference: str = Field(min_length=1, max_length=120)


class Deposit(BaseModel):
    id: str = Field(default_factory=new_id)
    user_id: str
    user_email: str = ""
    method: DepositMethod
    game: Game | None = None
    amount: float  # full amount credited to the player
    reference: str
    status: DepositStatus = "pending"
    admin_note: str = ""
    created_at: UTCDateTime = Field(default_factory=now)
    reviewed_at: Optional[UTCDateTime] = None
    # BytePayout instant deposits
    source: Literal["manual", "bytepayout", "uspay"] = "manual"
    provider_id: Optional[str] = None
    checkout_url: str = ""
    pay_tag: str = ""
    pay_tag_email: str = ""
    fee_amount: float = 0  # BytePayout processing fee, recorded separately
    first_deposit_bonus: float = 0
    juwa_recharge_status: Optional[str] = None
    juwa_recharge_amount: Optional[float] = None
    juwa_order_id: Optional[str] = None
    juwa_transaction_id: Optional[str] = None
    gamevault_recharge_status: Optional[str] = None
    gamevault_recharge_amount: Optional[float] = None
    gamevault_order_id: Optional[str] = None
    gamevault_provider_order_id: Optional[str] = None
    gamevault_transaction_id: Optional[str] = None
    gamevault_error: Optional[str] = None
    expires_at: Optional[UTCDateTime] = None
    has_payment_proof: bool = False


class InstantDepositCreate(BaseModel):
    method: InstantMethod
    game: Game | None = None
    amount: Money


class WithdrawalCreate(BaseModel, extra="forbid"):
    game: Literal["juwa", "game-vault"]
    amount: Money
    request_id: uuid.UUID


class Withdrawal(BaseModel):
    id: str = Field(default_factory=new_id)
    user_id: str
    user_email: str = ""
    method: Method | Literal["main-wallet"]
    game: Game | Literal["main-wallet"]
    amount: float
    payout_handle: str = ""
    status: ReviewStatus = "pending"
    admin_note: str = ""
    created_at: UTCDateTime = Field(default_factory=now)
    reviewed_at: Optional[UTCDateTime] = None
    juwa_state: Optional[str] = None
    juwa_transaction_id: Optional[str] = None
    juwa_wdw_order_id: Optional[str] = None
    gamevault_state: Optional[str] = None
    gamevault_order_id: Optional[str] = None
    gamevault_transaction_id: Optional[str] = None
    gamevault_wdw_order_id: Optional[str] = None
    gamevault_error: Optional[str] = None
    payout_status: str = "pending"
    payout_note: str = ""
    payout_paid_at: Optional[UTCDateTime] = None
    payout_paid_by: Optional[str] = None



class ReviewIn(BaseModel):
    note: str = Field("", max_length=300)


class CreditAdjust(BaseModel):
    game: Game
    amount: Money
    direction: Literal["add", "deduct"]
    note: str = Field("", max_length=300)


class CreditTxn(BaseModel):
    id: str = Field(default_factory=new_id)
    user_id: str
    user_email: str = ""
    game: Game
    amount: float
    kind: Literal["deposit", "withdrawal", "manual_add", "manual_deduct", "referral_bonus", "first_deposit_bonus"]
    note: str = ""
    admin_id: Optional[str] = None
    ref: Optional[str] = None  # idempotency key, e.g. "deposit:<id>"
    created_at: UTCDateTime = Field(default_factory=now)


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


class Message(BaseModel):
    id: str = Field(default_factory=new_id)
    user_id: str
    sender: Literal["player", "admin"]
    body: str
    read_by_admin: bool = False
    created_at: UTCDateTime = Field(default_factory=now)


class Thread(BaseModel):
    user_id: str
    user_email: str
    user_name: str
    last_body: str
    last_at: UTCDateTime
    unread: int


class Settings(BaseModel):
    telegram_url: str = Field("", max_length=200)
    whatsapp_number: str = Field("", max_length=30)
    cashapp_tag: str = Field("", max_length=80)
    chime_tag: str = Field("", max_length=80)
    venmo_handle: str = Field("", max_length=80)
    google_pay_id: str = Field("", max_length=80)
    apple_pay_id: str = Field("", max_length=80)
    referral_bonus: float = Field(5, ge=0, le=1000)
    min_deposit: float = Field(10, ge=0, le=10000)
    min_withdrawal: float = Field(20, ge=0, le=10000)

    @field_validator("telegram_url")
    @classmethod
    def _safe_link(cls, v: str) -> str:
        v = v.strip()
        if v and not v.lower().startswith(("https://", "http://")):
            raise ValueError("Telegram link must start with https:// (e.g. https://t.me/yourname)")
        return v


class Option(BaseModel):
    id: str
    label: str
    handle: str = ""


class InstantOption(BaseModel):
    id: str
    label: str
    amounts: list[float]


class BytePayoutStatus(BaseModel):
    configured: bool
    mode: str
    balance: Optional[float] = None
    methods: list[InstantOption] = []
    error: str = ""


class USPayStatus(BaseModel):
    configured: bool
    balance: Optional[float] = None
    methods: list[InstantOption] = []
    webhook_configured: bool = False
    error: str = ""


class PublicConfig(BaseModel):
    games: list[Option]
    payment_methods: list[Option]
    instant_methods: list[InstantOption] = []
    telegram_url: str
    whatsapp_url: str
    referral_bonus: float
    min_deposit: float
    min_withdrawal: float


class FlowPoint(BaseModel):
    date: str
    money_in: float
    money_out: float


class MethodFlow(BaseModel):
    method: str
    money_in: float
    money_out: float


class Stats(BaseModel):
    total_members: int
    active_members: int
    deposits_total: float
    withdrawals_total: float
    revenue: float
    pending_deposits: int
    pending_withdrawals: int
    unread_messages: int
    referral_bonuses_total: float
    fees_total: float = 0
    flow: list[FlowPoint]
    by_method: list[MethodFlow]


class PlayerUpdate(BaseModel):
    status: Literal["active", "suspended"]


class PlayerDetail(BaseModel):
    member: Member
    deposits: list[Deposit]
    withdrawals: list[Withdrawal]
    credit_txns: list[CreditTxn]


class Referral(BaseModel):
    id: str = Field(default_factory=new_id)
    referrer_id: str
    referrer_email: str = ""
    referred_id: str
    referred_email: str = ""
    rewarded: bool = False
    bonus: float = 0
    created_at: UTCDateTime = Field(default_factory=now)


class UsersPage(BaseModel):
    roles: list[str]
    users: list[Member]


class RoleIn(BaseModel):
    role: str

class MafiaStatus(BaseModel):
    password_change_required: bool = False
    can_create: bool = False
    status: Literal["not_created", "creating", "unknown", "active"]
    username: str | None = None


class MafiaCredentials(BaseModel):
    player_number: str = Field(repr=False)
    username: str
    password: str = Field(repr=False)


class MafiaBalance(BaseModel):
    balance: int
    is_game: bool

class MafiaTransferRequest(BaseModel):
    model_config = {"extra": "forbid"}
    amount: str = Field(pattern=r"^(0|[1-9][0-9]{0,7})(\.[0-9]{1,2})?$")
    request_id: uuid.UUID


class MafiaTransferView(BaseModel):
    request_id: str
    id: str
    direction: Literal["load", "redeem"]
    amount_cents: int
    cash_cents: int
    bonus_cents: int
    status: str
    created_at: datetime
    updated_at: datetime


class MafiaWallet(BaseModel):
    cash_cents: int
    bonus_cents: int
    unclassified_cents: int
    eligible_cents: int
    cents_per_credit: int
    can_load: bool
    can_redeem: bool
    pending_id: str | None = None
