from fastapi import APIRouter, Response

from ...schemas.auth import (
    AuthResponse,
    DeleteAccountRequest,
    EducationLevelRequest,
    LoginRequest,
    MeResponse,
    RegisterRequest,
    UserOut,
)
from ...services import auth_service
from ..deps import CurrentUser

router = APIRouter(tags=["auth"])


@router.post("/auth/register", status_code=201)
async def register(req: RegisterRequest) -> AuthResponse:
    return await auth_service.register(req)


@router.post("/auth/login")
async def login(req: LoginRequest) -> AuthResponse:
    return await auth_service.login(req)


@router.get("/me")
async def me(user: CurrentUser) -> MeResponse:
    return MeResponse(
        **auth_service.user_out(user).model_dump(),
        daily_goal_minutes=user.daily_goal_minutes,
        role=user.role,
    )


@router.put("/me/education-level")
async def set_education_level(req: EducationLevelRequest, user: CurrentUser) -> UserOut:
    """Only for accounts without a jenjang yet; 409 once it is set."""
    return await auth_service.set_education_level(user, req)


@router.delete("/me", status_code=204)
async def delete_me(req: DeleteAccountRequest, user: CurrentUser) -> Response:
    """Delete the account for good. Body {password}; the token stops working."""
    await auth_service.delete_account(user, req)
    return Response(status_code=204)
