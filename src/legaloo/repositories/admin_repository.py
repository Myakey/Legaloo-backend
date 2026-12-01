"""Content authoring: courses, levels and lesson steps.

Invariants kept here (the app depends on them):
- levels.position is 1..n with no gaps within a course (it is the app's LevelNode.id),
- courses.number is 1..n with no gaps (display order),
- a level's steps are 1..n and are always replaced as a whole.

Renumbering moves rows out of the way (+OFFSET) before writing the final values,
because the unique keys aren't deferrable. lesson_steps and level_completions
follow a level's new position through ON UPDATE CASCADE (migration 0002).

Every mutation locks the course row first (`for update`), so two admins editing
the same course are serialized instead of corrupting the numbering.
"""

from collections.abc import Sequence
from dataclasses import dataclass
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


@dataclass(frozen=True)
class CourseRow:
    id: int
    number: int
    title: str
    unit_number: int
    unit_label: str
    levels: list[LevelRow]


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
        select(Level.position, Level.type, Level.title, step_count)
        .where(Level.course_id == course_id)
        .order_by(Level.position)
    )
    return [LevelRow(p, t, title, n) for p, t, title, n in rows]


async def _course(s: AsyncSession, course_id: int) -> CourseRow | None:
    c = await s.get(Course, course_id)
    if c is None:
        return None
    return CourseRow(
        c.id, c.number, c.title, c.unit_number, c.unit_label, await _levels(s, c.id)
    )


async def list_courses() -> list[CourseRow]:
    async with db.use(None) as s:
        ids = (await s.scalars(select(Course.id).order_by(Course.number))).all()
        return [c for i in ids if (c := await _course(s, i)) is not None]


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


async def _renumber_courses(s: AsyncSession, ordered_ids: Sequence[int]) -> None:
    await s.execute(update(Course).values(number=Course.number + _OFFSET))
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
    title: str, unit_number: int, unit_label: str | None
) -> CourseRow:
    async with db.transaction() as s:
        # Serialize course creation so two admins can't pick the same id/number.
        await s.execute(select(func.pg_advisory_xact_lock(4_242_001)))
        next_id = (await s.scalar(select(func.coalesce(func.max(Course.id), 0)))) + 1
        number = (await s.scalar(select(func.coalesce(func.max(Course.number), 0)))) + 1
        label = unit_label or f"KURSUS {number}, UNIT {unit_number}"
        s.add(
            Course(
                id=next_id,
                number=number,
                title=title,
                unit_number=unit_number,
                unit_label=label,
            )
        )
        await s.flush()
        return await _course(s, next_id)  # type: ignore[return-value]


async def update_course(course_id: int, values: dict[str, Any]) -> CourseRow | None:
    async with db.transaction() as s:
        if not await lock_course(s, course_id):
            return None
        if values:
            await s.execute(
                update(Course).where(Course.id == course_id).values(**values)
            )
        return await _course(s, course_id)


async def delete_course(course_id: int) -> bool:
    """Deletes the course, its levels, steps and every learner's completions in it."""
    async with db.transaction() as s:
        await s.execute(select(func.pg_advisory_xact_lock(4_242_001)))
        result = await s.execute(delete(Course).where(Course.id == course_id))
        if not result.rowcount:
            return False
        remaining = (await s.scalars(select(Course.id).order_by(Course.number))).all()
        await _renumber_courses(s, remaining)
        return True


async def reorder_courses(ordered_ids: Sequence[int]) -> list[int] | None:
    """Returns the current ids if `ordered_ids` isn't a permutation of them."""
    async with db.transaction() as s:
        await s.execute(select(func.pg_advisory_xact_lock(4_242_001)))
        current = (await s.scalars(select(Course.id))).all()
        if sorted(current) != sorted(ordered_ids):
            return list(current)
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
) -> None:
    """Call inside a transaction after lock_course; `position` is already clamped."""
    existing = [lv.position for lv in await _levels(s, course_id)]
    await _renumber_levels(s, course_id, {p: p + 1 for p in existing if p >= position})
    s.add(Level(course_id=course_id, position=position, type=type_, title=title))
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
