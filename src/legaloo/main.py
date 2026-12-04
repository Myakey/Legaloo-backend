from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.routes import (
    admin,
    admin_ui,
    auth,
    chat,
    courses,
    game,
    health,
    lessons,
    wallet,
)
from .core.config import get_settings
from .core.errors import install_error_handlers

app = FastAPI(title="Legaloo API")
install_error_handlers(app)

# Only for browser clients (the Next.js admin). The Android app doesn't need CORS.
# Pure ASGI middleware: it never reads the body, so /chat keeps streaming.
if origins := get_settings().cors_origin_list:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["authorization", "content-type"],
    )

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(courses.router)
app.include_router(lessons.router)
app.include_router(game.router)
app.include_router(wallet.router)
app.include_router(chat.router)
app.include_router(admin.router)
app.include_router(admin_ui.router)
