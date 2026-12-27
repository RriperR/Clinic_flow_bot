import hashlib
import json
import secrets
from unittest.mock import AsyncMock

import cbor2
import httpx
import pytest
from app import web_auth
from app.auth_config import auth_config
from app.infrastructure.db.models import Account, Base, LoginCode, WebSession, Worker
from app.infrastructure.phone_calls import CallUnavailableError, SmsRu
from app.web import app
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from webauthn.helpers import bytes_to_base64url as encode

PHONE = "79000000011"
ORIGIN = "https://clinic.test"


@pytest.fixture
async def client(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite://")
    factory = async_sessionmaker(engine)
    async with engine.begin() as conn:
        await conn.exec_driver_sql("PRAGMA foreign_keys=ON")
        await conn.run_sync(Base.metadata.create_all)
    async with factory.begin() as db:
        db.add(Worker(id=1, phone=PHONE, full_name="Test"))
    monkeypatch.setattr(web_auth, "async_session", factory)
    monkeypatch.setattr(web_auth, "TOKEN", "")
    monkeypatch.setenv("AUTH_METHODS", "flash_call,call_check,passkey")
    monkeypatch.setenv("AUTH_SECRET", "a" * 64)
    monkeypatch.setenv("SMS_RU_API_ID", "fake")
    monkeypatch.setenv("PASSKEY_ORIGIN", ORIGIN)
    monkeypatch.setattr(SmsRu, "flash", AsyncMock(return_value="0123"))
    monkeypatch.setattr(SmsRu, "start", AsyncMock(return_value=("internal-id", "+78000000000", "+74950000000")))
    monkeypatch.setattr(SmsRu, "status", AsyncMock(side_effect=["pending", "confirmed"]))
    auth_config.cache_clear()
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=ORIGIN + "/api/auth/", headers={"X-Clinic-Flow": "1"}
        ) as c:
            yield c
    finally:
        auth_config.cache_clear()
        await engine.dispose()


async def start(client, method="flash_call"):
    r = await client.post("request", json={"phone": PHONE, "method": method})
    assert r.status_code == 200
    assert "internal-id" not in r.text and "0123" not in r.text.replace(r.json()["challenge"], "")
    return r.json()


async def signin(client):
    data = await start(client)
    assert (await client.post("verify", json={**data, "code": "0123"})).status_code == 200


async def test_phone_methods(client, monkeypatch):
    assert (await client.post("request", json={"phone": PHONE})).status_code == 403
    data = await start(client)
    async with web_auth.async_session() as db:
        assert (await db.get(LoginCode, 1)).digest != "0123"
    assert (await client.post("verify", json={**data, "code": "0000"})).status_code == 401
    assert (await client.post("verify", json={**data, "code": "0123"})).status_code == 200
    assert (await client.post("verify", json={**data, "code": "0123"})).status_code == 401
    assert (await client.get("me")).status_code == 200
    monkeypatch.setenv("AUTH_METHODS", "call_check")
    auth_config.cache_clear()
    assert (await client.get("me")).status_code == 401
    assert (await client.post("passkeys/login/options")).status_code == 403


async def test_outgoing(client):
    data = await start(client, "call_check")
    assert data.pop("number") == "+78000000000"
    assert (await client.post("verify", json={**data, "code": "0123"})).status_code == 401
    assert (await client.post("call-status", json=data)).json()["status"] == "pending"
    assert not client.cookies
    assert (await client.post("call-status", json=data)).json()["status"] == "confirmed"
    assert (await client.get("me")).status_code == 200
    assert (await client.post("call-status", json=data)).status_code == 401
    SmsRu.status.assert_called_with("internal-id")


async def test_calls_blocked(client):
    async with web_auth.async_session.begin() as db:
        db.add(Account(worker_id=1, blocked=True))
    for _ in range(5):
        await start(client)
    assert (await client.post("request", json={"phone": PHONE, "method": "flash_call"})).status_code == 429
    SmsRu.flash.assert_not_called()


async def test_gateway(monkeypatch):
    gateway = SmsRu("fake")
    monkeypatch.setattr(
        gateway,
        "_request",
        AsyncMock(
            side_effect=[
                {"code": "0123"},
                {"check_id": "provider", "call_phone": "78000000000"},
                {"check_status": "400"},
                {"check_status": 401},
                {"check_status": "402"},
                {"status_code": 100},
            ]
        ),
    )
    assert await gateway.flash(PHONE, "127.0.0.1") == "0123"
    assert await gateway.start(PHONE) == ("provider", "+78000000000", None)
    assert [await gateway.status("provider") for _ in range(3)] == ["pending", "confirmed", "expired"]
    with pytest.raises(CallUnavailableError):
        await gateway.status("provider")


