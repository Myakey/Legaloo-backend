"""Content authoring API for the Next.js admin. Every route requires role ADMIN."""

from fastapi import APIRouter, Depends, Response

from ...schemas.admin import (
    AdminCourse,
    AdminLevel,
    AdminMeta,
    CourseCreate,
    CourseOrder,
    CourseSummary,
    CourseUpdate,
    LevelCreate,
    LevelOrder,
    LevelUpdate,
    StepsReplace,
)
from ...schemas.wallet import AdminBorder, AdminBorderUpdate, AdminUserCoins
from ...services import admin_service, wallet_service
from ..deps import get_admin_user

router = APIRouter(
    prefix="/admin", tags=["admin"], dependencies=[Depends(get_admin_user)]
)


@router.get("/meta")
async def meta() -> AdminMeta:
    return admin_service.meta()


# ---------------------------------------------------------------------- courses


@router.get("/courses")
async def list_courses() -> list[CourseSummary]:
    return await admin_service.list_courses()


@router.post("/courses", status_code=201)
async def create_course(req: CourseCreate) -> AdminCourse:
    return await admin_service.create_course(req)


# Declared before /courses/{course_id} so "order" isn't parsed as an id.
@router.put("/courses/order")
async def reorder_courses(req: CourseOrder) -> list[CourseSummary]:
    return await admin_service.reorder_courses(req.course_ids)


@router.get("/courses/{course_id}")
async def get_course(course_id: int) -> AdminCourse:
    return await admin_service.get_course(course_id)


@router.patch("/courses/{course_id}")
async def update_course(course_id: int, req: CourseUpdate) -> AdminCourse:
    return await admin_service.update_course(course_id, req)


@router.delete("/courses/{course_id}", status_code=204)
async def delete_course(course_id: int) -> Response:
    await admin_service.delete_course(course_id)
    return Response(status_code=204)


# ----------------------------------------------------------------------- levels


@router.post("/courses/{course_id}/levels", status_code=201)
async def create_level(course_id: int, req: LevelCreate) -> AdminLevel:
    return await admin_service.create_level(course_id, req)


@router.put("/courses/{course_id}/levels/order")
async def reorder_levels(course_id: int, req: LevelOrder) -> AdminCourse:
    return await admin_service.reorder_levels(course_id, req.positions)


@router.get("/courses/{course_id}/levels/{position}")
async def get_level(course_id: int, position: int) -> AdminLevel:
    return await admin_service.get_level(course_id, position)


@router.patch("/courses/{course_id}/levels/{position}")
async def update_level(course_id: int, position: int, req: LevelUpdate) -> AdminLevel:
    return await admin_service.update_level(course_id, position, req)


@router.put("/courses/{course_id}/levels/{position}/steps")
async def replace_steps(course_id: int, position: int, req: StepsReplace) -> AdminLevel:
    unit_kind = req.unit_kind if "unit_kind" in req.model_fields_set else ...
    return await admin_service.replace_steps(
        course_id, position, req.steps, req.type, unit_kind
    )


@router.delete("/courses/{course_id}/levels/{position}")
async def delete_level(course_id: int, position: int) -> AdminCourse:
    return await admin_service.delete_level(course_id, position)


# ------------------------------------------------------------- borders and coins


@router.get("/borders")
async def list_borders() -> list[AdminBorder]:
    """Every border, inactive ones included."""
    return await wallet_service.admin_list_borders()


@router.patch("/borders/{border_id}")
async def update_border(border_id: str, req: AdminBorderUpdate) -> AdminBorder:
    """Name, price, active, sort. The id is the app's key and never changes.
    A price change doesn't refund earlier buyers (user_borders keeps price_paid)."""
    return await wallet_service.admin_update_border(border_id, req)


@router.get("/coins")
async def user_coins(email: str) -> AdminUserCoins:
    """One account's wallet and its latest 200 coin_ledger rows."""
    return await wallet_service.admin_user_coins(email)
