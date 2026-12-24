from fastapi import APIRouter, Request, Response

from app import web_auth as auth
from app.application.registration import sessions as use_cases
from app.application.registration.sessions import handle as handle
from app.infrastructure.db.identity_store import SqlIdentityStore
from app.web_access import employee_dependency

router = APIRouter(prefix="/api/auth/sessions")


@router.get("")
async def sessions(request: Request, employee=employee_dependency):
    db, worker = employee
    return await use_cases.sessions(
        SqlIdentityStore(db), worker.id, auth.session_hash(request.cookies.get(auth.COOKIE, ""))
    )


@router.post("/{session_id}/revoke")
async def revoke(session_id: str, request: Request, response: Response, employee=employee_dependency):
    db, worker = employee
    await use_cases.revoke(
        SqlIdentityStore(db), worker.id, auth.session_hash(request.cookies.get(auth.COOKIE, "")), session_id
    )
    if session_id == "all":
        response.delete_cookie(auth.COOKIE, secure=True, httponly=True, samesite="strict")
    return {"ok": True}
