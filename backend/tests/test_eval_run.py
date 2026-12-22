"""Evaluation runner: seeding, running and scoring, against the test database.

A stand-in provider with a non-fake name plays the "real model" so no network is
used; the fake provider itself must always be refused.
"""

import csv
import json
from dataclasses import replace

import pytest
from sqlalchemy import func, select

from evaluation.metrics import Label
from evaluation.run_eval import (
    EVAL_OWNER_EMAIL,
    EvaluationAbortedError,
    SeededDataMismatchError,
    build_reports,
    format_report,
    run_evaluation,
    seed_testset,
    write_reports,
)
from evaluation.data import FakeProviderNotAllowedError
from evaluation.testset import EvalRow, EvalSurveySpec, LabelsNotReadyError, load_testset
from llm.base import LLMProviderError, LLMTimeoutError
from llm.providers.fake import FakeProvider, build_fake_report
from models import AnalysisReport, User
from models.enums import AnalysisErrorType, AnalysisPurpose, SurveyStatus, UserRole
from models.survey import Survey
from services.analysis import latest_report, runs_today


class StandInModel(FakeProvider):
    """Keyword reports, but under a non-fake name, as a real provider would be."""

    name = "stand-in"


def spec(key="parks", texts=("I support this, safer roads", "Against it, waste of money", "When does it start?")):
    labels = [Label("positive", frozenset({"safety"})), Label("negative", frozenset({"cost_and_budget"})),
              Label("neutral", frozenset({"other"}))]
    rows = [EvalRow(i, t, labels[(i - 1) % 3]) for i, t in enumerate(texts, start=1)]
    return EvalSurveySpec(key, f"Test survey {key}", "A proposal.", None, rows)


def eval_rows(db):
    return list(db.scalars(select(AnalysisReport).where(AnalysisReport.purpose == AnalysisPurpose.EVALUATION)))


# ---------------------------------------------------------------- loading


def test_real_testset_loads_complete():
    specs = load_testset()
    assert [len(s.rows) for s in specs] == [15, 15, 15]
    assert all(row.gold.sentiment and row.gold.topics for s in specs for row in s.rows)


def test_incomplete_labels_are_refused(tmp_path):
    (tmp_path / "surveys.json").write_text(json.dumps({"surveys": [{"file": "s.csv", "title": "T", "description": "D"}]}))
    with open(tmp_path / "s.csv", "w", newline="") as f:
        csv.writer(f).writerows([["id", "response_text", "sentiment", "topics", "notes"],
                                 [1, "A", "positive", "safety", ""], [2, "B", "", "", ""]])
    with pytest.raises(LabelsNotReadyError, match="1 unlabeled"):
        load_testset(tmp_path)


# ---------------------------------------------------------------- seeding


def test_seeding_is_idempotent(db):
    first = seed_testset(db, [spec("a"), spec("b")])
    users_before = db.scalar(select(func.count()).select_from(User))
    second = seed_testset(db, [spec("a"), spec("b")])

    assert [s.survey_id for s in first] == [s.survey_id for s in second]
    assert first[0].rows_by_response_id.keys() == second[0].rows_by_response_id.keys()
    assert db.scalar(select(func.count()).select_from(User)) == users_before
    survey = db.get(Survey, first[0].survey_id)
    assert survey.status is SurveyStatus.CLOSED
    assert survey.creator.email == EVAL_OWNER_EMAIL and survey.creator.role is UserRole.GOVERNMENT
    # Response ids follow CSV order, and every stored response maps back to its row.
    mapping = first[0].rows_by_response_id
    assert [mapping[rid].row_id for rid in sorted(mapping)] == [1, 2, 3]


def test_seeding_detects_changed_response_text(db):
    seed_testset(db, [spec()])
    changed = spec()
    changed = replace(changed, rows=[replace(changed.rows[0], text="Edited text"), *changed.rows[1:]])
    with pytest.raises(SeededDataMismatchError, match="no longer matches"):
        seed_testset(db, [changed])


# ---------------------------------------------------------------- running


def test_run_refuses_fake_provider(db):
    seeded = seed_testset(db, [spec()])
    with pytest.raises(FakeProviderNotAllowedError):
        run_evaluation(db, seeded, FakeProvider(), runs=1, log=lambda _: None)
    assert eval_rows(db) == []


