from contextlib import asynccontextmanager
from datetime import date as date_cls, datetime

from sqlalchemy import delete, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.registration.phone import normalize_phone
from app.domain.entities import (
    AdminUser as AdminUserEntity,
    Answer as AnswerEntity,
    Cabinet as CabinetEntity,
    Instrument as InstrumentEntity,
    InstrumentMove as InstrumentMoveEntity,
    KnowledgeManipulation as KnowledgeManipulationEntity,
    KnowledgeSection as KnowledgeSectionEntity,
    Pair as PairEntity,
    Shift as ShiftEntity,
    Survey as SurveyEntity,
    Worker as WorkerEntity,
)
from app.domain.instruments.entities import MovePhotoKeys
from app.domain.repositories import (
    AdminRepository,
    AnswerRepository,
    CabinetRepository,
    InstrumentMoveRepository,
    InstrumentRepository,
    KnowledgeBaseRepository,
    PairRepository,
    ShiftRepository,
    SurveyRepository,
    WorkerRepository,
)
from app.domain.shifts.matching import can_remove_import
from app.domain.shifts.value_objects import future_slot, ShiftImportRow
from app.domain.workers.roles import MAIN_BRANCH
from app.infrastructure.db.audit import record, record_telegram, telegram_actor
from app.infrastructure.db.auth import lock_phone
from app.infrastructure.db.mappers import (
    from_admin_entity,
    from_answer_entity,
    from_cabinet_entity,
    from_instrument_entity,
    from_instrument_move_entity,
    from_pair_entity,
    from_survey_entity,
    from_worker_entity,
    to_admin_entity,
    to_answer_entity,
    to_cabinet_entity,
    to_instrument_entity,
    to_instrument_move_entity,
    to_knowledge_item_entity,
    to_knowledge_manipulation_entity,
    to_knowledge_section_entity,
    to_pair_entity,
    to_shift_entity,
    to_survey_entity,
    to_worker_entity,
)
from app.infrastructure.db.models import (
    AdminUser as AdminUserModel,
    Answer as AnswerModel,
    Appointment,
    async_session,
    Cabinet as CabinetModel,
    Instrument as InstrumentModel,
    InstrumentMove as InstrumentMoveModel,
    KnowledgeItem as KnowledgeItemModel,
    KnowledgeManipulation as KnowledgeManipulationModel,
    KnowledgeSection as KnowledgeSectionModel,
    Pair as PairModel,
    ScheduleIssue,
    Shift as ShiftModel,
    ShiftPlan,
    ShiftSession,
    Survey as SurveyModel,
    Worker as WorkerModel,
)
from app.infrastructure.db.positions import resolve_schedule, roster
from app.infrastructure.db.review_assignments import lock_assignments
from app.infrastructure.db.sterilization import rooms
from app.text_utils import name_key


@asynccontextmanager
async def _session_scope(external: AsyncSession | None):
    """Дать сессию для работы репозитория.

    Если сессия пришла извне (из Unit of Work) — отдаём её и не управляем
    транзакцией: коммит/откат за вызывающим (owns=False). Иначе открываем
    собственную сессию и владеем её жизненным циклом (owns=True).
    """
    if external is not None:
        yield external, False
    else:
        async with async_session() as session:
            yield session, True


