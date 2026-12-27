from datetime import date, datetime
from typing import Protocol

from app.application import errors
from app.application.store import Transaction
from app.domain.surveys.feedback import published_summary, questions
from app.text_utils import name_key


class FeedbackStore(Transaction, Protocol):
    async def count(self, worker, today): ...
    async def assignments(self, worker, today): ...
    async def lock(self): ...
    async def surveys(self): ...
    def template(self, survey_id, title): ...
    async def templates(self): ...
    async def candidates(self, now): ...
    def create_pairs(self, pairs, surveys): ...
    async def access(self, actor): ...
    async def worker(self, worker_id): ...
    async def answers(self, worker_id): ...
    async def journal(self, filters, limit): ...
    async def pending(self, worker, today, pair_id, survey_id): ...


async def pending_count(
    store: FeedbackStore,
    actor,
):
    return {"count": await store.count(actor, date.today())}


async def assignments(
    store: FeedbackStore,
    actor,
):
    worker = actor
    rows = await store.assignments(worker, date.today())
    return [
        dict(id=p.id, day=p.date, colleague=name or p.object, title=p.survey, survey_id=s.id, questions=questions(s))
        for p, s, name in rows
    ]


def _new_template(store: FeedbackStore, existing, title, texts, ratings):
    # The legacy sheet owns nonnegative IDs. Keep local templates immutable.
    survey = store.template(min([-9999, *(s.id for s in existing)]) - 1, title)
    for i, (question, rating) in enumerate(zip(texts, ratings, strict=True), 1):
        setattr(survey, f"question{i}", question.strip())
        setattr(survey, f"question{i}_type", "int" if rating else "str")
    return survey


async def create_template(store: FeedbackStore, actor, data):
    if not data.title.strip() or any(not q.strip() or len(q) > 500 for q in data.questions):
        raise errors.InvalidInputError()
    await store.lock()
    title = "PWA · " + data.title.strip()
    existing = await store.surveys()
    if any(name_key(s.speciality) == name_key(title) for s in existing):
        raise errors.ConflictError()
    survey = _new_template(store, existing, title, data.questions, data.ratings)
    store.audit(actor.id, "feedback.template", survey.id)
    await store.commit()
    return {"ok": True}


async def preview(
    store: FeedbackStore,
    actor,
):
    pairs, skipped = await store.candidates(datetime.now())
    return dict(
        pairs=pairs,
        skipped=skipped,
        templates=[
            dict(id=s.id, title=s.speciality, questions=questions(s)) for s in (await store.templates()).values()
        ],
    )


async def assign(store: FeedbackStore, actor, data):
    await store.lock()
    surveys = await store.templates()
    if data.for_doctor not in surveys or data.for_assistant not in surveys:
        raise errors.InvalidInputError()
    pairs, _ = await store.candidates(datetime.now())
    if not data.shifts.issubset({p["id"] for p in pairs}):
        raise errors.ConflictError()
    count = store.create_pairs(
        [p for p in pairs if p["id"] in data.shifts],
        {"doctor": surveys[data.for_doctor], "assistant": surveys[data.for_assistant]},
    )
    store.audit(actor.id, "feedback.assign", None, count=count)
    await store.commit()
    return {"count": count}


async def summary(store: FeedbackStore, actor, worker_id):
    target = actor
    if worker_id is not None and worker_id != actor.id:
        if not (await store.access(actor))["can_view_team"]:
            raise errors.DeniedError()
        target = await store.worker(worker_id)
        if not target or not target.active_employee:
            raise errors.MissingError()
    surveys = {s.speciality: s for s in (await store.templates()).values()}
    answers = await store.answers(target.id)
    return published_summary(answers, surveys, date.today())


async def journal(store: FeedbackStore, actor, filters):
    if filters.start and filters.end and filters.start > filters.end:
        raise errors.InvalidInputError()
    rows = await store.journal(filters, 21)
    return dict(
        more=len(rows) > 20,
        items=[
            dict(
                id=row.id,
                author_id=row.subject_id,
                recipient_id=row.object_id,
                author=author_label,
                recipient=recipient_label,
                title=row.survey,
                day=row.survey_date,
                submitted=row.completed_at,
                responses=[
                    dict(question=getattr(row, f"question{i}"), value=getattr(row, f"answer{i}")) for i in range(1, 6)
                ],
            )
            for row, author_label, recipient_label in rows[:20]
        ],
    )


async def submit(store: FeedbackStore, actor, pair_id, data, flow):
    worker = actor
    row = await store.pending(worker, date.today(), pair_id, data.survey_id)
    if not row:
        raise errors.ConflictError()
    pair, survey = row
    answers = [value.strip() for value in data.answers]
    if not any(answers):
        raise errors.InvalidInputError()
    for question, value in zip(questions(survey), answers, strict=True):
        if len(value) > 4000 or (question["rating"] and value not in {"1", "2", "3", "4", "5"}):
            raise errors.InvalidInputError()
    # The shared Telegram/PWA flow writes answers in its own transaction.
    await store.release()
    if not await flow.save_answers(pair, survey, answers):
        raise errors.ConflictError()
    return {"ok": True}


DEFAULTS = {
    "doctor": (
        "Работа с врачом",
        "Насколько понятными были просьбы врача?",
        "Как вы оцените взаимодействие во время приёма?",
    ),
    "assistant": (
        "Работа с ассистентом",
        "Как был подготовлен кабинет?",
        "Как вы оцените помощь ассистента на приёме?",
    ),
}


async def auto_assign(store: FeedbackStore, now, template_ids):
    await store.lock()
    pairs, skipped = await store.candidates(now)
    if not pairs:
        return 0, skipped
    available = await store.templates()
    chosen = {}
    for kind, (title, first, second) in DEFAULTS.items():
        template_id = template_ids.get(kind)
        if template_id is not None:
            if template_id not in available:
                raise ValueError(f"Unknown feedback template for {kind}: {template_id}")
            chosen[kind] = available[template_id]
            continue
        title = "PWA · " + title + " · авто"
        survey = next((s for s in available.values() if s.speciality == title), None)
        if not survey:
            existing = await store.surveys()
            if any(s.speciality == title for s in existing):
                raise ValueError(f"Invalid feedback template for {kind}")
            texts = (first, second, "Насколько слаженно прошла смена?", "Что особенно помогло?", "Что можно улучшить?")
            survey = _new_template(store, existing, title, texts, (True, True, True, False, False))
            await store.flush()
        chosen[kind] = survey
    return store.create_pairs(pairs, chosen), skipped
