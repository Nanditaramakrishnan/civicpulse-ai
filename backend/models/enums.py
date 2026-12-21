from enum import StrEnum


class UserRole(StrEnum):
    CITIZEN = "citizen"
    GOVERNMENT = "government"


class SurveyStatus(StrEnum):
    DRAFT = "draft"
    OPEN = "open"
    CLOSED = "closed"


def enum_values(enum_cls: type[StrEnum]) -> list[str]:
    """Store enum *values* ("citizen") in the database, not member names ("CITIZEN")."""
    return [member.value for member in enum_cls]
