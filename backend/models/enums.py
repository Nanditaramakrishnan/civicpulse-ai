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


class AnalysisErrorType(StrEnum):
    """Why a run failed. Only INVALID_OUTPUT (and REFUSAL) reflect the model itself."""

    INVALID_OUTPUT = "invalid_output"  # model answered, but the report failed validation
    REFUSAL = "refusal"  # model declined to answer
    TRANSIENT = "transient"  # provider stayed busy (429/503) through every retry
    PROVIDER_ERROR = "provider_error"  # auth, quota, network, bad request...


class DecisionOutcome(StrEnum):
    """An official's final decision on a survey's proposal."""

    APPROVE = "approve"
    APPROVE_WITH_CHANGES = "approve_with_changes"
    REJECT = "reject"


def enum_values(enum_cls: type[StrEnum]) -> list[str]:
    """Store enum *values* ("citizen") in the database, not member names ("CITIZEN")."""
    return [member.value for member in enum_cls]
