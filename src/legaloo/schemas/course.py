from typing import Any, Literal
from uuid import UUID

from pydantic import Field

from .base import CamelModel

LevelType = Literal["LESSON", "PRACTICE"]
LevelStateName = Literal["COMPLETED", "ACTIVE", "LOCKED"]
StepKind = Literal["READ", "EXAMPLES", "QUIZ", "SPOT", "IMAGE", "CASE", "DRAG"]
UnitKind = Literal["INTRO", "ILLUSTRATED", "QUIZ", "ADVANCED", "PRACTICE", "EXAM"]


class LevelNode(CamelModel):
    id: int
    type: LevelType
    state: LevelStateName
    title: str
    stars: int = 0  # best result, 0 until completed
    # Unit of a 5-unit chapter; null for old content.
    unit_kind: UnitKind | None = None
    # EXAM only: the recorded score (first attempt), null until attempted.
    exam_score: int | None = None


class Course(CamelModel):
    id: int
    number: int
    title: str
    progress: float
    unit_label: str
    is_current: bool
    levels: list[LevelNode]
    stars: int = 0
    max_stars: int = 0  # 3 per level that can give stars (QUIZ, PRACTICE, EXAM units)
    education_level: str | None = None
    objectives: list[str] = Field(default_factory=list)  # "Tujuan pembelajaran"
    legal_basis: list[str] = Field(default_factory=list)  # "Dasar hukum"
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


class ExamInfo(CamelModel):
    recorded_score: int | None  # first attempt, never overwritten
    attempt_count: int
    passed: bool  # some attempt reached the passing score
    passing_score: int
    question_count: int


class Lesson(CamelModel):
    course_id: int
    level_id: int
    type: LevelType
    title: str
    steps: list[LessonStep]
    unit_kind: UnitKind | None = None
    # EXAM levels only. Their QUIZ steps come without `correct`, `explanation` and
    # the feedback texts: the exam is graded by POST .../exam.
    exam: ExamInfo | None = None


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
    # Coins for the stars above the best already paid (0 on a replay or a retry).
    coins_earned: int = 0
    coin_multiplier: float = 1.0
    coins_balance: int | None = None


class ExamSubmitRequest(CamelModel):
    # Chosen option index (0-3) per question in step order; null = left blank.
    answers: list[int | None] = Field(max_length=50)
    minutes_spent: int = 0  # clamped to 0..60


class ExamReviewItem(CamelModel):
    position: int  # step position
    selected_index: int | None
    correct_index: int
    correct: bool
    explanation: str | None


class ExamResult(CamelModel):
    score: int  # 0-100 (correct x 10 with 10 questions)
    correct_count: int
    total: int
    passing_score: int
    attempt_number: int
    is_first_attempt: bool
    recorded_score: int  # always the first attempt's score
    passed: bool  # this attempt reached the passing score
    exam_passed: bool  # some attempt ever did: the level is COMPLETED
    next_course_unlocked: bool  # this attempt opened the next chapter
    stars: int  # what this attempt's score is worth (0 if it failed)
    best_stars: int  # kept on the level: from the first attempt that passed
    review: list[ExamReviewItem]
    course: Course
    progress: UserProgress
    coins_earned: int = 0
    coin_multiplier: float = 1.0
    coins_balance: int | None = None
