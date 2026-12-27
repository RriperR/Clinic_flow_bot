"""Match eligible schedule rows to the clinic directory without consulting external systems."""

from dataclasses import replace

from app.domain.workers.roles import Position
from app.text_utils import name_key as key


def match_schedule(eligible, aliases, room_ids, branches, ordinary):
    resolved = []
    issues = []
    for r in eligible:
        if not r.sterilization and ordinary:
            room = ordinary.get(key(r.cabinet))
            if not room or room.cabinet_id not in branches:
                issues.append((r.date, f"Кабинет · {r.cabinet}"))
                continue
            r = replace(r, cabinet_id=room.cabinet_id, chair_no=room.chair_no, branch_id=branches[room.cabinet_id])
        if r.sterilization:
            cabinet_id = room_ids.get(key(r.cabinet))
            if cabinet_id is None:
                issues.append((r.date, f"Стерилизационная · {r.cabinet or 'нет кабинета'}"))
                continue
            r = replace(
                r,
                cabinet_id=cabinet_id,
                branch_id=branches[cabinet_id],
                doctor_name="Стерилизационная",
                speciality="Стерилизация",
            )
        if r.doctor_alias is None:
            resolved.append(r)
            continue
        doctor, doc = aliases.get(key(r.doctor_alias), (None, None))
        assistant, worker = aliases.get(key(r.assistant_alias), (None, None))
        problem = None
        if not r.sterilization and (not doctor or doctor.role != Position.DOCTOR):
            problem = f"Врач · {r.doctor_alias or 'нет имени'}"
        elif not r.assistant_alias and r.scheduled_assistant_name:
            problem = "Пропущено имя ассистента"
        elif r.assistant_alias and (
            not assistant or assistant.role == Position.DOCTOR or (not r.sterilization and worker.id == doc.id)
        ):
            problem = f"Ассистент · {r.assistant_alias}"
        if problem:
            issues.append((r.date, problem))
            continue
        resolved.append(
            replace(
                r,
                doctor_alias=None,
                assistant_alias=None,
                doctor_position=None if r.sterilization else doctor.id,
                assistant_position=assistant.id if assistant else None,
                doctor_name="Стерилизационная" if r.sterilization else doc.full_name,
                scheduled_assistant_name=worker.full_name if worker else None,
                speciality=r.speciality or doctor.speciality,
            )
        )
    return resolved, issues


def can_remove_import(shift, *, covered, protected, truncated):
    """Only an unambiguous snapshot may retire a free imported place."""
    return (
        covered
        and not truncated
        and shift.date not in protected
        and shift.from_schedule
        and not shift.manual
        and shift.assistant_id is None
    )
