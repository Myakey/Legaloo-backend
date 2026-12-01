"""SQLAlchemy ORM models. Alembic autogenerates migrations from `Base.metadata`.

Schema changes: edit these models, then
`uv run alembic revision --autogenerate -m "..."`, review the file, and
`uv run alembic upgrade head`. Things autogenerate can't see (RLS, extensions,
expression indexes it misreads) go into the migration by hand.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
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
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )


class Course(Base):
    __tablename__ = "courses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    number: Mapped[int] = mapped_column(Integer, unique=True)
    title: Mapped[str] = mapped_column(Text)
    unit_number: Mapped[int] = mapped_column(Integer, server_default="1")
    unit_label: Mapped[str] = mapped_column(Text)


class Level(Base):
    __tablename__ = "levels"
    __table_args__ = (
        CheckConstraint("position > 0", name="levels_position_check"),
        CheckConstraint("type in ('LESSON', 'PRACTICE')", name="levels_type_check"),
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
            "kind in ('READ', 'EXAMPLES', 'QUIZ')", name="lesson_steps_kind_check"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    course_id: Mapped[int] = mapped_column(Integer)
    level_position: Mapped[int] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(Text)
    mode_label: Mapped[str] = mapped_column(Text)  # 'MODE BACA' | 'MODE KUIS'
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


class StudyLog(Base):
    __tablename__ = "study_log"
    __table_args__ = (CheckConstraint("minutes >= 0", name="study_log_minutes_check"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    study_date: Mapped[date] = mapped_column(Date, primary_key=True)  # Asia/Jakarta day
    minutes: Mapped[int] = mapped_column(Integer, server_default="0")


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