class SqlAlchemyAdminRepository(AdminRepository):
    @staticmethod
    def _matches(chat_id):
        active = select(WorkerModel.id).where(WorkerModel.chat_id == chat_id, WorkerModel.active_employee)
        return AdminUserModel.worker_id.in_(active) | (
            AdminUserModel.worker_id.is_(None) & (AdminUserModel.chat_id == chat_id)
        )

    async def list_all(self):
        async with async_session() as session:
            result = await session.execute(
                select(AdminUserModel).where(AdminUserModel.chat_id.is_not(None)).order_by(AdminUserModel.chat_id)
            )
            return [to_admin_entity(item) for item in result.scalars().all()]

    async def get_by_chat_id(self, chat_id: str) -> AdminUserEntity | None:
        async with async_session() as session:
            stmt = select(AdminUserModel).where(self._matches(chat_id))
            result = await session.execute(stmt)
            return to_admin_entity(result.scalar_one_or_none())

    async def exists(self, chat_id: str) -> bool:
        async with async_session() as session:
            stmt = select(AdminUserModel.id).where(self._matches(chat_id))
            result = await session.execute(stmt)
            return result.scalar_one_or_none() is not None

    async def add(self, admin: AdminUserEntity) -> bool:
        async with async_session() as session:
            stmt = select(AdminUserModel.id).where(self._matches(admin.chat_id))
            existing = await session.execute(stmt)
            if existing.scalar_one_or_none():
                return False
            model = from_admin_entity(admin)
            session.add(model)
            targets = list(
                await session.scalars(
                    select(WorkerModel.id).where(WorkerModel.chat_id == admin.chat_id, WorkerModel.active_employee)
                )
            )
            if len(targets) != 1:
                return False
            target = targets[0]
            model.worker_id = target
            record_telegram(session, "admin.grant", target, **({} if target else {"target_chat_id": admin.chat_id}))
            await session.commit()
            return True

    async def delete_by_chat_id(self, chat_id: str) -> bool:
        async with async_session() as session:
            stmt = select(AdminUserModel).where(self._matches(chat_id))
            result = await session.execute(stmt)
            admin = result.scalar_one_or_none()
            if not admin:
                return False
            target = await session.scalar(select(WorkerModel.id).where(WorkerModel.chat_id == admin.chat_id))
            record_telegram(session, "admin.revoke", target, **({} if target else {"target_chat_id": admin.chat_id}))
            await session.delete(admin)
            await session.commit()
            return True


class SqlAlchemyWorkerRepository(WorkerRepository):
    async def schedule_rows(self):
        async with async_session() as session:
            return [
                [alias.label, w.full_name, a.speciality, a.role, str(w.id), str(a.id)]
                for a, alias, w in await roster(session)
                if alias and w.is_active
            ]

    @staticmethod
    def _active_clause():
        return or_(WorkerModel.is_active.is_(True), WorkerModel.is_active.is_(None))

    async def get_by_fullname(self, full_name: str, include_inactive: bool = False) -> WorkerEntity | None:
        async with async_session() as session:
            stmt = select(WorkerModel).where(WorkerModel.full_name == full_name)
            if not include_inactive:
                stmt = stmt.where(self._active_clause())
            result = await session.execute(stmt)
            return to_worker_entity(result.scalar_one_or_none())

    async def get_by_chat_id(self, chat_id: int, include_inactive: bool = False) -> WorkerEntity | None:
        async with async_session() as session:
            stmt = select(WorkerModel).where(WorkerModel.chat_id == str(chat_id))
            if not include_inactive:
                stmt = stmt.where(self._active_clause())
            stmt = stmt.order_by(
                WorkerModel.is_active.desc().nulls_last(),
                WorkerModel.id.desc(),
            ).limit(1)
            result = await session.execute(stmt)
            return to_worker_entity(result.scalar_one_or_none())

    async def get_by_id(self, worker_id: int, include_inactive: bool = False) -> WorkerEntity | None:
        async with async_session() as session:
            stmt = select(WorkerModel).where(WorkerModel.id == worker_id)
            if not include_inactive:
                stmt = stmt.where(self._active_clause())
            result = await session.execute(stmt)
            return to_worker_entity(result.scalar_one_or_none())

    async def list_all(self, include_inactive: bool = False):
        async with async_session() as session:
            stmt = select(WorkerModel)
            if not include_inactive:
                stmt = stmt.where(self._active_clause())
            result = await session.execute(stmt)
            return [to_worker_entity(item) for item in result.scalars().all()]

    async def has_position(self, worker_id: int, role: str) -> bool:
        async with async_session() as session:
            return (
                await session.scalar(
                    select(Appointment.id)
                    .where(
                        Appointment.worker_id == worker_id,
                        Appointment.branch_id == MAIN_BRANCH,
                        Appointment.role == role,
                        Appointment.active,
                    )
                    .limit(1)
                )
                is not None
            )

    async def list_unregistered(self):
        async with async_session() as session:
            stmt = select(WorkerModel).where(
                ((WorkerModel.chat_id.is_(None)) | (WorkerModel.chat_id == "")),
                self._active_clause(),
            )
            result = await session.execute(stmt)
            return [to_worker_entity(item) for item in result.scalars().all()]

    async def add(self, worker: WorkerEntity) -> None:
        async with async_session() as session:
            session.add(from_worker_entity(worker))
            await session.commit()

    async def bind_phone(self, phone: str, chat_id: str) -> int | None:
        # Registration is infrequent. Serialize competing claims in a stable order.
        async with async_session.begin() as session:
            await lock_phone(session, phone)
            rows = (await session.scalars(select(WorkerModel).order_by(WorkerModel.id).with_for_update())).all()
            linked = [row for row in rows if row.chat_id == chat_id]
            if linked:
                # A known Telegram account may only fill its own empty card.
                worker = linked[0]
                if len(linked) != 1 or not worker.active_employee or (worker.phone or "").strip():
                    return None
                if any(normalize_phone(row.phone) == phone for row in rows):
                    return None
                worker.phone = phone
                worker.staff_version += 1
                record(session, worker.id, "staff.phone_link", worker.id, source="telegram")
                return worker.id
            matches = [row for row in rows if row.active_employee and normalize_phone(row.phone) == phone]
            if len(matches) != 1 or matches[0].chat_id:
                return None
            matches[0].chat_id = chat_id
            return matches[0].id

    async def clear_chat_id(self, worker_id: int) -> bool:
        async with async_session() as session:
            worker = await session.get(WorkerModel, worker_id)
            if not worker:
                return False
            worker.chat_id = None
            await session.commit()
            return True

    async def set_file_id(self, worker_id: int, file_id: str) -> None:
        async with async_session() as session:
            worker = await session.get(WorkerModel, worker_id)
            if worker:
                worker.file_id = file_id
                await session.commit()

    async def set_active(self, worker_id: int, is_active: bool) -> bool:
        async with async_session() as session:
            worker = await session.get(WorkerModel, worker_id)
            if not worker:
                return False
            worker.is_active = is_active
            await session.commit()
            return True