def test_runs_are_stored_as_evaluation_and_hidden_from_officials(db):
    seeded = seed_testset(db, [spec("a"), spec("b")])
    sleeps = []
    run_evaluation(db, seeded, StandInModel(), runs=2, delay_seconds=3, sleep=sleeps.append, log=lambda _: None)

    rows = eval_rows(db)
    assert len(rows) == 4 and {r.provider for r in rows} == {"stand-in"}
    assert sleeps == [3, 3, 3]  # between calls, not before the first
    assert latest_report(db, seeded[0].survey_id) is None  # officials never see evaluation runs
    assert runs_today(db) == 0  # and they don't use up the daily limit


def test_provider_error_stops_the_run(db):
    seeded = seed_testset(db, [spec("a"), spec("b")])
    broken = StandInModel(outputs=[LLMProviderError("invalid API key")])
    with pytest.raises(EvaluationAbortedError, match="invalid API key"):
        run_evaluation(db, seeded, broken, runs=3, log=lambda _: None)
    assert len(eval_rows(db)) == 1


def test_timeout_is_retried_once_and_never_counts_against_the_model(db):
    seeded = seed_testset(db, [spec()])
    report_text = json.dumps(build_fake_report([(rid, row.text) for rid, row in seeded[0].rows_by_response_id.items()]))
    model = StandInModel(outputs=[LLMTimeoutError("gemini: 504 DEADLINE_EXCEEDED"), report_text])
    sleeps = []
    run_evaluation(db, seeded, model, runs=1, transient_delay_seconds=30, sleep=sleeps.append, log=lambda _: None)

    assert sleeps == [30]
    assert [r.error_type for r in eval_rows(db)] == [AnalysisErrorType.TRANSIENT, None]
    [report] = build_reports(db, seeded)
    assert (report.validity.valid, report.validity.invalid, report.validity.excluded_transient) == (1, 0, 1)
    assert report.validity.rate == 1.0
    assert report.usage.calls == 1  # the timed-out call's latency isn't the model's


def test_transient_retry_gives_up_after_the_limit(db):
    seeded = seed_testset(db, [spec("a"), spec("b")])
    timeouts = [LLMTimeoutError("timed out")] * 2
    model = StandInModel(outputs=[*timeouts, *timeouts])
    run_evaluation(db, seeded, model, runs=1, transient_retries=1, sleep=lambda _: None, log=lambda _: None)
    assert len(eval_rows(db)) == 4  # two tries per survey, then it moves on


# ---------------------------------------------------------------- scoring


def test_report_scores_current_runs_only(db, tmp_path):
    seeded = seed_testset(db, [spec()])
    run_evaluation(db, seeded, StandInModel(), runs=2, log=lambda _: None)
    run_evaluation(db, seeded, StandInModel(outputs=["not json", "still not json"]), runs=1, log=lambda _: None)
    # A run from an older prompt (different fingerprint) and a fake-provider run: both ignored.
    stale = eval_rows(db)[0]
    db.add(AnalysisReport(**{c.name: getattr(stale, c.name) for c in AnalysisReport.__table__.columns
                             if c.name not in ("id", "created_at")} | {"input_hash": "0" * 64}))
    run_fake = AnalysisReport(**{c.name: getattr(stale, c.name) for c in AnalysisReport.__table__.columns
                                 if c.name not in ("id", "created_at")} | {"provider": "fake"})
    db.add(run_fake)
    db.commit()

    [report] = build_reports(db, seeded)
    assert (report.provider, report.model) == ("stand-in", "fake-keyword-v1")
    assert report.stale_runs_ignored == 1
    assert (report.validity.valid, report.validity.invalid) == (2, 2)
    assert report.validity.rate == 0.5

    [survey] = report.surveys
    assert survey.successful_runs == 2
    # The keyword model is deterministic: perfectly consistent, whatever its accuracy.
    assert survey.consistency.sentiment_unanimous == 1.0
    assert survey.decision_signal.modal_share == 1.0
    assert survey.agreement.pairs == 6
    assert survey.agreement.sentiment_accuracy == 1.0  # texts were written to match the keywords

    text = format_report(report)
    assert "Schema validity" in text and "advisory" in text and "Cohen's kappa" in text
    paths = write_reports([report], tmp_path)
    assert sorted(p.name for p in paths) == ["stand-in__fake-keyword-v1.json", "stand-in__fake-keyword-v1.md"]
    assert json.loads(paths[1].read_text())["validity"]["rate"] == 0.5


def test_no_runs_no_reports(db):
    assert build_reports(db, seed_testset(db, [spec()])) == []