def test_config(monkeypatch):
    auth_config.cache_clear()
    for methods in ("passkey", "unavailable", "flash_call", "telegram,passkey"):
        monkeypatch.setenv("AUTH_METHODS", methods)
        monkeypatch.setenv("PASSKEY_ORIGIN", "http://clinic.test")
        monkeypatch.setenv("SMS_RU_API_ID", "")
        with pytest.raises(ValueError):
            auth_config()


class Authenticator:
    """Synthetic discoverable ES256 credential. Exercise actual WebAuthn verification."""

    def __init__(self):
        self.private = ec.generate_private_key(ec.SECP256R1())
        self.cid = secrets.token_bytes(32)
        self.counter = 0
        self.rp = hashlib.sha256(b"clinic.test").digest()

    def proof(self, opts, *, origin=ORIGIN, uv=True):
        create = "user" in opts
        challenge = opts["challenge"]
        client = json.dumps(
            {"type": "webauthn.create" if create else "webauthn.get", "challenge": challenge, "origin": origin}
        ).encode()
        response = {"clientDataJSON": encode(client)}
        flags = (5 if uv else 1) | (64 if create else 0)
        if not create:
            self.counter += 1
        data = self.rp + bytes([flags]) + self.counter.to_bytes(4, "big")
        if create:
            self.handle = opts["user"]["id"]
            point = self.private.public_key().public_numbers()
            key = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: point.x.to_bytes(32, "big"), -3: point.y.to_bytes(32, "big")})
            data += bytes(16) + len(self.cid).to_bytes(2, "big") + self.cid + key
            response["attestationObject"] = encode(cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": data}))
        else:
            signature = self.private.sign(data + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
            response.update(userHandle=self.handle, signature=encode(signature), authenticatorData=encode(data))
        return {
            "challenge": challenge,
            "credential": {
                "type": "public-key",
                "id": encode(self.cid),
                "rawId": encode(self.cid),
                "response": response,
            },
        }


async def test_passkeys(client):
    device = Authenticator()
    assert (await client.post("passkeys/register/options")).status_code == 401
    await signin(client)
    opts = (await client.post("passkeys/register/options")).json()
    assert opts["authenticatorSelection"]["userVerification"] == "required"
    register = device.proof(opts)
    assert (await client.post("passkeys/register", json=register)).status_code == 200
    assert (await client.post("passkeys/register", json=register)).status_code == 401
    original = client.cookies[web_auth.COOKIE]
    client.cookies.clear()
    for params in ({"uv": False}, {"origin": "https://other.test"}, {}):
        opts = (await client.post("passkeys/login/options")).json()
        proof = device.proof(opts, **params)
        assert (await client.post("passkeys/login", json=proof)).status_code == (401 if params else 200)
        assert (await client.post("passkeys/login", json=proof)).status_code == 401
    assert (await client.get("me")).status_code == 200
    assert (await client.post("passkeys/reset")).status_code == 403
    token = client.cookies[web_auth.COOKIE]
    client.cookies.clear()
    client.cookies.set(web_auth.COOKIE, original)
    assert (await client.post("passkeys/reset")).status_code == 200
    async with web_auth.async_session() as db:
        assert not await db.scalar(select(WebSession).where(WebSession.digest == web_auth.session_hash(token)))


async def test_outgoing_unknown_phone(client):
    result = await client.post("request", json={"phone": "79000000022", "method": "call_check"})
    assert result.status_code == 200
    assert result.json()["backup"] == "+74950000000"
    data = {"challenge": result.json()["challenge"]}
    assert (await client.post("call-status", json=data)).json()["status"] == "pending"
    assert (await client.post("call-status", json=data)).status_code == 401
    assert not client.cookies


async def register_device(client, label):
    device = Authenticator()
    opts = (await client.post("passkeys/register/options")).json()
    assert (await client.post("passkeys/register", json={**device.proof(opts), "label": label})).status_code == 200
    return device


async def use_device(client, device):
    opts = (await client.post("passkeys/login/options")).json()
    return await client.post("passkeys/login", json=device.proof(opts))


def switch_cookie(client, token):
    client.cookies.clear()
    client.cookies.set(web_auth.COOKIE, token, domain="clinic.test", path="/")


async def test_device_controls(client):
    await signin(client)
    original = client.cookies[web_auth.COOKIE]
    assert (await client.get("passkeys")).json()["offer"]
    assert (await client.post("passkeys/dismiss")).status_code == 200
    assert not (await client.get("passkeys")).json()["offer"]
    first = await register_device(client, "Личный")
    second = await register_device(client, "Рабочий")
    info = (await client.get("passkeys")).json()
    assert info["count"] == 2
    handle = next(k["id"] for k in info["keys"] if k["label"] == "Личный")
    assert encode(first.cid) not in str(info)
    for device in [first, second]:
        client.cookies.clear()
        assert (await use_device(client, device)).status_code == 200
    other = client.cookies[web_auth.COOKIE]
    assert (await client.post(f"passkeys/{handle}/revoke")).status_code == 403
    switch_cookie(client, original)
    assert (await client.post(f"passkeys/{handle}/revoke")).status_code == 200
    assert (await client.get("passkeys")).json()["count"] == 1
    assert (await use_device(client, first)).status_code == 401
    sessions = (await client.get("sessions")).json()
    assert len(sessions) == 2 and sessions[0]["current"] and sessions[1]["method"] == "passkey"
    assert original not in str(sessions) and web_auth.session_hash(original) not in str(sessions)
    assert (await client.post("sessions/" + sessions[0]["id"] + "/revoke")).status_code == 409
    assert (await client.post("sessions/" + sessions[1]["id"] + "/revoke")).status_code == 200
    switch_cookie(client, other)
    assert (await client.get("me")).status_code == 401
    switch_cookie(client, original)
    assert (await client.post("sessions/all/revoke")).status_code == 200
    assert (await client.get("me")).status_code == 401
    assert (await use_device(client, second)).status_code == 200


async def test_manager_lost_phone(client):
    from app.application.registration.sessions import handle
    from app.infrastructure.db.models import Appointment, AuditEvent, Branch, LoginIdentity, Passkey

    await signin(client)
    device = await register_device(client, "Телефон")
    original = client.cookies[web_auth.COOKIE]
    async with web_auth.async_session.begin() as db:
        db.add(Worker(id=2, phone="79000000012", full_name="Nurse"))
        await db.flush()
        db.add(Account(id=2, worker_id=2))
        await db.flush()
        db.add(LoginIdentity(id=3, account_id=2, provider="flash_call", phone="79000000012", subject="79000000012"))
        await db.flush()
        db.add(
            WebSession(digest=web_auth.session_hash("other"), identity_id=3, expires=int(web_auth.time.time()) + 600)
        )
    assert (await client.post(f"sessions/{handle(web_auth.session_hash('other'))}/revoke")).status_code == 404
    switch_cookie(client, "other")
    url = ORIGIN + "/api/staff/directory/1/reset-access"
    assert (await client.post(url)).status_code == 403
    async with web_auth.async_session.begin() as db:
        db.add(Branch(id=1, name="Филиал"))
        await db.flush()
        db.add_all([Appointment(worker_id=i, branch_id=1, role="head_nurse") for i in (1, 2)])
    assert (await client.post(url)).status_code == 403
    assert (await client.post(url.replace("/1/", "/2/"))).status_code == 403
    async with web_auth.async_session.begin() as db:
        (await db.scalar(select(Appointment).where(Appointment.worker_id == 1))).role = "assistant"
    assert (await client.post(url)).status_code == 200
    assert (await client.get("me")).status_code == 200
    switch_cookie(client, original)
    assert (await client.get("me")).status_code == 401
    assert (await use_device(client, device)).status_code == 401
    async with web_auth.async_session() as db:
        assert not await db.scalar(select(Passkey))
        assert not await db.get(LoginCode, 1)
        assert (await db.get(Worker, 1)).is_active
        assert (await db.scalar(select(AuditEvent).where(AuditEvent.action == "staff.reset_access"))).actor_id == 2


async def test_public_bot_name_only_for_enabled_telegram(client, monkeypatch):
    monkeypatch.setattr(app, "state", type(app.state)())
    app.state.bot_username = "example_bot"
    assert "bot_username" not in (await client.get("methods")).json()
    monkeypatch.setenv("AUTH_METHODS", "telegram")
    auth_config.cache_clear()
    assert (await client.get("methods")).json() == {"methods": ["telegram"], "bot_username": "example_bot"}
    app.state.bot_username = None
    assert (await client.get("methods")).json() == {"methods": ["telegram"]}
