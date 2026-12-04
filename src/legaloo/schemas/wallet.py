"""Coins, border shop and profile (PROMPT-backend.md parts 4 and 6). camelCase."""

from datetime import datetime
from typing import Any

from pydantic import Field

from .base import CamelModel


class CoinReward(CamelModel):
    """Added to every response that can earn stars. Optional for older apps."""

    coins_earned: int = 0
    coin_multiplier: float = 1.0
    coins_balance: int | None = None


class Wallet(CamelModel):
    coins: int
    owned_borders: list[str]
    equipped_border: str | None
    bio: str
    weekly_streak: int  # streak days since Monday (WIB), max 5
    coin_multiplier: float  # applied to coins earned today


class StoreBorder(CamelModel):
    id: str
    name: str
    price: int
    tier: str  # SIMPLE | GRADIENT | PATTERN
    style: dict[str, Any]
    owned: bool


class ProfileUpdate(CamelModel):
    """All optional. `clearBorder: true` takes the border off."""

    bio: str | None = None
    equipped_border: str | None = None
    clear_border: bool = False


class BioImport(CamelModel):
    bio: str


# ----------------------------------------------------------------------- admin


class AdminBorder(CamelModel):
    id: str
    name: str
    price: int
    tier: str
    style: dict[str, Any]
    active: bool
    sort: int


class AdminBorderUpdate(CamelModel):
    name: str | None = None
    price: int | None = Field(default=None)
    active: bool | None = None
    sort: int | None = None


class LedgerEntry(CamelModel):
    id: int
    delta: int
    reason: str  # STARS | BUY_BORDER | MIGRATION
    source: str | None
    multiplier: float | None
    created_at: datetime


class AdminUserCoins(CamelModel):
    user_id: str
    name: str
    email: str
    coins: int
    owned_borders: list[str]
    equipped_border: str | None
    bio: str
    ledger: list[LedgerEntry]
