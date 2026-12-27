from datetime import date, datetime
from typing import Protocol

from app.application import errors
from app.application.registration.phone import normalize_phone
from app.application.reports.actual import period_starts
from app.application.store import Transaction
from app.domain.shifts.value_objects import finished_slot, no_assistant_required
from app.domain.workers.roles import ASSISTANT_POSITIONS, Position


class StaffStore(Transaction, Protocol):
    async def access(self, actor): ...
    async def admin(self, worker): ...
    async def positions(self, worker_id): ...
    async def roster(self): ...
    async def report(self, worker_id): ...
    async def doctor_slots(self, worker_id, start, end): ...
    async def details(self, worker_id, start, end, doctor=False): ...
    async def lock_phone(self, phone): ...
    async def lock_worker(self, worker_id): ...
    async def workers(self, include_archived=False): ...
    async def phones(self): ...
    async def active(self, worker_id): ...
    async def issues(self, today): ...
    def new_worker(self): ...
    async def roles_by_worker(self): ...
    async def reset(self, worker_id): ...
    async def save_jobs(self, worker_id, roles, jobs): ...
    async def scheduled(self, day): ...
    async def plan(self, worker_id, today, roles): ...


async def require_admin(store: StaffStore, actor):
    if not await store.admin(actor):
        raise errors.DeniedError()


async def require_manager(store: StaffStore, actor):
    rights = await store.access(actor)
    if not rights["can_view_team"]:
        raise errors.DeniedError()
    return rights


async def list_staff(
    store: StaffStore,
    actor,
):
    workers = await store.workers()
    by_worker = await store.roles_by_worker()
    return [
        {
            "id": worker.id,
            "name": worker.full_name,
            "avatar": worker.avatar_key,
            "roles": sorted(by_worker.get(worker.id, [])),
        }
        for worker in workers
    ]


async def shift_report(store: StaffStore, actor, start, end, worker_id, doctor=False):
    if worker_id is not None and worker_id != actor.id:
        await require_manager(store, actor)
        if not await store.active(worker_id):
            raise errors.MissingError()
    today = date.today()
    starts = period_starts(today)
    if (start is None) != (end is None) or (start and end and start > end):
        raise errors.InvalidInputError()
    rows = await store.details(
        actor.id if worker_id is None else worker_id, start or min(starts.values()), min(end or today, today), doctor
    )
    if doctor:
        # Multiple chairs and assistants can share a doctor's time slot.
        slots = {}
        for row in rows:
            key = row["day"], row["type"]
            slot = slots.setdefault(
                key, dict(id=row["id"], day=row["day"], type=row["type"], team=[], metrics=["shifts"])
            )
            slot["team"].append(
                dict(name=row["actual"], room=row["room"], assistant_required=row["assistant_required"])
            )
        rows = list(slots.values())
    return {"today": today, "starts": starts, "rows": rows}


async def assign_roles(store: StaffStore, actor, worker_id, data):
    target = await store.lock_worker(worker_id)
    if not target or not target.active_employee:
        raise errors.MissingError()
    previous = await store.positions(worker_id)
    if data.expected is not None and set(previous) != data.expected:
        raise errors.ConflictError("Должности уже изменились")
    target.staff_version += 1
    saved = await replace_roles(store, worker_id, data.roles)
    store.audit(actor.id, "staff.roles", worker_id, previous=previous, roles=sorted(saved))
    await store.commit()
    return sorted(saved)


async def coverage(store: StaffStore, day: date):
    rows = await store.scheduled(day)
    required = 0
    gaps = []
    for shift, branch, sterilization in rows:
        if shift.assistant_required is False or (
            shift.assistant_required is None and no_assistant_required(shift.scheduled_assistant_name)
        ):
            continue
        required += 1
        if shift.assistant_id is None:
            gaps.append(
                dict(
                    id=shift.id,
                    type=shift.type,
                    branch=branch,
                    room=shift.room_label,
                    target=sterilization or shift.doctor_name,
                    planned=shift.scheduled_assistant_name,
                )
            )
    return dict(day=day, required=required, filled=required - len(gaps), gaps=gaps)