class SqlAlchemySurveyRepository(SurveyRepository):
    async def get_by_name(self, name: str) -> SurveyEntity | None:
        async with async_session() as session:
            stmt = select(SurveyModel).where(SurveyModel.speciality == name)
            result = await session.execute(stmt)
            return to_survey_entity(result.scalar_one_or_none())

    async def clear_all(self) -> None:
        async with async_session() as session:
            await session.execute(delete(SurveyModel).where(SurveyModel.id >= 0))
            await session.commit()

    async def add(self, survey: SurveyEntity) -> None:
        async with async_session() as session:
            session.add(from_survey_entity(survey))
            if survey.id is not None:
                await session.flush()
                await session.execute(
                    text(
                        "SELECT setval("
                        "pg_get_serial_sequence('surveys', 'id'), "
                        "GREATEST((SELECT COALESCE(MAX(id), 1) FROM surveys), 1), "
                        "true"
                        ")"
                    )
                )
            await session.commit()


async def unique_ids(session):
    owners = {}
    for worker_id, name in await session.execute(select(WorkerModel.id, WorkerModel.full_name)):
        label = name_key(name)
        if label and not label.startswith("#"):
            owners[label] = worker_id if label not in owners else None
    return owners


class SqlAlchemyPairRepository(PairRepository):
    @staticmethod
    def _recipient():
        return PairModel.object_id.in_(select(WorkerModel.id))

    async def list_ready_by_date(self, date: date_cls):
        async with async_session() as session:
            stmt = (
                select(PairModel)
                .where(PairModel.status == "ready", PairModel.date <= date, self._recipient())
                .order_by(PairModel.id)
            )
            result = await session.execute(stmt)
            return [to_pair_entity(item) for item in result.scalars().all()]

    async def next_ready_for_subject(self, subject: int) -> PairEntity | None:
        async with async_session() as session:
            stmt = (
                select(PairModel)
                .where(PairModel.subject_id == subject, self._recipient(), PairModel.status == "ready")
                .order_by(PairModel.id)
                .limit(1)
            )
            result = await session.execute(stmt)
            return to_pair_entity(result.scalar_one_or_none())

    async def update_status(self, pair_id: int, status: str) -> None:
        async with async_session() as session:
            stmt = update(PairModel).where(PairModel.id == pair_id, PairModel.status != "done").values(status=status)
            await session.execute(stmt)
            await session.commit()

    async def reset_incomplete(self) -> None:
        async with async_session() as session:
            stmt = update(PairModel).where(PairModel.status == "in_progress").values(status="ready")
            await session.execute(stmt)
            await session.commit()

    async def add(self, pair: PairEntity) -> bool:
        async with async_session.begin() as session:
            await lock_assignments(session)
            owners = await unique_ids(session)
            if pair.subject_id is None:
                pair.subject_id = owners.get(name_key(pair.subject))
            if pair.object_id is None:
                pair.object_id = owners.get(name_key(pair.object))
            if pair.subject_id is None or pair.object_id is None:
                return False
            exists = select(PairModel.id).where(
                PairModel.subject_id == pair.subject_id,
                PairModel.object_id == pair.object_id,
                PairModel.date == pair.date,
            )
            if await session.scalar(exists) is not None:
                return False
            row = from_pair_entity(pair)
            candidates = list(
                await session.scalars(select(SurveyModel.id).where(SurveyModel.speciality == pair.survey))
            )
            if len(candidates) == 1:
                row.survey_id = candidates[0]
            session.add(row)
            return True

    async def clear_all(self) -> None:
        async with async_session() as session:
            await session.execute(delete(PairModel))
            await session.commit()


