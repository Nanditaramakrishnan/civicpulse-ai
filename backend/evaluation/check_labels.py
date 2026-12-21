"""Check hand labels in the evaluation test set. Never writes or suggests labels.

Run from backend/:
    python -m evaluation.check_labels                     # progress + format errors
    python -m evaluation.check_labels --require-complete  # also fail on unlabeled rows

Format per row: sentiment = one of positive, negative, mixed, neutral;
topics = 1-3 topics separated by ";" (e.g. "safety; local_economy").
Definitions: docs/LABELING_GUIDE.md.
"""

import argparse
import csv
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from schemas.report import Sentiment, Topic

TESTSET_DIR = Path(__file__).resolve().parent / "testset"
EXPECTED_HEADER = ["id", "response_text", "sentiment", "topics", "notes"]
SENTIMENTS = {s.value for s in Sentiment}
TOPICS = {t.value for t in Topic}


@dataclass
class FileReport:
    name: str
    rows: int = 0
    labeled: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def unlabeled(self) -> int:
        return self.rows - self.labeled


def _parse_topics(raw: str) -> list[str]:
    return [t.strip().lower() for t in raw.split(";") if t.strip()]


def check_file(path: Path) -> FileReport:
    report = FileReport(path.name)
    # utf-8-sig tolerates the byte-order mark Excel adds when saving CSV.
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        if header is None or [h.strip().lower() for h in header] != EXPECTED_HEADER:
            report.errors.append(f"header must be exactly: {','.join(EXPECTED_HEADER)} (found: {header})")
            return report

        seen_ids: set[str] = set()
        for line_no, row in enumerate(reader, start=2):
            if not any(cell.strip() for cell in row):
                continue  # ignore blank lines spreadsheet apps sometimes add
            where = f"line {line_no}"
            if len(row) != len(EXPECTED_HEADER):
                report.errors.append(f"{where}: expected 5 columns, found {len(row)} (a comma inside text needs quotes)")
                continue
            rid, text, sentiment_raw, topics_raw, _notes = (cell.strip() for cell in row)
            report.rows += 1
            where = f"id {rid or '?'} ({where})"

            if not rid.isdigit():
                report.errors.append(f"{where}: id must be a whole number")
            elif rid in seen_ids:
                report.errors.append(f"{where}: duplicate id")
            seen_ids.add(rid)
            if not text:
                report.errors.append(f"{where}: response_text is empty")

            sentiment = sentiment_raw.lower()
            topics = _parse_topics(topics_raw)
            if not sentiment and not topics:
                continue  # not labeled yet
            if not sentiment:
                report.errors.append(f"{where}: topics filled in but sentiment is empty")
            elif sentiment not in SENTIMENTS:
                report.errors.append(f"{where}: unknown sentiment '{sentiment_raw}' (use: {', '.join(sorted(SENTIMENTS))})")
            if not topics:
                report.errors.append(f"{where}: sentiment filled in but topics are empty")
            else:
                if unknown := [t for t in topics if t not in TOPICS]:
                    report.errors.append(f"{where}: unknown topic(s) {unknown} (see LABELING_GUIDE.md)")
                if len(topics) > 3:
                    report.errors.append(f"{where}: {len(topics)} topics; use at most 3")
                if len(set(topics)) != len(topics):
                    report.errors.append(f"{where}: a topic is listed twice")
                if "other" in topics and len(topics) > 1:
                    report.errors.append(f"{where}: 'other' is only for when no other topic fits")
            if sentiment in SENTIMENTS and topics and not any(
                e.startswith(where) for e in report.errors
            ):
                report.labeled += 1
    return report


def check_testset(directory: Path = TESTSET_DIR) -> list[FileReport]:
    manifest = json.loads((directory / "surveys.json").read_text(encoding="utf-8"))
    return [check_file(directory / survey["file"]) for survey in manifest["surveys"]]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check hand labels in the evaluation test set.")
    parser.add_argument("--require-complete", action="store_true", help="fail if any row is unlabeled")
    parser.add_argument("--dir", type=Path, default=TESTSET_DIR, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    reports = check_testset(args.dir)
    total_rows = sum(r.rows for r in reports)
    total_labeled = sum(r.labeled for r in reports)
    for r in reports:
        status = "OK" if not r.errors else f"{len(r.errors)} problem(s)"
        print(f"{r.name:20} {r.labeled:>3}/{r.rows} labeled  {status}")
        for error in r.errors:
            print(f"    - {error}")
    print(f"{'total':20} {total_labeled:>3}/{total_rows} labeled")

    if any(r.errors for r in reports):
        return 1
    if args.require_complete and total_labeled < total_rows:
        print("Not complete: some rows are still unlabeled.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
