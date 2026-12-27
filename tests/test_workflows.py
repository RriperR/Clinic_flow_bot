from base64 import b64encode
from datetime import date

import httpx
import pytest
from app import attachments, web_assistant
from app.application.llm.ports import LlmCompletion, ToolCall
from app.infrastructure.db import repositories
from app.infrastructure.db.models import (
    Answer,
    Appointment,
    Base,
    Cabinet,
    Instrument,
    KnowledgeItem,
    KnowledgeManipulation,
    KnowledgeSection,
    Pair,
    SterilizationRoom,
    Survey,
    Worker,
)
from app.web import app
from app.web_auth import current_employee
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import AsyncAdaptedQueuePool


@pytest.fixture
async def client(monkeypatch, tmp_path):
    monkeypatch.setattr(attachments, "storage", attachments.LocalStorage(tmp_path))
    # No spare connections. A nested checkout while holding an auth transaction must fail.
    engine = create_async_engine(
        "sqlite+aiosqlite://", poolclass=AsyncAdaptedQueuePool, pool_size=1, max_overflow=0, pool_timeout=0.5
    )
    sessions = async_sessionmaker(engine)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    monkeypatch.setattr(repositories, "async_session", sessions)
    async with sessions.begin() as db:
        db.add_all(
            [
                Worker(id=1, full_name="А"),
                Cabinet(id=1, name="Кабинет"),
                Cabinet(id=2, name="Стерилизационная"),
                SterilizationRoom(cabinet_id=2),
                Cabinet(id=3, name="Другой"),
                Instrument(id=1, name="Зонд", cabinet_id=1),
                Pair(
                    id=1,
                    subject_id=1,
                    object_id=2,
                    subject="А",
                    object="Б",
                    survey="Врач",
                    date=date.today(),
                    status="in_progress",
                ),
                Pair(id=2, subject_id=2, object_id=1, subject="Б", object="А", survey="Врач", date=date.today()),
                Survey(id=1, speciality="Врач", question1_type="int", **{f"question{i}": str(i) for i in range(1, 6)}),
                KnowledgeSection(id=1, title="Правила"),
                KnowledgeManipulation(id=1, section_id=1, title="Журнал"),
                KnowledgeItem(id=1, manipulation_id=1, text="Запись переноса"),
            ]
        )

    async def employee():
        async with sessions() as db:
            yield db, await db.get(Worker, 1)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://test/api/", headers={"X-Clinic-Flow": "1"}
    ) as http:
        for path in ("feedback", "instruments", "instruments/1/before", "avatars/unknown"):
            assert (await http.get(path)).status_code == 401
        assert (await http.post("assistant", json={"text": "вопрос"})).status_code == 401
        monkeypatch.setitem(app.dependency_overrides, current_employee, employee)
        yield http
    await engine.dispose()


async def test_review(client):
    (survey,) = (await client.get("feedback")).json()
    assert survey["colleague"] == "Б"
    body = {"survey_id": 1, "answers": ["6", "а", "б", "в", "г"]}
    assert (await client.post("feedback/1", json=body)).status_code == 422
    body["answers"] = ["", "текст", "", "", ""]
    assert (await client.post("feedback/1", json=body)).status_code == 422
    body["answers"] = ["5", "", "  ", "", "г"]
    assert (await client.post("feedback/2", json=body)).status_code == 409
    assert (await client.post("feedback/1", json=body)).status_code == 200
    await repositories.SqlAlchemyPairRepository().update_status(1, "in_progress")
    assert (await client.post("feedback/1", json=body)).status_code == 409
    async with repositories.async_session() as db:
        (answer,) = list(await db.scalars(select(Answer)))
        assert answer.pair_id == 1
        assert not answer.answer2 and not answer.answer3
        assert (answer.answer1, answer.answer5, answer.object) == ("5", "г", "Б")


async def test_take_with_one_connection(client, monkeypatch):
    from app import web_shifts
    from app.infrastructure.db.models import Shift

    today = date.today()
    async with repositories.async_session.begin() as db:
        db.add(Appointment(worker_id=1, branch_id=1, role="assistant"))
        db.add(Shift(id=1, date=today, type="morning", doctor_name="Врач"))
    monkeypatch.setattr(web_shifts.service, "guess_shift_type_from_now", lambda: ("morning", today))
    data = dict(day=today.isoformat(), slot="morning", action="take", target=1)
    assert (await client.post("shifts", json=data)).status_code == 200
    assert (await client.post("shifts", json=data)).status_code == 409


async def test_route(client, tmp_path):
    from app.infrastructure.db.models import MovePhotos

    raw = b"\xff\xd8\xfftest\xff\xd9"
    image = b64encode(raw).decode()
    data = dict(instrument=1, source=1, target=2, before=image, after=image)
    assert (await client.post("instruments", json={**data, "after": "bad"})).status_code == 422
    assert (await client.post("instruments", json=data)).status_code == 200
    assert (await client.post("instruments", json=data)).status_code == 409
    async with repositories.async_session() as db:
        photos = await db.get(MovePhotos, 1)
        assert photos.before_key != photos.after_key
        assert {p.name for p in tmp_path.iterdir()} == {photos.before_key, photos.after_key}
        assert (tmp_path / photos.before_key).read_bytes() == raw
    inventory = (await client.get("instruments")).json()
    assert inventory["items"][0]["target"] == 1
    assert inventory["history"][0]["photos"]
    assert (await client.get("instruments/1/before")).content == raw
    assert (await client.get("instruments/1/after")).content == raw
    (tmp_path / photos.before_key).unlink()
    assert (await client.get("instruments/1/before")).status_code == 404
    assert (await client.post("instruments", json={**data, "source": 2, "target": 3})).status_code == 409
    assert (await client.post("instruments", json={**data, "source": 2, "target": 1})).status_code == 200


async def test_failed_second_write(client, monkeypatch, tmp_path):
    original = attachments.storage.put
    image = b64encode(b"\xff\xd8\xfftest\xff\xd9").decode()

    async def fail_second(key, chunks):
        if list(tmp_path.iterdir()):
            raise OSError("no space")
        await original(key, chunks)

    monkeypatch.setattr(attachments.storage, "put", fail_second)
    with pytest.raises(OSError, match="no space"):
        await client.post("instruments", json=dict(instrument=1, source=1, target=2, before=image, after=image))
    assert not list(tmp_path.iterdir())
    assert not (await client.get("instruments")).json()["history"]


async def test_assistant(client, monkeypatch):
    settings = web_assistant.settings
    monkeypatch.setattr(settings, "api_key", "")
    body = {"text": "Запись"}
    result = (await client.post("assistant", json=body)).json()
    assert not result["answer"] and result["sources"][0]["title"] == "Журнал"
    for field in ("api_key", "model", "base_url"):
        monkeypatch.setattr(settings, field, "test")

    async def complete(self, messages, *, system, tools):
        assert len(tools) == 3
        if messages[-1].role == "tool":
            assert "Запись переноса" in messages[-1].content
            return LlmCompletion(text="Из журнала")
        return LlmCompletion(tool_calls=(ToolCall("1", "get_manipulation_content", {"manipulation_id": 1}),))

    monkeypatch.setattr(web_assistant.OpenAICompatibleLlmClient, "complete", complete)
    result = (await client.post("assistant", json=body)).json()
    assert result["answer"] == "Из журнала"
    assert result["sources"] == [{"id": 1, "title": "Журнал"}]


