"""Coins, the border shop and the profile bio (migration 0005).

Every coin change goes through a transaction that first locks the user's
user_wallet row (lock()), so parallel requests of one user (two purchases, a
completion and a sync) are serialized and the balance can't go wrong.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import session as db
from ..db.models import (
    BorderCatalog,
    CoinLedger,
    StarPayout,
    UserBorder,
    UserWallet,
)
from ..services.game_rules import COINS_PER_STAR


@dataclass(frozen=True)
class WalletRow:
    coins: int
    equipped_border: str | None
    bio: str
    owned_borders: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class BorderRow:
    id: str
    name: str
    price: int
    tier: str
    style: dict[str, Any]
    active: bool
    sort: int


@dataclass(frozen=True)
class LedgerRow:
    id: int
    delta: int
    reason: str
    source: str | None
    multiplier: float | None
    created_at: datetime


def _border(b: BorderCatalog) -> BorderRow:
    return BorderRow(b.id, b.name, b.price, b.tier, b.style, b.active, b.sort)


# One-off payout of the stars earned before coins existed (PROMPT-backend.md
# part 6): every star source's current best goes into star_payouts, and the coins
# are 10 per star without a multiplier. Runs only when the wallet row is new.
_MIGRATE_SQL = text("""
insert into star_payouts (user_id, source, paid_stars)
select user_id, 'level:' || course_id || ':' || level_position, stars
from level_completions where user_id = cast(:user_id as uuid) and stars > 0
union all
select user_id, 'judge:' || case_id, best_stars
from judge_attempts where user_id = cast(:user_id as uuid) and best_stars > 0
on conflict (user_id, source) do update
  set paid_stars = greatest(star_payouts.paid_stars, excluded.paid_stars)
