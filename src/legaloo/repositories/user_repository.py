"""Data access for the `users` table."""

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..db import session as db
from ..db.models import User


@dataclass(frozen=True)
class UserRow:
    id: str
    name: str
    email: str
    password_hash: str
    daily_goal_minutes: int
    role: str = "LEARNER"  # LEARNER | ADMIN

    @property
    def is_admin(self) -> bool:
        return self.role == "ADMIN"


class EmailTakenError(Exception):
    pass


def _row(u: User | None) -> UserRow | None:
    if u is None:
        return None
    return UserRow(
        id=str(u.id),
        name=u.name,
        email=u.email,
        password_hash=u.password_hash,
        daily_goal_minutes=u.daily_goal_minutes,
        role=u.role,
    )


async def get_by_email(email: str) -> UserRow | None:
    async with db.use(None) as s:
        u = await s.scalar(select(User).where(func.lower(User.email) == email.lower()))
    return _row(u)


async def get_by_id(user_id: str) -> UserRow | None:
    try:
        uid = uuid.UUID(user_id)
    except ValueError:
        return None
    async with db.use(None) as s:
        return _row(await s.get(User, uid))


async def create(name: str, email: str, password_hash: str) -> UserRow:
    user = User(name=name, email=email, password_hash=password_hash)
    try:
        async with db.use(None) as s:
            s.add(user)
            await s.flush()
            await s.refresh(user)  # server defaults: id, daily_goal_minutes, role
    except IntegrityError as e:  # users_email_lower_key
        raise EmailTakenError(email) from e
    return _row(user)  # type: ignore[return-value]


async def set_role(email: str, role: str) -> UserRow | None:
    """Used by scripts/make_admin.py. Returns the updated user, or None if unknown."""
    async with db.use(None) as s:
        u = await s.scalar(select(User).where(func.lower(User.email) == email.lower()))
        if u is None:
            return None
        u.role = role
        await s.flush()
    return _row(u)