async def test_manage_inventory_and_admins(client):
    from app.infrastructure.db.models import AdminUser

    assert (await client.get("admin")).status_code == 403
    async with repositories.async_session.begin() as db:
        (await db.get(Worker, 1)).chat_id = "77"
        db.add_all([AdminUser(chat_id="77"), Worker(id=2, full_name="Б", chat_id="88")])
    assert (await client.post("admin/rights/1?grant=false")).status_code == 403
    assert (await client.post("admin/rights/2?grant=true")).status_code == 200
    assert all(p["admin"] for p in (await client.get("admin")).json()["people"])
    assert (await client.post("admin/rights/2?grant=false")).status_code == 200

    async def change(kind, action, **data):
        return (await client.post("admin/catalog", json=dict(kind=kind, action=action, **data))).status_code

    assert await change("room", "create", name="Запасной") == 200
    assert await change("room", "archive", id=2) == 409
    assert await change("room", "archive", id=1) == 409
    assert await change("item", "create", room=3, name="Пинцет") == 200
    assert await change("item", "rename", id=2, name="Пинцет 2") == 200
    assert await change("item", "archive", id=2) == 200
    assert await change("item", "delete", id=2) == 200
    assert await change("room", "archive", id=3) == 200
    assert await change("room", "restore", id=3) == 200


async def test_save_quiz_before_assignment(client):
    from app.infrastructure.db.models import Appointment

    quiz = dict(title="Порядок", questions=[dict(text="Ответ", options=["А", "Б"], correct=[0])])
    assert (await client.post("quizzes", json=quiz)).status_code == 403
    async with repositories.async_session.begin() as db:
        db.add(Appointment(worker_id=1, branch_id=1, role="head_nurse"))
    assert (await client.post("quizzes", json=quiz)).status_code == 200
    assert (await client.get("quizzes")).json() == []
    (saved,) = (await client.get("quizzes/results?grouped=true")).json()
    assert saved["results"] == []
    path = f"quizzes/{saved['id']}"
    assert (await client.get(path + "/template")).json() == quiz
    assert (await client.post(path + "/assign", json={"workers": []})).status_code == 422
    assert (await client.post(path + "/assign", json={"workers": [1]})).status_code == 200
    (attempt,) = (await client.get("quizzes")).json()
    assert attempt["title"] == quiz["title"]


async def test_quiz_edit_before_first_assignment_only(client):
    path = "quizzes/1"
    assert (await client.post(path + "/edit", json={})).status_code == 403
    async with repositories.async_session.begin() as db:
        db.add(Appointment(worker_id=1, branch_id=1, role="head_nurse"))
    quiz = dict(title="Тест", questions=[dict(text="Ответ", options=["А", "Б"], correct=[0])])
    assert (await client.post("quizzes", json=quiz)).status_code == 200
    template = path + "/template?editing=true"
    preview = (await client.get(path + "/preview")).json()
    assert preview["questions"] == [dict(text="Ответ", options=["А", "Б"], multiple=False)]
    first = (await client.get(template)).json()
    assert (await client.post(path + "/edit", json={**first, "title": "Изменён"})).status_code == 200
    assert (await client.post(path + "/edit", json=first)).status_code == 409
    updated = (await client.get(template)).json()
    assert updated["title"] == "Изменён"
    assert (await client.post(path + "/assign", json={"workers": [1]})).status_code == 200
    assert (await client.get(template)).status_code == 403
    assert (await client.get(path + "/preview")).status_code == 403
    assert (await client.post(path + "/edit", json=updated)).status_code == 409
    assert (await client.post("quizzes/attempts/1/cancel", json={})).status_code == 200
    assert (await client.post(path + "/edit", json=updated)).status_code == 409


async def test_section_rename_and_search(client):
    url = "knowledge/sections/1"
    change = dict(title="Регламенты", previous="Правила")
    assert (await client.post(url, json=change)).status_code == 403
    hits = (await client.post("knowledge/search", json={"query": "переноса"})).json()
    assert [hit["id"] for hit in hits] == [1]
    async with repositories.async_session.begin() as db:
        db.add(Appointment(worker_id=1, branch_id=1, role="head_nurse"))
    assert (await client.post(url, json=change)).status_code == 200
    assert (await client.post(url, json=change)).status_code == 409
    assert (await client.get("knowledge")).json()[0]["title"] == "Регламенты"


async def test_quiz_add_recipients(client):
    from app.infrastructure.db.models import Appointment

    assert (await client.get("quizzes/worker/2")).status_code == 403
    launch = dict(title="Порядок", workers=[1], questions=[dict(text="Ответ", options=["А", "Б"], correct=0)])
    assert (await client.post("quizzes/1/assign", json={"workers": [2]})).status_code == 403
    async with repositories.async_session.begin() as db:
        db.add_all([Appointment(worker_id=1, branch_id=1, role="head_nurse"), Worker(id=2, full_name="Б")])
    assert (await client.post("quizzes", json=launch)).status_code == 200
    assert (await client.post("quizzes/1/assign", json={"workers": [1, 2]})).status_code == 409
    assert (await client.post("quizzes/1/assign", json={"workers": [2]})).status_code == 200
    assert (await client.post("quizzes/1/assign", json={"workers": [2]})).status_code == 409
    assert {r["worker"] for r in (await client.get("quizzes/results")).json()} == {1, 2}

    (mine,) = (await client.get("quizzes/pending")).json()
    (other,) = (await client.get("quizzes/worker/2")).json()
    assert mine["id"] != other["id"]
    assert other == dict(id=other["id"], title="Порядок", score=None, total=1, started=False)


async def test_today_coverage(client):
    from app.infrastructure.db.models import Shift

    assert (await client.get("staff/today")).status_code == 403
    async with repositories.async_session.begin() as db:
        db.add(Appointment(worker_id=1, branch_id=1, role="head_nurse"))
        for index, fields in enumerate(
            [
                dict(assistant_required=False),
                dict(scheduled_assistant_name="N/A"),
                dict(assistant_id=1),
                dict(chair_no=2, cabinet_id=1),
                dict(from_schedule=False),
                dict(date=date(2000, 1, 1)),
            ]
        ):
            db.add(Shift(**(dict(id=index + 1, from_schedule=True, date=date.today(), type="morning") | fields)))
    data = (await client.get("staff/today")).json()
    assert data["filled"] == 1 and data["required"] == 2
    assert [gap["id"] for gap in data["gaps"]] == [4]


