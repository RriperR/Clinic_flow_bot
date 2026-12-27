import datetime as dt

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncAttrs, create_async_engine
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.config import DbSettings

engine = create_async_engine(DbSettings().url, hide_parameters=True, pool_pre_ping=True)

async_session = async_sessionmaker(engine)


class Base(AsyncAttrs, DeclarativeBase):
    pass


class AdminUser(Base):
    __tablename__ = "admins"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    __table_args__ = (CheckConstraint("worker_id IS NOT NULL OR chat_id IS NOT NULL", name="ck_admin_identity"),)
    worker_id: Mapped[int | None] = mapped_column(ForeignKey("workers.id"), unique=True)
    chat_id: Mapped[str | None] = mapped_column(String(31), unique=True)
    added_at: Mapped[dt.datetime | None] = mapped_column(DateTime)


class Worker(Base):
    __tablename__ = "workers"
    staff_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    full_name: Mapped[str | None] = mapped_column(Text)
    avatar_key: Mapped[str | None] = mapped_column(String(32))
    file_id: Mapped[str | None] = mapped_column(String(255))
    chat_id: Mapped[str | None] = mapped_column(String(31))
    speciality: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(31))
    is_active: Mapped[bool | None] = mapped_column(Boolean, default=True)

    @hybrid_property
    def active_employee(self):
        return self.is_active

    @active_employee.inplace.expression
    @classmethod
    def _active_employee_expression(cls):
        return cls.is_active.is_(True)


class Pair(Base):
    survey_id: Mapped[int | None] = mapped_column(ForeignKey("surveys.id"))
    __tablename__ = "pairs"
    __table_args__ = (Index("ix_pairs_subject_id", "subject_id"),)
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    subject_id: Mapped[int | None] = mapped_column(ForeignKey("workers.id"))
    object_id: Mapped[int | None] = mapped_column(ForeignKey("workers.id"))
    subject: Mapped[str | None] = mapped_column(Text)
    object: Mapped[str | None] = mapped_column(Text)
    survey: Mapped[str | None] = mapped_column(Text)
    weekday: Mapped[str | None] = mapped_column(String(31))
    date: Mapped[dt.date | None] = mapped_column(Date)
    status: Mapped[str | None] = mapped_column(String(15), default="ready")


class Survey(Base):
    __tablename__ = "surveys"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    speciality: Mapped[str | None] = mapped_column(String(511))
    question1: Mapped[str | None] = mapped_column(Text)
    question1_type: Mapped[str | None] = mapped_column(String(7))
    question2: Mapped[str | None] = mapped_column(Text)
    question2_type: Mapped[str | None] = mapped_column(String(7))
    question3: Mapped[str | None] = mapped_column(Text)
    question3_type: Mapped[str | None] = mapped_column(String(7))
    question4: Mapped[str | None] = mapped_column(Text)
    question4_type: Mapped[str | None] = mapped_column(String(7))
    question5: Mapped[str | None] = mapped_column(Text)
    question5_type: Mapped[str | None] = mapped_column(String(7))


class Answer(Base):
    pair_id: Mapped[int | None] = mapped_column(ForeignKey("pairs.id"), unique=True)
    __tablename__ = "answers"
    __table_args__ = (Index("ix_answers_object_id", "object_id"),)
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    subject_id: Mapped[int | None] = mapped_column(ForeignKey("workers.id"))
    object_id: Mapped[int | None] = mapped_column(ForeignKey("workers.id"))
    subject: Mapped[str | None] = mapped_column(Text)
    object: Mapped[str | None] = mapped_column(Text)
    survey: Mapped[str | None] = mapped_column(Text)
    survey_date: Mapped[dt.date | None] = mapped_column(Date)
    completed_at: Mapped[dt.datetime | None] = mapped_column(DateTime)
    question1: Mapped[str | None] = mapped_column(Text)
    answer1: Mapped[str | None] = mapped_column(Text)
    question2: Mapped[str | None] = mapped_column(Text)
    answer2: Mapped[str | None] = mapped_column(Text)
    question3: Mapped[str | None] = mapped_column(Text)
    answer3: Mapped[str | None] = mapped_column(Text)
    question4: Mapped[str | None] = mapped_column(Text)
    answer4: Mapped[str | None] = mapped_column(Text)
    question5: Mapped[str | None] = mapped_column(Text)
    answer5: Mapped[str | None] = mapped_column(Text)


