from typing import Literal

from .base import CamelModel

EducationLevel = Literal["SD", "SMP", "SMA"]

# Request fields default to "" and are validated in auth_service, so the app gets
# the exact AuthValidator messages instead of generic Pydantic errors.


class RegisterRequest(CamelModel):
    name: str = ""
    email: str = ""
    password: str = ""
    # SD | SMP | SMA. Required, and can never be changed later.
    education_level: str = ""


class LoginRequest(CamelModel):
    email: str = ""
    password: str = ""


class EducationLevelRequest(CamelModel):
    education_level: str = ""  # SD | SMP | SMA, validated in auth_service


class DeleteAccountRequest(CamelModel):
    password: str = ""  # re-checked so a stolen token alone can't delete the account


class UserOut(CamelModel):
    id: str
    name: str
    email: str
    # Null only for accounts made before jenjang existed: the app then shows the
    # one-time "Pilih Jenjang" screen (PUT /me/education-level).
    education_level: EducationLevel | None = None


class AuthResponse(CamelModel):
    token: str
    user: UserOut


class MeResponse(UserOut):
    daily_goal_minutes: int
    # LEARNER | ADMIN. The Next.js admin checks this after login; the app can ignore it.
    role: str
