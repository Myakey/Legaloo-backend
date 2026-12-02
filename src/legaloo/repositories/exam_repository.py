"""Chapter exam attempts (unit 5). Every submitted exam is one row; the recorded
score (attempt 1), the attempt count and "passed" are computed from them."""

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import session as db
from ..db.models import ExamAttempt


@dataclass(frozen=True)
class ExamSummary:
    recorded_score: int | None  # attempt 1
    attempt_count: int
    passed: bool


async def summary(
    user_id: str,
    course_id: int,
    level_position: int,
    session: AsyncSession | None = None,
) -> ExamSummary:
    a = ExamAttempt
    stmt = select(
        func.max(a.score).filter(a.attempt_number == 1),
        func.count(),
        func.coalesce(func.bool_or(a.passed), False),
    ).where(
        a.user_id == uuid.UUID(user_id),
        a.course_id == course_id,
        a.level_position == level_position,
    )
    async with db.use(session) as s:
        recorded, count, passed = (await s.execute(stmt)).one()
    return ExamSummary(recorded, int(count), bool(passed))


async def lock(
    s: AsyncSession, user_id: str, course_id: int, level_position: int
) -> None:
    """Serialize submissions of one user's exam (a double tap on KUMPULKAN), so
    attempt numbers never collide. Released at the end of the transaction."""
    await s.execute(
        text("select pg_advisory_xact_lock(hashtext(:k))"),
        {"k": f"exam:{user_id}:{course_id}:{level_position}"},
    )


async def add_attempt(
    s: AsyncSession,
    user_id: str,
    course_id: int,
    level_position: int,
    attempt_number: int,
    score: int,
    correct_count: int,
    total: int,
    answers: list[int | None],
    passed: bool,
    minutes: int,
) -> None:
    s.add(
        ExamAttempt(
            user_id=uuid.UUID(user_id),
            course_id=course_id,
            level_position=level_position,
            attempt_number=attempt_number,
            score=score,
            correct_count=correct_count,
            total=total,
            answers=answers,
            passed=passed,
            minutes_spent=minutes,
        )
    )
    await s.flush()
