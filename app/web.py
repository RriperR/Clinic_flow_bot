"""Standalone PWA entry point. Uses the bot's PostgreSQL database."""

import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.web_auth import router

app = FastAPI(title="Clinic Flow")


app.include_router(router)
development = os.getenv("APP_ENV") == "development"


@app.middleware("http")
async def auth_headers(request: Request, call_next):
    if not request.url.path.startswith("/api/auth/"):
        return await call_next(request)
    if request.method == "POST" and request.headers.get("x-clinic-flow") != "1":
        return JSONResponse({}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


dist = Path(__file__).resolve().parents[1] / "web" / "dist"
app.mount("/", StaticFiles(directory=dist, html=True, check_dir=False), name="web")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.web:app",
        host="0.0.0.0",  # noqa: S104 - Docker publishes this port on loopback only.
        port=8148,
        reload=development,
        reload_dirs=["app"] if development else None,
    )
