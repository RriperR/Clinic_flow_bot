import time as time
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Request, Response
from pydantic import BaseModel, Field

from app.application.errors import UnauthorizedError
from app.application.registration.login import LIFETIME, LoginService, session_hash
from app.auth_config import auth_config
from app.config import BotSettings
from app.infrastructure import telegram_login
from app.infrastructure.db.identity_store import IdentityTransactions, SqlIdentityStore
from app.infrastructure.db.models import async_session
from app.infrastructure.phone_calls import SmsRu

router = APIRouter(prefix="/api/auth")
TOKEN = BotSettings().token
COOKIE = "__Host-clinic"


async def deliver(chat_id, code):
    await telegram_login.deliver(TOKEN, chat_id, code)


class Phone(BaseModel):
    phone: str = Field(max_length=32)
    method: Literal["telegram", "flash_call", "call_check"] = "telegram"


class Challenge(BaseModel):
    challenge: str = Field(pattern=r"^[A-Za-z0-9_-]{32}$")


class Verification(Challenge):
    code: str = Field(pattern=r"^(?:[0-9]{4}|[0-9]{6})$")


@router.get("/methods")
async def methods(request: Request):
    enabled = auth_config().methods
    username = getattr(request.app.state, "bot_username", None)
    if "telegram" in enabled and username:
        return {"methods": enabled, "bot_username": username}
    return {"methods": enabled}


def device_label(request):
    ua = request.headers.get("user-agent", "").lower()
    platform = next(
        (name for name in ("iPhone", "iPad", "Android", "Windows", "Macintosh", "Linux") if name.lower() in ua),
        "Устройство",
    )
    browser = next(
        (
            name
            for part, name in (
                ("edg/", "Edge"),
                ("crios/", "Chrome"),
                ("chrome/", "Chrome"),
                ("fxios/", "Firefox"),
                ("firefox/", "Firefox"),
                ("safari/", "Safari"),
            )
            if part in ua
        ),
        "Браузер",
    )
    return f"{platform} · {browser}"


def calls():
    return SmsRu(auth_config().sms_key)


def login_service(request):
    return LoginService(
        IdentityTransactions(async_session),
        auth_config(),
        TOKEN,
        calls,
        deliver,
        ip=request.client.host if request.client else "",
        device=device_label(request),
        digest=session_hash(request.cookies.get(COOKIE, "")),
    )


def set_session(response, service):
    if service.session_token:
        response.set_cookie(
            COOKIE, service.session_token, max_age=LIFETIME, secure=True, httponly=True, samesite="strict"
        )


@router.post("/request")
async def request_code(data: Phone, tasks: BackgroundTasks, request: Request):
    return await login_service(request).request_code(data, tasks.add_task)


@router.post("/verify")
async def verify(data: Verification, response: Response, request: Request):
    service = login_service(request)
    result = await service.verify(data)
    set_session(response, service)
    return result


@router.post("/call-status")
async def call_status(data: Challenge, response: Response, request: Request):
    service = login_service(request)
    result = await service.call_status(data)
    set_session(response, service)
    return result


async def current_employee(request: Request):
    if not request.cookies.get(COOKIE):
        raise UnauthorizedError
    async with async_session() as db:
        worker = await login_service(request).authenticated(SqlIdentityStore(db))
        yield db, worker


@router.post("/logout")
async def logout(request: Request, response: Response):
    if request.cookies.get(COOKIE):
        await login_service(request).logout()
    response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict")
    return {"ok": True}
