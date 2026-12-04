from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from ...schemas.chat import ChatRequest
from ...services import chat_service
from ..deps import CurrentUser

router = APIRouter(tags=["chat"])


@router.post("/chat")
async def chat(req: ChatRequest, user: CurrentUser) -> StreamingResponse:
    """Signed-in accounts only (any jenjang), so the Gemini quota can't be used
    by anyone who finds the URL. No token or a bad one → 401 before any call."""
    return StreamingResponse(
        chat_service.answer(req), media_type="text/plain; charset=utf-8"
    )
