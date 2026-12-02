"""Lesson content: a level's ordered steps."""

from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import session as db
from ..db.models import Course, LessonStep, Level


@dataclass(frozen=True)
class StepRow:
    position: int
    kind: str
    mode_label: str
    title: str | None
    mascot_message: str | None
    content: dict[str, Any]


async def get_steps(
    course_id: int, level_position: int, session: AsyncSession | None = None
) -> list[StepRow]:
    stmt = (
        select(LessonStep)
        .where(
            LessonStep.course_id == course_id,
            LessonStep.level_position == level_position,
        )
        .order_by(LessonStep.position)
    )
    async with db.use(session) as s:
        steps = (await s.scalars(stmt)).all()
    return [
        StepRow(
            position=st.position,
            kind=st.kind,
            mode_label=st.mode_label,
            title=st.title,
            mascot_message=st.mascot_message,
            content=st.content,
        )
        for st in steps
    ]


async def list_read_paragraphs() -> list[tuple[str, str]]:
    """(level title, paragraph) for every paragraph of every READ step of an
    active course (archived courses stay out of the chat corpus).

    Used by scripts/ingest_lessons.py to build the demo chat corpus.
    """
    paragraph = (
        func.jsonb_array_elements_text(LessonStep.content["paragraphs"])
        .table_valued("value")
        .lateral("p")
    )
    stmt = (
        select(Level.title, paragraph.c.value)
        .select_from(LessonStep)
        .join(
            Level,
            (Level.course_id == LessonStep.course_id)
            & (Level.position == LessonStep.level_position),
        )
        .join(paragraph, paragraph.c.value.is_not(None))
        .join(Course, Course.id == LessonStep.course_id)
        .where(LessonStep.kind == "READ", Course.is_active)
        .order_by(LessonStep.course_id, LessonStep.level_position, LessonStep.position)
    )
    async with db.use(None) as s:
        rows = (await s.execute(stmt)).all()
    return [(title, text) for title, text in rows]


async def list_level_titles() -> list[str]:
    """Every level title, archived courses included.

    scripts/ingest_lessons.py deletes chat-corpus rows by these sources, so rows
    of archived or renamed-away courses don't linger after a re-ingest.
    """
    async with db.use(None) as s:
        return list((await s.scalars(select(Level.title).distinct())).all())