async def test_review_launch(client):
    from datetime import timedelta

    from app.domain.surveys.entities import Pair as ImportedPair
    from app.infrastructure.db.models import Appointment, Shift

    assert (await client.get("feedback/preview")).status_code == 403
    yesterday = date.today() - timedelta(days=1)
    async with repositories.async_session.begin() as db:
        db.add_all(
            [
                Worker(id=3, full_name="В"),
                Worker(id=4, full_name=" в "),
                Appointment(worker_id=1, branch_id=1, role="head_nurse"),
                Appointment(worker_id=3, branch_id=1, role="doctor"),
            ]
        )
        for slot in ("morning", "evening"):
            db.add(Shift(date=yesterday, assistant_id=1, doctor_name="В", type=slot))
    preview = (await client.get("feedback/preview")).json()
    assert preview["skipped"] == 2 and not preview["pairs"]
    async with repositories.async_session.begin() as db:
        (await db.get(Worker, 4)).full_name = "Г"
    assert not (await client.get("feedback/preview")).json()["pairs"]
    async with repositories.async_session.begin() as db:
        for shift in await db.scalars(select(Shift)):
            shift.legacy_doctor_id = 3
    template = dict(title="Тест", questions=list("12345"), ratings=[True] * 4 + [False])
    assert (await client.post("feedback/templates", json=template)).status_code == 200
    assert (await client.post("feedback/templates", json=template)).status_code == 409
    await repositories.SqlAlchemySurveyRepository().clear_all()
    preview = (await client.get("feedback/preview")).json()
    (pair,) = preview["pairs"]
    (survey,) = preview["templates"]
    body = dict(shifts=[pair["id"]], for_doctor=survey["id"], for_assistant=survey["id"])
    assert (await client.post("feedback/assign", json=body)).json() == {"count": 2}
    assert (await client.post("feedback/assign", json=body)).status_code == 409
    assert not await repositories.SqlAlchemyPairRepository().add(
        ImportedPair(subject="А", object="В", survey="Врач", date=yesterday, weekday="Monday")
    )
    assert not await repositories.SqlAlchemyPairRepository().list_ready_by_date(yesterday)
    (review,) = (await client.get("feedback")).json()
    reply = dict(survey_id=survey["id"], answers=["5", "4", "5", "3", "Спасибо"])
    assert (await client.post(f"feedback/{review['id']}", json=reply)).status_code == 200
    result = (await client.get("feedback/summary?worker_id=3")).json()
    assert result["ratings"] == result["comments"] == []


def test_private_monthly_batches():
    from datetime import datetime

    from app.domain.surveys.feedback import published_summary

    surveys = {"Врач": Survey(speciality="Врач", question1_type="int", question1="Балл", question2="Текст")}
    entries = [
        Answer(
            subject_id=[1, 2, 1, 3][i],
            subject=name,
            survey="Врач",
            completed_at=datetime(2026, 12, i + 1),
            answer1="4",
            answer2=word,
        )
        for i, (name, word) in enumerate([("А", "Я"), ("Б", "Б"), (" а ", "В"), ("В", "А")])
    ]

    def report(day):
        return published_summary(entries, surveys, date(2027, 1, day))

    assert not report(7)["ratings"] and not report(7)["comments"]
    assert not published_summary(entries[:3], surveys, date(2027, 1, 8))["ratings"]
    assert report(8)["ratings"][0]["month"] == 4
    assert [r["value"] for r in report(8)["comments"]] == ["А", "Б", "В", "Я"]
    entries.append(
        Answer(
            subject_id=4, subject="Г", survey="Врач", completed_at=datetime(2027, 1, 1), answer1="1", answer2="Скрыт"
        )
    )
    later = published_summary(entries, surveys, date(2027, 2, 8))
    assert not later["comments"] and later["ratings"][0]["total"] == 4


async def test_article_archive(client, tmp_path):
    from app.application.agent.catalog import _format_knowledge_content
    from app.application.knowledge_base.dto import KnowledgeContentItem
    from app.infrastructure.db.models import Appointment

    assert (
        _format_knowledge_content([KnowledgeContentItem("Заголовок", None, "Текст", "Примечание")])
        == "Заголовок\nТекст — Примечание"
    )
    assert (await client.get("knowledge/archive")).status_code == 403
    async with repositories.async_session.begin() as db:
        db.add(Appointment(worker_id=1, branch_id=1, role="head_nurse"))
    path = "knowledge/articles/1"
    bad = await client.post(path + "/files?name=a.pdf", content=b"bad", headers={"Content-Type": "application/pdf"})
    assert bad.status_code == 415
    assert not list(tmp_path.iterdir())
    result = await client.post(
        path + "/files?name=a.pdf", content=b"%PDF-example", headers={"Content-Type": "application/pdf"}
    )
    assert result.status_code == 200
    article = (await client.get(path)).json()
    key = article["files"][0]["id"]
    assert (await client.post(path + "/visibility", json=dict(active=False, version="old"))).status_code == 409
    assert (
        await client.post(path + "/visibility", json=dict(active=False, version=article["version"]))
    ).status_code == 200
    assert (await client.get(path)).status_code == 404
    assert (await client.get("knowledge/files/" + key)).status_code == 404
    assert (await client.get("knowledge/archive")).json() == [dict(id=1, title="Журнал")]
    assert (await client.post(path + "/visibility", json=dict(active=True))).status_code == 200
    assert (await client.get("knowledge/files/" + key)).status_code == 200
    assert (await client.post(path + "/files/" + key + "/remove", json={})).status_code == 200
    assert not list(tmp_path.iterdir())


async def test_multiple_choice_and_personal_score(client):
    from app.infrastructure.db.models import Appointment

    async with repositories.async_session.begin() as db:
        db.add(Appointment(worker_id=1, branch_id=1, role="head_nurse"))
    question = dict(text="Вопрос", options=["А", "Б", "В"], correct=[0, 2])
    launch = dict(title="Тест", workers=[1], questions=[question] * 3)
    assert (await client.post("quizzes", json=launch)).status_code == 200
    (attempt,) = (await client.get("quizzes")).json()
    assert attempt["questions"][0]["multiple"] and attempt["score"] is None
    path = f"quizzes/{attempt['id']}"
    data = dict(answers=[[0, 0], [0], [0, 1, 2]], finish=True, version=0)
    assert (await client.post(path, json=data)).status_code == 422
    data["answers"][0] = [2, 0]
    assert (await client.post(path, json=data)).json()["score"] == 1
    assert (await client.get("quizzes")).json()[0]["score"] == 1
    assert (await client.post(path, json=data)).status_code == 409


async def test_archived_employee_retained_but_excluded_from_reports(client):
    async with repositories.async_session.begin() as db:
        db.add(Appointment(worker_id=1, branch_id=1, role="head_nurse"))
        db.add(Worker(id=4, full_name="Архив", is_active=False))
    for path in ("staff/report", "feedback/summary"):
        assert (await client.get(path, params={"worker_id": 4})).status_code == 404
    async with repositories.async_session() as db:
        assert (await db.get(Worker, 4)).full_name == "Архив"


