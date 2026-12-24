"""Discoverable WebAuthn credentials. Registration requires recent phone verification."""

import json
import secrets
import time

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from webauthn import (
    base64url_to_bytes,
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import bytes_to_base64url
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app import web_auth as auth
from app.auth_config import auth_config, PHONE
from app.infrastructure.db.auth import login_worker
from app.infrastructure.db.models import Account, LoginIdentity, Passkey, PasskeyChallenge, WebSession

router = APIRouter(prefix="/api/auth/passkeys")
UV = UserVerificationRequirement.REQUIRED


class Proof(BaseModel):
    challenge: str = Field(pattern=r"^[a-zA-Z0-9_-]{43}$")
    credential: dict


class Registration(Proof):
    label: str = Field(default="", max_length=100)


def enabled():
    config = auth_config()
    if "passkey" not in config.methods:
        raise HTTPException(403)
    return config


async def owner(db, request, *, fresh=True):
    digest = auth.session_hash(request.cookies.get(auth.COOKIE, ""))
    session = await db.get(WebSession, digest)
    if not session or session.expires <= time.time():
        raise HTTPException(401)
    source = await db.get(LoginIdentity, session.identity_id)
    worker = await auth.valid_worker(db, source)
    if not worker or not await login_worker(db, worker.id, source.provider):
        raise HTTPException(401)
    # A reset may have completed while waiting for the worker lock.
    if not await db.scalar(select(WebSession.digest).where(WebSession.digest == digest).with_for_update()):
        raise HTTPException(401)
    recent = source.provider in PHONE and session.expires > time.time() + auth.LIFETIME - 600
    if fresh and not recent:
        raise HTTPException(403)
    identity = await db.scalar(
        select(LoginIdentity).where(LoginIdentity.account_id == source.account_id, LoginIdentity.provider == "passkey")
    )
    return digest, source, worker, identity, recent


async def credentials(db, identity):
    if not identity:
        return []
    return list(await db.scalars(select(Passkey.credential).where(Passkey.identity_id == identity.id)))


def save_options(db, opts, digest=None):
    data = json.loads(options_to_json(opts))
    db.add(PasskeyChallenge(challenge=data["challenge"], session_digest=digest, expires=int(time.time()) + 180))
    return data


async def consume(challenge, digest=None):
    # Commit consumption separately so even failed proofs cannot be replayed.
    async with auth.async_session.begin() as db:
        used = await db.scalar(
            delete(PasskeyChallenge)
            .where(
                PasskeyChallenge.challenge == challenge,
                PasskeyChallenge.session_digest == digest,
                PasskeyChallenge.expires > int(time.time()),
            )
            .returning(PasskeyChallenge.challenge)
        )
    if not used:
        raise HTTPException(401)


@router.get("")
async def info(request: Request):
    enabled()
    async with auth.async_session() as db:
        _, source, _, identity, recent = await owner(db, request, fresh=False)
        account = await db.get(Account, source.account_id)
        keys = []
        if identity:
            for key in await db.scalars(
                select(Passkey).where(Passkey.identity_id == identity.id).order_by(Passkey.credential)
            ):
                handle = auth.session_hash("key:" + key.credential)
                keys.append(dict(id=handle, label=key.label or "Ключ", suffix=handle[:6]))
        return dict(count=len(keys), keys=keys, recent=recent, offer=recent and not keys and not account.key_offer_seen)


@router.post("/dismiss")
async def dismiss(request: Request):
    enabled()
    async with auth.async_session.begin() as db:
        _, source, _, _, _ = await owner(db, request, fresh=False)
        (await db.get(Account, source.account_id)).key_offer_seen = True
    return {"ok": True}


@router.post("/{handle}/revoke")
async def revoke(handle: str, request: Request):
    enabled()
    async with auth.async_session.begin() as db:
        _, _, _, identity, _ = await owner(db, request)
        credential = next(
            (key for key in await credentials(db, identity) if auth.session_hash("key:" + key) == handle), None
        )
        if not credential:
            raise HTTPException(404)
        # Older sessions have no credential link and cannot safely be attributed to another key.
        await db.execute(
            delete(WebSession).where(WebSession.identity_id == identity.id, WebSession.passkey_id.is_(None))
        )
        await db.execute(delete(Passkey).where(Passkey.credential == credential, Passkey.identity_id == identity.id))
    return {"ok": True}


@router.post("/reset")
async def reset(request: Request):
    enabled()
    async with auth.async_session.begin() as db:
        digest, _, _, identity, _ = await owner(db, request)
        await db.execute(delete(PasskeyChallenge).where(PasskeyChallenge.session_digest == digest))
        if identity:
            await db.delete(identity)
    return {"ok": True}


@router.post("/register/options")
async def register_options(request: Request):
    config = enabled()
    await auth.check_rate(request, "register", 20)
    async with auth.async_session.begin() as db:
        digest, source, worker, identity, _ = await owner(db, request)
        if not identity:
            identity = LoginIdentity(
                account_id=source.account_id, provider="passkey", subject=secrets.token_urlsafe(32), phone=source.phone
            )
            db.add(identity)
            await db.flush()
        known = await credentials(db, identity)
        return save_options(
            db,
            generate_registration_options(
                rp_id=config.rp_id,
                challenge=secrets.token_bytes(32),
                rp_name="Clinic Flow",
                user_id=base64url_to_bytes(identity.subject),
                user_name=worker.full_name or "Сотрудник",
                authenticator_selection=AuthenticatorSelectionCriteria(
                    resident_key=ResidentKeyRequirement.REQUIRED, require_resident_key=True, user_verification=UV
                ),
                exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(k)) for k in known],
            ),
            digest,
        )


