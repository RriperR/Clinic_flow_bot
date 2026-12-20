from enum import StrEnum

MAIN_BRANCH = 1


class Position(StrEnum):
    ASSISTANT = "assistant"
    DOCTOR = "doctor"
    HEAD_NURSE = "head_nurse"


ASSISTANT_POSITIONS = (Position.ASSISTANT, Position.HEAD_NURSE)


def schedule_name(value):
    return " ".join((value or "").casefold().split())
