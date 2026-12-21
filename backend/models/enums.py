from enum import StrEnum


class UserRole(StrEnum):
    CITIZEN = "citizen"
    GOVERNMENT = "government"


class SurveyStatus(StrEnum):
    DRAFT = "draft"
    OPEN = "open"
    CLOSED = "closed"


class AnalysisStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class AnalysisPurpose(StrEnum):
    """Keeps evaluation runs separate from the reports officials see."""

    API = "api"
    EVALUATION = "evaluation"


def enum_values(enum_cls: type[StrEnum]) -> list[str]:
    """Store enum *values* ("citizen") in the database, not member names ("CITIZEN")."""
    return [member.value for member in enum_cls]