class ShiftSession(Base):
    __tablename__ = "shift_sessions"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date)
    type: Mapped[str] = mapped_column(String(10))
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"))
    cabinet_id: Mapped[int | None] = mapped_column(BigInteger)
    doctor_id: Mapped[int | None] = mapped_column(ForeignKey("workers.id"))
    __table_args__ = (
        ForeignKeyConstraint(["cabinet_id", "branch_id"], ["cabinets.id", "cabinets.branch_id"]),
        UniqueConstraint("id", "date", "type", name="uq_session_time"),
    )


class Shift(Base):
    """Individual assistant place. The physical session is shared by confirmed additional signups."""

    room: Mapped["Cabinet | None"] = relationship(lazy="selectin", viewonly=True)

    @property
    def room_label(self):
        if self.chair_no is None or not self.room:
            return self.cabinet
        number = (self.room.name or "").removeprefix("Кабинет ")
        return f"{number} · кресло {self.chair_no}"

    session_header: Mapped[ShiftSession | None] = relationship(lazy="selectin", viewonly=True)
    chair_no: Mapped[int | None] = mapped_column(Integer)
    session_id: Mapped[int | None] = mapped_column(BigInteger)
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"), default=1)
    plan: Mapped["ShiftPlan | None"] = relationship(lazy="selectin", cascade="all, delete-orphan")
    __tablename__ = "shifts"
    cabinet_id: Mapped[int | None] = mapped_column(BigInteger)
    legacy_doctor_id: Mapped[int | None] = mapped_column(ForeignKey("workers.id"))
    legacy_planned_id: Mapped[int | None] = mapped_column(ForeignKey("workers.id"))

    @property
    def doctor_id(self):
        if self.session_header:
            return self.session_header.doctor_id
        return self.plan.doctor_id if self.plan else self.legacy_doctor_id

    @property
    def planned_id(self):
        if self.plan:
            return self.plan.assistant.worker_id if self.plan.assistant else None
        return self.legacy_planned_id

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    assistant_id: Mapped[int | None] = mapped_column(ForeignKey("workers.id"))
    doctor_name: Mapped[str | None] = mapped_column(Text)
    date: Mapped[dt.date | None] = mapped_column(Date)
    type: Mapped[str | None] = mapped_column(String(10))
    scheduled_assistant_name: Mapped[str | None] = mapped_column(Text)
    speciality: Mapped[str | None] = mapped_column(Text)
    cabinet: Mapped[str | None] = mapped_column(Text)
    assistant_name: Mapped[str | None] = mapped_column(Text)
    assistant_required: Mapped[bool | None] = mapped_column(Boolean)
    from_schedule: Mapped[bool] = mapped_column(Boolean, default=False)
    manual: Mapped[bool | None] = mapped_column(Boolean, default=False)

    # Один ассистент — не больше одной смены в слоте (дата + тип).
    # В Postgres NULL-значения assistant_id считаются различными,
    # поэтому свободные смены (assistant_id IS NULL) индекс не ограничивает.
    __table_args__ = (
        UniqueConstraint("assistant_id", "date", "type", name="uq_shift_assistant_slot"),
        ForeignKeyConstraint(
            ["cabinet_id", "branch_id"], ["cabinets.id", "cabinets.branch_id"], name="fk_shift_room_branch"
        ),
        CheckConstraint("cabinet_id IS NULL OR branch_id IS NOT NULL", name="ck_room_branch"),
        Index("ix_shift_session", "session_id"),
        ForeignKeyConstraint(
            ["session_id", "date", "type"],
            ["shift_sessions.id", "shift_sessions.date", "shift_sessions.type"],
            name="fk_assignment_time",
        ),
        Index("ix_shift_date_slot", "date", "type"),
        Index("ix_shift_room_slot", "cabinet_id", "date", "type"),
    )


class Cabinet(Base):
    __table_args__ = (UniqueConstraint("id", "branch_id", name="uq_cabinet_branch"),)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), default=1, server_default="1")
    __tablename__ = "cabinets"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    name: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool | None] = mapped_column(Boolean, default=True)


class SterilizationRoom(Base):
    __tablename__ = "sterilization_rooms"
    cabinet_id: Mapped[int] = mapped_column(ForeignKey("cabinets.id"), primary_key=True)


class CabinetAlias(Base):
    chair_no: Mapped[int | None] = mapped_column(Integer)
    __tablename__ = "cabinet_aliases"
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    cabinet_id: Mapped[int] = mapped_column(ForeignKey("cabinets.id"))


class SterilizationAlias(Base):
    __tablename__ = "sterilization_aliases"
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    label: Mapped[str] = mapped_column(Text)
    cabinet_id: Mapped[int] = mapped_column(ForeignKey("sterilization_rooms.cabinet_id"))


