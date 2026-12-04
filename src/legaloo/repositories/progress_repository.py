"""Streak, daily minutes and completions.

"Today" is always computed in SQL as (now() at time zone 'Asia/Jakarta')::date,
never from the Python clock (Vercel runs in UTC). The streak query is ported
verbatim from db/queries.sql.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Date, case, cast, func, literal, literal_column, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.types import TIMESTAMP

from ..db import session as db
from ..db.models import LevelCompletion, StudyLog, SyncEvent

# Offline results older than this still complete the level, but their minutes
# no longer count, so a streak can't be backfilled indefinitely.
OFFLINE_MINUTES_WINDOW = "7 days"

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


async def claim_client_id(
    session: AsyncSession, user_id: str, client_id: uuid.UUID, kind: str
) -> bool:
    """Record a client-generated result id. False if it was already applied.

    Call inside the same transaction as the result, so a failed apply also
    releases the id and the app can retry.
    """
    stmt = (
        insert(SyncEvent)
        .values(user_id=uuid.UUID(user_id), client_id=client_id, kind=kind)
        .on_conflict_do_nothing(index_elements=["user_id", "client_id"])
        .returning(SyncEvent.client_id)
    )
    return (await session.execute(stmt)).first() is not None


async def record_completion(
    session: AsyncSession,
    user_id: str,
    course_id: int,
    level_position: int,
    correct: bool,
    minutes: int,
    stars: int = 3,
    played_at: datetime | None = None,
) -> int:
    """Call inside a transaction: the completion and the minutes land together.

    Keeps the best stars and returns them. `played_at` (offline sync) dates the
    completion and the minutes to when the child played, never later than now;
    minutes older than OFFLINE_MINUTES_WINDOW are dropped. The WIB day is
    computed in SQL.
    """
    uid = uuid.UUID(user_id)
    when = (
        func.now()
        if played_at is None
        else func.least(
            cast(
                literal(played_at, TIMESTAMP(timezone=True)), TIMESTAMP(timezone=True)
            ),
            func.now(),
        )
    )

    completion = insert(LevelCompletion).values(
        user_id=uid,
        course_id=course_id,
        level_position=level_position,
        correct=correct,
        completed_at=when,
        stars=stars,
        stars_updated_at=func.now(),
    )
    old = LevelCompletion.__table__.c
    new = completion.excluded
    best = await session.scalar(
        completion.on_conflict_do_update(
            index_elements=["user_id", "course_id", "level_position"],
            set_={
                "correct": new.correct,
                # An old offline result synced late must not look like the newest.
                "completed_at": func.greatest(old.completed_at, new.completed_at),
                "stars": func.greatest(old.stars, new.stars),
                "stars_updated_at": case(
                    (new.stars > old.stars, func.now()), else_=old.stars_updated_at
                ),
            },
        ).returning(LevelCompletion.stars)
    )

    await _log_minutes(session, uid, minutes, when)
    return int(best or stars)


async def _log_minutes(
    session: AsyncSession, uid: uuid.UUID, minutes: int, when
) -> None:  # type: ignore[no-untyped-def]
    if minutes <= 0:
        return
    window = func.now() - literal_column(f"interval '{OFFLINE_MINUTES_WINDOW}'")
    log = insert(StudyLog).values(
        user_id=uid,
        study_date=cast(func.timezone("Asia/Jakarta", when), Date),
        minutes=case((when >= window, minutes), else_=0),
    )
    await session.execute(
        log.on_conflict_do_update(
            index_elements=["user_id", "study_date"],
            set_={"minutes": StudyLog.minutes + log.excluded.minutes},
        )
    )


async def add_minutes(session: AsyncSession, user_id: str, minutes: int) -> None:
    """Study minutes without a completion (an exam attempt), on today's WIB day."""
    await _log_minutes(session, uuid.UUID(user_id), minutes, func.now())


_WEEKDAY_SQL = text(
    "select extract(isodow from (now() at time zone 'Asia/Jakarta')::date)::int"
)


async def streak_and_weekday(session: AsyncSession, user_id: str) -> tuple[int, int]:
    """(streak, today's WIB ISO weekday, Monday = 1) inside the caller's
    transaction, so it includes minutes just logged by the current play."""
    streak = await session.scalar(_STREAK_SQL, {"user_id": user_id})
    weekday = await session.scalar(_WEEKDAY_SQL)
    return int(streak or 0), int(weekday)


async def level_best(
    session: AsyncSession, user_id: str, course_id: int, level_position: int
) -> int:
    """Best stars stored for one level (0 if never completed)."""
    best = await session.scalar(
        select(LevelCompletion.stars).where(
            LevelCompletion.user_id == uuid.UUID(user_id),
            LevelCompletion.course_id == course_id,
            LevelCompletion.level_position == level_position,
        )
    )
    return int(best or 0)