async def test_auto_reviews_after_shift(client):
    from datetime import datetime

    from app.application.feedback import auto_assign
    from app.infrastructure.db.feedback_store import SqlFeedbackStore
    from app.infrastructure.db.models import Shift

    today = date.today()
    now = datetime.now().replace(hour=14, minute=0)
    async with repositories.async_session.begin() as db:
        db.add_all(
            [
                Worker(id=4, full_name="Г"),
                Appointment(worker_id=4, branch_id=1, role="assistant"),
                Shift(date=today, type="morning", assistant_id=4, legacy_doctor_id=3, doctor_name="В"),
                Worker(id=3, full_name="В"),
                Appointment(worker_id=1, branch_id=1, role="assistant"),
                Appointment(worker_id=3, branch_id=1, role="doctor"),
                Shift(date=today, type="morning", assistant_id=1, legacy_doctor_id=3, doctor_name="В"),
                Shift(date=today, type="evening", assistant_id=1, legacy_doctor_id=3, doctor_name="В"),
            ]
        )
        assert await auto_assign(SqlFeedbackStore(db), now.replace(hour=13), {}) == (0, 0)
        assert await auto_assign(SqlFeedbackStore(db), now, {}) == (4, 0)
        assert await auto_assign(SqlFeedbackStore(db), now.replace(hour=21), {}) == (0, 0)
        pairs = list(await db.scalars(select(Pair).where(Pair.status == "web")))
        assert {(p.subject, p.object) for p in pairs} == {("А", "В"), ("В", "А"), ("Г", "В"), ("В", "Г")}
        assert len({p.survey for p in pairs}) == 2
    assert any(p["colleague"] == "В" for p in (await client.get("feedback")).json())


async def test_named_feedback_admin_only(client):
    from app.infrastructure.db.models import AdminUser

    assert (await client.post("feedback/journal", json={})).status_code == 403
    async with repositories.async_session.begin() as db:
        db.add(Appointment(worker_id=1, branch_id=1, role="head_nurse"))
        (await db.get(Worker, 1)).chat_id = "journal"
    body = dict(survey_id=1, answers=["5", "текст", "3", "4", "Комментарий"])
    assert (await client.post("feedback/1", json=body)).status_code == 200
    assert (await client.post("feedback/journal", json={})).status_code == 403
    async with repositories.async_session.begin() as db:
        db.add(AdminUser(chat_id="journal"))
    result = (await client.post("feedback/journal", json={"author": "А", "recipient": "Б"})).json()
    (row,) = result["items"]
    assert row["author"] == "А" and row["recipient"] == "Б" and row["submitted"]
    assert [r["value"] for r in row["responses"]] == body["answers"]
    same_day = dict(author_id=1, recipient_id=2, start=row["day"], end=row["day"])
    assert (await client.post("feedback/journal", json=same_day)).json() == result
    assert (await client.post("feedback/journal", json=dict(start="2026-01-02", end="2026-01-01"))).status_code == 422
    for filters in [
        {"author_id": 9},
        {"recipient_id": 1},
        {"end": "1999-01-01"},
        {"before": row["id"]},
        {"recipient": "А"},
        {"author": "Б"},
    ]:
        assert (await client.post("feedback/journal", json=filters)).json()["items"] == []

    async with repositories.async_session.begin() as db:
        (await db.get(Worker, 1)).full_name = "Новое имя"
        db.add(Worker(id=9, full_name="А"))
    renamed = await client.post("feedback/journal", json={"author": "Новое имя"})
    assert renamed.json()["items"][0]["id"] == row["id"]


async def test_pending_count_matches_visible_forms(client):
    from datetime import timedelta

    async with repositories.async_session.begin() as db:
        db.add_all(
            [
                Survey(id=2, speciality="Неполная", question1="Вопрос"),
                Pair(subject="А", object="Б", survey="Неполная", date=date.today()),
                Pair(subject="А", object="", survey="Врач", date=date.today()),
                Pair(subject="А", object="В", survey="Врач", date=date.today() - timedelta(days=2)),
            ]
        )
    assert (await client.get("feedback/count")).json() == {"count": 1}
    assert len((await client.get("feedback")).json()) == 1
    async with repositories.async_session.begin() as db:
        db.add(Worker(id=5, full_name=" а ", is_active=False))
        (await db.get(Worker, 1)).full_name = "Другое имя"
    assert (await client.get("feedback/count")).json() == {"count": 1}
    assert len((await client.get("feedback")).json()) == 1
    assert (await client.get("feedback/summary")).status_code == 200
    body = {"survey_id": 1, "answers": ["5"] * 5}
    assert (await client.post("feedback/1", json=body)).status_code == 200
    async with repositories.async_session.begin() as db:
        answer = await db.scalar(select(Answer))
        assert (answer.subject_id, answer.object_id) == (1, 2)


async def test_audit_admin_only(client):
    from app.infrastructure.db.models import AdminUser

    async with repositories.async_session.begin() as db:
        db.add(Appointment(worker_id=1, branch_id=1, role="head_nurse"))
        (await db.get(Worker, 1)).chat_id = "audit"
    assert (await client.get("admin/audit")).status_code == 403
    assert (await client.post("knowledge/sections", json={"title": "Инструкции"})).status_code == 200
    async with repositories.async_session.begin() as db:
        db.add(AdminUser(chat_id="audit"))
    assert (
        await client.post("admin/catalog", json={"kind": "room", "action": "create", "name": ""})
    ).status_code == 422
    result = (await client.get("admin/audit")).json()
    (entry,) = result["items"]
    assert entry["action"] == "section.create" and entry["actor_id"] == 1
    assert (await client.get("admin/audit", params={"before": entry["id"]})).json()["items"] == []


async def test_sterilization_without_doctors(client, monkeypatch):
    from datetime import datetime

    from app import web_shifts
    from app.infrastructure.db.models import Shift
    from app.infrastructure.db.review_assignments import candidates

    day = date.today()
    monkeypatch.setattr(web_shifts.service, "guess_shift_type_from_now", lambda: ("morning", day))
    manual = dict(day=day.isoformat(), slot="morning", action="manual", target="sterilization")
    async with repositories.async_session.begin() as db:
        db.add(Appointment(worker_id=1, branch_id=1, role="assistant"))
    assert (await client.post("shifts", json={**manual, "action": "create"})).status_code == 403
    assert (await client.post("shifts", json={**manual, "action": "take"})).status_code == 422
    assert (await client.post("shifts", json=manual)).status_code == 200
    assert (await client.post("shifts", json=manual)).status_code == 409
    current = (await client.get("shifts")).json()["current"]
    assert current["name"] == "Стерилизационная"
    async with repositories.async_session.begin() as db:
        shift = await db.get(Shift, current["id"])
        assert shift.manual and shift.doctor_id is None and shift.assistant_id == 1
        assert not (await candidates(db, datetime.now().replace(hour=22)))[0]
    cancel = {**manual, "action": "cancel", "target": current["id"]}
    assert (await client.post("shifts", json=cancel)).status_code == 200
    async with repositories.async_session.begin() as db:
        assert await db.get(Shift, current["id"]) is None
        db.add(Shift(id=7, date=day, type="morning", cabinet_id=2, doctor_name="Стерилизационная", legacy_planned_id=1))
    assert (await client.post("shifts", json=manual)).status_code == 200
    async with repositories.async_session.begin() as db:
        shift = (await db.scalars(select(Shift))).one()
        assert shift.id == 7 and not shift.manual and shift.assistant_id == 1


