"""Load the hand-labeled test set. Refuses incomplete or malformed labels."""

import csv
import json
from dataclasses import dataclass
from pathlib import Path

from evaluation.check_labels import TESTSET_DIR, _parse_topics, check_testset
from evaluation.metrics import Label


# dev = used while revising the prompt; heldout = never used for that, so it shows
# whether a prompt change generalises beyond the surveys it was revised on.
SPLITS = ("dev", "heldout")


class LabelsNotReadyError(RuntimeError):
    pass


@dataclass(frozen=True)
class EvalRow:
    row_id: int  # the CSV's id column
    text: str
    gold: Label


@dataclass(frozen=True)
class EvalSurveySpec:
    key: str  # CSV file stem, e.g. "library"
    title: str
    description: str
    policy_context: str | None
    rows: list[EvalRow]
    split: str = "dev"


def load_testset(directory: Path = TESTSET_DIR) -> list[EvalSurveySpec]:
    problems = [
        f"{r.name}: {len(r.errors)} format problem(s)" if r.errors else f"{r.name}: {r.unlabeled} unlabeled row(s)"
        for r in check_testset(directory)
        if r.errors or r.unlabeled
    ]
    if problems:
        raise LabelsNotReadyError(
            "Test set is not fully labeled; run `python -m evaluation.check_labels`. " + "; ".join(problems)
        )

    manifest = json.loads((directory / "surveys.json").read_text(encoding="utf-8"))
    specs = []
    for entry in manifest["surveys"]:
        path = directory / entry["file"]
        with open(path, newline="", encoding="utf-8-sig") as f:
            rows = [
                EvalRow(
                    row_id=int(r["id"].strip()),
                    text=r["response_text"].strip(),
                    gold=Label(r["sentiment"].strip().lower(), frozenset(_parse_topics(r["topics"]))),
                )
                for r in csv.DictReader(f)
                if any((v or "").strip() for v in r.values())
            ]
        # Stored responses are matched back to rows by text, so texts must be unique.
        if len({r.text for r in rows}) != len(rows):
            raise LabelsNotReadyError(f"{path.name}: two rows have the same response_text")
        split = entry.get("split", "dev")
        if split not in SPLITS:
            raise LabelsNotReadyError(f"{path.name}: split must be one of {SPLITS}, not {split!r}")
        specs.append(
            EvalSurveySpec(
                key=path.stem,
                title=entry["title"],
                description=entry["description"],
                policy_context=entry.get("policy_context"),
                rows=rows,
                split=split,
            )
        )
    return specs
