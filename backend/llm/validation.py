"""One validation path for every provider.

A report is accepted only if:
1. it is valid JSON matching the DecisionReport schema (including length limits),
2. every response sent to the model is labeled exactly once, and no others,
3. every cited response id refers to a response that was sent.
"""

from collections import Counter
from collections.abc import Iterable

from pydantic import ValidationError

from schemas.report import DecisionReport

MAX_PROBLEMS_REPORTED = 10


class ReportValidationError(Exception):
    def __init__(self, problems: list[str]):
        self.problems = problems[:MAX_PROBLEMS_REPORTED]
        extra = len(problems) - len(self.problems)
        summary = "; ".join(self.problems) + (f"; and {extra} more" if extra > 0 else "")
        super().__init__(summary)


def _ids(values: Iterable[int]) -> str:
    return ", ".join(str(v) for v in sorted(values))


def validate_report(text: str, expected_ids: Iterable[int]) -> DecisionReport:
    if not text or not text.strip():
        raise ReportValidationError(["empty output"])

    try:
        report = DecisionReport.model_validate_json(text)
    except ValidationError as exc:
        problems = []
        for error in exc.errors():
            location = ".".join(str(part) for part in error["loc"]) or "(root)"
            problems.append(f"schema: {location}: {error['msg']}")
        raise ReportValidationError(problems) from exc

    expected = set(expected_ids)
    problems: list[str] = []

    label_counts = Counter(label.response_id for label in report.response_labels)
    if missing := expected - label_counts.keys():
        problems.append(f"unlabeled responses: {_ids(missing)}")
    if duplicates := {rid for rid, n in label_counts.items() if n > 1}:
        problems.append(f"responses labeled more than once: {_ids(duplicates)}")
    if unknown := label_counts.keys() - expected:
        problems.append(f"labels for unknown responses: {_ids(unknown)}")

    cited: set[int] = set()
    for item in [*report.key_themes, *report.concerns, *report.recommendations]:
        cited.update(item.supporting_response_ids)
    if unknown_cited := cited - expected:
        problems.append(f"citations of unknown responses: {_ids(unknown_cited)}")

    if problems:
        raise ReportValidationError(problems)
    return report
