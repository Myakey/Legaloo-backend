"""SQLAlchemy ORM models. Alembic autogenerates migrations from `Base.metadata`.

Schema changes: edit these models, then
`uv run alembic revision --autogenerate -m "..."`, review the file, and
`uv run alembic upgrade head`. Things autogenerate can't see (RLS, extensions,
expression indexes it misreads) go into the migration by hand.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    cast,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TIMESTAMP, UserDefinedType

# Must match the embedding size sent to Gemini (services/embedding_service.py).
EMBEDDING_DIM = 768


class Vector(UserDefinedType[list[float]]):
    """pgvector column. Hand-rolled to keep numpy (pulled in by the `pgvector`
    package) out of the Vercel bundle. Values go over the wire as '[1,2,3]' text."""

    cache_ok = True

    def __init__(self, dim: int) -> None:
        self.dim = dim

    def get_col_spec(self, **_: Any) -> str:
        return f"vector({self.dim})"

    def bind_expression(self, bindvalue: Any) -> Any:
        # Explicit cast so Postgres never has to guess the parameter's type.
        return cast(bindvalue, self)

    def bind_processor(self, dialect: Any):  # type: ignore[no-untyped-def]
        def process(value: list[float] | None) -> str | None:
            return None if value is None else "[" + ",".join(map(str, value)) + "]"

        return process

    def result_processor(self, dialect: Any, coltype: Any):  # type: ignore[no-untyped-def]
        def process(value: str | None) -> list[float] | None:
            return None if value is None else [float(x) for x in value[1:-1].split(",")]

        return process


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "daily_goal_minutes > 0", name="users_daily_goal_minutes_check"
        ),
        CheckConstraint("role in ('LEARNER', 'ADMIN')", name="users_role_check"),
        CheckConstraint(
            "education_level in ('SD', 'SMP', 'SMA')",
            name="users_education_level_check",
        ),
        Index("users_email_lower_key", func.lower(text("email")), unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    name: Mapped[str] = mapped_column(Text)
    email: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)  # bcrypt, never plaintext
    daily_goal_minutes: Mapped[int] = mapped_column(Integer, server_default="10")
    role: Mapped[str] = mapped_column(Text, server_default="LEARNER")  # LEARNER | ADMIN
    # SD | SMP | SMA. Chosen once (at registration, or once by older accounts) and
    # then immutable: the trg_lock_education_level trigger (migration 0004) refuses
    # any change once it is set.
    education_level: Mapped[str | None] = mapped_column(Text)
    education_level_set_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True)
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )


class Course(Base):
    """One chapter (bab) of one jenjang. `number` is 1..n among the active courses
    of the same jenjang. Inactive (archived) courses are kept for their history
    but never shown to learners."""

    __tablename__ = "courses"
    __table_args__ = (
        CheckConstraint(
            "education_level in ('SD', 'SMP', 'SMA')",
            name="courses_education_level_check",
        ),
        Index(
            "courses_level_number",
            "education_level",
            "number",
            unique=True,
            postgresql_where=text("is_active and education_level is not null"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text)
    unit_number: Mapped[int] = mapped_column(Integer, server_default="1")
    unit_label: Mapped[str] = mapped_column(Text)
    education_level: Mapped[str | None] = mapped_column(Text)  # null = old content
    is_active: Mapped[bool] = mapped_column(server_default="true")
    objectives: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
    legal_basis: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")


class Level(Base):
    __tablename__ = "levels"
    __table_args__ = (
        CheckConstraint("position > 0", name="levels_position_check"),
        CheckConstraint("type in ('LESSON', 'PRACTICE')", name="levels_type_check"),
        CheckConstraint(
            "unit_kind in "
            "('INTRO', 'ILLUSTRATED', 'QUIZ', 'ADVANCED', 'PRACTICE', 'EXAM')",
            name="levels_unit_kind_check",
        ),
    )

    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True
    )
    # Exposed to the app as LevelNode.id.
    position: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=False
    )
    type: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    # Unit of a 5-unit chapter; null for old content (old LESSON/PRACTICE rules).
    unit_kind: Mapped[str | None] = mapped_column(Text)


class LessonStep(Base):
    __tablename__ = "lesson_steps"
    __table_args__ = (
        ForeignKeyConstraint(
            ["course_id", "level_position"],
            ["levels.course_id", "levels.position"],
            name="lesson_steps_course_id_level_position_fkey",
            ondelete="CASCADE",
            onupdate="CASCADE",  # admin renumbering moves steps/completions too
        ),
        UniqueConstraint("course_id", "level_position", "position"),
        CheckConstraint("position > 0", name="lesson_steps_position_check"),
        CheckConstraint(
            "kind in ('READ', 'EXAMPLES', 'QUIZ', 'SPOT', 'IMAGE', 'CASE', 'DRAG')",
            name="lesson_steps_kind_check",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    course_id: Mapped[int] = mapped_column(Integer)
    level_position: Mapped[int] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(Text)
    mode_label: Mapped[str] = mapped_column(
        Text
    )  # 'MODE BACA' | 'MODE KUIS' | 'MODE MAIN'
    title: Mapped[str | None] = mapped_column(Text)
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)  # keys already camelCase
    mascot_message: Mapped[str | None] = mapped_column(Text)


class LevelCompletion(Base):
    __tablename__ = "level_completions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["course_id", "level_position"],
            ["levels.course_id", "levels.position"],
            name="level_completions_course_id_level_position_fkey",
            ondelete="CASCADE",
            onupdate="CASCADE",  # admin renumbering moves steps/completions too
        ),
        Index("level_completions_user_recent", "user_id", text("completed_at desc")),
        CheckConstraint("stars between 0 and 3", name="level_completions_stars_check"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    course_id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=False
    )
    level_position: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=False
    )
    correct: Mapped[bool] = mapped_column(server_default="true")
    completed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )
    # Best result over all plays (1-3 once completed). Never goes down.
    stars: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    # When `stars` last increased: the leaderboard tie-break.
    stars_updated_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))


class ExamAttempt(Base):
    """Every submitted chapter exam. Attempt 1 is the recorded score; the level is
    COMPLETED (a level_completions row exists) once any attempt passed."""

    __tablename__ = "exam_attempts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["course_id", "level_position"],
            ["levels.course_id", "levels.position"],
            name="exam_attempts_course_id_level_position_fkey",
            ondelete="CASCADE",
            onupdate="CASCADE",
        ),
        UniqueConstraint("user_id", "course_id", "level_position", "attempt_number"),
        CheckConstraint("score between 0 and 100", name="exam_attempts_score_check"),
        CheckConstraint("attempt_number > 0", name="exam_attempts_attempt_check"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE")
    )
    course_id: Mapped[int] = mapped_column(Integer)
    level_position: Mapped[int] = mapped_column(Integer)
    attempt_number: Mapped[int] = mapped_column(Integer)  # 1 = first attempt
    score: Mapped[int] = mapped_column(Integer)
    correct_count: Mapped[int] = mapped_column(Integer)
    total: Mapped[int] = mapped_column(Integer)
    answers: Mapped[list[int | None]] = mapped_column(
        JSONB
    )  # option index per question
    passed: Mapped[bool]
    minutes_spent: Mapped[int] = mapped_column(Integer, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )


class StudyLog(Base):
    __tablename__ = "study_log"
    __table_args__ = (CheckConstraint("minutes >= 0", name="study_log_minutes_check"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    study_date: Mapped[date] = mapped_column(Date, primary_key=True)  # Asia/Jakarta day
    minutes: Mapped[int] = mapped_column(Integer, server_default="0")


class JudgeCase(Base):
    """A "Jadi Hakim" case. Unlocks when every level of its course is completed."""

    __tablename__ = "judge_cases"
    __table_args__ = (
        UniqueConstraint("course_id", "position"),
        CheckConstraint("position > 0", name="judge_cases_position_check"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text)
    scenario: Mapped[str] = mapped_column(Text)
    # [{text, correct}] x4, exactly one correct (same shape as a QUIZ). The app
    # grades the verdict offline, so it is sent to the app like quiz answers.
    options: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    # Shown after the verdict: why the right verdict is right.
    explanation: Mapped[str] = mapped_column(Text)
    # 2-3 admin-written points the reasoning should cover (the AI grading rubric).
    key_points: Mapped[list[str]] = mapped_column(JSONB)


class JudgeAttempt(Base):
    """Best Judge result per user and case. Stars never go down."""

    __tablename__ = "judge_attempts"
    __table_args__ = (
        CheckConstraint(
            "best_stars between 0 and 3", name="judge_attempts_stars_check"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    case_id: Mapped[int] = mapped_column(
        ForeignKey("judge_cases.id", ondelete="CASCADE"), primary_key=True
    )
    best_stars: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    verdict_correct: Mapped[bool] = mapped_column(server_default="false")
    points_covered: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    stars_updated_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )


class AiTokenUsage(Base):
    """Token Hakim spent per user per WIB day. The daily allowance is computed."""

    __tablename__ = "ai_token_usage"
    __table_args__ = (CheckConstraint("used >= 0", name="ai_token_usage_used_check"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    usage_date: Mapped[date] = mapped_column(Date, primary_key=True)  # Asia/Jakarta day
    used: Mapped[int] = mapped_column(Integer, server_default="0")


class SyncEvent(Base):
    """Client-generated ids of results already applied, so a retried or re-synced
    offline result is never counted twice (minutes would double otherwise)."""

    __tablename__ = "sync_events"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    client_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    kind: Mapped[str] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )


class BorderCatalog(Base):
    """Avatar borders sold in the shop. `id` is the key the app draws by: never
    rename one. Seeded by migration 0005 with the app's 6 launch borders."""

    __tablename__ = "border_catalog"
    __table_args__ = (
        CheckConstraint("price > 0", name="border_catalog_price_check"),
        CheckConstraint(
            "tier in ('SIMPLE', 'GRADIENT', 'PATTERN')",
            name="border_catalog_tier_check",
        ),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    price: Mapped[int] = mapped_column(Integer)
    tier: Mapped[str] = mapped_column(Text)
    style: Mapped[dict[str, Any]] = mapped_column(JSONB)  # colours for the app
    active: Mapped[bool] = mapped_column(server_default="true")
    sort: Mapped[int] = mapped_column(Integer, server_default="0")


class UserWallet(Base):
    """Coins, equipped border and bio. Created on first use (wallet_repository.ensure),
    which also pays the stars earned before coins existed."""

    __tablename__ = "user_wallet"
    __table_args__ = (CheckConstraint("coins >= 0", name="user_wallet_coins_check"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    coins: Mapped[int] = mapped_column(Integer, server_default="0")
    equipped_border: Mapped[str | None] = mapped_column(ForeignKey("border_catalog.id"))
    bio: Mapped[str] = mapped_column(String(120), server_default="")
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )


class UserBorder(Base):
    __tablename__ = "user_borders"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    border_id: Mapped[str] = mapped_column(
        ForeignKey("border_catalog.id"), primary_key=True
    )
    bought_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )
    price_paid: Mapped[int] = mapped_column(Integer)


class StarPayout(Base):
    """Stars already paid in coins per source, so a result is never paid twice.
    source = 'level:<courseId>:<position>' or 'judge:<caseId>'."""

    __tablename__ = "star_payouts"
    __table_args__ = (
        CheckConstraint("paid_stars between 0 and 3", name="star_payouts_paid_check"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    source: Mapped[str] = mapped_column(Text, primary_key=True)
    paid_stars: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )


class CoinLedger(Base):
    """Every coin change (+ earned, - spent), for audit and debugging."""

    __tablename__ = "coin_ledger"
    __table_args__ = (
        CheckConstraint(
            "reason in ('STARS', 'BUY_BORDER', 'MIGRATION')",
            name="coin_ledger_reason_check",
        ),
        Index("coin_ledger_user_recent", "user_id", text("created_at desc")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE")
    )
    delta: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)  # STARS | BUY_BORDER | MIGRATION
    source: Mapped[str | None] = mapped_column(
        Text
    )  # 'level:101:3', 'border:solid_blue'
    multiplier: Mapped[Decimal | None] = mapped_column(Numeric(3, 1))
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        Index(
            "documents_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    content: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)  # citable name, shown to users
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
