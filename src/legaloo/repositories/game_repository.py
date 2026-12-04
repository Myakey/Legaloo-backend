"""Stars totals, leaderboard, Token Hakim, Judge cases and the offline content bundle.

Dates are WIB days computed in SQL, never with the Python clock. The leaderboard
and token SQL is also kept in db/queries.sql.
"""

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import case, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import session as db
from ..db.models import Course, JudgeAttempt, JudgeCase, LessonStep, Level

# ------------------------------------------------------------------ stars total

_STARS_SQL = """
select user_id, stars, stars_updated_at from level_completions where stars > 0
union all
select user_id, best_stars, stars_updated_at from judge_attempts where best_stars > 0
"""

_TOTAL_SQL = text(f"""
select coalesce(sum(stars), 0) from ({_STARS_SQL}) s where user_id = cast(:user_id as uuid)
""")

# Ties: whoever reached the total first ranks higher (stars_updated_at only moves
# when stars go up). Admin accounts are left out.
_LEADERBOARD_SQL = text(f"""
with t as (
  select user_id, sum(stars)::int as total, max(stars_updated_at) as reached
  from ({_STARS_SQL}) s group by user_id
),
r as (
  select u.id, u.name, t.total,
         row_number() over (order by t.total desc, t.reached asc nulls last, u.id) as rnk
  from t join users u on u.id = t.user_id
  where u.role = 'LEARNER'
)
select id::text as id, name, total, rnk from r
where rnk <= :top or id = cast(:user_id as uuid)
order by rnk
""")


async def total_stars(user_id: str) -> int:
    async with db.use(None) as s:
        return int(await s.scalar(_TOTAL_SQL, {"user_id": user_id}) or 0)


@dataclass(frozen=True)
class RankRow:
    user_id: str
    name: str
    total: int
    rank: int


async def leaderboard(user_id: str, top: int) -> list[RankRow]:
    """The top `top` learners, plus the caller's own row if they rank lower."""
    async with db.use(None) as s:
        rows = (
            (await s.execute(_LEADERBOARD_SQL, {"user_id": user_id, "top": top}))
            .mappings()
            .all()
        )
    return [RankRow(r["id"], r["name"], int(r["total"]), int(r["rnk"])) for r in rows]


# ------------------------------------------------------------------ Token Hakim

_USED_TODAY_SQL = text("""
select coalesce((select used from ai_token_usage
  where user_id = cast(:user_id as uuid)
    and usage_date = (now() at time zone 'Asia/Jakarta')::date), 0)
""")

# Atomic: the row lock taken by ON CONFLICT serializes parallel requests, and the
# WHERE stops at the allowance, so two requests can't spend the same token.
_RESERVE_SQL = text("""
insert into ai_token_usage (user_id, usage_date, used)
values (cast(:user_id as uuid), (now() at time zone 'Asia/Jakarta')::date, 1)
on conflict (user_id, usage_date) do update set used = ai_token_usage.used + 1
  where ai_token_usage.used < :max
returning usage_date
""")

_REFUND_SQL = text("""
update ai_token_usage set used = used - 1
where user_id = cast(:user_id as uuid) and usage_date = :day and used > 0
""")


async def tokens_used_today(user_id: str) -> int:
    async with db.use(None) as s:
        return int(await s.scalar(_USED_TODAY_SQL, {"user_id": user_id}) or 0)


async def reserve_token(user_id: str, max_tokens: int) -> date | None:
    """Spend one token today. Returns the WIB day it was charged to, or None if
    none are left. Commits at once, so parallel requests see it."""
    async with db.transaction() as s:
        return await s.scalar(_RESERVE_SQL, {"user_id": user_id, "max": max_tokens})


async def refund_token(user_id: str, day: date) -> None:
    async with db.transaction() as s:
        await s.execute(_REFUND_SQL, {"user_id": user_id, "day": day})


# ------------------------------------------------------------------- Judge Mode


@dataclass(frozen=True)
class JudgeCaseRow:
    id: int
    course_id: int
    position: int
    title: str
    scenario: str
    options: list[dict[str, Any]]
    explanation: str
    key_points: list[str]
    best_stars: int = 0


