from app.text_utils import name_key as key


class InvalidJobError(ValueError):
    """The submitted positions or aliases are invalid."""


def validated_jobs(roles, jobs):
    if {j.role for j in jobs} != roles:
        raise InvalidJobError("Проверьте должности")
    seen = set()
    for j in jobs:
        label = " ".join(j.alias.split())
        spec = j.speciality.strip()
        if (j.role, key(spec), key(label)) in seen or key(label) in {"n", "-----------"} or label.startswith("#"):
            raise InvalidJobError("Повтор специальности или служебное имя")
        seen.add((j.role, key(spec), key(label)))
        yield j, label, spec
