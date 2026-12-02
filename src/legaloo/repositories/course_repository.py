"""Per-user course/level state. Ported from db/queries.sql ("courses for user").

State, progress and the current course are computed here on every request,
never stored. Differences from queries.sql are additive only: the level
`title` and `c.unit_number` are selected, `:course_id` optionally filters to one
course (the `cur` CTE still looks at all courses, so `is_current` is unchanged),
and best stars per level plus the course's Judge totals are added.
"""

import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import session as db


@dataclass(frozen=True)
class LevelState:
    id: int
    type: str
    state: str
    title: str
    stars: int = 0


@dataclass(frozen=True)
class CourseState:
    id: int
    number: int
    title: str
    unit_number: int
    unit_label: str
    progress: float
    is_current: bool
    levels: list[LevelState]
    stars: int = 0
    judge_case_count: int = 0
    judge_stars: int = 0

    @property
    def all_completed(self) -> bool:
        return bool(self.levels) and all(lv.state == "COMPLETED" for lv in self.levels)


# Kept as SQL (tested in db/queries.sql) rather than rebuilt with the expression
# API. Bind params use cast(...) because `:name::type` confuses text() parsing.
_COURSES_SQL = text("""
with done as (
  select course_id, level_position, completed_at, stars from level_completions where user_id = cast(:user_id as uuid)
),
judge as (
  select j.course_id, count(*) as n, coalesce(sum(a.best_stars), 0) as s
  from judge_cases j
  left join judge_attempts a on a.case_id = j.id and a.user_id = cast(:user_id as uuid)
  group by j.course_id
),
cur as (
  select coalesce(
    (select d.course_id from done d
       join (select course_id, count(*) n from levels group by course_id) t using (course_id)
       where (select count(*) from done d2 where d2.course_id = d.course_id) < t.n
       order by d.completed_at desc limit 1),
    (select c.id from courses c where exists (select 1 from levels l where l.course_id=c.id
        and not exists (select 1 from done d where d.course_id=l.course_id and d.level_position=l.position)) order by c.number limit 1),
    (select min(id) from courses)) as course_id
)
select c.id, c.number, c.title, c.unit_number, c.unit_label,
  round((count(d.level_position)::numeric / count(l.position)),2) as progress,
  c.id = (select course_id from cur) as is_current,
  coalesce(sum(d.stars), 0) as stars,
  coalesce((select n from judge where judge.course_id = c.id), 0) as judge_case_count,
  coalesce((select s from judge where judge.course_id = c.id), 0) as judge_stars,
  json_agg(json_build_object('id', l.position, 'type', l.type, 'title', l.title,
     'stars', coalesce(d.stars, 0), 'state',
     case when d.level_position is not null then 'COMPLETED'
          when l.position = (select min(l2.position) from levels l2 where l2.course_id=c.id
               and not exists (select 1 from done d3 where d3.course_id=l2.course_id and d3.level_position=l2.position)) then 'ACTIVE'
          else 'LOCKED' end) order by l.position) as levels
from courses c join levels l on l.course_id=c.id
left join done d on d.course_id=l.course_id and d.level_position=l.position
where (cast(:course_id as int) is null or c.id = cast(:course_id as int))
group by c.id order by c.number
""")


def _course(r: Any) -> CourseState:
    levels = json.loads(r["levels"]) if isinstance(r["levels"], str) else r["levels"]
    return CourseState(
        id=r["id"],
        number=r["number"],
        title=r["title"],
        unit_number=r["unit_number"],
        unit_label=r["unit_label"],
        progress=float(r["progress"]),
        is_current=r["is_current"],
        levels=[LevelState(**lv) for lv in levels],
        stars=int(r["stars"]),
        judge_case_count=int(r["judge_case_count"]),
        judge_stars=int(r["judge_stars"]),
    )


async def list_for_user(
    user_id: str, session: AsyncSession | None = None
) -> list[CourseState]:
    async with db.use(session) as s:
        result = await s.execute(_COURSES_SQL, {"user_id": user_id, "course_id": None})
        rows = result.mappings().all()
    return [_course(r) for r in rows]


async def get_for_user(
    user_id: str, course_id: int, session: AsyncSession | None = None
) -> CourseState | None:
    async with db.use(session) as s:
        result = await s.execute(
            _COURSES_SQL, {"user_id": user_id, "course_id": course_id}
        )
        r = result.mappings().first()
    return _course(r) if r is not None else None