async def test_service_cards_are_not_employees(client):
    from app.infrastructure.db.auth import unique_worker

    async with repositories.async_session.begin() as db:
        db.add(Appointment(worker_id=1, branch_id=1, role="head_nurse"))
        db.add(Pair(subject_id=1, object_id=None, object="Стерилизационная", date=date.today(), survey="Врач"))
    assert (await client.get("feedback/count")).json() == {"count": 1}
    ready = await repositories.SqlAlchemyPairRepository().list_ready_by_date(date.today())
    assert [pair.id for pair in ready] == [2]
    for path in ("staff", "staff/directory"):
        assert [row["id"] for row in (await client.get(path)).json()] == [1]
    assert (await client.post("staff/directory/7/toggle?active=true")).status_code == 404
    async with repositories.async_session.begin() as db:
        assert await unique_worker(db, "79000000011", "flash_call") is None
    workers = await repositories.SqlAlchemyWorkerRepository().list_all(include_inactive=True)
    assert [worker.id for worker in workers] == [1]


async def test_room_signup_confirmations(client, monkeypatch):
    from app import web_shifts
    from app.infrastructure.db.models import AdminUser, Shift

    day = date.today()
    monkeypatch.setattr(web_shifts.service, "guess_shift_type_from_now", lambda: ("morning", day))
    config = {"name": "Стерилизационная №2", "aliases": ["A", "B"]}
    assert (await client.post("admin/sterilization", json=config)).status_code == 403
    async with repositories.async_session.begin() as db:
        (await db.get(Worker, 1)).chat_id = "77"
        db.add_all(
            [
                Worker(id=9, full_name="Другой"),
                AdminUser(chat_id="77"),
                Appointment(worker_id=1, branch_id=1, role="assistant"),
            ]
        )
    assert (await client.post("admin/sterilization", json=config)).status_code == 200
    assert (await client.post("admin/sterilization", json={"name": "Другая", "aliases": [" a "]})).status_code == 409
    rooms = (await client.get("shifts")).json()["rooms"]
    assert len(rooms) == 2
    second = rooms[1]["id"]
    async with repositories.async_session.begin() as db:
        db.add_all(
            [
                Shift(id=21, cabinet_id=2, date=day, type="morning", assistant_id=9),
                Shift(id=22, cabinet_id=2, date=day, type="morning", legacy_planned_id=1),
            ]
        )
    body = dict(day=day.isoformat(), slot="morning")
    manual = dict(**body, action="manual", target="sterilization")
    take = dict(**body, action="take", target=22)
    assert (await client.post("shifts", json=manual)).status_code == 409
    assert (await client.post("shifts", json={**manual, "cabinet_id": 2})).status_code == 412
    assert (await client.post("shifts", json=take)).status_code == 412
    assert (await client.post("shifts", json={**take, "extra_confirmed": True})).status_code == 200
    assert (await client.post("shifts", json={**manual, "cabinet_id": second})).status_code == 409
    assert (await client.post("shifts", json=dict(**body, action="cancel", target=22))).status_code == 200
    assert (await client.post("shifts", json={**manual, "cabinet_id": second})).status_code == 200
    async with repositories.async_session.begin() as db:
        assert (await db.get(Shift, 21)).assistant_id == 9
        assert (await db.get(Shift, 22)).assistant_id is None
        assert (await db.scalar(select(Shift).where(Shift.assistant_id == 1))).cabinet_id == second
    assert (await client.post("admin/catalog", json=dict(kind="room", action="archive", id=second))).status_code == 409
    item = (await client.get("instruments")).json()["items"][0]
    assert len(item["destinations"]) == 2 and item["target"] is None
    image = b64encode(b"\xff\xd8\xfftest\xff\xd9").decode()
    transfer = dict(instrument=1, source=1, target=second, before=image, after=image)
    assert (await client.post("instruments", json=transfer)).status_code == 200
    assert (await client.get("instruments")).json()["items"][0]["target"] == 1


async def test_phone_only_admin_and_distinct_active_roles(client):
    from app.infrastructure.db.access import is_admin
    from app.infrastructure.db.models import AdminUser
    from app.infrastructure.db.positions import positions

    async with repositories.async_session.begin() as db:
        db.add_all(
            [
                AdminUser(worker_id=1),
                Worker(id=8, full_name="Другая"),
                Appointment(worker_id=8, branch_id=1, role="doctor", speciality="А"),
                Appointment(worker_id=8, branch_id=1, role="doctor", speciality="Б"),
                Appointment(worker_id=8, branch_id=1, role="head_nurse", active=False),
            ]
        )
    assert (await client.post("admin/rights/8?grant=true")).status_code == 200
    async with repositories.async_session.begin() as db:
        assert await positions(db, 8) == ["doctor"]
        other = await db.get(Worker, 8)
        assert await is_admin(db, other)
        other.chat_id = "99"
        assert await is_admin(db, other)
    assert (await client.post("admin/rights/8?grant=false")).status_code == 200


@pytest.mark.parametrize("same_doctor", [True, False])
async def test_two_chairs_in_one_cabinet(client, monkeypatch, same_doctor):
    from app import web_shifts
    from app.infrastructure.db.models import Shift

    day = date.today()
    monkeypatch.setattr(web_shifts.service, "guess_shift_type_from_now", lambda: ("morning", day))
    async with repositories.async_session.begin() as db:
        (await db.get(Cabinet, 1)).name = "Кабинет 2"
        db.add(Appointment(worker_id=1, branch_id=1, role="assistant"))
        for chair, doctor in [(1, 3), (2, 3 if same_doctor else 4)]:
            db.add(
                Shift(
                    id=chair,
                    cabinet_id=1,
                    chair_no=chair,
                    date=day,
                    type="morning",
                    legacy_doctor_id=doctor,
                    doctor_name="Врач",
                    assistant_id=9 if chair == 1 else None,
                )
            )
    (offer,) = (await client.get("shifts")).json()["free"]
    assert "каб. 2 · кресло 2" in offer["label"]
    body = dict(day=day.isoformat(), slot="morning", target=2, action="take")
    if same_doctor:
        assert (await client.post("shifts", json=body)).status_code == 412
        body["extra_confirmed"] = True
    assert (await client.post("shifts", json=body)).status_code == 200
    assert (await client.post("shifts", json={**body, "action": "cancel"})).status_code == 200
    async with repositories.async_session() as db:
        assert (await db.get(Shift, 1)).assistant_id == 9
        assert (await db.get(Shift, 2)).assistant_id is None


async def test_branch_labels_for_signup(client, monkeypatch):
    from app import web_shifts
    from app.infrastructure.db.models import Branch, Shift

    day = date.today()
    monkeypatch.setattr(web_shifts.service, "guess_shift_type_from_now", lambda: ("morning", day))
    async with repositories.async_session.begin() as db:
        db.add_all(
            [
                Branch(id=1, name="Шамиля"),
                Branch(id=2, name="Гамидова"),
                Appointment(worker_id=1, branch_id=1, role="assistant"),
                Shift(date=day, type="morning", branch_id=1, doctor_name="Врач"),
                Shift(date=day, type="morning", branch_id=2, doctor_name="Врач"),
            ]
        )
    data = (await client.get("shifts")).json()
    assert {row["label"] for row in data["free"]} == {"Врач · Шамиля", "Врач · Гамидова"}
    assert data["rooms"][0]["name"] == "Стерилизационная (Шамиля)"


