from collections import Counter, defaultdict
from datetime import timedelta

from app.domain.shifts.value_objects import finished_slot
from app.domain.workers.roles import ASSISTANT_POSITIONS, Position


def questions(survey):
    return [
        {"text": getattr(survey, f"question{i}"), "rating": getattr(survey, f"question{i}_type") == "int"}
        for i in range(1, 6)
    ]


def published_summary(answers, surveys, today):
    # Publish only whole cohorts. Totals must never include a suppressed cohort.
    cutoff = (today - timedelta(days=7)).replace(day=1)
    last = (cutoff - timedelta(days=1)).replace(day=1)
    groups = defaultdict(lambda: defaultdict(list))
    for answer in answers:
        author = answer.subject_id
        submitted = answer.completed_at.date() if answer.completed_at else answer.survey_date
        survey = surveys.get(answer.survey)
        if author is None or not survey or not submitted or submitted >= cutoff:
            continue
        batch = submitted.replace(day=1)
        for i, q in enumerate(questions(survey), 1):
            value = (getattr(answer, f"answer{i}") or "").strip()
            question = getattr(answer, f"question{i}") or q["text"]
            if value and (not q["rating"] or value in {"1", "2", "3", "4", "5"}):
                groups[batch][answer.survey, question, q["rating"]].append((author, value))

    ratings = defaultdict(list)
    comments = defaultdict(list)
    # Keep whole months together. Published authors cannot unlock a later response.
    pending = defaultdict(list)
    authors = defaultdict(set)
    for batch, questions_in_month in sorted(groups.items()):
        age = (last.year - batch.year) * 12 + last.month - batch.month
        for key, entries in questions_in_month.items():
            pending[key].extend(value for _, value in entries)
            authors[key].update(author for author, _ in entries)
            if len(authors[key]) < 3:
                continue
            del authors[key]
            values = pending.pop(key)
            title, question, rating = key
            if rating:
                ratings[title, question].extend((age, int(value)) for value in values)
            else:
                comments[batch].extend(dict(title=title, question=question, value=value) for value in values)

    def average(values, months=None):
        numbers = [n for age, n in values if months is None or age < months]
        return round(sum(numbers) / len(numbers), 2) if numbers else None

    for items in comments.values():
        items.sort(key=lambda c: (c["title"], c["question"], c["value"]))

    return dict(
        period=last.strftime("%m.%Y"),
        comments=comments.pop(last, []),
        history=[
            dict(period=batch.strftime("%m.%Y"), comments=comments[batch]) for batch in sorted(comments, reverse=True)
        ],
        ratings=[
            dict(title=t, question=q, month=average(v, 1), half=average(v, 6), total=average(v), count=len(v))
            for (t, q), v in sorted(ratings.items())
        ],
    )


def eligible_pairs(shifts, active, roles, known, now):
    result = []
    skipped = 0
    for shift in shifts:
        if not finished_slot(shift.date, shift.type, now):
            continue
        doctor = active.get(shift.doctor_id)
        assistant = active.get(shift.assistant_id)
        if (
            not doctor
            or not assistant
            or shift.doctor_id == shift.assistant_id
            or Position.DOCTOR not in roles[shift.doctor_id]
            or not roles[shift.assistant_id].intersection(ASSISTANT_POSITIONS)
        ):
            skipped += 1
            continue
        targets = []
        for subject, target, kind in [
            (shift.assistant_id, shift.doctor_id, "doctor"),
            (shift.doctor_id, shift.assistant_id, "assistant"),
        ]:
            key = (shift.date, subject, target)
            if key not in known:
                known.add(key)
                targets.append(kind)
        if targets:
            result.append(
                dict(
                    id=shift.id,
                    day=shift.date,
                    doctor=doctor,
                    assistant=assistant,
                    doctor_id=shift.doctor_id,
                    assistant_id=shift.assistant_id,
                    targets=targets,
                )
            )
    return result, skipped


def valid_templates(surveys):
    counts = Counter(s.speciality for s in surveys)
    return {
        s.id: s for s in surveys if s.speciality and counts[s.speciality] == 1 and all(q["text"] for q in questions(s))
    }


def pair_values(pairs, surveys):
    for pair in pairs:
        for kind in pair["targets"]:
            other = "assistant" if kind == "doctor" else "doctor"
            survey = surveys[kind]
            yield dict(
                subject_id=pair[other + "_id"],
                object_id=pair[kind + "_id"],
                subject=pair[other],
                object=pair[kind],
                date=pair["day"],
                survey=survey.speciality,
                survey_id=survey.id,
                status="web",
                weekday=pair["day"].strftime("%A"),
            )