class SqlAlchemyAnswerRepository(AnswerRepository):
    async def save(self, answer: AnswerEntity, pair_id: int) -> bool:
        if answer.subject_id is None or answer.object_id is None:
            return False
        async with async_session.begin() as session:
            result = await session.execute(
                update(PairModel)
                .where(
                    PairModel.id == pair_id,
                    PairModel.status.in_(("ready", "in_progress", "web")),
                    PairModel.subject_id == answer.subject_id,
                    PairModel.object_id == answer.object_id,
                    PairModel.date == answer.survey_date,
                    PairModel.survey == answer.survey,
                )
                .values(status="done")
            )
            if not result.rowcount:
                return False
            row = from_answer_entity(answer)
            row.pair_id = pair_id
            session.add(row)
            return True

    async def list_all(self):
        async with async_session() as session:
            result = await session.execute(select(AnswerModel))
            return [to_answer_entity(item) for item in result.scalars().all()]


async def chair_session(db, row, doctor_id):
    """Reuse the same doctor's session across chairs, never across doctors."""
    if row.chair_no is None or doctor_id is None:
        return None
    existing = await db.scalar(
        select(ShiftSession.id)
        .where(
            ShiftSession.date == row.date,
            ShiftSession.type == row.type,
            ShiftSession.cabinet_id == row.cabinet_id,
            ShiftSession.doctor_id == doctor_id,
            ShiftSession.branch_id == row.branch_id,
        )
        .order_by(ShiftSession.id)
        .limit(1)
    )
    if existing is not None:
        return existing
    header = ShiftSession(
        date=row.date, type=row.type, cabinet_id=row.cabinet_id, branch_id=row.branch_id, doctor_id=doctor_id
    )
    db.add(header)
    await db.flush()
    return header.id


