from contextlib import asynccontextmanager

from sqlalchemy import case, delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError

from app.application import errors
from app.infrastructure.db.auth import login_identity, login_worker, unique_worker
from app.infrastructure.db.models import (
    Account,
    LoginCode,
    LoginIdentity,
    LoginLimit,
    OutgoingCall,
    Passkey,
    PasskeyChallenge,
    WebSession,
    Worker,
)
from app.infrastructure.db.store import SqlStore


def identities(worker_id):
    return select(LoginIdentity.id).join(Account).where(Account.worker_id == worker_id)


class SqlIdentityStore(SqlStore):
    async def count(self, key, minute):
        insert = sqlite_insert if self.session.get_bind().dialect.name == "sqlite" else pg_insert
        stmt = insert(LoginLimit).values(bucket=key, window=minute, requests=1)
        stmt = stmt.on_conflict_do_update(
            index_elements=[LoginLimit.bucket],
            set_={
                "window": minute,
                "requests": case((LoginLimit.window == minute, LoginLimit.requests + 1), else_=1),
            },
        ).returning(LoginLimit.requests)
        count = await self.session.scalar(stmt)
        return count

    async def account(self, account_id):
        return await self.session.get(Account, account_id)

    async def worker(self, worker_id):
        return await self.session.get(Worker, worker_id)

    async def find(self, phone, method):
        return await unique_worker(self.session, phone, method)

    async def lock_worker(self, worker_id, method):
        return await login_worker(self.session, worker_id, method)

    async def login(self, worker, method):
        return await login_identity(self.session, worker, method)

    async def code(self, worker_id):
        return await self.session.get(LoginCode, worker_id, with_for_update=True)

    async def identity(self, identity_id):
        return await self.session.get(LoginIdentity, identity_id)

    async def session_by_digest(self, digest):
        return await self.session.get(WebSession, digest)

    async def logout(self, digest):
        return await self.session.execute(delete(WebSession).where(WebSession.digest == digest))

    async def outgoing(self, challenge):
        return await self.session.scalar(
            select(OutgoingCall).where(OutgoingCall.challenge == challenge).with_for_update()
        )

    async def challenge(self, challenge):
        return (
            await self.session.execute(
                select(LoginCode.worker_id, LoginCode.method).where(LoginCode.challenge == challenge)
            )
        ).first()

    async def reference(self, challenge, since):
        return await self.session.scalar(
            select(OutgoingCall.reference).where(OutgoingCall.challenge == challenge, OutgoingCall.issued > since)
        )

    async def consume_call(self, challenge, ref):
        return await self.session.scalar(
            delete(OutgoingCall)
            .where(OutgoingCall.challenge == challenge, OutgoingCall.reference == ref)
            .returning(OutgoingCall.challenge)
        )

    async def lock_session(self, digest):
        return await self.session.scalar(select(WebSession.digest).where(WebSession.digest == digest).with_for_update())

    async def key_identity(self, account_id):
        return await self.session.scalar(
            select(LoginIdentity).where(LoginIdentity.account_id == account_id, LoginIdentity.provider == "passkey")
        )

    async def credentials(self, identity_id):
        return await self.session.scalars(select(Passkey.credential).where(Passkey.identity_id == identity_id))

    async def keys(self, identity_id):
        return await self.session.scalars(
            select(Passkey).where(Passkey.identity_id == identity_id).order_by(Passkey.credential)
        )

    async def lock_key(self, credential):
        return await self.session.get(Passkey, credential, with_for_update=True)

    async def reset_challenges(self, digest):
        return await self.session.execute(delete(PasskeyChallenge).where(PasskeyChallenge.session_digest == digest))

    async def digests(self, worker_id, now):
        return await self.session.scalars(
            select(WebSession.digest).where(WebSession.identity_id.in_(identities(worker_id)), WebSession.expires > now)
        )

    def new_code(self, **values):
        item = LoginCode(**values)
        self.session.add(item)
        return item

    def new_identity(self, **values):
        item = LoginIdentity(**values)
        self.session.add(item)
        return item

    def add_session(self, **values):
        item = WebSession(**values)
        self.session.add(item)
        return item

    def add_key(self, **values):
        item = Passkey(**values)
        self.session.add(item)
        return item

    def add_challenge(self, **values):
        item = PasskeyChallenge(**values)
        self.session.add(item)
        return item

    async def flash_target(self, challenge):
        pair = (
            await self.session.execute(
                select(LoginCode, Worker)
                .join(Worker, Worker.id == LoginCode.worker_id)
                .where(LoginCode.challenge == challenge)
                .with_for_update(of=LoginCode)
            )
        ).first()
        return pair

    async def reserve(self, digest, challenge, now, cutoff):
        insert = sqlite_insert if self.session.get_bind().dialect.name == "sqlite" else pg_insert
        values = dict(challenge=challenge, issued=now, reference=None)
        stmt = (
            insert(OutgoingCall)
            .values(phone_digest=digest, **values)
            .on_conflict_do_update(
                index_elements=[OutgoingCall.phone_digest], set_=values, where=OutgoingCall.issued <= cutoff
            )
            .returning(OutgoingCall.challenge)
        )
        return await self.session.scalar(stmt)

    async def consume_proof(self, challenge, digest, now):
        used = await self.session.scalar(
            delete(PasskeyChallenge)
            .where(
                PasskeyChallenge.challenge == challenge,
                PasskeyChallenge.session_digest == digest,
                PasskeyChallenge.expires > now,
            )
            .returning(PasskeyChallenge.challenge)
        )
        return used

    async def revoke_key(self, identity_id, credential):
        # Older sessions have no credential link and cannot safely be attributed to another key.
        await self.session.execute(
            delete(WebSession).where(WebSession.identity_id == identity_id, WebSession.passkey_id.is_(None))
        )
        await self.session.execute(
            delete(Passkey).where(Passkey.credential == credential, Passkey.identity_id == identity_id)
        )

    async def key_owner(self, credential):
        return await self.session.scalar(
            select(Account.worker_id)
            .join(LoginIdentity, LoginIdentity.account_id == Account.id)
            .join(Passkey, Passkey.identity_id == LoginIdentity.id)
            .where(Passkey.credential == credential)
        )

    async def sessions(self, worker_id, current, now):
        return await self.session.execute(
            select(WebSession, LoginIdentity.provider)
            .join(LoginIdentity, WebSession.identity_id == LoginIdentity.id)
            .where(WebSession.identity_id.in_(identities(worker_id)), WebSession.expires > now)
            .order_by((WebSession.digest == current).desc(), WebSession.expires.desc())
        )

    async def revoke(self, worker_id, digest=None):
        query = delete(WebSession).where(WebSession.identity_id.in_(identities(worker_id)))
        if digest is not None:
            query = query.where(WebSession.digest == digest)
        await self.session.execute(query)


class IdentityTransactions:
    def __init__(self, factory):
        self.factory = factory

    @asynccontextmanager
    async def __call__(self, *, write=False):
        try:
            async with self.factory.begin() if write else self.factory() as db:
                yield SqlIdentityStore(db)
        except IntegrityError as exc:
            raise errors.ConflictError from exc