def _case(c: JudgeCase, best: int | None = None) -> JudgeCaseRow:
    return JudgeCaseRow(
        id=c.id,
        course_id=c.course_id,
        position=c.position,
        title=c.title,
        scenario=c.scenario,
        options=c.options,
        explanation=c.explanation,
        key_points=c.key_points,
        best_stars=int(best or 0),
    )


async def list_cases(course_id: int, user_id: str) -> list[JudgeCaseRow]:
    stmt = (
        select(JudgeCase, JudgeAttempt.best_stars)
        .outerjoin(
            JudgeAttempt,
            (JudgeAttempt.case_id == JudgeCase.id)
            & (JudgeAttempt.user_id == uuid.UUID(user_id)),
        )
        .where(JudgeCase.course_id == course_id)
        .order_by(JudgeCase.position)
    )
    async with db.use(None) as s:
        rows = (await s.execute(stmt)).all()
    return [_case(c, best) for c, best in rows]


async def get_case(
    case_id: int, session: AsyncSession | None = None
) -> JudgeCaseRow | None:
    async with db.use(session) as s:
        c = await s.get(JudgeCase, case_id)
    return _case(c) if c is not None else None


async def record_attempt(
    session: AsyncSession,
    user_id: str,
    case_id: int,
    stars: int,
    verdict_correct: bool,
    points_covered: int,
) -> int:
    """Keep the best Judge result for this case. Returns the best stars."""
    stmt = insert(JudgeAttempt).values(
        user_id=uuid.UUID(user_id),
        case_id=case_id,
        best_stars=stars,
        verdict_correct=verdict_correct,
        points_covered=points_covered,
        attempts=1,
        stars_updated_at=func.now() if stars > 0 else None,
        updated_at=func.now(),
    )
    old = JudgeAttempt.__table__.c
    new = stmt.excluded
    better = new.best_stars > old.best_stars
    best = await session.scalar(
        stmt.on_conflict_do_update(
            index_elements=["user_id", "case_id"],
            set_={
                "best_stars": func.greatest(old.best_stars, new.best_stars),
                "verdict_correct": case(
                    (better, new.verdict_correct), else_=old.verdict_correct
                ),
                "points_covered": case(
                    (better, new.points_covered), else_=old.points_covered
                ),
                "attempts": old.attempts + 1,
                "stars_updated_at": case(
                    (better, func.now()), else_=old.stars_updated_at
                ),
                "updated_at": func.now(),
            },
        ).returning(JudgeAttempt.best_stars)
    )
    return int(best or 0)


# ------------------------------------------------------- offline content bundle


@dataclass
class ContentRows:
    courses: list[Course]
    levels: list[Level]
    steps: list[LessonStep]
    cases: list[JudgeCase]


async def content(education_level: str | None) -> ContentRows:
    """The active courses of one jenjang that have at least one level (an empty
    course is a draft learners never see), with their levels, steps and cases."""
    ids = (
        select(Course.id)
        .where(
            Course.is_active,
            Course.education_level == education_level,
            Course.id.in_(select(Level.course_id).distinct()),
        )
        .scalar_subquery()
    )
    async with db.use(None) as s:
        courses = (
            await s.scalars(
                select(Course).where(Course.id.in_(ids)).order_by(Course.number)
            )
        ).all()
        levels = (
            await s.scalars(
                select(Level)
                .where(Level.course_id.in_(ids))
                .order_by(Level.course_id, Level.position)
            )
        ).all()
        steps = (
            await s.scalars(
                select(LessonStep)
                .where(LessonStep.course_id.in_(ids))
                .order_by(
                    LessonStep.course_id, LessonStep.level_position, LessonStep.position
                )
            )
        ).all()
        cases = (
            await s.scalars(
                select(JudgeCase)
                .where(JudgeCase.course_id.in_(ids))
                .order_by(JudgeCase.course_id, JudgeCase.position)
            )
        ).all()
    return ContentRows(list(courses), list(levels), list(steps), list(cases))


async def judge_best(session: AsyncSession, user_id: str, case_id: int) -> int:
    """Best stars stored for one Judge case (0 if never answered)."""
    best = await session.scalar(
        select(JudgeAttempt.best_stars).where(
            JudgeAttempt.user_id == uuid.UUID(user_id), JudgeAttempt.case_id == case_id
        )
    )
    return int(best or 0)
