import secrets
import time

from app.application import errors
from app.application.registration.login import LIFETIME, LoginService, session_hash
from app.application.registration.ports_identity import PasskeyGateway
from app.domain.login import PHONE


class PasskeyService:
    def __init__(self, auth: LoginService, gateway: PasskeyGateway):
        self.auth = auth
        self.gateway = gateway

    def enabled(self):
        if "passkey" not in self.auth.config.methods:
            raise errors.DeniedError()
        return self.auth.config

    def save_options(self, store, data, digest=None):
        store.add_challenge(challenge=data["challenge"], session_digest=digest, expires=int(time.time()) + 180)
        return data

    async def consume(self, challenge, digest=None):
        # A failed proof still consumes its challenge in a separate transaction.
        async with self.auth.transactions(write=True) as store:
            used = await store.consume_proof(challenge, digest, int(time.time()))
        if not used:
            raise errors.UnauthorizedError()

    async def owner(self, store, *, fresh=True):
        digest = self.auth.digest
        session = await store.session_by_digest(digest)
        if not session or session.expires <= time.time():
            raise errors.UnauthorizedError()
        source = await store.identity(session.identity_id)
        worker = await self.auth.valid_worker(store, source)
        if not worker or not await store.lock_worker(worker.id, source.provider):
            raise errors.UnauthorizedError()
        # A reset may have completed while waiting for the worker lock.
        if not await store.lock_session(digest):
            raise errors.UnauthorizedError()
        recent = source.provider in PHONE and session.expires > time.time() + LIFETIME - 600
        if fresh and not recent:
            raise errors.DeniedError()
        identity = await store.key_identity(source.account_id)
        return digest, source, worker, identity, recent

    async def credentials(self, store, identity):
        if not identity:
            return []
        return list(await store.credentials(identity.id))

    async def info(self):
        self.enabled()
        async with self.auth.transactions() as store:
            _, source, _, identity, recent = await self.owner(store, fresh=False)
            account = await store.account(source.account_id)
            keys = []
            if identity:
                for key in await store.keys(identity.id):
                    handle = session_hash("key:" + key.credential)
                    keys.append(dict(id=handle, label=key.label or "Ключ", suffix=handle[:6]))
            return dict(
                count=len(keys), keys=keys, recent=recent, offer=recent and not keys and not account.key_offer_seen
            )

    async def dismiss(self):
        self.enabled()
        async with self.auth.transactions(write=True) as store:
            _, source, _, _, _ = await self.owner(store, fresh=False)
            (await store.account(source.account_id)).key_offer_seen = True
        return {"ok": True}

    async def reset(self):
        self.enabled()
        async with self.auth.transactions(write=True) as store:
            digest, _, _, identity, _ = await self.owner(store)
            await store.reset_challenges(digest)
            if identity:
                await store.remove(identity)
        return {"ok": True}

    async def revoke(self, handle):
        self.enabled()
        async with self.auth.transactions(write=True) as store:
            _, _, _, identity, _ = await self.owner(store)
            credential = next(
                (key for key in await self.credentials(store, identity) if session_hash("key:" + key) == handle), None
            )
            if not credential:
                raise errors.MissingError()
            await store.revoke_key(identity.id, credential)
        return {"ok": True}

    async def register_options(self):
        config = self.enabled()
        await self.auth.check_rate("register", 20)
        async with self.auth.transactions(write=True) as store:
            digest, source, worker, identity, _ = await self.owner(store)
            if not identity:
                identity = store.new_identity(
                    account_id=source.account_id,
                    provider="passkey",
                    subject=secrets.token_urlsafe(32),
                    phone=source.phone,
                )
                await store.flush()
            known = await self.credentials(store, identity)
            return self.save_options(
                store, self.gateway.registration_options(config, identity.subject, worker.full_name, known), digest
            )

    async def register(self, data):
        config = self.enabled()
        await self.consume(data.challenge, self.auth.digest)
        credential, public_key, counter, length = self.gateway.registration(config, data)
        async with self.auth.transactions(write=True) as store:
            _, source, _, identity, _ = await self.owner(store)
            if not identity or len(await self.credentials(store, identity)) >= 10 or length > 1023:
                raise errors.ConflictError
            (await store.account(source.account_id)).key_offer_seen = True
            store.add_key(
                label=data.label.strip() or self.auth.device,
                credential=credential,
                identity_id=identity.id,
                public_key=public_key,
                counter=counter,
            )
        return {"ok": True}

    async def login_options(self):
        config = self.enabled()
        await self.auth.check_rate("passkey", 30)
        async with self.auth.transactions(write=True) as store:
            return self.save_options(store, self.gateway.authentication_options(config))

    async def login(self, data):
        config = self.enabled()
        await self.auth.check_rate("passkey_verify", 60)
        await self.consume(data.challenge)
        credential = data.credential.get("id")
        if not isinstance(credential, str) or len(credential) > 1400:
            raise errors.UnauthorizedError()
        async with self.auth.transactions(write=True) as store:
            worker_id = await store.key_owner(credential)
            worker = await store.lock_worker(worker_id, "passkey") if worker_id else None
            key = await store.lock_key(credential) if worker else None
            identity = await store.identity(key.identity_id) if key else None
            if (
                not identity
                or identity.provider != "passkey"
                or await self.auth.valid_worker(store, identity) != worker
            ):
                raise errors.UnauthorizedError()
            key.counter = self.gateway.authenticate(config, data, identity.subject, key)
            self.auth.issue_session(store, identity, passkey_id=key.credential)
        return {"ok": True}