def test_feedback_accumulates_separate_question_batches_across_months():
    from app.domain.surveys.feedback import published_summary

    surveys = {"Врач": Survey(speciality="Врач", question1_type="int", question1="Балл", question2="Текст")}

    def answer(author, day, score, comment=None):
        return Answer(
            subject_id=author, survey="Врач", survey_date=date.fromisoformat(day), answer1=score, answer2=comment
        )

    entries = [
        answer(1, "2026-03-01", "5", "А"),
        answer(2, "2026-12-10", "4", "Б"),
        answer(1, "2026-12-11", "3"),
        answer(None, "2026-12-12", "1", "Без автора"),
        answer(3, "2027-01-03", "4"),
        answer(4, "2027-01-31", "4"),
        answer(3, "2027-02-01", "1", "В"),
    ]

    def report(day):
        return published_summary(reversed(entries), surveys, date.fromisoformat(day))

    assert not report("2027-02-07")["ratings"]
    first = report("2027-02-08")
    assert not first["comments"]
    (rating,) = first["ratings"]
    assert rating["month"] == rating["half"] == rating["total"] == 4
    assert rating["count"] == 5
    later = report("2027-03-08")
    assert [c["value"] for c in later["comments"]] == ["А", "Б", "В"]
    assert later["ratings"][0]["month"] is None
    assert later["ratings"][0]["total"] == 4
    assert report("2027-08-08")["ratings"][0]["half"] is None
    assert not later["history"]
    entries.extend(answer(i, "2027-04-03", "5", str(i)) for i in range(1, 4))
    entries.append(answer(4, "2027-05-02", "1", "Скрытый"))
    archive = report("2027-06-08")
    assert archive["comments"] == []
    newest, older = archive["history"]
    assert newest["period"] == "04.2027"
    assert [c["value"] for c in newest["comments"]] == ["1", "2", "3"]
    assert older == {"period": "02.2027", "comments": later["comments"]}
    assert all(set(c) == {"title", "question", "value"} for c in older["comments"])


async def test_staff_audit_and_active_directory(client):
    from app.infrastructure.db.models import AdminUser

    async with repositories.async_session.begin() as db:
        db.add(AdminUser(worker_id=1))
    body = dict(phone="79000000011", name="АБ", roles=[])
    path = "staff/directory"
    assert (await client.post(path, json=body)).status_code == 422
    body["roles"] = ["doctor"]
    assert (await client.post(path, json=body)).status_code == 200
    worker = next(w for w in (await client.get(path)).json() if not w["self"])
    url = f"{path}/{worker['id']}"
    body.update(version=worker["version"], phone="79000000022", name="АВ", roles=["assistant"])
    assert (await client.post(url, json=body)).status_code == 200
    assert (await client.post(url, json={**body, "name": "Устаревшее"})).status_code == 409
    assert (await client.post(url + "/toggle?active=false&version=1")).status_code == 409
    assert (await client.post(url + "/toggle?active=false&version=2")).status_code == 200
    assert all(w["self"] for w in (await client.get(path)).json())
    deleted, updated, created = (await client.get("admin/audit")).json()["items"]
    assert deleted["action"] == "staff.deactivate" and deleted["actor_id"] == 1
    assert updated["details"]["changes"] == {"name": ["АБ", "АВ"], "phone": ["79000000011", "79000000022"]}
    assert updated["details"]["previous"] == ["doctor"] and updated["details"]["roles"] == ["assistant"]
    assert created["target_id"] == updated["target_id"] == deleted["target_id"] == worker["id"]
    archived = next(w for w in (await client.get(path + "?include_archived=true")).json() if not w["active"])
    assert archived["name"] == "АВ" and archived["version"] == 3
    assert (await client.post(url + "/toggle?active=true&version=3")).status_code == 200
    restored = next(w for w in (await client.get(path)).json() if not w["self"])
    assert restored["id"] == worker["id"] and restored["roles"] == ["assistant"]


async def test_profile_avatar_lifecycle(client, tmp_path):
    from app.infrastructure.db.models import Shift

    path = "avatars"
    raw = b"\xff\xd8\xffimage\xff\xd9"
    body = {"image": b64encode(raw).decode()}
    async with repositories.async_session.begin() as db:
        (await db.get(Worker, 1)).file_id = "legacy"
        db.add(Appointment(worker_id=1, branch_id=1, role="head_nurse"))
        db.add(Shift(date=date.today(), type="morning", assistant_id=1, legacy_doctor_id=2, doctor_name="Б"))
        db.add(Worker(id=2, full_name="Б", avatar_key="a" * 32))
    assert (await client.post(path, json={"image": "not a jpeg"})).status_code == 422
    assert (await client.post(path, json=body)).status_code == 200
    profile = (await client.get("auth/me")).json()
    key = profile["avatar"]
    assert profile["shifts"][0]["avatar"] == "a" * 32
    assert (await client.get("staff/directory")).json()[0]["avatar"] == key
    assert (await client.get(f"avatars/{key}")).content == raw
    assert (await client.post(path, json=body)).status_code == 200
    assert (await client.get(f"avatars/{key}")).status_code == 404
    assert not (tmp_path / key).exists()
    assert (await client.post(path, json={"image": None})).status_code == 200
    assert not list(tmp_path.iterdir())
    async with repositories.async_session() as db:
        worker = await db.get(Worker, 1)
        assert not worker.avatar_key and worker.file_id == "legacy"


def sample_pdf():
    from io import BytesIO

    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 14 Tf 10 200 Td (UniquePDFMarker) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


async def test_pdf_search_and_private_followup(client, monkeypatch):
    from app.infrastructure.db.models import AssistantTurn

    async with repositories.async_session.begin() as db:
        db.add(Appointment(worker_id=1, branch_id=1, role="head_nurse"))
        db.add(Worker(id=2, full_name="Б"))
        db.add(
            AssistantTurn(
                worker_id=2, question="Другой чат", answer="Чужой ответ", sources=[{"id": 1, "title": "Журнал"}]
            )
        )
    path = "knowledge/articles/1"
    result = await client.post(
        path + "/files?name=guide.pdf", content=sample_pdf(), headers={"Content-Type": "application/pdf"}
    )
    assert result.status_code == 200
    article = (await client.get(path)).json()
    assert article["files"][0]["indexed"] is True
    monkeypatch.setattr(web_assistant.settings, "api_key", "")
    body = {"text": "UniquePDFMarker"}
    assert "UniquePDFMarker" in (await client.post("assistant", json=body)).json()["sources"][0]["excerpt"]
    for field in ("api_key", "model", "base_url"):
        monkeypatch.setattr(web_assistant.settings, field, "test")
    seen = []

    async def complete(self, messages, *, system, tools):
        if messages[-1].role == "tool":
            assert "UniquePDFMarker" in messages[-1].content
            return LlmCompletion(text="Из PDF")
        seen.append([m.content for m in messages])
        return LlmCompletion(tool_calls=(ToolCall("1", "get_manipulation_content", {"manipulation_id": 1}),))

    monkeypatch.setattr(web_assistant.OpenAICompatibleLlmClient, "complete", complete)
    assert (await client.post("assistant", json=body)).json()["answer"] == "Из PDF"
    assert (await client.post("assistant", json={"text": "Подробнее?"})).json()["answer"] == "Из PDF"
    assert seen == [["UniquePDFMarker"], ["UniquePDFMarker", "Из PDF", "Подробнее?"]]
    history = (await client.get("assistant/history")).json()
    assert len(history) == 2 and history[1]["sources"] == [{"id": 1, "title": "Журнал"}]
    assert (
        await client.post(path + "/visibility", json=dict(active=False, version=article["version"]))
    ).status_code == 200
    assert (await client.get("assistant/history")).json() == []
    assert (await client.post("assistant/clear", json={})).status_code == 200
    assert (await client.get("assistant/history")).json() == []
    async with repositories.async_session() as db:
        assert (await db.scalar(select(AssistantTurn))).worker_id == 2
    monkeypatch.setattr(web_assistant.settings, "api_key", "")
    assert not (await client.post("assistant", json=body)).json()["sources"]