class Instrument(Base):
    __tablename__ = "instruments"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    name: Mapped[str | None] = mapped_column(Text)
    cabinet_id: Mapped[int | None] = mapped_column(ForeignKey("cabinets.id"))
    is_active: Mapped[bool | None] = mapped_column(Boolean, default=True)


class InstrumentMove(Base):
    worker_id: Mapped[int | None] = mapped_column(ForeignKey("workers.id"))
    __tablename__ = "instrument_moves"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    instrument_id: Mapped[int | None] = mapped_column(ForeignKey("instruments.id"))
    from_cabinet_id: Mapped[int | None] = mapped_column(ForeignKey("cabinets.id"))
    to_cabinet_id: Mapped[int | None] = mapped_column(ForeignKey("cabinets.id"))
    before_photo_id: Mapped[str | None] = mapped_column(String(255))
    after_photo_id: Mapped[str | None] = mapped_column(String(255))
    moved_by_chat_id: Mapped[str | None] = mapped_column(String(31))
    moved_at: Mapped[dt.datetime | None] = mapped_column(DateTime)


class KnowledgeSection(Base):
    __tablename__ = "knowledge_sections"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class KnowledgeManipulation(Base):
    __tablename__ = "knowledge_manipulations"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    section_id: Mapped[int] = mapped_column(ForeignKey("knowledge_sections.id"))
    title: Mapped[str] = mapped_column(Text, nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class KnowledgeItem(Base):
    __tablename__ = "knowledge_items"
    markdown: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    manipulation_id: Mapped[int] = mapped_column(ForeignKey("knowledge_manipulations.id"))
    title: Mapped[str | None] = mapped_column(Text)
    item_number: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str | None] = mapped_column(Text)
    extra: Mapped[str | None] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class Account(Base):
    __tablename__ = "accounts"
    key_offer_seen: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    worker_id: Mapped[int] = mapped_column(ForeignKey("workers.id", ondelete="CASCADE"), unique=True)
    blocked: Mapped[bool] = mapped_column(default=False)


class LoginIdentity(Base):
    __tablename__ = "login_identities"
    __table_args__ = (
        UniqueConstraint("provider", "subject"),
        UniqueConstraint("account_id", "provider"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(30))
    subject: Mapped[str] = mapped_column(String(64))
    phone: Mapped[str] = mapped_column(String(16))


class LoginCode(Base):
    __tablename__ = "login_codes"
    worker_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("workers.id", ondelete="CASCADE"), primary_key=True, autoincrement=False
    )
    challenge: Mapped[str] = mapped_column(String(64), unique=True)
    digest: Mapped[str] = mapped_column(String(64))
    issued: Mapped[int] = mapped_column(BigInteger)
    attempts: Mapped[int] = mapped_column(Integer)
    method: Mapped[str] = mapped_column(String(30), server_default="telegram")


class OutgoingCall(Base):
    __tablename__ = "outgoing_calls"
    phone_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    challenge: Mapped[str] = mapped_column(String(64), unique=True)
    issued: Mapped[int] = mapped_column(BigInteger)
    reference: Mapped[str | None] = mapped_column(String(128))


class Passkey(Base):
    __tablename__ = "passkeys"
    label: Mapped[str | None] = mapped_column(String(100))
    credential: Mapped[str] = mapped_column(String(1400), primary_key=True)
    identity_id: Mapped[int] = mapped_column(ForeignKey("login_identities.id", ondelete="CASCADE"))
    public_key: Mapped[str] = mapped_column(Text)
    counter: Mapped[int] = mapped_column(BigInteger)


class PasskeyChallenge(Base):
    __tablename__ = "passkey_challenges"
    challenge: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_digest: Mapped[str | None] = mapped_column(String(64))
    expires: Mapped[int] = mapped_column(BigInteger)


class WebSession(Base):
    __tablename__ = "web_sessions"
    device: Mapped[str | None] = mapped_column(String(100))
    passkey_id: Mapped[str | None] = mapped_column(ForeignKey("passkeys.credential", ondelete="CASCADE"))
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    identity_id: Mapped[int] = mapped_column(ForeignKey("login_identities.id", ondelete="CASCADE"))
    expires: Mapped[int] = mapped_column(BigInteger)


class Branch(Base):
    __tablename__ = "branches"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(Text)


