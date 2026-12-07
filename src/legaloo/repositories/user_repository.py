"""Data access for the `users` table."""

import uuid
from dataclasses import dataclass

from sqlalchemy import delete as sql_delete
from sqlalchemy import func, select, update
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
    education_level: str | None = None  # SD | SMP | SMA; None = not chosen yet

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
        education_level=u.education_level,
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


async def create(
    name: str, email: str, password_hash: str, education_level: str | None = None
) -> UserRow:
    user = User(
        name=name,
        email=email,
        password_hash=password_hash,
        education_level=education_level,
        education_level_set_at=func.now() if education_level else None,
    )
    try:
        async with db.use(None) as s:
            s.add(user)
            await s.flush()
            await s.refresh(user)  # server defaults: id, daily_goal_minutes, role
    except IntegrityError as e:  # users_email_lower_key
        raise EmailTakenError(email) from e
    return _row(user)  # type: ignore[return-value]


async def set_education_level(user_id: str, level: str) -> UserRow | None:
    """Set the jenjang only if it is still empty (atomic). None if it was already
    set, so the caller answers 409. The DB trigger refuses changes anyway."""
    async with db.use(None) as s:
        u = await s.scalar(
            update(User)
            .where(User.id == uuid.UUID(user_id), User.education_level.is_(None))
            .values(education_level=level, education_level_set_at=func.now())
            .returning(User)
        )
        return _row(u)


async def set_role(email: str, role: str) -> UserRow | None:
    """Used by scripts/make_admin.py. Returns the updated user, or None if unknown."""
    async with db.use(None) as s:
        u = await s.scalar(select(User).where(func.lower(User.email) == email.lower()))
        if u is None:
            return None
        u.role = role
        await s.flush()
    return _row(u)


async def delete(user_id: str) -> str:
    """Delete the account; every user-owned row goes with it (ON DELETE CASCADE).

    Returns "deleted", "missing" or "last_admin". The admin rows are locked first,
    so two admins deleting themselves at once can't leave the site with none.
    """
    uid = uuid.UUID(user_id)
    async with db.transaction() as s:
        admins = (
            await s.scalars(
                select(User.id).where(User.role == "ADMIN").with_for_update()
            )
        ).all()
        if uid in admins and len(admins) == 1:
            return "last_admin"
        gone = await s.scalar(sql_delete(User).where(User.id == uid).returning(User.id))
    return "deleted" if gone is not None else "missing"
