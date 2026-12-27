"""Standalone PWA entry point. Uses the bot's PostgreSQL database."""

import asyncio
import os
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app import (
    staff,
    web_admin,
    web_assistant,
    web_avatars,
    web_feedback,
    web_instruments,
    web_knowledge,
    web_passkeys,
    web_quizzes,
    web_sessions,
    web_shifts,
)
from app.application.errors import ApplicationError
from app.auth_config import auth_config
from app.infrastructure.telegram_login import public_username
from app.logger import setup_logger
from app.operations import health_status
from app.presentation.errors import application_error
from app.web_auth import router, TOKEN

setup_logger("agent", "agent.log")


async def refresh_bot_name(application):
    while True:
        application.state.bot_username = await public_username(TOKEN)
        await asyncio.sleep(3600 if application.state.bot_username else 60)


@asynccontextmanager
async def lifespan(application):
    # A Telegram outage must never delay the login page or other sign-in methods.
    task = None
    if TOKEN and "telegram" in auth_config().methods:
        task = asyncio.create_task(refresh_bot_name(application))
    try:
        yield
    finally:
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(
    title="Clinic Flow",
    openapi_url=None if os.getenv("APP_ENV") == "production" else "/openapi.json",
    lifespan=lifespan,
)


auth_config()
app.add_exception_handler(ApplicationError, application_error)
app.include_router(router)
app.include_router(web_passkeys.router)
app.include_router(web_sessions.router)
app.include_router(staff.router)
app.include_router(web_avatars.router)
app.include_router(web_admin.router)
app.include_router(web_feedback.router)
app.include_router(web_instruments.router)
app.include_router(web_assistant.router)
app.include_router(web_knowledge.router)
app.include_router(web_shifts.router)
app.include_router(web_quizzes.router)
app.add_api_route("/api/auth/me", staff.me, methods=["GET"])
development = os.getenv("APP_ENV") == "development"
if development and os.getenv("LOCAL_DEMO") == "1":
    from tools.demo import install

    install(app)


# Limit concurrent JSON decoding before FastAPI buffers both base64 photos.
transfer_slots = asyncio.Semaphore(2)


@app.middleware("http")
async def auth_headers(request: Request, call_next):
    if not request.url.path.startswith("/api/"):
        return await call_next(request)
    if request.method == "POST" and request.headers.get("x-clinic-flow") != "1":
        return JSONResponse({}, status_code=403)
    if request.method == "POST" and request.url.path.rstrip("/") == "/api/instruments":
        async with transfer_slots:
            response = await call_next(request)
    else:
        response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/health")
async def health():
    result = await health_status()
    return JSONResponse(result, status_code=200 if result["status"] == "ok" else 503)


@app.get("/api/ready")
async def ready():
    result = await health_status()
    return JSONResponse({"database": result["database"]}, status_code=200 if result["database"] == "ok" else 503)


dist = Path(__file__).resolve().parents[1] / "web" / "dist"
app.mount("/", StaticFiles(directory=dist, html=True, check_dir=False), name="web")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.web:app" if development else app,
        host="0.0.0.0",  # noqa: S104 - Docker publishes this port on loopback only.
        port=8148,
        access_log=development,
        reload=development,
        reload_dirs=["app"] if development else None,
    )
