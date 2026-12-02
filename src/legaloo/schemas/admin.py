"""Admin (content authoring) request/response models. camelCase on the wire.

Requests are typed loosely (plain str/list/dict) on purpose: the rules live in
services/admin_service.py so every rejection carries an Indonesian message and
the dotted path of the bad field, which the Next.js form shows inline.
"""

from typing import Any

from pydantic import Field

from .base import CamelModel
from .course import LevelType

# --------------------------------------------------------------------- requests


class StepIn(CamelModel):
    kind: str  # READ | EXAMPLES | QUIZ | SPOT (see GET /admin/meta)
    title: str | None = None
    mascot_message: str | None = None
    content: dict[str, Any] = Field(default_factory=dict)


class CourseCreate(CamelModel):
    title: str = ""
    unit_number: int = 1
    # Defaults to "KURSUS <number>, UNIT <unitNumber>".
    unit_label: str | None = None


class CourseUpdate(CamelModel):
    title: str | None = None
    unit_number: int | None = None
    unit_label: str | None = None


class CourseOrder(CamelModel):
    course_ids: list[int]  # every course id, in the new order


class LevelCreate(CamelModel):
    type: str = ""
    title: str = ""
    # 1-based slot to insert at; later levels shift down. Omit to append.
    position: int | None = None
    # A level is created with its steps, so learners never see an empty lesson.
    steps: list[StepIn] = Field(default_factory=list)


class LevelUpdate(CamelModel):
    type: str | None = None
    title: str | None = None


class StepsReplace(CamelModel):
    steps: list[StepIn]
    # Optional: change the level type in the same call, so LESSON <-> PRACTICE
    # can be switched together with steps that fit the new type.
    type: str | None = None


class LevelOrder(CamelModel):
    positions: list[int]  # every current position, in the new order


# -------------------------------------------------------------------- responses


class StepOut(CamelModel):
    position: int
    kind: str
    mode_label: str
    title: str | None
    mascot_message: str | None
    content: dict[str, Any]


class LevelSummary(CamelModel):
    position: int  # = LevelNode.id in the app
    type: LevelType
    title: str
    step_count: int


class AdminLevel(CamelModel):
    course_id: int
    position: int
    type: LevelType
    title: str
    steps: list[StepOut]


class CourseSummary(CamelModel):
    id: int
    number: int
    title: str
    unit_number: int
    unit_label: str
    level_count: int
    # Learners only see courses with at least one level.
    visible_to_learners: bool


class AdminCourse(CourseSummary):
    levels: list[LevelSummary]


class IllustrationOut(CamelModel):
    key: str
    description: str


class SceneOut(CamelModel):
    """A SPOT scene the app can draw, with the spots that can differ."""

    key: str
    description: str
    spots: list[IllustrationOut]


class AdminMeta(CamelModel):
    """Everything the admin UI needs to build its dropdowns and inline help."""

    level_types: list[str]
    step_kinds: list[str]
    mode_labels: dict[str, str]
    example_tones: list[str]
    illustrations: list[IllustrationOut]
    scenes: list[SceneOut]
    rules: dict[str, str]
