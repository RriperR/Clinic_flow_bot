import re


def normalize_phone(value: str | None) -> str | None:
    number = re.sub(r"[\s()\-]", "", value or "")
    if re.fullmatch(r"8[0-9]{10}", number):
        number = "7" + number[1:]
    if re.fullmatch(r"[0-9]{10}", number):
        number = "7" + number
    if re.fullmatch(r"\+?7[0-9]{10}", number):
        return number.lstrip("+")
    return None
