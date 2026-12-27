import hashlib
import json
from typing import Protocol

from app.application import errors
from app.application.store import Transaction
from app.domain.quizzes import grade, indices, valid


class QuizzesStore(Transaction, Protocol):
    async def quiz(self, quiz_id, lock=False): ...
    async def recipients(self, workers): ...
    async def new_quiz(self, title, questions, creator_id): ...
    def add_attempt(self, quiz_id, worker_id, answers): ...
    async def existing(self, quiz_id, workers): ...
    async def summaries(self, worker_id, pending_only): ...
    async def attempts(self, worker_id): ...
    async def results(self): ...
    async def editable_ids(self): ...
    async def quizzes(self): ...
    async def pending(self, quiz_id, actor_id): ...
    async def completed(self, attempt_id): ...
    async def own_attempt(self, attempt_id, worker_id): ...
    async def lock_attempt(self, attempt_id): ...


def questions(data):
    for q in data.questions:
        if not valid(q.correct, q.options) or len(set(q.options)) != len(q.options):
            raise errors.InvalidInputError()
    return [dict(text=q.text, options=q.options, correct=q.correct) for q in data.questions]


def revision(quiz):
    content = json.dumps([quiz.title, quiz.questions], sort_keys=True)
    return hashlib.sha256(content.encode()).hexdigest()


async def edit(store: QuizzesStore, actor, quiz_id, data):
    quiz = await store.quiz(quiz_id, lock=True)
    if not quiz:
        raise errors.MissingError()
    if quiz.archived or quiz_id not in await store.editable_ids() or revision(quiz) != data.version:
        raise errors.ConflictError()
    quiz.questions = questions(data)
    quiz.title = data.title
    store.audit(actor.id, "quiz.edit", quiz.id)
    await store.commit()
    return {"ok": True}


async def launch(store: QuizzesStore, actor, data):
    quiz = await store.new_quiz(data.title, questions(data), actor.id)
    store.audit(actor.id, "quiz.create", quiz.id, recipients=len(data.workers))
    if data.workers:
        return await assign(store, actor, quiz, data.workers)
    await store.commit()
    return {"ok": True}


async def assign(store: QuizzesStore, actor, quiz, workers):
    active = await store.recipients(workers)
    if set(active) != workers:
        raise errors.InvalidInputError()
    for worker_id in workers:
        store.add_attempt(quiz.id, worker_id, [None] * len(quiz.questions))
    await store.commit()
    return {"ok": True}


async def extend(store: QuizzesStore, actor, quiz_id, data):
    quiz = await store.quiz(quiz_id, lock=True)
    if not quiz:
        raise errors.MissingError()
    if quiz.archived:
        raise errors.ConflictError()
    existing = await store.existing(quiz_id, data.workers)
    if existing is not None:
        raise errors.ConflictError()
    store.audit(actor.id, "quiz.assign", quiz.id, recipients=len(data.workers))
    return await assign(store, actor, quiz, data.workers)


async def summaries(store: QuizzesStore, worker_id: int, *, pending_only=False):
    rows = await store.summaries(worker_id, pending_only)
    return [
        dict(id=row.id, title=row.title, score=row.score, total=len(row.questions), started=row.version > 0)
        for row in rows
    ]


def public_questions(quiz):
    return [
        dict(text=item["text"], options=item["options"], multiple=len(indices(item["correct"])) > 1)
        for item in quiz.questions
    ]


async def preview(store: QuizzesStore, actor, quiz_id):
    quiz = await answer_key(store, actor, quiz_id, actor.id)
    return dict(title=quiz.title, questions=public_questions(quiz))


async def assigned(
    store: QuizzesStore,
    actor,
):
    rows = await store.attempts(actor.id)
    return [
        dict(
            id=a.id,
            title=q.title,
            version=a.version,
            answers=a.answers,
            done=a.score is not None,
            score=a.score,
            questions=public_questions(q),
        )
        for a, q in rows
    ]


async def results(store: QuizzesStore, actor, grouped):
    rows = await store.results()
    quizzes = await store.quizzes()
    editable = await store.editable_ids() if grouped else set()
    groups = {
        q.id: dict(
            id=q.id, title=q.title, archived=q.archived, total=len(q.questions), results=[], locked=False,
            editable=q.id in editable and not q.archived,
        )
        for q in quizzes
    }
    items = []
    for row in rows:
        group = groups.get(row.quiz_id)
        if not group:
            continue
        if row.worker_id == actor.id and row.score is None:
            group["locked"] = True
        item = dict(
            id=row.id,
            worker=row.worker_id,
            title=group["title"],
            quiz=row.quiz_id,
            name=row.full_name,
            score=row.score,
            total=group["total"],
            started=row.version > 0 or row.score is not None,
        )
        group["results"].append(item)
        items.append(item)
    return list(groups.values()) if grouped else items


async def answer_key(store: QuizzesStore, actor, quiz_id, actor_id):
    quiz = await store.quiz(quiz_id)
    if not quiz:
        raise errors.MissingError()
    pending = await store.pending(quiz_id, actor_id)
    if pending is not None:
        raise errors.DeniedError("Сначала сдайте свой тест")
    return quiz


async def template(store: QuizzesStore, actor, quiz_id, editing=False):
    quiz = await answer_key(store, actor, quiz_id, actor.id)
    result = dict(title=quiz.title, questions=[{**q, "correct": indices(q["correct"])} for q in quiz.questions])
    if editing:
        if quiz.archived or quiz_id not in await store.editable_ids():
            raise errors.ConflictError()
        result["version"] = revision(quiz)
    return result


async def review(store: QuizzesStore, actor, attempt_id):
    attempt = await store.completed(attempt_id)
    if not attempt:
        raise errors.MissingError()
    quiz = await answer_key(store, actor, attempt.quiz_id, actor.id)
    return [
        dict(
            text=q["text"],
            chosen=[q["options"][i] for i in indices(value)],
            correct=[q["options"][i] for i in indices(q["correct"])],
            ok=set(indices(value)) == set(indices(q["correct"])),
        )
        for q, value in zip(quiz.questions, attempt.answers, strict=True)
    ]


async def archive(store: QuizzesStore, actor, quiz_id, archived):
    quiz = await store.quiz(quiz_id, lock=True)
    if not quiz:
        raise errors.MissingError()
    quiz.archived = archived
    store.audit(actor.id, "quiz.archive" if archived else "quiz.restore", quiz.id)
    await store.commit()
    return {"ok": True}


async def cancel(store: QuizzesStore, actor, attempt_id):
    attempt = await store.lock_attempt(attempt_id)
    if not attempt:
        raise errors.MissingError()
    if attempt.version or attempt.score is not None or any(answer is not None for answer in attempt.answers):
        raise errors.ConflictError("Сотрудник уже начал тест")
    store.audit(actor.id, "quiz.cancel", attempt.quiz_id, worker_id=attempt.worker_id)
    await store.remove(attempt)
    await store.commit()
    return {"ok": True}


async def save(store: QuizzesStore, actor, attempt_id, data):
    attempt = await store.own_attempt(attempt_id, actor.id)
    if not attempt:
        raise errors.MissingError()
    if attempt.score is not None or attempt.version != data.version:
        raise errors.ConflictError()
    quiz = await store.quiz(attempt.quiz_id)
    try:
        score = grade(quiz.questions, data.answers, data.finish)
    except ValueError as exc:
        raise errors.InvalidInputError from exc
    attempt.answers = data.answers
    attempt.version += 1
    if data.finish:
        attempt.score = score
    await store.commit()
    return {"ok": True, "score": score if data.finish else None}
