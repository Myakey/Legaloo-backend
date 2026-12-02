from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ..core.errors import MSG_ADMIN_ONLY, MSG_NEED_LEVEL, MSG_UNAUTHORIZED, AppError
from ..core.security import decode_access_token
from ..repositories import user_repository
from ..repositories.user_repository import UserRow

# auto_error=False: we raise our own 401 with the app's message.
_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> UserRow:
    if creds is None or creds.scheme.lower() != "bearer":
        raise AppError(401, MSG_UNAUTHORIZED)
    user_id = decode_access_token(creds.credentials)
    user = await user_repository.get_by_id(user_id) if user_id else None
    if user is None:  # bad/expired token, or the account was deleted
        raise AppError(401, MSG_UNAUTHORIZED)
    return user


CurrentUser = Annotated[UserRow, Depends(get_current_user)]


async def get_learner(user: CurrentUser) -> UserRow:
    """Course content is per jenjang. An account without one gets 409 with
    field "educationLevel", which tells the app to open the Pilih Jenjang screen."""
    if user.education_level is None:
        raise AppError(409, MSG_NEED_LEVEL, "educationLevel")
    return user


Learner = Annotated[UserRow, Depends(get_learner)]


async def get_admin_user(user: CurrentUser) -> UserRow:
    # The role is read from the database on every request (get_current_user), not
    # from the token, so demoting an admin takes effect immediately.
    if not user.is_admin:
        raise AppError(403, MSG_ADMIN_ONLY)
    return user


AdminUser = Annotated[UserRow, Depends(get_admin_user)]