class SqlAlchemyShiftRepository(ShiftRepository):
    def __init__(self, session: AsyncSession | None = None):
        # session != None — репозиторий работает внутри Unit of Work на общей
        # сессии и не коммитит сам. session == None — открывает свою сессию
        # на каждый вызов (поведение по умолчанию для прямого использования).
        self._session = session

    async def clear_all(self) -> None:
        async with _session_scope(self._session) as (session, owns):
            await session.execute(delete(ShiftModel))
            if owns:
                await session.commit()

    async def sync_schedule(
        self,
        records: list[ShiftImportRow],
        *,
        protected_dates: set[date_cls | None] | None = None,
        empty_chairs: set[tuple[date_cls, str, str]] | None = None,
        truncated: bool = False,
    ) -> int:
        """Reconcile unstarted slots only on dates represented in the snapshot."""
        if not records:
            raise ValueError("Empty schedule")
        async with _session_scope(self._session) as (session, owns):
            if session.get_bind().dialect.name == "postgresql":
                await session.execute(text("SELECT pg_advisory_xact_lock(4819021)"))
            now = datetime.now()
            vacancies = empty_chairs or set()
            records, unresolved = await resolve_schedule(session, records, now)
            # Missing rows cannot prove deletion when part of a snapshot was rejected.
            incomplete = unresolved.union(protected_dates or ())
            may_be_truncated = truncated or None in incomplete
            dates = {row.date for row in records}
            if not dates:
                if owns:
                    await session.commit()
                return 0
            warning = "Дата отсутствует в графике. Сохранены ранее загруженные смены."
            await session.execute(delete(ScheduleIssue).where(ScheduleIssue.message == warning))
            missing = set()
            rows = await session.scalars(
                select(ShiftModel)
                .where(ShiftModel.date >= now.date(), ShiftModel.from_schedule)
                .order_by(ShiftModel.id)
                .with_for_update()
            )
            pending = {row.import_key(): row for row in records if future_slot(row.date, row.type, now)}
            removed = 0
            count = len(pending)
            for shift in rows:
                if not future_slot(shift.date, shift.type, now) or shift.manual:
                    continue
                previous = ShiftImportRow(
                    doctor_name=shift.doctor_name,
                    date=shift.date,
                    type=shift.type,
                    scheduled_assistant_name=shift.scheduled_assistant_name,
                    speciality=shift.speciality or "",
                    cabinet=shift.cabinet or "",
                    cabinet_id=shift.cabinet_id,
                    chair_no=shift.chair_no,
                    branch_id=shift.branch_id,
                    doctor_position=shift.plan.doctor_position if shift.plan else None,
                    assistant_position=shift.plan.assistant_position if shift.plan else None,
                )
                covered = shift.date in dates or (shift.date, shift.type, shift.cabinet) in vacancies
                incoming = pending.pop(previous.import_key(), None)
                if incoming:
                    shift.assistant_required = incoming.assistant_required
                elif not covered:
                    missing.add(shift.date)
                elif can_remove_import(shift, covered=covered, protected=incomplete, truncated=may_be_truncated):
                    await session.delete(shift)
                    removed += 1
            session.add_all(ScheduleIssue(day=day, message=warning) for day in missing)
            if pending or removed:
                record(
                    session,
                    None,
                    "schedule.sync",
                    None,
                    source="scheduler",
                    added=len(pending),
                    removed=removed,
                    protected_dates=len(incomplete),
                )
            owners = await unique_ids(session) if any(not r.doctor_position for r in pending.values()) else {}
            for row in pending.values():
                legacy = not row.doctor_position and not row.sterilization
                doctor_id = owners.get(name_key(row.doctor_name)) if legacy else None
                if row.chair_no is not None and row.doctor_position is not None:
                    doctor_id = (await session.get(Appointment, row.doctor_position)).worker_id
                header_id = await chair_session(session, row, doctor_id)
                session.add(
                    ShiftModel(
                        doctor_name=row.doctor_name,
                        legacy_doctor_id=doctor_id,
                        session_id=header_id,
                        chair_no=row.chair_no,
                        legacy_planned_id=owners.get(name_key(row.scheduled_assistant_name))
                        if not row.assistant_position
                        else None,
                        date=row.date,
                        type=str(row.type),
                        scheduled_assistant_name=row.scheduled_assistant_name,
                        speciality=row.speciality,
                        cabinet=row.cabinet,
                        cabinet_id=row.cabinet_id,
                        branch_id=row.branch_id,
                        manual=False,
                        from_schedule=True,
                        assistant_required=row.assistant_required,
                        plan=ShiftPlan(doctor_position=row.doctor_position, assistant_position=row.assistant_position)
                        if row.doctor_position or (row.sterilization and row.assistant_position)
                        else None,
                    )
                )
            if owns:
                await session.commit()
            return count

    async def get_by_id(self, shift_id: int) -> ShiftEntity | None:
        async with _session_scope(self._session) as (session, _):
            shift = await session.get(ShiftModel, shift_id)
            return to_shift_entity(shift)

    async def get_for_assistant(self, assistant_id: int, date: date_cls, shift_type: str) -> ShiftEntity | None:
        async with _session_scope(self._session) as (session, _):
            result = await session.execute(
                select(ShiftModel).where(
                    ShiftModel.assistant_id == assistant_id,
                    ShiftModel.date == date,
                    ShiftModel.type == shift_type,
                )
            )
            return to_shift_entity(result.scalar_one_or_none())

    async def remove_assistant(self, assistant_id: int, date: date_cls, shift_type: str) -> None:
        async with _session_scope(self._session) as (session, owns):
            criteria = (
                ShiftModel.assistant_id == assistant_id,
                ShiftModel.date == date,
                ShiftModel.type == shift_type,
            )
            current = await session.scalar(select(ShiftModel.id).where(*criteria).with_for_update())
            if current is not None:
                record(session, assistant_id, "shift.cancel", current, source="telegram")
            await session.execute(delete(ShiftModel).where(*criteria, ShiftModel.manual.is_(True)))
            await session.execute(update(ShiftModel).where(*criteria).values(assistant_id=None, assistant_name=None))
            if owns:
                await session.commit()

    async def add_by_id(self, assistant_id: int, assistant_name: str, shift_id: int) -> bool:
        # Бизнес-правило записи проверяет домен. Здесь — только атомарные
        # гарантии: условный UPDATE не даёт занять уже занятую смену, а
        # уникальный индекс (assistant_id, date, type) — записаться дважды
        # в один слот при гонке запросов.
        async with _session_scope(self._session) as (session, owns):
            stmt = (
                update(ShiftModel)
                .where(ShiftModel.id == shift_id, ShiftModel.assistant_id.is_(None))
                .values(assistant_id=assistant_id, assistant_name=assistant_name, manual=False)
            )
            try:
                result = await session.execute(stmt)
                if result.rowcount:
                    record(
                        session,
                        assistant_id,
                        "shift.signup",
                        shift_id,
                        source="telegram" if telegram_actor.get() else "web",
                        manual=False,
                    )
                if owns:
                    await session.commit()
                else:
                    await session.flush()
            except IntegrityError:
                await session.rollback()
                return False
            return result.rowcount > 0

    async def add_manual(
        self,
        assistant_id: int,
        assistant_name: str,
        doctor_id: int,
        doctor_name: str,
        shift_type: str,
        date: date_cls,
    ) -> bool:
        async with _session_scope(self._session) as (session, owns):
            shift = ShiftModel(
                legacy_doctor_id=doctor_id,
                assistant_id=assistant_id,
                assistant_name=assistant_name,
                doctor_name=doctor_name,
                type=shift_type,
                date=date,
                manual=True,
            )
            session.add(shift)
            try:
                await session.flush()
                record(session, assistant_id, "shift.signup", shift.id, source="telegram", manual=True)
                if owns:
                    await session.commit()
                else:
                    await session.flush()
            except IntegrityError:
                await session.rollback()
                return False
            return True

    async def add_slot(self, doctor_id: int, doctor_name: str, date: date_cls, shift_type: str) -> bool:
        async with _session_scope(self._session) as (session, owns):
            existing = await session.scalars(
                select(ShiftModel).where(ShiftModel.date == date, ShiftModel.type == shift_type)
            )
            if any(row.doctor_id == doctor_id for row in existing):
                return False

            shift = ShiftModel(
                legacy_doctor_id=doctor_id,
                doctor_name=doctor_name,
                date=date,
                type=shift_type,
                manual=False,
            )
            session.add(shift)
            await session.flush()
            record_telegram(session, "shift.create", shift.id, day=str(date), slot=shift_type)
            if owns:
                await session.commit()
            return True

    async def delete_by_id(self, shift_id: int) -> bool:
        async with _session_scope(self._session) as (session, owns):
            shift = await session.get(ShiftModel, shift_id)
            if not shift:
                return False
            record_telegram(
                session, "shift.delete", shift.id, day=str(shift.date), slot=shift.type, assistant=shift.assistant_id
            )
            await session.delete(shift)
            if owns:
                await session.commit()
            return True

    async def list_by_date(self, date: date_cls):
        async with _session_scope(self._session) as (session, _):
            result = await session.execute(select(ShiftModel).where(ShiftModel.date == date))
            return [to_shift_entity(item) for item in result.scalars().all()]

    async def list_all(self):
        async with _session_scope(self._session) as (session, _):
            result = await session.execute(select(ShiftModel))
            return [to_shift_entity(item) for item in result.scalars().all()]


