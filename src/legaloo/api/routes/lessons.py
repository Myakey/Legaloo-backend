from fastapi import APIRouter

from ...schemas.course import (
    CompleteRequest,
    CompleteResponse,
    ExamResult,
    ExamSubmitRequest,
    Lesson,
)
from ...services import lesson_service
from ..deps import Learner

router = APIRouter(tags=["lessons"])


@router.get("/courses/{course_id}/levels/{level_id}/lesson")
async def get_lesson(course_id: int, level_id: int, user: Learner) -> Lesson:
    return await lesson_service.get_lesson(user, course_id, level_id)


@router.post("/courses/{course_id}/levels/{level_id}/complete")
async def complete_level(
    course_id: int, level_id: int, req: CompleteRequest, user: Learner
) -> CompleteResponse:
    return await lesson_service.complete_level(user, course_id, level_id, req)


@router.post("/courses/{course_id}/levels/{level_id}/exam")
async def submit_exam(
    course_id: int, level_id: int, req: ExamSubmitRequest, user: Learner
) -> ExamResult:
    """Grade a chapter exam (unit 5). Needs a connection: the key is server-only."""
    return await lesson_service.submit_exam(user, course_id, level_id, req)
