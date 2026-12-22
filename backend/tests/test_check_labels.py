"""The label checker validates format only; it uses its own made-up rows, never the real test set."""

import csv
import json

import pytest

from evaluation.check_labels import check_file, check_testset, main

HEADER = ["id", "response_text", "sentiment", "topics", "notes"]


def write(tmp_path, rows, name="s.csv", header=HEADER, encoding="utf-8"):
    path = tmp_path / name
    with open(path, "w", newline="", encoding=encoding) as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    (tmp_path / "surveys.json").write_text(json.dumps({"surveys": [{"file": name}]}))
    return path


def test_unlabeled_rows_are_progress_not_errors(tmp_path):
    report = check_file(write(tmp_path, [[1, "Text, with comma", "", "", ""], [2, "More", "", "", ""]]))
    assert (report.rows, report.labeled, report.errors) == (2, 0, [])


def test_valid_labels_accepted_with_flexible_spacing_and_case(tmp_path):
    rows = [
        [1, "A", "Positive", "safety; LOCAL_ECONOMY", ""],
        [2, "B", "mixed", "housing", "hard one"],
        [3, "C", "", "", ""],
    ]
    report = check_file(write(tmp_path, rows))
    assert (report.labeled, report.unlabeled, report.errors) == (2, 1, [])


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ([1, "A", "happy", "safety", ""], "unknown sentiment"),
        ([1, "A", "positive", "parking", ""], "unknown topic"),
        ([1, "A", "positive", "safety; housing; environment; cost_and_budget", ""], "use at most 3"),
        ([1, "A", "positive", "safety; safety", ""], "listed twice"),
        ([1, "A", "positive", "other; safety", ""], "'other' is only"),
        ([1, "A", "positive", "", ""], "topics are empty"),
        ([1, "A", "", "safety", ""], "sentiment is empty"),
        (["x", "A", "", "", ""], "whole number"),
        ([1, "", "", "", ""], "response_text is empty"),
        ([1, "A", "positive", "safety", "", "extra"], "expected 5 columns"),
    ],
)
def test_format_errors_reported(tmp_path, row, message):
    report = check_file(write(tmp_path, [row]))
    assert any(message in e for e in report.errors), report.errors
    assert report.labeled == 0


def test_duplicate_ids(tmp_path):
    report = check_file(write(tmp_path, [[1, "A", "", "", ""], [1, "B", "", "", ""]]))
    assert any("duplicate id" in e for e in report.errors)


def test_wrong_header(tmp_path):
    report = check_file(write(tmp_path, [[1, "A", "", "", ""]], header=["id", "text", "label", "topics", "notes"]))
    assert "header must be exactly" in report.errors[0]


def test_excel_byte_order_mark_and_blank_lines_tolerated(tmp_path):
    path = write(tmp_path, [[1, "A", "neutral", "other", ""], ["", "", "", "", ""]], encoding="utf-8-sig")
    report = check_file(path)
    assert (report.rows, report.labeled, report.errors) == (1, 1, [])


def test_exit_codes(tmp_path, capsys):
    write(tmp_path, [[1, "A", "positive", "safety", ""], [2, "B", "", "", ""]])
    assert main(["--dir", str(tmp_path)]) == 0
    assert main(["--dir", str(tmp_path), "--require-complete"]) == 1
    write(tmp_path, [[1, "A", "positive", "parking", ""]])
    assert main(["--dir", str(tmp_path)]) == 1
    assert "1/2 labeled" in capsys.readouterr().out


def test_real_testset_is_well_formed():
    """The shipped CSVs parse cleanly: 4 files, 15 rows each (labels may be empty)."""
    reports = check_testset()
    assert [r.rows for r in reports] == [15, 15, 15, 15]
    assert all(not r.errors for r in reports), [r.errors for r in reports]
