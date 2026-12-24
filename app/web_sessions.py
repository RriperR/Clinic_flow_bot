"""Manage the authenticated worker's sessions without disclosing cookie digests."""

import time

from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import delete, select

from app import web_auth as auth
from app.infrastructure.db.models import Account, LoginIdentity, WebSession
from app.web_access import employee_dependency

router = APIRouter(prefix="/api/auth/sessions")


def identities(worker_id):
    return select(LoginIdentity.id).join(Account).where(Account.worker_id == worker_id)


def handle(digest):
    return auth.session_hash("session:" + digest)


@router.get("")
async def sessions(request: Request, employee=employee_dependency):
    db, worker = employee
    current = auth.session_hash(request.cookies.get(auth.COOKIE, ""))
    rows = await db.execute(
        select(WebSession, LoginIdentity.provider)
        .join(LoginIdentity, WebSession.identity_id == LoginIdentity.id)
        .where(WebSession.identity_id.in_(identities(worker.id)), WebSession.expires > time.time())
        .order_by((WebSession.digest == current).desc(), WebSession.expires.desc())
    )
    return [
        dict(
            id=handle(s.digest),
            current=s.digest == current,
            device=s.device or "Устройство не определено",
            method=method,
            started=s.expires - auth.LIFETIME,
        )
        for s, method in rows
    ]


@router.post("/{session_id}/revoke")
async def revoke(session_id: str, request: Request, response: Response, employee=employee_dependency):
    db, worker = employee
    own = WebSession.identity_id.in_(identities(worker.id))
    if session_id == "all":
        await db.execute(delete(WebSession).where(own))
    else:
        digests = await db.scalars(select(WebSession.digest).where(own, WebSession.expires > time.time()))
        digest = next((d for d in digests if handle(d) == session_id), None)
        if not digest:
            raise HTTPException(404)
        if digest == auth.session_hash(request.cookies.get(auth.COOKIE, "")):
            raise HTTPException(409)
        await db.execute(delete(WebSession).where(own, WebSession.digest == digest))
    await db.commit()
    if session_id == "all":
        response.delete_cookie(auth.COOKIE, secure=True, httponly=True, samesite="strict")
    return {"ok": True}
