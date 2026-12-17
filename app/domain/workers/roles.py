from enum import StrEnum

MAIN_BRANCH = 1


class Position(StrEnum):
    ASSISTANT = "assistant"
    DOCTOR = "doctor"
    HEAD_NURSE = "head_nurse"
