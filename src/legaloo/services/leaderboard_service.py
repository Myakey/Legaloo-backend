"""Global all-time star leaderboard (docs/gamification.md, section 4)."""

from ..repositories import game_repository
from ..repositories.user_repository import UserRow
from ..schemas.game import Leaderboard, LeaderboardEntry, LeaderboardMe
from .game_rules import display_name

TOP = 20


async def get(user: UserRow) -> Leaderboard:
    rows = await game_repository.leaderboard(user.id, TOP)
    mine = next((r for r in rows if r.user_id == user.id), None)
    return Leaderboard(
        entries=[
            LeaderboardEntry(
                rank=r.rank,
                display_name=display_name(r.name),
                total_stars=r.total,
                is_me=r.user_id == user.id,
            )
            for r in rows
            if r.rank <= TOP
        ],
        me=LeaderboardMe(
            rank=mine.rank if mine else None,
            display_name=display_name(user.name),
            total_stars=mine.total if mine else 0,
        ),
    )
