from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from ...schemas.game import (
    JudgeAnswerRequest,
    JudgeAnswerResponse,
    JudgeCourse,
    Leaderboard,
    SyncRequest,
    SyncResponse,
)
from ...services import (
    content_service,
    judge_service,
    leaderboard_service,
    sync_service,
)
from ..deps import CurrentUser

router = APIRouter(tags=["game"])


@router.get("/leaderboard")
async def leaderboard(user: CurrentUser) -> Leaderboard:
    return await leaderboard_service.get(user)


@router.get("/courses/{course_id}/judge")
async def judge_cases(course_id: int, user: CurrentUser) -> JudgeCourse:
    return await judge_service.list_cases(user, course_id)


@router.post("/judge/{case_id}/answer")
async def judge_answer(
    case_id: int, req: JudgeAnswerRequest, user: CurrentUser
) -> JudgeAnswerResponse:
    return await judge_service.answer(user, case_id, req)


@router.get("/content", responses={304: {"description": "Not modified"}})
async def content(request: Request, user: CurrentUser) -> Response:
    """Everything needed to play offline. Send If-None-Match with the last ETag."""
    bundle = await content_service.bundle()
    etag = f'"{bundle.version}"'
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return JSONResponse(bundle.model_dump(mode="json", by_alias=True), headers=headers)


@router.post("/sync")
async def sync(req: SyncRequest, user: CurrentUser) -> SyncResponse:
    return await sync_service.sync(user, req)
