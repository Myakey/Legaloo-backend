"""Per-user course/level state. Ported from db/queries.sql ("courses for user").

State, progress and the current course are computed here on every request,
never stored. A learner sees only the active courses of their own jenjang that
have at least one level. Within a jenjang the chapters unlock in order: a
course opens once every earlier course (by number) is completed or has its
exam passed. (The exam is normally the last level, so these are the same; the
second rule keeps a chapter open for learners who passed an exam before a
PRACTICE level was inserted in front of it.) `:course_id` optionally filters to
one course (the `cur` CTE still looks at all of them, so `is_current` is
unchanged).
"""

import json
from dataclasses import dataclass, field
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
    unit_kind: str | None = None
    exam_score: int | None = None  # recorded score (attempt 1), EXAM levels only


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
    education_level: str | None = None
    objectives: list[str] = field(default_factory=list)
    legal_basis: list[str] = field(default_factory=list)
    star_levels: int = -1  # levels that can give stars; -1 = all of them

    @property
    def all_completed(self) -> bool:
        return bool(self.levels) and all(lv.state == "COMPLETED" for lv in self.levels)

    @property
    def max_stars(self) -> int:
        n = len(self.levels) if self.star_levels < 0 else self.star_levels
        return 3 * n

    @property
    def next_unit_number(self) -> int:
        """Position of the first unfinished level (the last one when all are done)."""
        return next(
            (lv.id for lv in self.levels if lv.state != "COMPLETED"),
            self.levels[-1].id if self.levels else 1,
        )


# Kept as SQL (tested in db/queries.sql) rather than rebuilt with the expression
# API. Bind params use cast(...) because `:name::type` confuses text() parsing.
_COURSES_SQL = text("""
with vis as (
  select c.* from courses c
  where c.is_active and c.education_level = cast(:level as text)
    and exists (select 1 from levels l where l.course_id = c.id)
),
done as (
  select course_id, level_position, completed_at, stars from level_completions
  where user_id = cast(:user_id as uuid) and course_id in (select id from vis)
),
counts as (
  select v.id, v.number,
    (select count(*) from levels l where l.course_id = v.id) as n,
    (select count(*) from done d where d.course_id = v.id) as n_done,
    exists (select 1 from done d join levels l on l.course_id = d.course_id
              and l.position = d.level_position
            where d.course_id = v.id and l.unit_kind = 'EXAM') as exam_passed
  from vis v
),
opened as (
  select c.id, not exists (
    select 1 from counts p where p.number < c.number
      and p.n_done < p.n and not p.exam_passed) as is_open
  from counts c
),
exam as (
  select course_id, level_position, score from exam_attempts
  where user_id = cast(:user_id as uuid) and attempt_number = 1
),
judge as (
  select j.course_id, count(*) as n, coalesce(sum(a.best_stars), 0) as s
  from judge_cases j
  left join judge_attempts a on a.case_id = j.id and a.user_id = cast(:user_id as uuid)
  group by j.course_id
),
cur as (
  select coalesce(
    (select d.course_id from done d join counts t on t.id = d.course_id
       where t.n_done < t.n order by d.completed_at desc limit 1),
    (select id from counts where n_done < n order by number limit 1),
    (select id from vis order by number limit 1)) as course_id
)
select c.id, c.number, c.title, c.unit_number, c.unit_label, c.education_level,
  c.objectives, c.legal_basis,
  round((count(d.level_position)::numeric / count(l.position)),2) as progress,
  c.id = (select course_id from cur) as is_current,
  coalesce(sum(d.stars), 0) as stars,
  count(*) filter (where l.unit_kind is null
                   or l.unit_kind in ('QUIZ', 'PRACTICE', 'EXAM')) as star_levels,
  coalesce((select n from judge where judge.course_id = c.id), 0) as judge_case_count,
  coalesce((select s from judge where judge.course_id = c.id), 0) as judge_stars,
  json_agg(json_build_object('id', l.position, 'type', l.type, 'title', l.title,
     'unit_kind', l.unit_kind, 'exam_score', e.score,
     'stars', coalesce(d.stars, 0), 'state',
     case when d.level_position is not null then 'COMPLETED'
          when o.is_open and l.position = (select min(l2.position) from levels l2 where l2.course_id=c.id
               and not exists (select 1 from done d3 where d3.course_id=l2.course_id and d3.level_position=l2.position)) then 'ACTIVE'
          else 'LOCKED' end) order by l.position) as levels
from vis c
join levels l on l.course_id = c.id
join opened o on o.id = c.id
left join done d on d.course_id = l.course_id and d.level_position = l.position
left join exam e on e.course_id = l.course_id and e.level_position = l.position
  and l.unit_kind = 'EXAM'
where (cast(:course_id as int) is null or c.id = cast(:course_id as int))
group by c.id, c.number, c.title, c.unit_number, c.unit_label, c.education_level,
  c.objectives, c.legal_basis, o.is_open
order by c.number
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
        education_level=r["education_level"],
        objectives=list(r["objectives"] or []),
        legal_basis=list(r["legal_basis"] or []),
        star_levels=int(r["star_levels"]),
    )


async def list_for_user(
    user_id: str, level: str | None, session: AsyncSession | None = None
) -> list[CourseState]:
    """The learner's courses: active, of their jenjang `level`, in order."""
    async with db.use(session) as s:
        result = await s.execute(
            _COURSES_SQL, {"user_id": user_id, "level": level, "course_id": None}
        )
        rows = result.mappings().all()
    return [_course(r) for r in rows]


async def get_for_user(
    user_id: str, level: str | None, course_id: int, session: AsyncSession | None = None
) -> CourseState | None:
    """None if the course doesn't exist, is archived, or belongs to another jenjang."""
    async with db.use(session) as s:
        result = await s.execute(
            _COURSES_SQL, {"user_id": user_id, "level": level, "course_id": course_id}
        )
        r = result.mappings().first()
    return _course(r) if r is not None else None
