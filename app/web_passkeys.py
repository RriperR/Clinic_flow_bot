from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from app import web_auth as auth
from app.application.registration.passkeys import PasskeyService
from app.infrastructure import webauthn_gateway

router = APIRouter(prefix="/api/auth/passkeys")


class Proof(BaseModel):
    challenge: str = Field(pattern=r"^[a-zA-Z0-9_-]{43}$")
    credential: dict


class Registration(Proof):
    label: str = Field(default="", max_length=100)


def service(request):
    return PasskeyService(auth.login_service(request), webauthn_gateway)


@router.get("")
async def info(request: Request):
    return await service(request).info()


@router.post("/dismiss")
async def dismiss(request: Request):
    return await service(request).dismiss()


@router.post("/{handle}/revoke")
async def revoke(handle: str, request: Request):
    return await service(request).revoke(handle)


@router.post("/reset")
async def reset(request: Request):
    return await service(request).reset()


@router.post("/register/options")
async def register_options(request: Request):
    return await service(request).register_options()


@router.post("/register")
async def register(data: Registration, request: Request):
    return await service(request).register(data)


@router.post("/login/options")
async def login_options(request: Request):
    return await service(request).login_options()


@router.post("/login")
async def login(data: Proof, request: Request, response: Response):
    login = service(request)
    result = await login.login(data)
    auth.set_session(response, login.auth)
    return result