async def test_anonymous_gaps_are_not_outages(client, monkeypatch):
    for field in ("api_key", "model", "base_url"):
        monkeypatch.setattr(web_assistant.settings, field, "test")

    async def complete(self, messages, *, system, tools):
        if messages[-1].content == "Сбой":
            raise TimeoutError
        return LlmCompletion(text="NO_ANSWER")

    monkeypatch.setattr(web_assistant.OpenAICompatibleLlmClient, "complete", complete)
    await client.post("assistant", json={"text": "Сбой"})
    for _ in range(2):
        result = await client.post("assistant", json={"text": "Где материалы?"})
        assert result.json()["unanswered"]
    assert (await client.get("assistant/gaps")).status_code == 403
    assert (await client.post("assistant/gaps/1/resolve", json={})).status_code == 403
    assert (await client.get("assistant/history")).json() == []
    async with repositories.async_session.begin() as db:
        db.add(Appointment(worker_id=1, branch_id=1, role="head_nurse"))
    (gap,) = (await client.get("assistant/gaps")).json()
    assert gap == {"id": gap["id"], "question": "Где материалы?", "count": 2}
    assert (await client.post(f"assistant/gaps/{gap['id']}/resolve", json={})).status_code == 200
    assert not (await client.get("assistant/gaps")).json()


async def test_quiz_management_preserves_started_and_completed_attempts(client):
    from app.infrastructure.db.models import Attempt, Quiz

    for url in ("quizzes/1/template", "quizzes/results/1"):
        assert (await client.get(url)).status_code == 403
    for url in ("quizzes/attempts/1/cancel", "quizzes/1/archive?archived=true"):
        assert (await client.post(url, json={})).status_code == 403
    async with repositories.async_session.begin() as db:
        db.add(Appointment(worker_id=1, branch_id=1, role="head_nurse"))
        db.add(Worker(id=2, full_name="Б"))
    question = dict(text="Вопрос", options=["А", "Б"], correct=0)
    launch = dict(title="Тест", workers=[1], questions=[question])
    assert (await client.post("quizzes", json=launch)).status_code == 200
    assert (await client.get("quizzes/1/template")).status_code == 403
    assert (await client.post("quizzes/attempts/1/cancel", json={})).status_code == 200
    catalog = (await client.get("quizzes/results?grouped=true")).json()
    assert catalog[0]["results"] == [] and not catalog[0]["locked"]
    assert (await client.post("quizzes/1/assign", json={"workers": [1]})).status_code == 200
    (attempt,) = (await client.get("quizzes")).json()
    path = f"quizzes/{attempt['id']}"
    cancel = f"quizzes/attempts/{attempt['id']}/cancel"
    assert (await client.post(path, json=dict(answers=[None], version=0, finish=False))).status_code == 200
    assert (await client.post(cancel, json={})).status_code == 409
    assert (await client.get("quizzes/results/" + str(attempt["id"]))).status_code == 404
    assert (await client.post("quizzes/1/archive?archived=true", json={})).status_code == 200
    assert (await client.post("quizzes/1/assign", json={"workers": [2]})).status_code == 409
    assert (await client.post(path, json=dict(answers=[1], version=1, finish=True))).json()["score"] == 0
    assert (await client.post(cancel, json={})).status_code == 409
    assert (await client.get("quizzes/results/" + str(attempt["id"]))).json() == [
        dict(text="Вопрос", chosen=["Б"], correct=["А"], ok=False)
    ]
    copied = (await client.get("quizzes/1/template")).json()
    assert copied["questions"][0]["correct"] == [0]
    copied["questions"][0]["correct"] = [1]
    assert (await client.post("quizzes", json={**copied, "workers": [2]})).status_code == 200
    assert (await client.post("quizzes/1/archive?archived=false", json={})).status_code == 200
    assert (await client.post("quizzes/1/assign", json={"workers": [1]})).status_code == 409
    assert (await client.post("quizzes/1/assign", json={"workers": [2]})).status_code == 200
    async with repositories.async_session() as db:
        assert (await db.get(Quiz, 1)).questions == [question]
        assert (await db.get(Attempt, attempt["id"])).score == 0