class AssistantTurn(Base):
    __tablename__ = "assistant_turns"
    __table_args__ = (
        Index("ix_assistant_worker_turn", "worker_id", "id"),
        Index("ix_assistant_chat_turn", "worker_id", "chat_id", "id"),
    )
    chat_id: Mapped[str] = mapped_column(String(32), default="legacy", server_default="legacy")
    unanswered: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    id: Mapped[int] = mapped_column(primary_key=True)
    worker_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("workers.id", ondelete="CASCADE"))
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    sources: Mapped[list] = mapped_column(JSON)


class KnowledgeGap(Base):
    __tablename__ = "knowledge_gaps"
    id: Mapped[int] = mapped_column(primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True)
    question: Mapped[str] = mapped_column(Text)
    count: Mapped[int] = mapped_column(default=1)


class ArticleFile(Base):
    pdf_text: Mapped[str | None] = mapped_column(Text, deferred=True)
    __tablename__ = "article_files"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("knowledge_manipulations.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(255))
    mime: Mapped[str] = mapped_column(String(64))


class Quiz(Base):
    __tablename__ = "quizzes"
    archived: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(150))
    questions: Mapped[list] = mapped_column(JSON)
    creator_id: Mapped[int] = mapped_column(ForeignKey("workers.id"))


class Attempt(Base):
    __tablename__ = "quiz_attempts"
    __table_args__ = (UniqueConstraint("quiz_id", "worker_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    quiz_id: Mapped[int] = mapped_column(ForeignKey("quizzes.id"))
    worker_id: Mapped[int] = mapped_column(ForeignKey("workers.id"), index=True)
    answers: Mapped[list] = mapped_column(JSON)
    score: Mapped[int | None]
    version: Mapped[int] = mapped_column(default=0)


class MovePhotos(Base):
    __tablename__ = "move_photos"
    move_id: Mapped[int] = mapped_column(ForeignKey("instrument_moves.id", ondelete="CASCADE"), primary_key=True)
    worker_id: Mapped[int] = mapped_column(ForeignKey("workers.id"))
    before_key: Mapped[str] = mapped_column(String(32))
    after_key: Mapped[str] = mapped_column(String(32))


class Appointment(Base):
    __tablename__ = "appointments"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    worker_id: Mapped[int] = mapped_column(ForeignKey("workers.id"))
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"))
    role: Mapped[str] = mapped_column(String(32))
    speciality: Mapped[str] = mapped_column(String(255), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class SheetAlias(Base):
    __tablename__ = "sheet_aliases"
    appointment_id: Mapped[int] = mapped_column(ForeignKey("appointments.id"), primary_key=True)
    label: Mapped[str] = mapped_column(Text)
    key: Mapped[str] = mapped_column(Text, unique=True)


class ShiftPlan(Base):
    __tablename__ = "shift_plans"
    shift_id: Mapped[int] = mapped_column(ForeignKey("shifts.id", ondelete="CASCADE"), primary_key=True)
    doctor_position: Mapped[int | None] = mapped_column(ForeignKey("appointments.id"))
    assistant_position: Mapped[int | None] = mapped_column(ForeignKey("appointments.id"))
    doctor: Mapped[Appointment | None] = relationship(foreign_keys=[doctor_position], lazy="joined")
    assistant: Mapped[Appointment | None] = relationship(foreign_keys=[assistant_position], lazy="joined")

    @property
    def doctor_id(self) -> int | None:
        return self.doctor.worker_id if self.doctor else None


class ScheduleIssue(Base):
    __tablename__ = "schedule_issues"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    day: Mapped[dt.date] = mapped_column(Date)
    message: Mapped[str] = mapped_column(Text)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    created: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=lambda: dt.datetime.now(dt.UTC))
    actor_id: Mapped[int | None] = mapped_column(BigInteger)
    source: Mapped[str] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(64))
    target_id: Mapped[int | None] = mapped_column(BigInteger)
    details: Mapped[dict] = mapped_column(JSON)


class LoginLimit(Base):
    __tablename__ = "login_limits"
    bucket: Mapped[str] = mapped_column(String(64), primary_key=True)
    window: Mapped[int] = mapped_column(BigInteger)
    requests: Mapped[int] = mapped_column(Integer)


class JobState(Base):
    __tablename__ = "job_states"
    job: Mapped[str] = mapped_column(String(64), primary_key=True)
    updated: Mapped[int] = mapped_column(BigInteger)
    ok: Mapped[bool] = mapped_column(Boolean)


class ExpiredMoveFile(Base):
    __tablename__ = "expired_move_files"
    key: Mapped[str] = mapped_column(String(32), primary_key=True)
