import hashlib
import hmac
import logging
import secrets
import time

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import case, delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.application.registration.phone import normalize_phone
from app.config import BotSettings
from app.infrastructure.db.auth import login_worker, telegram_identity, unique_worker
from app.infrastructure.db.models import (
    Account,
    async_session,
    LoginCode,
    LoginIdentity,
    LoginLimit,
    WebSession,
    Worker,
)

router = APIRouter(prefix="/api/auth")
TOKEN = BotSettings().token
COOKIE = "__Host-clinic"
LIFETIME = 30 * 86400


async def check_rate(request: Request, action: str, limit: int):
    # Uvicorn resolves trusted proxies. Never read a client-supplied forwarding header here.
    client = request.client.host if request.client else "unknown"
    key = hmac.digest(TOKEN.encode(), f"login:{action}:{client}".encode(), "sha256").hex()
    now = int(time.time())
    minute = now // 60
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
        raise HTTPException(429, headers={"Retry-After": str(60 - now % 60)})


class Phone(BaseModel):
    phone: str = Field(max_length=32)


class Verification(BaseModel):
    challenge: str = Field(pattern=r"^[A-Za-z0-9_-]{32}$")
    code: str = Field(pattern=r"^[0-9]{6}$")


def code_hash(challenge, code, worker):
    return hmac.digest(
        TOKEN.encode(),
        f"clinic-login:{worker.id}:{worker.phone}:{worker.chat_id}:{challenge}:{code}".encode(),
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
    if not identity or identity.provider != "telegram":
        return None
    account = await db.get(Account, identity.account_id)
    if not account or account.blocked:
        return None
    row = await unique_worker(db, identity.phone)
    if row and row.id == account.worker_id and row.chat_id == identity.subject:
        return await db.get(Worker, row.id)
    return None


@router.post("/request")
async def request_code(data: Phone, tasks: BackgroundTasks, request: Request):
    await check_rate(request, "request", 20)
    if not TOKEN:
        raise HTTPException(503)
    challenge = secrets.token_urlsafe(24)
    reply = {"challenge": challenge}
    phone = normalize_phone(data.phone)
    now = int(time.time())
    async with async_session.begin() as db:
        row = await unique_worker(db, phone)
        if not row:
            return reply
        worker = await login_worker(db, row.id)
        if not worker or normalize_phone(worker.phone) != phone or worker.chat_id != row.chat_id:
            return reply
        old = await db.get(LoginCode, worker.id, with_for_update=True)
        if old and old.issued > now - 60:
            return reply
        code = f"{secrets.randbelow(1000000):06d}"
        record = old or LoginCode(worker_id=worker.id)
        record.challenge = challenge
        record.digest = code_hash(challenge, code, worker)
        record.issued = now
        record.attempts = 5
        db.add(record)
        tasks.add_task(deliver, row.chat_id, code)
    return reply


@router.post("/verify")
async def verify(data: Verification, response: Response, request: Request):
    await check_rate(request, "verify", 60)
    now = int(time.time())
    async with async_session.begin() as db:
        worker_id = await db.scalar(select(LoginCode.worker_id).where(LoginCode.challenge == data.challenge))
        worker = await login_worker(db, worker_id) if worker_id else None
        if not TOKEN or not worker:
            raise HTTPException(401)
        record = await db.get(LoginCode, worker_id, with_for_update=True)
        if not record or record.challenge != data.challenge or record.attempts <= 0 or record.issued <= now - 300:
            raise HTTPException(401)
        record.attempts -= 1
        if hmac.compare_digest(record.digest, code_hash(data.challenge, data.code, worker)):
            identity = await telegram_identity(db, worker)
            if not identity:
                raise HTTPException(401)
            record.attempts = 0
            token = secrets.token_urlsafe(32)
            db.add(WebSession(digest=session_hash(token), identity_id=identity.id, expires=now + LIFETIME))
            response.set_cookie(COOKIE, token, max_age=LIFETIME, secure=True, httponly=True, samesite="strict")
            return {"name": worker.full_name}
    # Commit the failed attempt before returning an error.
    raise HTTPException(401)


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
