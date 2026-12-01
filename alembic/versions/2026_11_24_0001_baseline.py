"""Baseline schema: users, curriculum, progress, documents (RAG).

Written idempotently (`if not exists`) on purpose: it matches what the old
db/schema.sql already created in Supabase, so `alembic upgrade head` works on a
fresh database *and* on the existing one (it just records the revision).

RLS is enabled with NO policies on every table. The backend connects as
`postgres` (bypasses RLS) and the public Supabase REST API can't read anything.

Revision ID: 0001
Revises:
Create Date: 2026-11-24
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "users",
    "courses",
    "levels",
    "lesson_steps",
    "level_completions",
    "study_log",
    "documents",
)


def upgrade() -> None:
    op.execute("create extension if not exists vector")

    op.execute("""
create table if not exists users (
  id                 uuid primary key default gen_random_uuid(),
  name               text not null,
  email              text not null,
  password_hash      text not null,
  daily_goal_minutes int  not null default 10
                     constraint users_daily_goal_minutes_check check (daily_goal_minutes > 0),
  created_at         timestamptz not null default now()
)""")
    op.execute(
        "create unique index if not exists users_email_lower_key on users (lower(email))"
    )

    op.execute("""
create table if not exists courses (
  id          int  primary key,
  number      int  not null unique,
  title       text not null,
  unit_number int  not null default 1,
  unit_label  text not null
)""")

    op.execute("""
create table if not exists levels (
  course_id int  not null references courses(id) on delete cascade,
  position  int  not null constraint levels_position_check check (position > 0),
  type      text not null constraint levels_type_check check (type in ('LESSON', 'PRACTICE')),
  title     text not null,
  primary key (course_id, position)
)""")

    op.execute("""
create table if not exists lesson_steps (
  id             bigserial primary key,
  course_id      int  not null,
  level_position int  not null,
  position       int  not null constraint lesson_steps_position_check check (position > 0),
  kind           text not null
                 constraint lesson_steps_kind_check check (kind in ('READ', 'EXAMPLES', 'QUIZ')),
  mode_label     text not null,
  title          text,
  content        jsonb not null,
  mascot_message text,
  foreign key (course_id, level_position) references levels(course_id, position) on delete cascade,
  unique (course_id, level_position, position)
)""")

    op.execute("""
create table if not exists level_completions (
  user_id        uuid not null references users(id) on delete cascade,
  course_id      int  not null,
  level_position int  not null,
  correct        boolean not null default true,
  completed_at   timestamptz not null default now(),
  primary key (user_id, course_id, level_position),
  foreign key (course_id, level_position) references levels(course_id, position) on delete cascade
)""")
    op.execute(
        "create index if not exists level_completions_user_recent "
        "on level_completions (user_id, completed_at desc)"
    )

    op.execute("""
create table if not exists study_log (
  user_id    uuid not null references users(id) on delete cascade,
  study_date date not null,
  minutes    int  not null default 0 constraint study_log_minutes_check check (minutes >= 0),
  primary key (user_id, study_date)
)""")

    op.execute("""
create table if not exists documents (
  id        bigserial primary key,
  content   text not null,
  source    text not null,
  embedding vector(768)
)""")
    op.execute(
        "create index if not exists documents_embedding_hnsw "
        "on documents using hnsw (embedding vector_cosine_ops)"
    )

    for table in TABLES:
        op.execute(f"alter table {table} enable row level security")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f"drop table if exists {table} cascade")
