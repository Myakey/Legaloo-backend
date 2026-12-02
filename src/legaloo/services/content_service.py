"""The offline content bundle: every course, level, step and Judge case in one
response, so the app can store it and play without a connection.

It holds no per-user state (the app computes locks from its own progress and
the cached GET /courses). `version` is a hash of the content and doubles as the
ETag, so an unchanged bundle costs a 304 and no body.
"""

import hashlib
import json

from ..repositories import game_repository
from ..schemas.game import (
    ContentBundle,
    ContentCourse,
    ContentJudgeCase,
    ContentLevel,
    ContentStep,
    JudgeOption,
)


async def bundle() -> ContentBundle:
    rows = await game_repository.content()
    courses = []
    for c in rows.courses:
        levels = [
            ContentLevel(
                id=lv.position,
                type=lv.type,
                title=lv.title,
                steps=[
                    ContentStep(
                        position=st.position,
                        kind=st.kind,
                        mode_label=st.mode_label,
                        title=st.title,
                        mascot_message=st.mascot_message,
                        content=st.content,
                    )
                    for st in rows.steps
                    if st.course_id == c.id and st.level_position == lv.position
                ],
            )
            for lv in rows.levels
            if lv.course_id == c.id
        ]
        cases = [
            ContentJudgeCase(
                id=j.id,
                position=j.position,
                title=j.title,
                scenario=j.scenario,
                options=[
                    JudgeOption(text=o["text"], correct=o["correct"]) for o in j.options
                ],
                explanation=j.explanation,
                key_point_count=len(j.key_points),
            )
            for j in rows.cases
            if j.course_id == c.id
        ]
        courses.append(
            ContentCourse(
                id=c.id,
                number=c.number,
                title=c.title,
                unit_number=c.unit_number,
                unit_label=c.unit_label,
                levels=levels,
                judge_cases=cases,
            )
        )
    payload = json.dumps(
        [c.model_dump(by_alias=True) for c in courses],
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    version = hashlib.sha256(payload.encode()).hexdigest()[:16]
    return ContentBundle(version=version, courses=courses)
