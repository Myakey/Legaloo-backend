from fastapi import APIRouter

from ...schemas.course import Course, UserProgress
from ...services import course_service
from ..deps import Learner

router = APIRouter(tags=["courses"])


@router.get("/courses")
async def list_courses(user: Learner) -> list[Course]:
    return await course_service.list_courses(user)


@router.get("/courses/{course_id}")
async def get_course(course_id: int, user: Learner) -> Course:
    return await course_service.get_course(user, course_id)


@router.get("/me/progress")
async def get_progress(user: Learner) -> UserProgress:
    return await course_service.get_progress(user)