async def upcoming(store: StaffStore, actor, roles):
    worker = actor
    result = []
    now = datetime.now()
    people, cabinets, shifts = await store.plan(worker.id, date.today(), roles)
    names = {w.id: w.full_name for w in people}
    avatars = {w.id: w.avatar_key for w in people if w.is_active and w.avatar_key}
    for shift in shifts:
        assistant = names.get(shift.assistant_id)
        as_doctor = Position.DOCTOR in roles and shift.doctor_id == worker.id
        planned = shift.planned_id == worker.id and set(roles).intersection(ASSISTANT_POSITIONS)
        if not as_doctor and not planned and shift.assistant_id != worker.id:
            continue
        item = dict(
            id=shift.id,
            doctor=cabinets.get(shift.cabinet_id) or names.get(shift.doctor_id) or shift.doctor_name,
            avatar=avatars.get(shift.doctor_id),
            speciality=shift.speciality,
            room=shift.room_label,
            day=shift.date,
            finished=finished_slot(shift.date, shift.type, now),
            type=shift.type,
        )
        if as_doctor:
            item["team"] = {
                **({"planned_avatar": avatars[shift.planned_id]} if shift.planned_id in avatars else {}),
                **({"actual_avatar": avatars[shift.assistant_id]} if shift.assistant_id in avatars else {}),
                **({"assistant_required": False} if shift.assistant_required is False else {}),
                "planned": names.get(shift.planned_id) or shift.scheduled_assistant_name,
                "actual": (assistant or shift.assistant_name or "Имя не указано")
                if shift.assistant_id is not None
                else None,
            }
        elif shift.assistant_id == worker.id:
            item["status"] = "signed"
        else:
            item["status"] = "planned" if shift.assistant_id is None else "covered"
        result.append(item)
        if len(result) == 10:
            break
    return result


async def me(
    store: StaffStore,
    actor,
):
    worker = actor
    permissions = await store.access(worker)
    shifts = await upcoming(store, worker, permissions["roles"])
    if Position.DOCTOR in permissions["roles"]:
        today = date.today()
        starts = period_starts(today)
        slots = await store.doctor_slots(worker.id, min(starts.values()), today)
        week, month = (sum(day >= starts[period] for day, _ in slots) for period in ("week", "month"))
    else:
        report = await store.report(worker.id)
        week, month = report["shifts_week"], report["shifts_month"]
    return {
        **permissions,
        "worker_id": worker.id,
        "today": date.today(),
        "avatar": worker.avatar_key,
        "name": worker.full_name,
        "role": worker.speciality,
        "week": week,
        "month": month,
        "shifts": shifts,
    }


async def editable(store: StaffStore, actor, target, roles):
    rights = await require_manager(store, actor)
    if target and target.id == actor.id:
        raise errors.DeniedError("Нельзя менять собственную запись")
    if target and await store.admin(target):
        raise errors.DeniedError("Сначала снимите права администратора")
    if not rights["can_manage_roles"] and (
        Position.HEAD_NURSE in roles or (target and Position.HEAD_NURSE in await store.positions(target.id))
    ):
        raise errors.DeniedError("Только администратор может менять старших медсестёр")


async def directory(store: StaffStore, actor, include_archived=False):
    workers = list(await store.workers(include_archived))
    jobs = {}
    for a, alias, _ in await store.roster():
        jobs.setdefault(a.worker_id, []).append(
            dict(id=a.id, role=a.role, speciality=a.speciality, alias=alias.label if alias else "")
        )
    return [
        {
            "id": w.id,
            "version": w.staff_version,
            "jobs": jobs.get(w.id, []),
            "name": w.full_name,
            "avatar": w.avatar_key,
            "speciality": w.speciality,
            "phone": w.phone,
            "active": w.is_active,
            "roles": sorted({job["role"] for job in jobs.get(w.id, [])}),
            "self": actor.id == w.id,
        }
        for w in workers
    ]