async def test_transition_booking_shared_with_web(client, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from aiogram import Bot, Dispatcher
    from aiogram.types import Update
    from app.application.shifts.booking import BookingService
    from app.bot import configure_routes
    from app.config import BotSettings
    from app.infrastructure.db import telegram_booking
    from app.infrastructure.db.models import AuditEvent, Branch, Shift

    today = date.today()
    monkeypatch.setattr(BookingService, "guess_shift_type_from_now", lambda self: ("morning", today))
    monkeypatch.setattr(telegram_booking, "async_session", repositories.async_session)
    async with repositories.async_session.begin() as db:
        (await db.get(Worker, 1)).chat_id = "42"
        db.add_all(
            [
                Branch(id=1, name="Шамиля"),
                Branch(id=2, name="Гамидова"),
                Appointment(worker_id=1, branch_id=1, role="head_nurse"),
                Worker(id=2, full_name="Врач"),
                Appointment(id=12, worker_id=2, branch_id=1, role="doctor"),
                Shift(id=55, date=today, type="morning", doctor_name="Врач"),
            ]
        )
    dp = Dispatcher()
    url = "https://clinic.test"
    settings = SimpleNamespace(bot=BotSettings(BOT_MODE="transition", PASSKEY_ORIGIN=url))
    commands = configure_routes(
        dp, SimpleNamespace(settings=settings, registration=AsyncMock(), worker_report=AsyncMock())
    )
    assert [c.command for c in commands] == ["start", "shift", "report"]
    bot = Bot("123:offline")
    bot.session = AsyncMock()
    user = {"id": 42, "first_name": "Test", "is_bot": False}

    async def send(value):
        bot.session.reset_mock()
        message = {"message_id": 1, "date": 123, "chat": {"type": "private", "id": 42}, "from": user}
        if value.startswith("/"):
            data = {"message": {**message, "text": value}}
        else:
            data = {
                "callback_query": {"id": "a", "from": user, "chat_instance": "a", "message": message, "data": value}
            }
        await dp.feed_update(bot, Update.model_validate({"update_id": 1, **data}))
        return bot.session.await_args_list[-1].args[1]

    async def click(value, index=0):
        response = await send(value)
        return response.reply_markup.inline_keyboard[index][0].callback_data

    assert (await send("/move_instrument")).reply_markup.inline_keyboard[0][0].url == url + "/"
    assert (await send("cancel_shift:morning")).reply_markup.inline_keyboard[0][0].url == url + "/"
    assert "Вы записаны" in (await send(await click("/shift"))).text
    assert (await client.get("shifts")).json()["current"]["id"] == 55
    cancel = await click("/shift")
    body = {"day": today.isoformat(), "slot": "morning", "action": "cancel", "target": 55}
    assert (await client.post("shifts", json=body)).status_code == 200
    branches = await click("/shift", -1)
    doctors = await click(branches, 1)
    assert "Вы записаны" in (await send(await click(doctors))).text
    assert (await send(cancel)).show_alert
    async with repositories.async_session() as db:
        assert (await db.scalar(select(Shift).where(Shift.assistant_id == 1))).branch_id == 2
        assert list(await db.scalars(select(AuditEvent.source).order_by(AuditEvent.id))) == [
            "telegram",
            "web",
            "telegram",
        ]
    assert "отменена" in (await send(await click("/shift"))).text
    assert not (await client.get("shifts")).json()["current"]


async def test_team_doctor_report_groups_chairs_and_keeps_permissions(client):
    from app.infrastructure.db.models import Shift

    async with repositories.async_session.begin() as db:
        db.add(Worker(id=2, full_name="Врач"))
        db.add(Worker(id=3, full_name="Ассистент"))
        for i in (1, 3):
            db.add(
                Shift(id=i, date=date.today(), type="morning", legacy_doctor_id=2, assistant_id=i, from_schedule=True)
            )
    url = "staff/report?doctor=true&worker_id=2"
    assert (await client.get(url)).status_code == 403
    async with repositories.async_session.begin() as db:
        db.add(Appointment(worker_id=1, branch_id=1, role="head_nurse"))
    (slot,) = (await client.get(url)).json()["rows"]
    assert {item["name"] for item in slot["team"]} == {"А", "Ассистент"}
    assert (await client.get("feedback/summary?worker_id=2")).status_code == 200
    assert (await client.post("feedback/journal", json={})).status_code == 403
    assert (await client.post("staff/2/roles", json={"roles": ["head_nurse"]})).status_code == 403


async def test_doctor_schedule_includes_empty_slots_without_counting_manual_bookings(client):
    from app.infrastructure.db.models import Shift

    async with repositories.async_session.begin() as db:
        db.add(Appointment(worker_id=1, branch_id=1, role="doctor"))
        db.add(Worker(id=2, full_name="Б"))
        common = dict(date=date.today(), legacy_doctor_id=1)
        db.add_all(
            [
                Shift(**common, type="morning", from_schedule=True, scheduled_assistant_name="N/A"),
                Shift(**common, type="evening", from_schedule=True, scheduled_assistant_name="Б"),
                Shift(**common, type="legacy", speciality="", cabinet="1", manual=False, from_schedule=True),
                Shift(**common, type="manual", speciality="", cabinet="1", manual=True, assistant_id=2),
                Shift(**common, type="extra", manual=False),
            ]
        )
    rows = (await client.get("staff/report?doctor=true")).json()["rows"]
    assert {row["type"] for row in rows} == {"morning", "evening", "legacy"}
    assert (await client.get("staff/report")).json()["rows"] == []
    profile = (await client.get("auth/me")).json()
    assert profile["week"] == profile["month"] == 3


async def test_system_status_admin_only(client, tmp_path, monkeypatch):
    from app import diagnostics
    from app.infrastructure.db.models import AdminUser

    monkeypatch.setattr(diagnostics, "STATUS", tmp_path)
    assert (await client.get("admin/status")).status_code == 403
    async with repositories.async_session.begin() as db:
        db.add(Appointment(worker_id=1, branch_id=1, role="head_nurse"))
    assert (await client.get("admin/status")).status_code == 403
    async with repositories.async_session.begin() as db:
        db.add(AdminUser(worker_id=1))
    data = (await client.get("admin/status")).json()
    assert data["host"] is None and data["services"] is None
    assert data["scheduler"] is False


async def test_chat_isolation_history_and_delete(client, monkeypatch):
    from app.infrastructure.db.models import AssistantTurn

    for field in ("api_key", "model", "base_url"):
        monkeypatch.setattr(web_assistant.settings, field, "test")
    seen = []

    async def complete(self, messages, *, system, tools):
        if messages[-1].role == "tool":
            return LlmCompletion(text="Ответ")
        seen.append([m.content for m in messages])
        return LlmCompletion(tool_calls=(ToolCall("1", "get_manipulation_content", {"manipulation_id": 1}),))

    monkeypatch.setattr(web_assistant.OpenAICompatibleLlmClient, "complete", complete)
    foreign = "a" * 32
    async with repositories.async_session.begin() as db:
        db.add(Worker(id=2, full_name="Б"))
        await db.flush()
        db.add(AssistantTurn(worker_id=2, chat_id=foreign, question="Другой чат", answer="Ответ", sources=[{"id": 1}]))
    assert (await client.get(f"assistant/history?chat_id={foreign}")).json() == []
    assert (await client.post("assistant", json={"chat_id": foreign, "text": "Чужой"})).status_code == 404
    await client.post(f"assistant/clear?chat_id={foreign}", json={})
    first = (await client.post("assistant", json={"chat_id": "new", "text": "Первый"})).json()["chat_id"]
    second = (await client.post("assistant", json={"chat_id": "new", "text": "Второй"})).json()["chat_id"]
    await client.post("assistant", json={"chat_id": first, "text": "Уточнение"})
    assert seen == [["Первый"], ["Второй"], ["Первый", "Ответ", "Уточнение"]]
    assert [c["id"] for c in (await client.get("assistant/chats")).json()] == [first, second]
    assert len((await client.get(f"assistant/history?chat_id={first}")).json()) == 2
    await client.post(f"assistant/clear?chat_id={first}", json={})
    assert (await client.get("assistant/chats")).json() == [{"id": second, "title": "Второй"}]
    async with repositories.async_session() as db:
        assert await db.scalar(select(AssistantTurn).where(AssistantTurn.chat_id == foreign))


async def test_markdown_roundtrip_and_search(client):
    async with repositories.async_session.begin() as db:
        db.add(Appointment(worker_id=1, branch_id=1, role="head_nurse"))
    old = (await client.get("knowledge/articles/1")).json()
    assert not any(i.get("markdown") for i in old["items"])
    block = {"text": "## Порядок\n\n- **ПроверкаИмпорта**", "markdown": True}
    body = {"section_id": old["section_id"], "title": "Порядок", "items": [block]}
    saved = (await client.post("knowledge/articles", json=body)).json()
    data = (await client.get(f"knowledge/articles/{saved['id']}")).json()
    assert data["items"][0]["markdown"] and data["items"][0]["text"] == block["text"]
    assert (await client.post("knowledge/search", json={"query": "ПроверкаИмпорта"})).json()[0]["id"] == saved["id"]
