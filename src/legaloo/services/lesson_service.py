"""Playing and completing levels. Lock rules come from the course-state query."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..core.errors import (
    MSG_COURSE_NOT_FOUND,
    MSG_LEVEL_LOCKED,
    MSG_LEVEL_NOT_FOUND,
    AppError,
)
from ..db import session
from ..repositories import course_repository, lesson_repository, progress_repository
from ..repositories.course_repository import CourseState, LevelState
from ..repositories.user_repository import UserRow
from ..schemas.course import CompleteRequest, CompleteResponse, Lesson, LessonStep
from . import course_service, game_rules

MAX_MINUTES_PER_COMPLETION = 60


@dataclass(frozen=True)
class PlayResult:
    """What the app reports for one play of a level (online or synced)."""

    correct: bool | None = None
    attempts: int | None = None
    correct_count: int | None = None
    hints_used: int = 0
    minutes_spent: int = 0


def _playable_level(course: CourseState | None, level_id: int) -> LevelState:
    if course is None:
        raise AppError(404, MSG_COURSE_NOT_FOUND)
    level = next((lv for lv in course.levels if lv.id == level_id), None)
    if level is None:
        raise AppError(404, MSG_LEVEL_NOT_FOUND)
    if level.state == "LOCKED":
        raise AppError(403, MSG_LEVEL_LOCKED)
    return level  # ACTIVE, or COMPLETED (replay is allowed)


async def get_lesson(user: UserRow, course_id: int, level_id: int) -> Lesson:
    course = await course_repository.get_for_user(user.id, course_id)
    level = _playable_level(course, level_id)
    steps = await lesson_repository.get_steps(course_id, level_id)
    return Lesson(
        course_id=course_id,
        level_id=level_id,
        type=level.type,
        title=level.title,
        steps=[
            LessonStep(
                position=s.position,
                kind=s.kind,
                mode_label=s.mode_label,
                title=s.title,
                mascot_message=s.mascot_message,
                content=s.content,
            )
            for s in steps
        ],
    )


async def apply_completion(
    s: AsyncSession,
    user: UserRow,
    course_id: int,
    level_id: int,
    play: PlayResult,
    played_at: datetime | None = None,
) -> tuple[int, int]:
    """Check the lock, compute the stars, record the completion and minutes.

    Runs inside the caller's transaction. Returns (stars for this play, best stars).
    """
    course = await course_repository.get_for_user(user.id, course_id, s)
    level = _playable_level(course, level_id)
    steps = await lesson_repository.get_steps(course_id, level_id, s)
    total = sum(st.kind in game_rules.GRADED_KINDS for st in steps)
    stars = game_rules.level_stars(
        level.type,
        total,
        attempts=play.attempts,
        correct_count=play.correct_count,
        hints_used=play.hints_used,
        correct=play.correct,
    )
    minutes = max(0, min(MAX_MINUTES_PER_COMPLETION, play.minutes_spent))
    correct = (
        play.correct if play.correct is not None else stars == game_rules.MAX_STARS
    )
    best = await progress_repository.record_completion(
        s, user.id, course_id, level_id, correct, minutes, stars, played_at
    )
    return stars, best


async def complete_level(
    user: UserRow, course_id: int, level_id: int, req: CompleteRequest
) -> CompleteResponse:
    play = PlayResult(
        correct=req.correct,
        attempts=req.attempts,
        correct_count=req.correct_count,
        hints_used=req.hints_used,
        minutes_spent=req.minutes_spent,
    )
    stars: int | None = None
    best = 0
    async with session.transaction() as s:
        if await _first_time(s, user, req.client_id):
            stars, best = await apply_completion(s, user, course_id, level_id, play)
    updated = await course_service.get_course(user, course_id)
    if stars is None:  # a retry of a request already applied: report what's stored
        best = next((lv.stars for lv in updated.levels if lv.id == level_id), 0)
        stars = best
    progress = await course_service.get_progress(user)
    return CompleteResponse(
        course=updated, progress=progress, stars=stars, best_stars=best
    )


async def _first_time(s: AsyncSession, user: UserRow, client_id: UUID | None) -> bool:
    if client_id is None:
        return True
    return await progress_repository.claim_client_id(
        s, user.id, client_id, "LEVEL_COMPLETE"
    )
