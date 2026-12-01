"""Streak, daily minutes and completions.

"Today" is always computed in SQL as (now() at time zone 'Asia/Jakarta')::date,
never from the Python clock (Vercel runs in UTC). The streak query is ported
verbatim from db/queries.sql.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import Date, cast, func, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import session as db
from ..db.models import LevelCompletion, StudyLog

# Bind params use cast(...) because `:name::type` confuses text() parsing.
_STREAK_SQL = text("""
with today as (select (now() at time zone 'Asia/Jakarta')::date d),
goal as (select daily_goal_minutes g from users where id = cast(:user_id as uuid)),
met as (select study_date from study_log, goal where user_id = cast(:user_id as uuid) and minutes >= g),
start as (select case when exists (select 1 from met, today where study_date = today.d) then (select d from today) else (select d from today) - 1 end s)
select count(*) as streak from (
  select study_date, (select s from start) - study_date as off,
         row_number() over (order by study_date desc) - 1 as rn
  from met where study_date <= (select s from start)
) x where off = rn
""")

# Monday..Sunday of the current WIB week. Future days have no study_log rows,
# and are forced to false anyway.
_WEEK_SQL = text("""
with today as (select (now() at time zone 'Asia/Jakarta')::date d),
goal as (select daily_goal_minutes g from users where id = cast(:user_id as uuid)),
week as (
  select today.d - (extract(isodow from today.d)::int - 1) + i as day, today.d as today
  from today, generate_series(0, 6) as i
)
select w.day, w.day = w.today as is_today, coalesce(sl.minutes, 0) as minutes,
       (w.day <= w.today and coalesce(sl.minutes, 0) >= goal.g) as completed
from week w cross join goal
left join study_log sl on sl.user_id = cast(:user_id as uuid) and sl.study_date = w.day
order by w.day
""")


def _today_wib():  # type: ignore[no-untyped-def]
    return cast(func.timezone("Asia/Jakarta", func.now()), Date)


@dataclass(frozen=True)
class DayRow:
    is_today: bool
    minutes: int
    completed: bool


@dataclass(frozen=True)
class StudyStats:
    streak: int
    week: list[DayRow]  # Monday first, always 7 entries

    @property
    def minutes_today(self) -> int:
        return next((d.minutes for d in self.week if d.is_today), 0)


async def get_stats(user_id: str) -> StudyStats:
    params = {"user_id": user_id}
    async with db.use(None) as s:
        streak = await s.scalar(_STREAK_SQL, params)
        rows = (await s.execute(_WEEK_SQL, params)).mappings().all()
    week = [
        DayRow(is_today=r["is_today"], minutes=r["minutes"], completed=r["completed"])
        for r in rows
    ]
    return StudyStats(streak=int(streak or 0), week=week)


async def record_completion(
    session: AsyncSession,
    user_id: str,
    course_id: int,
    level_position: int,
    correct: bool,
    minutes: int,
) -> None:
    """Call inside a transaction: the completion and the minutes land together."""
    uid = uuid.UUID(user_id)

    completion = insert(LevelCompletion).values(
        user_id=uid,
        course_id=course_id,
        level_position=level_position,
        correct=correct,
        completed_at=func.now(),
    )
    await session.execute(
        completion.on_conflict_do_update(
            index_elements=["user_id", "course_id", "level_position"],
            set_={
                "correct": completion.excluded.correct,
                "completed_at": completion.excluded.completed_at,
            },
        )
    )

    log = insert(StudyLog).values(user_id=uid, study_date=_today_wib(), minutes=minutes)
    await session.execute(
        log.on_conflict_do_update(
            index_elements=["user_id", "study_date"],
            set_={"minutes": StudyLog.minutes + log.excluded.minutes},
        )
    )
