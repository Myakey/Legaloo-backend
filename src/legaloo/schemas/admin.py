"""Admin (content authoring) request/response models. camelCase on the wire.

Requests are typed loosely (plain str/list/dict) on purpose: the rules live in
services/admin_service.py so every rejection carries an Indonesian message and
the dotted path of the bad field, which the Next.js form shows inline.
"""

from typing import Any

from pydantic import Field

from .base import CamelModel
from .course import LevelType, UnitKind

# --------------------------------------------------------------------- requests


class StepIn(CamelModel):
    kind: str  # READ | EXAMPLES | QUIZ | SPOT | IMAGE | CASE | DRAG (GET /admin/meta)
    title: str | None = None
    mascot_message: str | None = None
    content: dict[str, Any] = Field(default_factory=dict)


class CourseCreate(CamelModel):
    title: str = ""
    # SD | SMP | SMA. Required; fixed after creation.
    education_level: str = ""
    unit_number: int = 1
    # Defaults to "BAB <number>".
    unit_label: str | None = None
    objectives: list[str] = Field(default_factory=list)
    legal_basis: list[str] = Field(default_factory=list)


class CourseUpdate(CamelModel):
    title: str | None = None
    unit_number: int | None = None
    unit_label: str | None = None
    objectives: list[str] | None = None
    legal_basis: list[str] | None = None
    # false archives the course (hidden from learners, progress kept).
    is_active: bool | None = None


class CourseOrder(CamelModel):
    # Every active course id of ONE jenjang, in the new order.
    course_ids: list[int]


class LevelCreate(CamelModel):
    type: str = ""  # may be omitted when unitKind is given (it fixes the type)
    unit_kind: str | None = None  # INTRO | ILLUSTRATED | QUIZ | ADVANCED | EXAM
    title: str = ""
    # 1-based slot to insert at; later levels shift down. Omit to append.
    position: int | None = None
    # A level is created with its steps, so learners never see an empty lesson.
    steps: list[StepIn] = Field(default_factory=list)


class LevelUpdate(CamelModel):
    type: str | None = None
    title: str | None = None
    # Send null to remove the unit kind (only if the field is present).
    unit_kind: str | None = None


class StepsReplace(CamelModel):
    steps: list[StepIn]
    # Optional: change the level type and/or unit kind in the same call, so the
    # level can switch shape together with steps that fit it. unitKind null
    # (sent explicitly) removes the unit kind.
    type: str | None = None
    unit_kind: str | None = None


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
    unit_kind: UnitKind | None = None
    title: str
    step_count: int


class AdminLevel(CamelModel):
    course_id: int
    position: int
    type: LevelType
    unit_kind: UnitKind | None = None
    title: str
    steps: list[StepOut]


class CourseSummary(CamelModel):
    id: int
    number: int  # 1..n within its jenjang (among active courses)
    title: str
    unit_number: int
    unit_label: str
    education_level: str | None  # null = old content without a jenjang
    is_active: bool
    objectives: list[str]
    legal_basis: list[str]
    level_count: int
    # Learners only see active courses of their jenjang with at least one level.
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

    education_levels: list[str]
    level_types: list[str]
    unit_kinds: list[IllustrationOut]  # key + label, e.g. QUIZ "Unit 3: Kuis singkat"
    unit_types: dict[str, str]  # unit kind -> the level type it requires
    quiz_categories: list[IllustrationOut]
    drag_scenes: list[IllustrationOut]
    drag_reactions: list[IllustrationOut]
    exam_questions: int
    step_kinds: list[str]
    mode_labels: dict[str, str]
    example_tones: list[str]
    illustrations: list[IllustrationOut]
    scenes: list[SceneOut]
    rules: dict[str, str]
