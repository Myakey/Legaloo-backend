"""Offline sync: results played without a connection, sent later in one batch.

- Each event carries a client-generated `clientId`; one already applied is
  reported as DUPLICATE and changes nothing (safe to re-send after a timeout).
- Events are applied in `playedAt` order, so completing level 3 and then 4 offline
  unlocks 4 even when both arrive in the same batch.
- Each event has its own transaction. A REJECTED event (locked level, level
  deleted by an admin, ...) changes nothing; the app should drop it, not retry.
- Coins: each applied event pays the stars above the best already paid for its
  source, in the event's own transaction (a DUPLICATE pays nothing). The coin
  multiplier is the one of the moment of syncing, not of playing.
- Minutes count on the WIB day the child played (computed in SQL), never later
  than now, and only within the last 7 days.
"""

from ..core.errors import MSG_EXAM_OFFLINE, AppError
from ..db import session
from ..repositories import progress_repository
from ..repositories.user_repository import UserRow
from ..schemas.game import (
    JudgeVerdictEvent,
    LevelCompleteEvent,
    SyncRequest,
    SyncResponse,
    SyncResult,
)
from . import course_service, judge_service, wallet_service
from .lesson_service import PlayResult, apply_completion


async def _apply(
    user: UserRow, ev: LevelCompleteEvent | JudgeVerdictEvent
) -> SyncResult:
    try:
        async with session.transaction() as s:
            if not await progress_repository.claim_client_id(
                s, user.id, ev.client_id, ev.type
            ):
                return SyncResult(client_id=ev.client_id, status="DUPLICATE")
            if isinstance(ev, LevelCompleteEvent):
                play = PlayResult(
                    correct=ev.correct,
                    attempts=ev.attempts,
                    correct_count=ev.correct_count,
                    hints_used=ev.hints_used,
                    minutes_spent=ev.minutes_spent,
                )
                stars, _, reward = await apply_completion(
                    s, user, ev.course_id, ev.level_id, play, ev.played_at,
                    exam_refusal=MSG_EXAM_OFFLINE,
                )  # fmt: skip
            else:
                stars, reward = await judge_service.apply_verdict_only(
                    s, user, ev.case_id, ev.verdict
                )
    except AppError as e:  # rolled back, including the claimed id
        return SyncResult(client_id=ev.client_id, status="REJECTED", detail=e.detail)
    return SyncResult(
        client_id=ev.client_id,
        status="APPLIED",
        stars=stars,
        coins_earned=reward.coins_earned,
        coin_multiplier=reward.coin_multiplier if reward.coins_earned else None,
    )


async def sync(user: UserRow, req: SyncRequest) -> SyncResponse:
    order = sorted(range(len(req.events)), key=lambda i: req.events[i].played_at)
    results: dict[int, SyncResult] = {}
    for i in order:
        results[i] = await _apply(user, req.events[i])
    return SyncResponse(
        results=[results[i] for i in range(len(req.events))],
        courses=await course_service.list_courses(user),
        progress=await course_service.get_progress(user),
        coins_balance=await wallet_service.balance(user),
    )