def check_version(target, expected):
    if expected != target.staff_version:
        raise errors.ConflictError("Карточка уже изменена. Откройте её заново.")
    target.staff_version += 1


async def save_worker(store: StaffStore, actor, data, worker_id):
    await editable(store, actor, None, data.roles)
    phone = normalize_phone(data.phone)
    if data.name.strip().casefold() in {"стерилизационная", "-----------"}:
        raise errors.InvalidInputError("Служебное имя")
    if not data.name.strip() or len(data.speciality) > 255:
        raise errors.InvalidInputError("Проверьте имя, специальность и номер телефона")
    if phone:
        await store.lock_phone(phone)
    target = await store.lock_worker(worker_id) if worker_id is not None else None
    if worker_id is not None and not target:
        raise errors.MissingError()
    await editable(store, actor, target, data.roles)
    if phone is None:
        if not target or (target.phone or "").strip() or (data.phone or "").strip():
            raise errors.InvalidInputError("Укажите корректный номер телефона")
    else:
        for other_id, other_phone in await store.phones():
            if other_id != worker_id and normalize_phone(other_phone) == phone:
                raise errors.ConflictError("Номер уже есть в справочнике")
    changes = {}
    if target:
        check_version(target, data.version)
        previous = await store.positions(target.id)
        if target.full_name != data.name.strip():
            changes["name"] = [target.full_name, data.name.strip()]
        if normalize_phone(target.phone) != phone:
            changes["phone"] = [normalize_phone(target.phone), phone]
        if (target.speciality or "") != data.speciality.strip():
            changes["speciality"] = [target.speciality, data.speciality.strip()]
    else:
        if not data.roles:
            raise errors.InvalidInputError("Выберите должность")
        previous = []
        target = store.new_worker()
    if not target.active_employee:
        raise errors.ConflictError("Сначала восстановите сотрудника")
    if normalize_phone(target.phone) != phone:
        target.chat_id = None
        target.phone = phone
    target.full_name = data.name.strip()
    target.speciality = data.speciality.strip() or None
    await store.flush()
    roles = await replace_roles(store, target.id, data.roles, data.jobs)
    store.audit(
        actor.id,
        "staff.create" if worker_id is None else "staff.update",
        target.id,
        previous=previous,
        roles=sorted(roles),
        changes=changes,
    )
    await store.commit()
    return {"ok": True}


async def reset_access(store: StaffStore, actor, worker_id):
    target = await store.lock_worker(worker_id)
    if not target or not target.active_employee:
        raise errors.MissingError()
    await editable(store, actor, target, set())
    await store.reset(worker_id)
    store.audit(actor.id, "staff.reset_access", worker_id)
    await store.commit()
    return {"ok": True}


async def change_status(store: StaffStore, actor, worker_id, active, version):
    await editable(store, actor, None, set())
    target = await store.lock_worker(worker_id)
    if not target:
        raise errors.MissingError()
    await editable(store, actor, target, set())
    check_version(target, version)
    store.audit(actor.id, "staff.activate" if active else "staff.deactivate", target.id)
    target.is_active = active
    if not active:
        target.chat_id = None
    await store.commit()
    return {"ok": True}


async def replace_roles(store: StaffStore, worker_id, roles, jobs=None):
    if Position.HEAD_NURSE in roles:
        roles = roles - {Position.ASSISTANT}
    await store.save_jobs(worker_id, roles, jobs)
    return roles


async def schedule_issues(
    store: StaffStore,
    actor,
):
    rows = await store.issues(date.today())
    return [f"{r.day:%d.%m.%Y} · {r.message}" for r in rows]
