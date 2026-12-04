from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from ...schemas.game import (
    ContentBundle,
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
from ..deps import CurrentUser, Learner

router = APIRouter(tags=["game"])


def _etags(header: str) -> set[str]:
    """If-None-Match uses weak comparison, and Vercel's gzip turns our ETag into
    W/"..." on the way out, so the app may send either form (or a list)."""
    return {t.strip().removeprefix("W/") for t in header.split(",") if t.strip()}


@router.get("/leaderboard")
async def leaderboard(user: CurrentUser) -> Leaderboard:
    return await leaderboard_service.get(user)


@router.get("/courses/{course_id}/judge")
async def judge_cases(course_id: int, user: Learner) -> JudgeCourse:
    return await judge_service.list_cases(user, course_id)


@router.post("/judge/{case_id}/answer")
async def judge_answer(
    case_id: int, req: JudgeAnswerRequest, user: Learner
) -> JudgeAnswerResponse:
    return await judge_service.answer(user, case_id, req)


# The route returns a raw Response (for ETag/304), so the 200 schema is declared
# here for the OpenAPI docs.
@router.get(
    "/content",
    responses={
        200: {"model": ContentBundle, "description": "The offline content bundle"},
        304: {"description": "Not modified"},
    },
)
async def content(request: Request, user: Learner) -> Response:
    """Everything of the user's jenjang needed to play offline. Send If-None-Match
    with the last ETag. Exam questions come without answers (exams need a
    connection)."""
    bundle = await content_service.bundle(user.education_level)
    etag = f'"{bundle.version}"'
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    if etag in _etags(request.headers.get("if-none-match", "")):
        return Response(status_code=304, headers=headers)
    return JSONResponse(bundle.model_dump(mode="json", by_alias=True), headers=headers)


@router.post("/sync")
async def sync(req: SyncRequest, user: Learner) -> SyncResponse:
    return await sync_service.sync(user, req)
