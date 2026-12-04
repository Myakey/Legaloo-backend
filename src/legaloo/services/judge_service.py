"""Judge Mode ("Jadi Hakim"), docs/gamification.md section 3.

A course's cases unlock once every level of the course is completed. The verdict
is graded without AI (the app can do it offline). FULL answers also send a
reasoning, which costs 1 Token Hakim and is graded by Gemini against the
admin-written key points. The AI never decides the law; it only reports which
key points the reasoning covers and writes short feedback.

VERDICT_ONLY answers (offline mode, out of tokens, or synced later) use no AI and
no token, and earn at most 1 star.
"""

import logging
import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ..core.errors import (
    MSG_AI_UNAVAILABLE,
    MSG_CASE_NOT_FOUND,
    MSG_COURSE_NOT_FOUND,
    MSG_JUDGE_LOCKED,
    MSG_PICK_VERDICT,
    MSG_REASONING_BLANK,
    MSG_REASONING_TOO_LONG,
    AppError,
)
from ..db import session
from ..repositories import course_repository, game_repository
from ..repositories.game_repository import JudgeCaseRow
from ..repositories.user_repository import UserRow
from ..schemas.game import (
    JudgeAnswerRequest,
    JudgeAnswerResponse,
    JudgeCaseOut,
    JudgeCourse,
    JudgeOption,
    KeyPointResult,
)
from ..schemas.wallet import CoinReward
from . import game_rules, llm_service, prompt_service, token_service, wallet_service

log = logging.getLogger(__name__)

MAX_REASONING_CHARS = 500
MAX_FEEDBACK_CHARS = 600

# Fixed, hand-checked text shown instead of the AI feedback when a child's reasoning
# says they are being hurt or want to hurt themselves. The model is asked to flag it
# (safetyConcern); a narrow first-person keyword check backs it up, because in a
# stress test the model kept grading such a message as "off topic" instead.
# Hotlines as in prompt_service (checked 2026-12-01); re-check before each release.
SAFETY_FEEDBACK = (
    "Terima kasih sudah mau bercerita. Kalau ada yang menyakitimu atau kamu merasa "
    "takut, itu bukan salahmu. Ceritakan segera kepada orang dewasa yang kamu percaya, "
    "seperti guru atau keluarga. Kamu juga bisa menghubungi SAPA 129 (WhatsApp "
    "08111-129-129), atau 112 kalau sedang dalam bahaya. Kalau kamu ingin menyakiti "
    "diri sendiri, telepon Healing119: 119 lalu pilih 8."
)
_FIRST_PERSON_HARM = re.compile(
    r"\b(aku|saya|gue|gw)\b(\W+\w+){0,3}?\W+"
    r"(di(pukul|pukuli|sakiti|ancam|aniaya|siksa|tendang|tampar|lecehkan|rundung|bully)"
    r"|takut pulang)\b"
    r"|\b(ingin|pengen|pengin|mau)\s+mati\b|\bbunuh\s+diri\b|\bmenyakiti\s+diri\b",
    re.IGNORECASE,
)


def mentions_harm(text: str) -> bool:
    """Backstop for the model's safetyConcern flag: the child says they are hurt."""
    return bool(_FIRST_PERSON_HARM.search(text))


async def _require_unlocked(
    user: UserRow, course_id: int, s: AsyncSession | None = None
) -> None:
    course = await course_repository.get_for_user(
        user.id, user.education_level, course_id, s
    )
    if course is None:
        raise AppError(404, MSG_COURSE_NOT_FOUND)
    if not course.all_completed:
        raise AppError(403, MSG_JUDGE_LOCKED)


def correct_index(case: JudgeCaseRow) -> int:
    return next(i for i, o in enumerate(case.options) if o.get("correct"))


def _check_verdict(case: JudgeCaseRow, verdict: int) -> bool:
    if not 0 <= verdict < len(case.options):
        raise AppError(422, MSG_PICK_VERDICT, "verdict")
    return verdict == correct_index(case)


def case_out(case: JudgeCaseRow) -> JudgeCaseOut:
    return JudgeCaseOut(
        id=case.id,
        position=case.position,
        title=case.title,
        scenario=case.scenario,
        options=[
            JudgeOption(text=o["text"], correct=o["correct"]) for o in case.options
        ],
        explanation=case.explanation,
        key_point_count=len(case.key_points),
        best_stars=case.best_stars,
    )


async def list_cases(user: UserRow, course_id: int) -> JudgeCourse:
    await _require_unlocked(user, course_id)
    cases = await game_repository.list_cases(course_id, user.id)
    return JudgeCourse(course_id=course_id, cases=[case_out(c) for c in cases])


async def _get_case(case_id: int) -> JudgeCaseRow:
    case = await game_repository.get_case(case_id)
    if case is None:
        raise AppError(404, MSG_CASE_NOT_FOUND)
    return case


