"""Coins, the border shop and the profile bio (docs/gamification.md, "Coins").

The server is the source of truth for coins; the app only animates the numbers
it gets back. Coins are paid only for stars above the best already paid for a
source (star_payouts), inside the same transaction that stores the stars, so a
retried or re-synced result is paid once. Rules: game_rules.coins_for.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from ..core.errors import (
    MSG_BIO_TOO_LONG,
    MSG_BORDER_NOT_FOUND,
    MSG_BORDER_NOT_OWNED,
    MSG_BORDER_OWNED,
    AppError,
    msg_coins_short,
)
from ..db import session
from ..repositories import progress_repository, user_repository, wallet_repository
from ..repositories.user_repository import UserRow
from ..schemas.wallet import (
    AdminBorder,
    AdminBorderUpdate,
    AdminUserCoins,
    CoinReward,
    LedgerEntry,
    ProfileUpdate,
    StoreBorder,
    Wallet,
)
from . import game_rules

MAX_BIO = 120


def level_source(course_id: int, level_position: int) -> str:
    # Course id included: level positions repeat in every course.
    return f"level:{course_id}:{level_position}"


def judge_source(case_id: int) -> str:
    return f"judge:{case_id}"


async def _multiplier(s: AsyncSession, user_id: str) -> tuple[int, float]:
    streak, weekday = await progress_repository.streak_and_weekday(s, user_id)
    weekly = game_rules.weekly_streak(streak, weekday)
    return weekly, game_rules.coin_multiplier(weekly)


async def pay_stars(
    s: AsyncSession, user: UserRow, source: str, previous_best: int, new_best: int
) -> CoinReward:
    """Pay the stars of `source` above what was already paid.

    Call inside the transaction that stored the stars, after the play's minutes
    were logged (today's play counts toward the weekly streak). Locks the wallet
    first, so read `previous_best` after calling lock_wallet() if it matters.
    """
    await wallet_repository.lock(s, user.id)
    weekly, mult = await _multiplier(s, user.id)
    paid = await wallet_repository.paid_stars(s, user.id, source)
    baseline = max(previous_best, paid)
    if new_best <= baseline:
        balance = (await wallet_repository.get(user.id, s)).coins
        return CoinReward(coins_earned=0, coin_multiplier=mult, coins_balance=balance)
    coins = game_rules.coins_for(baseline, new_best, weekly)
    balance = await wallet_repository.record_payout(
        s, user.id, source, new_best, coins, mult
    )
    return CoinReward(coins_earned=coins, coin_multiplier=mult, coins_balance=balance)


async def lock_wallet(s: AsyncSession, user: UserRow) -> None:
    """Take the wallet lock at the start of a star-earning transaction, so the
    previous best read after it can't change under a parallel request."""
    await wallet_repository.lock(s, user.id)


async def balance(user: UserRow) -> int:
    async with session.transaction() as s:
        await wallet_repository.ensure(s, user.id)
        return (await wallet_repository.get(user.id, s)).coins


async def _wallet(s: AsyncSession, user: UserRow) -> Wallet:
    w = await wallet_repository.get(user.id, s)
    weekly, mult = await _multiplier(s, user.id)
    return Wallet(
        coins=w.coins,
        owned_borders=w.owned_borders,
        equipped_border=w.equipped_border,
        bio=w.bio,
        weekly_streak=weekly,
        coin_multiplier=mult,
    )


async def get_wallet(user: UserRow) -> Wallet:
    async with session.transaction() as s:
        await wallet_repository.ensure(s, user.id)
        return await _wallet(s, user)


async def list_borders(user: UserRow) -> list[StoreBorder]:
    async with session.transaction() as s:
        await wallet_repository.ensure(s, user.id)
        owned = set((await wallet_repository.get(user.id, s)).owned_borders)
        borders = await wallet_repository.list_borders(True, s)
    return [
        StoreBorder(
            id=b.id,
            name=b.name,
            price=b.price,
            tier=b.tier,
            style=b.style,
            owned=b.id in owned,
        )
        for b in borders
    ]


async def buy_border(user: UserRow, border_id: str) -> Wallet:
    async with session.transaction() as s:
        wallet = await wallet_repository.lock(s, user.id)
        border = await wallet_repository.get_border(s, border_id)
        if border is None or not border.active:
            raise AppError(404, MSG_BORDER_NOT_FOUND, "border")
        if await wallet_repository.owns(s, user.id, border_id):
            raise AppError(409, MSG_BORDER_OWNED, "owned")
        if wallet.coins < border.price:
            raise AppError(409, msg_coins_short(border.price - wallet.coins), "coins")
        await wallet_repository.buy(s, user.id, border)
        return await _wallet(s, user)


def _bio(value: str) -> str:
    bio = value.strip()
    if len(bio) > MAX_BIO:
        raise AppError(422, MSG_BIO_TOO_LONG, "bio")
    return bio


async def update_profile(user: UserRow, req: ProfileUpdate) -> Wallet:
    values: dict[str, object] = {}
    if req.bio is not None:
        values["bio"] = _bio(req.bio)
    async with session.transaction() as s:
        await wallet_repository.lock(s, user.id)
        if req.clear_border:
            values["equipped_border"] = None
        elif req.equipped_border is not None:
            if not await wallet_repository.owns(s, user.id, req.equipped_border):
                raise AppError(403, MSG_BORDER_NOT_OWNED, "equippedBorder")
            values["equipped_border"] = req.equipped_border
        await wallet_repository.update_profile(s, user.id, values)
        return await _wallet(s, user)


async def import_bio(user: UserRow, bio: str) -> Wallet:
    """One-off move of the bio kept on the phone: only while the server's is empty."""
    text = _bio(bio)
    async with session.transaction() as s:
        wallet = await wallet_repository.lock(s, user.id)
        if not wallet.bio and text:
            await wallet_repository.update_profile(s, user.id, {"bio": text})
        return await _wallet(s, user)


# ----------------------------------------------------------------------- admin


def _admin_border(b: wallet_repository.BorderRow) -> AdminBorder:
    return AdminBorder(
        id=b.id,
        name=b.name,
        price=b.price,
        tier=b.tier,
        style=b.style,
        active=b.active,
        sort=b.sort,
    )


async def admin_list_borders() -> list[AdminBorder]:
    return [_admin_border(b) for b in await wallet_repository.list_borders(False)]


async def admin_update_border(border_id: str, req: AdminBorderUpdate) -> AdminBorder:
    values: dict[str, object] = {}
    if req.name is not None:
        name = req.name.strip()
        if not name or len(name) > 40:
            raise AppError(422, "Nama bingkai wajib diisi (maks. 40 karakter)", "name")
        values["name"] = name
    if req.price is not None:
        if not 1 <= req.price <= 100_000:
            raise AppError(422, "Harga harus 1-100000 koin", "price")
        values["price"] = req.price
    if req.active is not None:
        values["active"] = req.active
    if req.sort is not None:
        values["sort"] = req.sort
    b = await wallet_repository.update_border(border_id, values)
    if b is None:
        raise AppError(404, MSG_BORDER_NOT_FOUND, "border")
    return _admin_border(b)


async def admin_user_coins(email: str) -> AdminUserCoins:
    u = await user_repository.get_by_email(email.strip())
    if u is None:
        raise AppError(404, "Akun tidak ditemukan", "email")
    async with session.transaction() as s:
        await wallet_repository.ensure(s, u.id)
        w = await wallet_repository.get(u.id, s)
    rows = await wallet_repository.ledger(u.id)
    return AdminUserCoins(
        user_id=u.id,
        name=u.name,
        email=u.email,
        coins=w.coins,
        owned_borders=w.owned_borders,
        equipped_border=w.equipped_border,
        bio=w.bio,
        ledger=[
            LedgerEntry(
                id=r.id,
                delta=r.delta,
                reason=r.reason,
                source=r.source,
                multiplier=r.multiplier,
                created_at=r.created_at,
            )
            for r in rows
        ],
    )
