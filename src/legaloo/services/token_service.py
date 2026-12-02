"""Token Hakim: AI tokens earned by studying (docs/gamification.md, section 2).

Allowance per WIB day = 2 + min(streak, 5). Only the tokens spent are stored;
the allowance is computed from the streak, so nothing needs a daily reset job.
"""

from dataclasses import dataclass
from datetime import date

from ..core.errors import MSG_NO_TOKENS, AppError
from ..repositories import game_repository, progress_repository
from ..repositories.user_repository import UserRow
from . import game_rules


@dataclass(frozen=True)
class TokenStatus:
    left: int
    max: int


async def status(user: UserRow, streak: int | None = None) -> TokenStatus:
    if streak is None:
        streak = (await progress_repository.get_stats(user.id)).streak
    allowance = game_rules.tokens_max(streak)
    used = await game_repository.tokens_used_today(user.id)
    return TokenStatus(left=max(0, allowance - used), max=allowance)


async def spend(user: UserRow) -> date:
    """Spend one token atomically, or raise 403. Returns the day charged, for refund()."""
    stats = await progress_repository.get_stats(user.id)
    day = await game_repository.reserve_token(
        user.id, game_rules.tokens_max(stats.streak)
    )
    if day is None:
        raise AppError(403, MSG_NO_TOKENS, "tokens")
    return day


async def refund(user: UserRow, day: date) -> None:
    await game_repository.refund_token(user.id, day)