class SqlAlchemyCabinetRepository(CabinetRepository):
    async def sterilization_ids(self):
        async with async_session() as session:
            return set(await rooms(session))

    async def list_all(self, include_archived: bool = False):
        async with async_session() as session:
            stmt = select(CabinetModel).order_by(CabinetModel.name)
            if not include_archived:
                stmt = stmt.where(CabinetModel.is_active.is_(True))
            result = await session.execute(stmt)
            return [to_cabinet_entity(item) for item in result.scalars().all()]

    async def get_by_id(self, cabinet_id: int) -> CabinetEntity | None:
        async with async_session() as session:
            cabinet = await session.get(CabinetModel, cabinet_id)
            return to_cabinet_entity(cabinet)

    async def add(self, cabinet: CabinetEntity) -> None:
        async with async_session() as session:
            session.add(from_cabinet_entity(cabinet))
            await session.commit()

    async def update_name(self, cabinet_id: int, name: str) -> bool:
        async with async_session() as session:
            cabinet = await session.get(CabinetModel, cabinet_id)
            if not cabinet:
                return False
            cabinet.name = name
            await session.commit()
            return True

    async def set_active(self, cabinet_id: int, is_active: bool) -> bool:
        async with async_session() as session:
            cabinet = await session.get(CabinetModel, cabinet_id)
            if not cabinet:
                return False
            cabinet.is_active = is_active
            await session.commit()
            return True

    async def delete(self, cabinet_id: int) -> bool:
        async with async_session() as session:
            cabinet = await session.get(CabinetModel, cabinet_id)
            if not cabinet:
                return False
            await session.delete(cabinet)
            await session.commit()
            return True

    async def has_instruments(self, cabinet_id: int) -> bool:
        async with async_session() as session:
            result = await session.execute(
                select(InstrumentModel.id).where(InstrumentModel.cabinet_id == cabinet_id).limit(1)
            )
            return result.scalar_one_or_none() is not None


