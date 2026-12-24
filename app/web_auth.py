import hashlib
import hmac
import logging
import secrets
import time
from typing import Literal

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import case, delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.application.registration.phone import normalize_phone
from app.auth_config import auth_config, CALLS
from app.config import BotSettings
from app.infrastructure.db.auth import login_identity, login_worker, unique_worker
from app.infrastructure.db.models import (
    Account,
    async_session,
    LoginCode,
    LoginIdentity,
    LoginLimit,
    OutgoingCall,
    WebSession,
    Worker,
)
from app.infrastructure.phone_calls import CallUnavailableError, SmsRu

router = APIRouter(prefix="/api/auth")
TOKEN = BotSettings().token
COOKIE = "__Host-clinic"
LIFETIME = 30 * 86400


async def check_rate(request: Request, action: str, limit: int, *, subject=None, minutes=1):
    # Uvicorn resolves trusted proxies. Never read a client-supplied forwarding header here.
    client = subject or (request.client.host if request.client else "unknown")
    key = hmac.digest((auth_config().secret or TOKEN).encode(), f"login:{action}:{client}".encode(), "sha256").hex()
    now = int(time.time())
    minute = now // 60 // minutes * minutes
    async with async_session.begin() as db:
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
        stmt = insert(LoginLimit).values(bucket=key, window=minute, requests=1)
        stmt = stmt.on_conflict_do_update(
            index_elements=[LoginLimit.bucket],
            set_={
                "window": minute,
                "requests": case((LoginLimit.window == minute, LoginLimit.requests + 1), else_=1),
            },
        ).returning(LoginLimit.requests)
        count = await db.scalar(stmt)
    if count > limit:
        raise HTTPException(429, headers={"Retry-After": str(minutes * 60 - now % (minutes * 60))})


class Phone(BaseModel):
    phone: str = Field(max_length=32)
    method: Literal["telegram", "flash_call", "call_check"] = "telegram"


class Challenge(BaseModel):
    challenge: str = Field(pattern=r"^[A-Za-z0-9_-]{32}$")


class Verification(Challenge):
    code: str = Field(pattern=r"^(?:[0-9]{4}|[0-9]{6})$")


def code_hash(challenge, code, worker, method):
    return hmac.digest(
        (auth_config().secret or TOKEN).encode(),
        f"clinic-login:{method}:{worker.id}:{worker.phone}:{worker.chat_id}:{challenge}:{code}".encode(),
        "sha256",
    ).hex()


def session_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


async def deliver(chat_id, code):
    # Avoid logging exceptions containing Bot API URLs (they contain the token).
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            result = await client.post(
                f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                json={
                    "chat_id": chat_id,
                    "text": f"Код входа в Clinic Flow: {code}\nДействует 5 минут. Никому не сообщайте код. "
                    "Если вы не запрашивали вход, проигнорируйте сообщение.",
                    "protect_content": True,
                },
            )
            result.raise_for_status()
    except httpx.HTTPError:
        logging.warning("Telegram login delivery failed")


async def valid_worker(db, identity):
    if not identity or identity.provider not in auth_config().methods:
        return None
    account = await db.get(Account, identity.account_id)
    if not account or account.blocked:
        return None
    row = await unique_worker(db, identity.phone, identity.provider)
    if row and row.id == account.worker_id and (identity.provider != "telegram" or row.chat_id == identity.subject):
        return await db.get(Worker, row.id)
    return None


@router.get("/methods")
async def methods():
    return {"methods": auth_config().methods}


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


def issue_session(db, response, identity, request, *, passkey_id=None):
    token = secrets.token_urlsafe(32)
    db.add(
        WebSession(
            digest=session_hash(token),
            identity_id=identity.id,
            expires=int(time.time()) + LIFETIME,
            device=device_label(request),
            passkey_id=passkey_id,
        )
    )
    response.set_cookie(COOKIE, token, max_age=LIFETIME, secure=True, httponly=True, samesite="strict")


def calls():
    return SmsRu(auth_config().sms_key)


async def flash_delivery(phone, ip, challenge):
    try:
        code = await calls().flash(phone, ip)
    except CallUnavailableError:
        logging.warning("Flash call unavailable")
        return
    async with async_session.begin() as db:
        pair = (
            await db.execute(
                select(LoginCode, Worker)
                .join(Worker, Worker.id == LoginCode.worker_id)
                .where(LoginCode.challenge == challenge)
                .with_for_update(of=LoginCode)
            )
        ).first()
        if pair and normalize_phone(pair.Worker.phone) == phone:
            pair.LoginCode.digest = code_hash(challenge, code, pair.Worker, "flash_call")


async def outgoing(phone, challenge, now):
    # The number to dial and polling behavior must not reveal directory membership.
    await reserve_outgoing(phone, challenge, now)
    try:
        ref, number, backup = await calls().start(phone)
    except CallUnavailableError:
        raise HTTPException(503) from None
    async with async_session.begin() as db:
        pending = await db.scalar(select(OutgoingCall).where(OutgoingCall.challenge == challenge).with_for_update())
        if not pending:
            raise HTTPException(409)
        pending.reference = ref
    return {"challenge": challenge, "number": number, "backup": backup}