def _verdict_feedback(case: JudgeCaseRow, verdict_correct: bool) -> str:
    lead = "Putusanmu tepat!" if verdict_correct else "Putusanmu kurang tepat."
    return f"{lead} {case.explanation}"


def _clean_feedback(text: Any) -> str:
    if not isinstance(text, str):
        return ""
    # The app shows plain text; drop markdown the model may add anyway.
    text = re.sub(r"[*#_`]+", "", text).strip()
    return text[:MAX_FEEDBACK_CHARS]


async def _grade_reasoning(
    case: JudgeCaseRow, verdict: int, verdict_correct: bool, reasoning: str
) -> tuple[list[int], str] | None:
    """(covered key point indexes, feedback), or None if the AI is unavailable."""
    prompt = prompt_service.build_judge_prompt(
        scenario=case.scenario,
        verdict=case.options[verdict]["text"],
        verdict_correct=verdict_correct,
        correct_verdict=case.options[correct_index(case)]["text"],
        key_points=case.key_points,
        reasoning=reasoning,
    )
    try:
        data = await llm_service.generate_json(prompt, prompt_service.JUDGE_SCHEMA)
    except llm_service.LLMError:
        log.warning("judge grading unavailable for case %s", case.id)
        return None
    raw = data.get("coveredPoints")
    covered = sorted(
        {
            i
            for i in (raw if isinstance(raw, list) else [])
            if isinstance(i, int)
            and not isinstance(i, bool)
            and 0 <= i < len(case.key_points)
        }
    )
    feedback = _clean_feedback(data.get("feedback"))
    if data.get("safetyConcern") is True or mentions_harm(reasoning):
        return covered, SAFETY_FEEDBACK
    if not feedback:
        return None
    return covered, feedback


async def answer(
    user: UserRow, case_id: int, req: JudgeAnswerRequest
) -> JudgeAnswerResponse:
    case = await _get_case(case_id)
    verdict_correct = _check_verdict(case, req.verdict)
    reasoning = (req.reasoning or "").strip()
    if req.mode == "FULL":
        # Validated before any token is spent or Gemini is called.
        if not reasoning:
            raise AppError(422, MSG_REASONING_BLANK, "reasoning")
        if len(reasoning) > MAX_REASONING_CHARS:
            raise AppError(422, MSG_REASONING_TOO_LONG, "reasoning")
    await _require_unlocked(user, case.course_id)

    graded = None
    note = None
    if req.mode == "FULL":
        day = await token_service.spend(user)
        graded = await _grade_reasoning(case, req.verdict, verdict_correct, reasoning)
        if graded is None:
            await token_service.refund(user, day)
            note = MSG_AI_UNAVAILABLE

    if graded is not None:
        covered, feedback = graded
        stars = game_rules.judge_stars(
            verdict_correct, len(covered), len(case.key_points)
        )
    else:
        covered, feedback = [], _verdict_feedback(case, verdict_correct)
        stars = game_rules.judge_verdict_only_stars(verdict_correct)

    async with session.transaction() as s:
        await wallet_service.lock_wallet(s, user)
        previous = await game_repository.judge_best(s, user.id, case.id)
        best = await game_repository.record_attempt(
            s, user.id, case.id, stars, verdict_correct, len(covered)
        )
        reward = await wallet_service.pay_stars(
            s, user, wallet_service.judge_source(case.id), previous, best
        )
    tokens = await token_service.status(user)
    return JudgeAnswerResponse(
        stars=stars,
        best_stars=best,
        verdict_correct=verdict_correct,
        graded=graded is not None,
        points_covered=len(covered),
        # Revealed only after an AI-graded answer, so the free verdict-only mode
        # can't be used to read the rubric before spending a token.
        points=[
            KeyPointResult(text=p, covered=i in covered)
            for i, p in enumerate(case.key_points)
        ]
        if graded is not None
        else [],
        feedback=feedback,
        note=note,
        tokens_left=tokens.left,
        tokens_max=tokens.max,
        coins_earned=reward.coins_earned,
        coin_multiplier=reward.coin_multiplier,
        coins_balance=reward.coins_balance,
    )


async def apply_verdict_only(
    s: AsyncSession, user: UserRow, case_id: int, verdict: int
) -> tuple[int, CoinReward]:
    """An offline verdict synced later (no AI, no token). Returns the stars and
    coins earned."""
    case = await game_repository.get_case(case_id, s)
    if case is None:
        raise AppError(404, MSG_CASE_NOT_FOUND)
    verdict_correct = _check_verdict(case, verdict)
    await _require_unlocked(user, case.course_id, s)
    stars = game_rules.judge_verdict_only_stars(verdict_correct)
    await wallet_service.lock_wallet(s, user)
    previous = await game_repository.judge_best(s, user.id, case.id)
    best = await game_repository.record_attempt(
        s, user.id, case.id, stars, verdict_correct, 0
    )
    reward = await wallet_service.pay_stars(
        s, user, wallet_service.judge_source(case.id), previous, best
    )
    return stars, reward
