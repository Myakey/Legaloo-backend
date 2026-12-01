"""Admin authoring: users.role, and level FKs that follow renumbering.

- users.role ('LEARNER' | 'ADMIN'). Promote with `scripts/make_admin.py`.
- lesson_steps and level_completions reference levels(course_id, position). The
  admin API renumbers positions when levels are reordered or deleted (the app's
  LevelNode.id is the position, and must stay 1..n), so those FKs get
  ON UPDATE CASCADE: a level's steps and completions move with it.

The FKs are found by what they reference rather than by name, because the
Supabase DB was created by the old schema.sql and its names aren't guaranteed.
No new tables, so no RLS changes.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-01
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CHILDREN = ("lesson_steps", "level_completions")


def _replace_level_fk(table: str, on_update: str) -> None:
    op.execute(f"""
do $$
declare c record;
begin
  for c in
    select conname from pg_constraint
    where conrelid = '{table}'::regclass and confrelid = 'levels'::regclass and contype = 'f'
  loop
    execute format('alter table {table} drop constraint %I', c.conname);
  end loop;
end $$""")
    op.execute(f"""
alter table {table} add constraint {table}_course_id_level_position_fkey
  foreign key (course_id, level_position) references levels(course_id, position)
  on delete cascade on update {on_update}""")


def upgrade() -> None:
    op.execute("""
alter table users add column if not exists role text not null default 'LEARNER'
  constraint users_role_check check (role in ('LEARNER', 'ADMIN'))""")
    for table in _CHILDREN:
        _replace_level_fk(table, "cascade")


def downgrade() -> None:
    for table in _CHILDREN:
        _replace_level_fk(table, "no action")
    op.execute("alter table users drop column if exists role")