async def reserve_outgoing(phone, challenge, now):
    digest = hmac.digest(auth_config().secret.encode(), f"outgoing:{phone}".encode(), "sha256").hex()
    async with async_session.begin() as db:
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
        values = dict(challenge=challenge, issued=now, reference=None)
        stmt = (
            insert(OutgoingCall)
            .values(phone_digest=digest, **values)
            .on_conflict_do_update(
                index_elements=[OutgoingCall.phone_digest], set_=values, where=OutgoingCall.issued <= now - 60
            )
            .returning(OutgoingCall.challenge)
        )
        if not await db.scalar(stmt):
            raise HTTPException(429)
        row = await unique_worker(db, phone, "call_check")
        worker = await login_worker(db, row.id, "call_check") if row else None
        if worker and normalize_phone(worker.phone) == phone:
            record = await db.get(LoginCode, worker.id, with_for_update=True) or LoginCode(worker_id=worker.id)
            record.challenge = challenge
            record.method = "call_check"
            record.digest = code_hash(challenge, "confirmed", worker, record.method)
            record.issued = now
            record.attempts = 1
            db.add(record)


@router.post("/request")
async def request_code(data: Phone, tasks: BackgroundTasks, request: Request):
    method = data.method
    if method not in auth_config().methods:
        raise HTTPException(403)
    await check_rate(request, "request", 20)
    if method == "telegram" and not TOKEN:
        raise HTTPException(503)
    challenge = secrets.token_urlsafe(24)
    reply = {"challenge": challenge}
    phone = normalize_phone(data.phone)
    if method in CALLS:
        if not phone or not phone.startswith("79"):
            raise HTTPException(422)
        await check_rate(request, "calls", 5, subject=phone, minutes=60)
    now = int(time.time())
    if method == "call_check":
        await check_rate(request, "outgoing_budget", 100, subject="clinic", minutes=1440)
        return await outgoing(phone, challenge, now)
    async with async_session.begin() as db:
        row = await unique_worker(db, phone, method)
        worker = await login_worker(db, row.id, method) if row else None
        if not worker or normalize_phone(worker.phone) != phone:
            return reply
        old = await db.get(LoginCode, worker.id, with_for_update=True)
        if old and old.issued > now - 60:
            return reply
        record = old or LoginCode(worker_id=worker.id)
        record.challenge = challenge
        record.method = method
        record.digest = ""
        record.issued = now
        record.attempts = 5 if method == "telegram" else 3
        db.add(record)
        if method == "telegram":
            code = f"{secrets.randbelow(1000000):06d}"
            record.digest = code_hash(challenge, code, worker, method)
            tasks.add_task(deliver, worker.chat_id, code)
    if method in CALLS:
        await check_rate(request, "call_budget", 100, subject="clinic", minutes=1440)
    if method == "flash_call":
        tasks.add_task(flash_delivery, phone, request.client.host if request.client else "", challenge)
    return reply


async def complete(challenge, response, request, *, code=None, confirmed=False):
    now = int(time.time())
    async with async_session.begin() as db:
        row = (
            await db.execute(select(LoginCode.worker_id, LoginCode.method).where(LoginCode.challenge == challenge))
        ).first()
        if not row or row.method not in auth_config().methods or (row.method == "telegram" and not TOKEN):
            raise HTTPException(401)
        worker = await login_worker(db, row.worker_id, row.method)
        if not worker:
            raise HTTPException(401)
        record = await db.get(LoginCode, worker.id, with_for_update=True)
        if not record or record.challenge != challenge or record.attempts <= 0 or record.issued <= now - 300:
            raise HTTPException(401)
        if record.method == "call_check":
            if not confirmed:
                raise HTTPException(401)
        elif confirmed or not code or not record.digest:
            raise HTTPException(401)
        record.attempts -= 1
        if hmac.compare_digest(
            record.digest, code_hash(challenge, "confirmed" if confirmed else code, worker, record.method)
        ):
            identity = await login_identity(db, worker, record.method)
            if not identity:
                raise HTTPException(401)
            record.attempts = 0
            issue_session(db, response, identity, request)
            return {"name": worker.full_name}
    raise HTTPException(401)


@router.post("/verify")
async def verify(data: Verification, response: Response, request: Request):
    await check_rate(request, "verify", 60)
    return await complete(data.challenge, response, request, code=data.code)


@router.post("/call-status")
async def call_status(data: Challenge, response: Response, request: Request):
    if "call_check" not in auth_config().methods:
        raise HTTPException(403)
    await check_rate(request, "poll", 120)
    await check_rate(request, "poll_one", 20, subject=data.challenge)
    async with async_session() as db:
        ref = await db.scalar(
            select(OutgoingCall.reference).where(
                OutgoingCall.challenge == data.challenge, OutgoingCall.issued > int(time.time()) - 300
            )
        )
    if not ref:
        raise HTTPException(401)
    try:
        status = await calls().status(ref)
    except CallUnavailableError:
        raise HTTPException(503) from None
    if status != "pending":
        async with async_session.begin() as db:
            consumed = await db.scalar(
                delete(OutgoingCall)
                .where(OutgoingCall.challenge == data.challenge, OutgoingCall.reference == ref)
                .returning(OutgoingCall.challenge)
            )
            if not consumed:
                raise HTTPException(401)
    if status == "expired":
        raise HTTPException(401)
    if status == "confirmed":
        await complete(data.challenge, response, request, confirmed=True)
    return {"status": status}


async def current_employee(request: Request):
    token = request.cookies.get(COOKIE)
    if token:
        async with async_session() as db:
            session = await db.get(WebSession, session_hash(token))
            if session and session.expires > time.time():
                worker = await valid_worker(db, await db.get(LoginIdentity, session.identity_id))
                if worker:
                    yield db, worker
                    return
    raise HTTPException(401)


@router.post("/logout")
async def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE)
    if token:
        async with async_session.begin() as db:
            await db.execute(delete(WebSession).where(WebSession.digest == session_hash(token)))
    response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict")
    return {"ok": True}