returning paid_stars
""")


async def ensure(s: AsyncSession, user_id: str) -> None:
    """Create the user's wallet if it doesn't exist yet (and pay out old stars).

    Two first requests at once: the second waits on the primary key until the
    first commits, then finds the row and does nothing.
    """
    uid = uuid.UUID(user_id)
    created = await s.scalar(
        insert(UserWallet)
        .values(user_id=uid)
        .on_conflict_do_nothing(index_elements=["user_id"])
        .returning(UserWallet.user_id)
    )
    if created is None:
        return
    stars = sum((await s.scalars(_MIGRATE_SQL, {"user_id": user_id})).all())
    coins = stars * COINS_PER_STAR
    if coins > 0:
        await s.execute(
            update(UserWallet).where(UserWallet.user_id == uid).values(coins=coins)
        )
        s.add(CoinLedger(user_id=uid, delta=coins, reason="MIGRATION", source=None))
        await s.flush()


async def lock(s: AsyncSession, user_id: str) -> WalletRow:
    """Create if needed, then lock the wallet row until the transaction ends."""
    await ensure(s, user_id)
    w = (
        await s.execute(
            select(UserWallet.coins, UserWallet.equipped_border, UserWallet.bio)
            .where(UserWallet.user_id == uuid.UUID(user_id))
            .with_for_update()
        )
    ).one()
    return WalletRow(w.coins, w.equipped_border, w.bio)


async def get(user_id: str, session: AsyncSession | None = None) -> WalletRow:
    """The wallet with the owned border ids (in purchase order). Call after
    ensure()/lock() in the same transaction, or for a user who has a wallet."""
    uid = uuid.UUID(user_id)
    async with db.use(session) as s:
        w = (
            await s.execute(
                select(
                    UserWallet.coins, UserWallet.equipped_border, UserWallet.bio
                ).where(UserWallet.user_id == uid)
            )
        ).one()
        owned = (
            await s.scalars(
                select(UserBorder.border_id)
                .where(UserBorder.user_id == uid)
                .order_by(UserBorder.bought_at, UserBorder.border_id)
            )
        ).all()
    return WalletRow(w.coins, w.equipped_border, w.bio, list(owned))


async def paid_stars(s: AsyncSession, user_id: str, source: str) -> int:
    paid = await s.scalar(
        select(StarPayout.paid_stars).where(
            StarPayout.user_id == uuid.UUID(user_id), StarPayout.source == source
        )
    )
    return int(paid or 0)


async def record_payout(
    s: AsyncSession,
    user_id: str,
    source: str,
    new_best: int,
    coins: int,
    multiplier: float,
) -> int:
    """Mark `new_best` stars of `source` as paid and add `coins`. Returns the
    balance. Call with the wallet locked."""
    uid = uuid.UUID(user_id)
    stmt = insert(StarPayout).values(user_id=uid, source=source, paid_stars=new_best)
    await s.execute(
        stmt.on_conflict_do_update(
            index_elements=["user_id", "source"],
            set_={
                "paid_stars": func.greatest(
                    StarPayout.paid_stars, stmt.excluded.paid_stars
                ),
                "updated_at": func.now(),
            },
        )
    )
    balance = await s.scalar(
        update(UserWallet)
        .where(UserWallet.user_id == uid)
        .values(coins=UserWallet.coins + coins, updated_at=func.now())
        .returning(UserWallet.coins)
    )
    if coins:
        s.add(
            CoinLedger(
                user_id=uid,
                delta=coins,
                reason="STARS",
                source=source,
                multiplier=multiplier,
            )
        )
        await s.flush()
    return int(balance or 0)


# ------------------------------------------------------------------------ shop


async def list_borders(
    active_only: bool = True, session: AsyncSession | None = None
) -> list[BorderRow]:
    stmt = select(BorderCatalog).order_by(
        BorderCatalog.sort, BorderCatalog.price, BorderCatalog.id
    )
    if active_only:
        stmt = stmt.where(BorderCatalog.active)
    async with db.use(session) as s:
        return [_border(b) for b in (await s.scalars(stmt)).all()]


async def get_border(s: AsyncSession, border_id: str) -> BorderRow | None:
    b = await s.get(BorderCatalog, border_id)
    return _border(b) if b is not None else None


async def owns(s: AsyncSession, user_id: str, border_id: str) -> bool:
    found = await s.scalar(
        select(UserBorder.border_id).where(
            UserBorder.user_id == uuid.UUID(user_id), UserBorder.border_id == border_id
        )
    )
    return found is not None


async def buy(s: AsyncSession, user_id: str, border: BorderRow) -> None:
    """Spend the coins and own the border. Call with the wallet locked and the
    balance checked; the coins >= 0 check constraint is the backstop."""
    uid = uuid.UUID(user_id)
    await s.execute(
        update(UserWallet)
        .where(UserWallet.user_id == uid)
        .values(coins=UserWallet.coins - border.price, updated_at=func.now())
    )
    s.add(UserBorder(user_id=uid, border_id=border.id, price_paid=border.price))
    s.add(
        CoinLedger(
            user_id=uid,
            delta=-border.price,
            reason="BUY_BORDER",
            source=f"border:{border.id}",
        )
    )
    await s.flush()


async def update_profile(s: AsyncSession, user_id: str, values: dict[str, Any]) -> None:
    """values: any of bio, equipped_border (None takes the border off)."""
    if values:
        await s.execute(
            update(UserWallet)
            .where(UserWallet.user_id == uuid.UUID(user_id))
            .values(**values, updated_at=func.now())
        )


# ----------------------------------------------------------------------- admin


async def update_border(border_id: str, values: dict[str, Any]) -> BorderRow | None:
    async with db.transaction() as s:
        b = await s.get(BorderCatalog, border_id, with_for_update=True)
        if b is None:
            return None
        for k, v in values.items():
            setattr(b, k, v)
        await s.flush()
        return _border(b)


async def ledger(user_id: str, limit: int = 200) -> list[LedgerRow]:
    async with db.use(None) as s:
        rows = (
            await s.scalars(
                select(CoinLedger)
                .where(CoinLedger.user_id == uuid.UUID(user_id))
                .order_by(CoinLedger.created_at.desc(), CoinLedger.id.desc())
                .limit(limit)
            )
        ).all()
    return [
        LedgerRow(
            r.id,
            r.delta,
            r.reason,
            r.source,
            float(r.multiplier) if r.multiplier is not None else None,
            r.created_at,
        )
        for r in rows
    ]
