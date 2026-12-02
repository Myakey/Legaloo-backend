"""Serves the admin website: one static HTML page with plain JS that calls /admin/*.

Same origin as the API, so no CORS is needed. Images may load from Cloudinary
(lesson illustrations, previewed in the level editor). The page holds no secrets; every
call it makes is authorized by the admin's Bearer token on the API side.
"""

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse, RedirectResponse

router = APIRouter(include_in_schema=False)

_PAGE = Path(__file__).resolve().parents[2] / "static" / "admin.html"


@router.get("/admin-ui")
async def admin_ui() -> FileResponse:
    return FileResponse(
        _PAGE,
        media_type="text/html; charset=utf-8",
        headers={
            "cache-control": "no-cache",
            "x-frame-options": "DENY",
            "referrer-policy": "no-referrer",
            "content-security-policy": (
                "default-src 'self'; script-src 'unsafe-inline'; "
                "style-src 'unsafe-inline'; img-src 'self' data: https://res.cloudinary.com; "
                "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
                "form-action 'none'"
            ),
        },
    )


@router.get("/admin-ui/")
async def admin_ui_slash() -> RedirectResponse:
    return RedirectResponse("/admin-ui")