class SqlAlchemyInstrumentRepository(InstrumentRepository):
    async def list_by_cabinet(self, cabinet_id: int, include_archived: bool = False):
        async with async_session() as session:
            stmt = (
                select(InstrumentModel).where(InstrumentModel.cabinet_id == cabinet_id).order_by(InstrumentModel.name)
            )
            if not include_archived:
                stmt = stmt.where(InstrumentModel.is_active.is_(True))
            result = await session.execute(stmt)
            return [to_instrument_entity(item) for item in result.scalars().all()]

    async def get_by_id(self, instrument_id: int) -> InstrumentEntity | None:
        async with async_session() as session:
            instrument = await session.get(InstrumentModel, instrument_id)
            return to_instrument_entity(instrument)

    async def update_cabinet(self, instrument_id: int, cabinet_id: int) -> bool:
        async with async_session() as session:
            instrument = await session.get(InstrumentModel, instrument_id)
            if not instrument:
                return False
            instrument.cabinet_id = cabinet_id
            await session.commit()
            return True

    async def add(self, instrument: InstrumentEntity) -> None:
        async with async_session() as session:
            session.add(from_instrument_entity(instrument))
            await session.commit()

    async def update_name(self, instrument_id: int, name: str) -> bool:
        async with async_session() as session:
            instrument = await session.get(InstrumentModel, instrument_id)
            if not instrument:
                return False
            instrument.name = name
            await session.commit()
            return True

    async def set_active(self, instrument_id: int, is_active: bool) -> bool:
        async with async_session() as session:
            instrument = await session.get(InstrumentModel, instrument_id)
            if not instrument:
                return False
            instrument.is_active = is_active
            await session.commit()
            return True

    async def delete(self, instrument_id: int) -> bool:
        async with async_session() as session:
            instrument = await session.get(InstrumentModel, instrument_id)
            if not instrument:
                return False
            await session.delete(instrument)
            await session.commit()
            return True


