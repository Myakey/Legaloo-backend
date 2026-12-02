"""Content authoring: courses, levels and lesson steps.

Invariants kept here (the app depends on them):
- levels.position is 1..n with no gaps within a course (it is the app's LevelNode.id),
- courses.number is 1..n with no gaps among the active courses of one jenjang
  (display and unlock order); archived courses keep their old number,
- a level's steps are 1..n and are always replaced as a whole.

Renumbering moves rows out of the way (+OFFSET) before writing the final values,
because the unique keys aren't deferrable. lesson_steps and level_completions
follow a level's new position through ON UPDATE CASCADE (migration 0002).

Every mutation locks the course row first (`for update`), so two admins editing
the same course are serialized instead of corrupting the numbering.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import session as db
from ..db.models import Course, LessonStep, Level

_OFFSET = 10_000


@dataclass(frozen=True)
class StepData:
    kind: str
    mode_label: str
    title: str | None
    mascot_message: str | None
    content: dict[str, Any]


@dataclass(frozen=True)
class LevelRow:
    position: int
    type: str
    title: str
    step_count: int
    unit_kind: str | None = None


@dataclass(frozen=True)
class CourseRow:
    id: int
    number: int
    title: str
    unit_number: int
    unit_label: str
    levels: list[LevelRow]
    education_level: str | None = None
    is_active: bool = True
    objectives: list[str] = field(default_factory=list)
    legal_basis: list[str] = field(default_factory=list)


_LEVEL_ORDER = {"SD": 0, "SMP": 1, "SMA": 2}


# ------------------------------------------------------------------------ reads


async def _levels(s: AsyncSession, course_id: int) -> list[LevelRow]:
    step_count = (
        select(func.count())
        .where(
            LessonStep.course_id == Level.course_id,
            LessonStep.level_position == Level.position,
        )
        .scalar_subquery()
    )
    rows = await s.execute(
        select(Level.position, Level.type, Level.title, step_count, Level.unit_kind)
        .where(Level.course_id == course_id)
        .order_by(Level.position)
    )
    return [LevelRow(p, t, title, n, uk) for p, t, title, n, uk in rows]


async def _course(s: AsyncSession, course_id: int) -> CourseRow | None:
    c = await s.get(Course, course_id)
    if c is None:
        return None
    return CourseRow(
        c.id,
        c.number,
        c.title,
        c.unit_number,
        c.unit_label,
        await _levels(s, c.id),
        c.education_level,
        c.is_active,
        list(c.objectives or []),
        list(c.legal_basis or []),
    )


async def list_courses() -> list[CourseRow]:
    """SD, SMP, SMA, then old courses without a jenjang; active first, by number."""
    async with db.use(None) as s:
        ids = (await s.scalars(select(Course.id))).all()
        rows = [c for i in ids if (c := await _course(s, i)) is not None]
    return sorted(
        rows,
        key=lambda c: (
            _LEVEL_ORDER.get(c.education_level or "", 3),
            not c.is_active,
            c.number,
            c.id,
        ),
    )


async def get_course(
    course_id: int, session: AsyncSession | None = None
) -> CourseRow | None:
    async with db.use(session) as s:
        return await _course(s, course_id)


async def get_steps(
    course_id: int, position: int, session: AsyncSession | None = None
) -> list[StepData]:
    async with db.use(session) as s:
        steps = await s.scalars(
            select(LessonStep)
            .where(
                LessonStep.course_id == course_id,
                LessonStep.level_position == position,
            )
            .order_by(LessonStep.position)
        )
        return [
            StepData(st.kind, st.mode_label, st.title, st.mascot_message, st.content)
            for st in steps
        ]


# ---------------------------------------------------------------------- helpers


async def lock_course(s: AsyncSession, course_id: int) -> bool:
    found = await s.scalar(
        select(Course.id).where(Course.id == course_id).with_for_update()
    )
    return found is not None


async def _renumber_levels(
    s: AsyncSession, course_id: int, new_of: dict[int, int]
) -> None:
    """Move levels to new positions: new_of maps old position -> new position."""
    moving = {old: new for old, new in new_of.items() if old != new}
    if not moving:
        return
    await s.execute(
        update(Level)
        .where(Level.course_id == course_id, Level.position.in_(moving))
        .values(position=Level.position + _OFFSET)
    )
    for old, new in moving.items():
        await s.execute(
            update(Level)
            .where(Level.course_id == course_id, Level.position == old + _OFFSET)
            .values(position=new)
        )


def _group(level: str | None):  # type: ignore[no-untyped-def]
    """Active courses of one jenjang (None = old courses without one)."""
    same = (
        Course.education_level.is_(None)
        if level is None
        else Course.education_level == level
    )
    return [Course.is_active, same]


async def _active_ids(s: AsyncSession, level: str | None) -> list[int]:
    stmt = select(Course.id).where(*_group(level)).order_by(Course.number, Course.id)
    return list((await s.scalars(stmt)).all())


async def _renumber_courses(s: AsyncSession, ordered_ids: Sequence[int]) -> None:
    """Number these courses 1..n in this order (one jenjang's active courses)."""
    if not ordered_ids:
        return
    await s.execute(
        update(Course)
        .where(Course.id.in_(ordered_ids))
        .values(number=Course.number + _OFFSET)
    )
    for number, cid in enumerate(ordered_ids, start=1):
        await s.execute(update(Course).where(Course.id == cid).values(number=number))


async def _write_steps(
    s: AsyncSession, course_id: int, position: int, steps: Sequence[StepData]
) -> None:
    await s.execute(
        delete(LessonStep).where(
            LessonStep.course_id == course_id, LessonStep.level_position == position
        )
    )
    if steps:
        await s.execute(
            insert(LessonStep),
            [
                {
                    "course_id": course_id,
                    "level_position": position,
                    "position": i,
                    "kind": st.kind,
                    "mode_label": st.mode_label,
                    "title": st.title,
                    "mascot_message": st.mascot_message,
                    "content": st.content,
                }
                for i, st in enumerate(steps, start=1)
            ],
        )


# ---------------------------------------------------------------------- courses


async def create_course(
    title: str,
    unit_number: int,
    unit_label: str | None,
    education_level: str,
    objectives: list[str],
    legal_basis: list[str],
) -> CourseRow:
    async with db.transaction() as s:
        # Serialize course creation so two admins can't pick the same id/number.
        await s.execute(select(func.pg_advisory_xact_lock(4_242_001)))
        next_id = (await s.scalar(select(func.coalesce(func.max(Course.id), 0)))) + 1
        number = len(await _active_ids(s, education_level)) + 1
        label = unit_label or f"BAB {number}"
        s.add(
            Course(
                id=next_id,
                number=number,
                title=title,
                unit_number=unit_number,
                unit_label=label,
                education_level=education_level,
                is_active=True,
                objectives=objectives,
                legal_basis=legal_basis,
            )
        )
        await s.flush()
        return await _course(s, next_id)  # type: ignore[return-value]


async def update_course(course_id: int, values: dict[str, Any]) -> CourseRow | None:
    """`is_active` archives or restores: a restored course goes last in its
    jenjang, and an archived one closes the gap it leaves."""
    async with db.transaction() as s:
        await s.execute(select(func.pg_advisory_xact_lock(4_242_001)))
        c = await s.get(Course, course_id, with_for_update=True)
        if c is None:
            return None
        level, was_active = c.education_level, c.is_active
        if values.get("is_active") is True and not was_active:
            values["number"] = len(await _active_ids(s, level)) + 1
        if values:
            await s.execute(
                update(Course).where(Course.id == course_id).values(**values)
            )
        if values.get("is_active") is False and was_active:
            await _renumber_courses(s, await _active_ids(s, level))
        s.expire_all()
        return await _course(s, course_id)


async def delete_course(course_id: int) -> bool:
    """Deletes the course, its levels, steps and every learner's completions in it."""
    async with db.transaction() as s:
        await s.execute(select(func.pg_advisory_xact_lock(4_242_001)))
        level = await s.scalar(
            select(Course.education_level).where(Course.id == course_id)
        )
        result = await s.execute(delete(Course).where(Course.id == course_id))
        if not result.rowcount:
            return False
        await _renumber_courses(s, await _active_ids(s, level))
        return True


async def reorder_courses(ordered_ids: Sequence[int]) -> list[int] | None:
    """`ordered_ids` must be every active course of one jenjang. Returns the
    expected ids when they aren't."""
    async with db.transaction() as s:
        await s.execute(select(func.pg_advisory_xact_lock(4_242_001)))
        if not ordered_ids:
            return []
        first = await s.get(Course, ordered_ids[0])
        if first is None:
            return []
        current = await _active_ids(s, first.education_level)
        if sorted(current) != sorted(ordered_ids):
            return current
        await _renumber_courses(s, ordered_ids)
        return None


# ----------------------------------------------------------------------- levels


async def create_level(
    s: AsyncSession,
    course_id: int,
    position: int,
    type_: str,
    title: str,
    steps: Sequence[StepData],
    unit_kind: str | None = None,
) -> None:
    """Call inside a transaction after lock_course; `position` is already clamped."""
    existing = [lv.position for lv in await _levels(s, course_id)]
    await _renumber_levels(s, course_id, {p: p + 1 for p in existing if p >= position})
    s.add(
        Level(
            course_id=course_id,
            position=position,
            type=type_,
            title=title,
            unit_kind=unit_kind,
        )
    )
    await s.flush()
    await _write_steps(s, course_id, position, steps)


async def update_level(
    s: AsyncSession, course_id: int, position: int, values: dict[str, Any]
) -> None:
    if values:
        await s.execute(
            update(Level)
            .where(Level.course_id == course_id, Level.position == position)
            .values(**values)
        )


async def replace_steps(
    s: AsyncSession, course_id: int, position: int, steps: Sequence[StepData]
) -> None:
    await _write_steps(s, course_id, position, steps)


async def delete_level(s: AsyncSession, course_id: int, position: int) -> None:
    """Deletes the level (its steps and completions cascade) and closes the gap."""
    await s.execute(
        delete(Level).where(Level.course_id == course_id, Level.position == position)
    )
    remaining = [lv.position for lv in await _levels(s, course_id)]
    await _renumber_levels(
        s, course_id, {p: i for i, p in enumerate(remaining, start=1)}
    )


async def reorder_levels(
    s: AsyncSession, course_id: int, ordered: Sequence[int]
) -> None:
    await _renumber_levels(s, course_id, {p: i for i, p in enumerate(ordered, start=1)})