def expected(config, data):
    return dict(
        credential=data.credential,
        expected_challenge=base64url_to_bytes(data.challenge),
        expected_origin=config.origin,
        expected_rp_id=config.rp_id,
        require_user_verification=True,
    )


@router.post("/register")
async def register(data: Registration, request: Request):
    config = enabled()
    await consume(data.challenge, auth.session_hash(request.cookies.get(auth.COOKIE, "")))
    try:
        proof = verify_registration_response(**expected(config, data))
    except (WebAuthnException, ValueError, TypeError, KeyError, AttributeError, IndexError):
        raise HTTPException(401) from None
    try:
        async with auth.async_session.begin() as db:
            _, source, _, identity, _ = await owner(db, request)
            if not identity or len(await credentials(db, identity)) >= 10 or len(proof.credential_id) > 1023:
                raise HTTPException(409)
            (await db.get(Account, source.account_id)).key_offer_seen = True
            db.add(
                Passkey(
                    label=data.label.strip() or auth.device_label(request),
                    credential=bytes_to_base64url(proof.credential_id),
                    identity_id=identity.id,
                    public_key=bytes_to_base64url(proof.credential_public_key),
                    counter=proof.sign_count,
                )
            )
    except IntegrityError:
        raise HTTPException(409) from None
    return {"ok": True}


@router.post("/login/options")
async def login_options(request: Request):
    config = enabled()
    await auth.check_rate(request, "passkey", 30)
    async with auth.async_session.begin() as db:
        return save_options(
            db,
            generate_authentication_options(
                rp_id=config.rp_id, challenge=secrets.token_bytes(32), user_verification=UV
            ),
        )


@router.post("/login")
async def login(data: Proof, request: Request, response: Response):
    config = enabled()
    await auth.check_rate(request, "passkey_verify", 60)
    await consume(data.challenge)
    credential = data.credential.get("id")
    if not isinstance(credential, str) or len(credential) > 1400:
        raise HTTPException(401)
    async with auth.async_session.begin() as db:
        worker_id = await db.scalar(
            select(Account.worker_id)
            .join(LoginIdentity, LoginIdentity.account_id == Account.id)
            .join(Passkey, Passkey.identity_id == LoginIdentity.id)
            .where(Passkey.credential == credential)
        )
        worker = await login_worker(db, worker_id, "passkey") if worker_id else None
        key = await db.get(Passkey, credential, with_for_update=True) if worker else None
        identity = await db.get(LoginIdentity, key.identity_id) if key else None
        if not identity or identity.provider != "passkey" or await auth.valid_worker(db, identity) != worker:
            raise HTTPException(401)
        try:
            if data.credential["response"]["userHandle"] != identity.subject:
                raise HTTPException(401)
            proof = verify_authentication_response(
                **expected(config, data),
                credential_public_key=base64url_to_bytes(key.public_key),
                credential_current_sign_count=key.counter,
            )
        except (WebAuthnException, ValueError, TypeError, KeyError, AttributeError, IndexError):
            raise HTTPException(401) from None
        key.counter = proof.new_sign_count
        auth.issue_session(db, response, identity, request, passkey_id=key.credential)
    return {"ok": True}
