"""Playing and completing levels, and grading chapter exams.

Lock rules come from the course-state query. Exam (unit 5) levels are graded only
here on the server: their lesson comes without answers, POST .../complete refuses
them, and POST .../exam grades the submitted answers.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..core.errors import (
    MSG_CHAPTER_LOCKED,
    MSG_COURSE_NOT_FOUND,
    MSG_EXAM_ANSWER_COUNT,
    MSG_EXAM_USE_ENDPOINT,
    MSG_LEVEL_LOCKED,
    MSG_LEVEL_NOT_FOUND,
    MSG_NOT_AN_EXAM,
    AppError,
)
from ..db import session
from ..repositories import (
    course_repository,
    exam_repository,
    lesson_repository,
    progress_repository,
)
from ..repositories.course_repository import CourseState, LevelState
from ..repositories.lesson_repository import StepRow
from ..repositories.user_repository import UserRow
from ..schemas.course import (
    CompleteRequest,
    CompleteResponse,
    ExamInfo,
    ExamResult,
    ExamReviewItem,
    ExamSubmitRequest,
    Lesson,
    LessonStep,
)
from ..schemas.wallet import CoinReward
from . import course_service, game_rules, wallet_service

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
        # Every earlier unit done but still locked: the whole chapter is closed
        # until the previous chapter's exam is passed.
        earlier = [lv for lv in course.levels if lv.id < level_id]
        chapter = all(lv.state == "COMPLETED" for lv in earlier)
        raise AppError(403, MSG_CHAPTER_LOCKED if chapter else MSG_LEVEL_LOCKED)
    return level  # ACTIVE, or COMPLETED (replay is allowed)


def is_exam(level: LevelState) -> bool:
    return level.unit_kind == "EXAM"


def exam_content(content: dict[str, Any]) -> dict[str, Any]:
    """A QUIZ step as an exam question: no answer, explanation or feedback, so
    the key never reaches the device (the server grades the exam)."""
    out = {k: content[k] for k in ("question", "category", "imageUrl") if k in content}
    out["options"] = [{"text": o["text"]} for o in content.get("options", [])]
    return out


def public_step_content(
    kind: str, content: dict[str, Any], exam: bool
) -> dict[str, Any]:
    return exam_content(content) if exam and kind == "QUIZ" else content


async def _course(
    user: UserRow, course_id: int, s: AsyncSession | None = None
) -> CourseState | None:
    return await course_repository.get_for_user(
        user.id, user.education_level, course_id, s
    )


async def get_lesson(user: UserRow, course_id: int, level_id: int) -> Lesson:
    level = _playable_level(await _course(user, course_id), level_id)
    steps = await lesson_repository.get_steps(course_id, level_id)
    exam = is_exam(level)
    info = None
    if exam:
        ex = await exam_repository.summary(user.id, course_id, level_id)
        info = ExamInfo(
            recorded_score=ex.recorded_score,
            attempt_count=ex.attempt_count,
            passed=ex.passed,
            passing_score=game_rules.EXAM_PASSING_SCORE,
            question_count=sum(st.kind == "QUIZ" for st in steps),
        )
    return Lesson(
        course_id=course_id,
        level_id=level_id,
        type=level.type,
        title=level.title,
        unit_kind=level.unit_kind,
        exam=info,
        steps=[
            LessonStep(
                position=st.position,
                kind=st.kind,
                mode_label=st.mode_label,
                title=st.title,
                mascot_message=st.mascot_message,
                content=public_step_content(st.kind, st.content, exam),
            )
            for st in steps
        ],
    )


async def apply_completion(
    s: AsyncSession,
    user: UserRow,
    course_id: int,
    level_id: int,
    play: PlayResult,
    played_at: datetime | None = None,
    exam_refusal: str = MSG_EXAM_USE_ENDPOINT,
) -> tuple[int, int, CoinReward]:
    """Check the lock, compute the stars, record the completion and minutes, and
    pay coins for stars above the best already paid.

    Runs inside the caller's transaction. Returns (stars for this play, best
    stars, coins).
    """
    await wallet_service.lock_wallet(s, user)
    level = _playable_level(await _course(user, course_id, s), level_id)
    if is_exam(level):
        raise AppError(400, exam_refusal)
    steps = await lesson_repository.get_steps(course_id, level_id, s)
    total = sum(st.kind in game_rules.GRADED_KINDS for st in steps)
    stars = game_rules.level_stars(
        level.type,
        total,
        attempts=play.attempts,
        correct_count=play.correct_count,
        hints_used=play.hints_used,
        correct=play.correct,
        unit_kind=level.unit_kind,
    )
    minutes = max(0, min(MAX_MINUTES_PER_COMPLETION, play.minutes_spent))
    correct = (
        play.correct if play.correct is not None else stars == game_rules.MAX_STARS
    )
    previous = await progress_repository.level_best(s, user.id, course_id, level_id)
    best = await progress_repository.record_completion(
        s, user.id, course_id, level_id, correct, minutes, stars, played_at
    )
    reward = await wallet_service.pay_stars(
        s, user, wallet_service.level_source(course_id, level_id), previous, best
    )
    return stars, best, reward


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
    reward = CoinReward()
    async with session.transaction() as s:
        if await _first_time(s, user, req.client_id):
            stars, best, reward = await apply_completion(
                s, user, course_id, level_id, play
            )
    updated = await course_service.get_course(user, course_id)
    if stars is None:  # a retry of a request already applied: report what's stored
        best = next((lv.stars for lv in updated.levels if lv.id == level_id), 0)
        stars = best
        reward = CoinReward(coins_balance=await wallet_service.balance(user))
    progress = await course_service.get_progress(user)
    return CompleteResponse(
        course=updated,
        progress=progress,
        stars=stars,
        best_stars=best,
        coins_earned=reward.coins_earned,
        coin_multiplier=reward.coin_multiplier,
        coins_balance=reward.coins_balance,
    )


async def _first_time(s: AsyncSession, user: UserRow, client_id: UUID | None) -> bool:
    if client_id is None:
        return True
    return await progress_repository.claim_client_id(
        s, user.id, client_id, "LEVEL_COMPLETE"
    )


# ------------------------------------------------------------------ chapter exam


def _grade(
    questions: list[StepRow], answers: list[int | None]
) -> tuple[int, list[ExamReviewItem]]:
    review = []
    for st, chosen in zip(questions, answers, strict=True):
        options = st.content.get("options", [])
        right = next(i for i, o in enumerate(options) if o.get("correct"))
        picked = chosen if chosen is not None and 0 <= chosen < len(options) else None
        review.append(
            ExamReviewItem(
                position=st.position,
                selected_index=picked,
                correct_index=right,
                correct=picked == right,
                explanation=st.content.get("explanation"),
            )
        )
    return sum(r.correct for r in review), review


async def submit_exam(
    user: UserRow, course_id: int, level_id: int, req: ExamSubmitRequest
) -> ExamResult:
    """Grade one exam attempt in one transaction.

    Attempt 1 is the recorded score and is never overwritten. The first attempt
    that passes (>= 70) completes the level, which opens the next chapter, and
    fixes the level's stars from its score; later attempts change neither.
    """
    minutes = max(0, min(MAX_MINUTES_PER_COMPLETION, req.minutes_spent))
    async with session.transaction() as s:
        await wallet_service.lock_wallet(s, user)
        level = _playable_level(await _course(user, course_id, s), level_id)
        if not is_exam(level):
            raise AppError(400, MSG_NOT_AN_EXAM)
        steps = await lesson_repository.get_steps(course_id, level_id, s)
        questions = [st for st in steps if st.kind == "QUIZ"]
        if len(req.answers) != len(questions):
            raise AppError(422, MSG_EXAM_ANSWER_COUNT, "answers")
        correct, review = _grade(questions, req.answers)
        score = game_rules.exam_score(correct, len(questions))
        passed = score >= game_rules.EXAM_PASSING_SCORE

        await exam_repository.lock(s, user.id, course_id, level_id)
        before = await exam_repository.summary(user.id, course_id, level_id, s)
        attempt = before.attempt_count + 1
        await exam_repository.add_attempt(
            s, user.id, course_id, level_id, attempt, score, correct,
            len(questions), list(req.answers), passed, minutes,
        )  # fmt: skip
        first_pass = passed and not before.passed
        previous = await progress_repository.level_best(s, user.id, course_id, level_id)
        best = previous
        if first_pass:
            best = await progress_repository.record_completion(
                s, user.id, course_id, level_id, True, 0,
                game_rules.exam_stars(score),
            )  # fmt: skip
        await progress_repository.add_minutes(s, user.id, minutes)
        reward = await wallet_service.pay_stars(
            s, user, wallet_service.level_source(course_id, level_id), previous, best
        )

    courses = await course_repository.list_for_user(user.id, user.education_level)
    current = next(c for c in courses if c.id == course_id)
    nxt = next((c for c in courses if c.number == current.number + 1), None)
    best = next((lv.stars for lv in current.levels if lv.id == level_id), 0)
    return ExamResult(
        score=score,
        correct_count=correct,
        total=len(questions),
        passing_score=game_rules.EXAM_PASSING_SCORE,
        attempt_number=attempt,
        is_first_attempt=attempt == 1,
        recorded_score=score if attempt == 1 else before.recorded_score or 0,
        passed=passed,
        exam_passed=passed or before.passed,
        next_course_unlocked=first_pass and nxt is not None,
        stars=game_rules.exam_stars(score),
        best_stars=best,
        review=review,
        course=course_service.to_course(current),
        progress=await course_service.get_progress(user),
        coins_earned=reward.coins_earned,
        coin_multiplier=reward.coin_multiplier,
        coins_balance=reward.coins_balance,
    )
