from enum import StrEnum

MAIN_BRANCH = 1


class Position(StrEnum):
    ASSISTANT = "assistant"
    DOCTOR = "doctor"
    HEAD_NURSE = "head_nurse"


ASSISTANT_POSITIONS = (Position.ASSISTANT, Position.HEAD_NURSE)


def can_take_shifts(roles) -> bool:
    return any(role in roles for role in ASSISTANT_POSITIONS)


def permissions(roles, admin):
    return {
        "roles": roles,
        "can_take_shifts": can_take_shifts(roles),
        "can_manage_roles": admin,
        "can_view_team": admin or Position.HEAD_NURSE in roles,
    }
