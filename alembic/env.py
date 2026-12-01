"""Alembic environment. Runs locally only, never on Vercel.

The database URL comes from DATABASE_URL (via legaloo.core.config, which reads
.env), so there's nothing secret in alembic.ini.

Prefer the Supabase *session* pooler (port 5432) or the direct connection for
migrations. The transaction pooler (6543) works too thanks to the
pooler-safe connect args, but DDL is happier on a real session.
"""

import asyncio
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import context
from legaloo.core.config import get_settings
from legaloo.db.models import Base
from legaloo.db.session import POOLER_SAFE_CONNECT_ARGS, async_url

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _url() -> str:
    url = get_settings().database_url
    if not url:
        raise SystemExit("DATABASE_URL is not set (see .env)")
    return async_url(url).render_as_string(hide_password=False)


def _configure(**kwargs: object) -> None:
    context.configure(
        target_metadata=target_metadata,
        compare_type=True,
        # Custom column types (Vector) render as legaloo.db.models.Vector(...);
        # script.py.mako imports that module.
        user_module_prefix="legaloo.db.models.",
        **kwargs,  # type: ignore[arg-type]
    )


def run_migrations_offline() -> None:
    """`alembic upgrade head --sql`: print SQL to paste into the Supabase SQL editor."""
    _configure(url=_url(), literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    _configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    engine = create_async_engine(
        _url(), poolclass=pool.NullPool, connect_args=POOLER_SAFE_CONNECT_ARGS
    )
    async with engine.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await engine.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
