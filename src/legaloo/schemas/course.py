from typing import Any, Literal
from uuid import UUID

from pydantic import Field

from .base import CamelModel

LevelType = Literal["LESSON", "PRACTICE"]
LevelStateName = Literal["COMPLETED", "ACTIVE", "LOCKED"]
StepKind = Literal["READ", "EXAMPLES", "QUIZ", "SPOT"]


class LevelNode(CamelModel):
    id: int
    type: LevelType
    state: LevelStateName
    title: str
    stars: int = 0  # best result, 0 until completed


class Course(CamelModel):
    id: int
    number: int
    title: str
    progress: float
    unit_label: str
    is_current: bool
    levels: list[LevelNode]
    stars: int = 0
    max_stars: int = 0  # 3 per level
    # Judge Mode: unlocked once every level is completed (and the course has cases).
    judge_unlocked: bool = False
    judge_stars: int = 0
    judge_max_stars: int = 0


class DayStatus(CamelModel):
    label: str
    completed: bool


class UserProgress(CamelModel):
    user_name: str
    streak_count: int
    minutes_studied: int
    daily_goal_minutes: int
    week: list[DayStatus]
    current_course_id: int
    current_unit_number: int
    total_stars: int = 0  # levels + Judge cases, as on the leaderboard
    tokens_left: int = 0  # Token Hakim left today (WIB)
    tokens_max: int = 0  # today's allowance: 2 + min(streak, 5)


class LessonStep(CamelModel):
    position: int
    kind: StepKind
    mode_label: str
    title: str | None
    mascot_message: str | None
    # Passed through unchanged from the jsonb column; its keys are already camelCase.
    content: dict[str, Any]


class Lesson(CamelModel):
    course_id: int
    level_id: int
    type: LevelType
    title: str
    steps: list[LessonStep]


class CompleteRequest(CamelModel):
    """Raw results; the server computes the stars (services/game_rules.py).

    LESSON levels send `attempts` (tries until the challenge was right), PRACTICE
    levels send `correctCount`. Older app versions send only `correct`.
    """

    correct: bool | None = None
    attempts: int | None = Field(default=None, ge=1, le=100)
    correct_count: int | None = Field(default=None, ge=0, le=100)
    hints_used: int = Field(default=0, ge=0, le=100)
    # Clamped to 0..60 in the service rather than rejected.
    minutes_spent: int = Field(default=0)
    # Optional client-generated id. A retry with the same id is applied only once.
    client_id: UUID | None = None


class CompleteResponse(CamelModel):
    course: Course
    progress: UserProgress
    stars: int  # this play
    best_stars: int  # kept best, shown on the level map