class SqlAlchemyInstrumentMoveRepository(InstrumentMoveRepository):
    async def transfer(self, move: InstrumentMoveEntity, photos: MovePhotoKeys | None) -> bool:
        from app.infrastructure.db.models import MovePhotos

        async with async_session.begin() as session:
            item = await session.get(InstrumentModel, move.instrument_id, with_for_update=True)
            if not item or not item.is_active or item.cabinet_id != move.from_cabinet_id:
                return False
            branches = set()
            for key in sorted((move.from_cabinet_id, move.to_cabinet_id)):
                cabinet = await session.get(CabinetModel, key, with_for_update=True)
                if not cabinet or not cabinet.is_active:
                    return False
                branches.add(cabinet.branch_id)
            if len(branches) != 1:
                return False
            item.cabinet_id = move.to_cabinet_id
            row = from_instrument_move_entity(move)
            session.add(row)
            if photos:
                row.worker_id = photos.worker_id
                await session.flush()
                session.add(
                    MovePhotos(
                        move_id=row.id,
                        worker_id=photos.worker_id,
                        before_key=photos.before_key,
                        after_key=photos.after_key,
                    )
                )
            return True

    async def add(self, move: InstrumentMoveEntity) -> None:
        async with async_session() as session:
            session.add(from_instrument_move_entity(move))
            await session.commit()

    async def list_recent(self, limit: int = 20):
        async with async_session() as session:
            result = await session.execute(
                select(InstrumentMoveModel).order_by(InstrumentMoveModel.id.desc()).limit(limit)
            )
            return [to_instrument_move_entity(item) for item in result.scalars().all()]

    async def get_last_for_instrument(self, instrument_id: int):
        async with async_session() as session:
            result = await session.execute(
                select(InstrumentMoveModel)
                .where(InstrumentMoveModel.instrument_id == instrument_id)
                .order_by(InstrumentMoveModel.id.desc())
                .limit(1)
            )
            return to_instrument_move_entity(result.scalar_one_or_none())

    async def get_by_id(self, move_id: int) -> InstrumentMoveEntity | None:
        async with async_session() as session:
            move = await session.get(InstrumentMoveModel, move_id)
            return to_instrument_move_entity(move)


class SqlAlchemyKnowledgeBaseRepository(KnowledgeBaseRepository):
    async def list_sections(self):
        async with async_session() as session:
            result = await session.execute(
                select(KnowledgeSectionModel)
                .where(KnowledgeSectionModel.is_active.is_(True))
                .order_by(KnowledgeSectionModel.position, KnowledgeSectionModel.id)
            )
            return [to_knowledge_section_entity(item) for item in result.scalars().all()]

    async def get_section(self, section_id: int) -> KnowledgeSectionEntity | None:
        async with async_session() as session:
            section = await session.get(KnowledgeSectionModel, section_id)
            if section and section.is_active:
                return to_knowledge_section_entity(section)
            return None

    async def list_manipulations(self, section_id: int):
        async with async_session() as session:
            result = await session.execute(
                select(KnowledgeManipulationModel)
                .where(
                    KnowledgeManipulationModel.section_id == section_id,
                    KnowledgeManipulationModel.is_active.is_(True),
                )
                .order_by(
                    KnowledgeManipulationModel.position,
                    KnowledgeManipulationModel.id,
                )
            )
            return [to_knowledge_manipulation_entity(item) for item in result.scalars().all()]

    async def get_manipulation(self, manipulation_id: int) -> KnowledgeManipulationEntity | None:
        async with async_session() as session:
            manipulation = await session.get(KnowledgeManipulationModel, manipulation_id)
            if manipulation and manipulation.is_active:
                return to_knowledge_manipulation_entity(manipulation)
            return None

    async def list_items(self, manipulation_id: int):
        async with async_session() as session:
            result = await session.execute(
                select(KnowledgeItemModel)
                .where(KnowledgeItemModel.manipulation_id == manipulation_id)
                .order_by(KnowledgeItemModel.position, KnowledgeItemModel.id)
            )
            return [to_knowledge_item_entity(item) for item in result.scalars().all()]
