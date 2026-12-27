from collections import defaultdict

from app.domain.workers.roles import MAIN_BRANCH
from app.text_utils import name_key as key


def choice_labels(choices):
    """Use one distinguishing detail only when names in the same list collide."""
    groups = defaultdict(list)
    labels = {}
    for item_id, name, *details in choices:
        labels[item_id] = " ".join((name or "").split()) or "Врач не указан"
        groups[key(labels[item_id])].append((item_id, details))
    for group in groups.values():
        if len(group) < 2:
            continue
        for index in range(len(group[0][1])):
            values = {key(details[index]) for _, details in group}
            if "" not in values and len(values) == len(group):
                for item_id, details in group:
                    labels[item_id] += f" · {details[index]}"
                break
        else:
            for item_id, _ in group:
                labels[item_id] += f" · №{item_id}"
    return labels


def present(actor, day, slot, schedule):
    assistant, manager = actor.assistant, actor.manager
    result = {"day": day, "slot": slot, "assistant": assistant, "manager": manager}
    if not slot:
        return result
    people, rows, branches = schedule.doctors, schedule.places, schedule.branches
    cabinets = {i: room.name for i, room in schedule.rooms.items()}
    if len(branches) > 1 and MAIN_BRANCH in branches:
        for i, room in schedule.rooms.items():
            if room.name == "Стерилизационная" and room.branch_id == MAIN_BRANCH:
                cabinets[i] = f"{room.name} ({branches[MAIN_BRANCH]})"
    current = schedule.current(actor)

    avatars = {w.id: w.avatar for w in people.values() if w.avatar}
    names = {w.id: w.name for w in people.values()}

    def slot_labels(items):
        return choice_labels(
            (
                r.id,
                cabinets.get(r.cabinet_id)
                or (
                    (names.get(r.doctor_id) or r.doctor_name or "Врач")
                    + (f" · каб. {r.room_label}" if r.chair_no else "")
                    + (" · " + branches[r.branch_id] if r.branch_id in branches and len(branches) > 1 else "")
                ),
                f"каб. {r.cabinet}" if r.cabinet else None,
                r.speciality,
                people[r.position_id].alias if r.position_id in people else None,
            )
            for r in items
        )

    manual = choice_labels((i, w.name, w.speciality, w.alias) for i, w in people.items() if manager or w.id != actor.id)
    management = slot_labels(rows) if manager else {}
    free = []
    if assistant and not current:
        available = [r for r in rows if schedule.available(actor, r)]
        labels = slot_labels(available)
        for row in available:
            preferred = row.planned_id == actor.id
            free.append(
                dict(
                    shift_id=row.id,
                    avatar=avatars.get(row.doctor_id),
                    cabinet_id=row.cabinet_id,
                    **({"assistant_required": False} if row.assistant_required is False else {}),
                    label=("⭐ " if preferred else "") + labels[row.id],
                )
            )
    return {
        **result,
        "branches": [dict(id=i, name=n) for i, n in branches.items()],
        "current": dict(id=current.id, avatar=avatars.get(current.doctor_id), name=slot_labels([current])[current.id])
        if current
        else None,
        "free": sorted(free, key=lambda f: not f["label"].startswith("⭐")),
        "rooms": [dict(id=i, name=name) for i, name in cabinets.items()],
        "doctors": [dict(id=i, name=name, avatar=people[i].avatar) for i, name in manual.items()],
        "slots": [dict(id=r.id, name=management[r.id], occupied=r.assistant_id is not None) for r in rows]
        if manager
        else [],
    }
