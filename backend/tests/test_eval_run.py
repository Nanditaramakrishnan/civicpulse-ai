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
    _num,
    _pct,
    build_reports,
    format_comparison,
    format_report,
    run_evaluation,
    seed_testset,
    write_reports,
)
from evaluation.check_labels import check_testset
from evaluation.data import FakeProviderNotAllowedError
from evaluation.testset import EvalRow, EvalSurveySpec, LabelsNotReadyError, load_testset
from llm.base import LLMProviderError, LLMTimeoutError
from llm.retry import LLMTransientError, TransientRetry
from llm.providers.fake import FakeProvider, build_fake_report
from models import AnalysisReport, User
from models.enums import AnalysisErrorType, AnalysisPurpose, SurveyStatus, UserRole
from models.survey import Survey
from services.analysis import latest_report, runs_today


class StandInModel(FakeProvider):
    """Keyword reports, but under a non-fake name, as a real provider would be."""

    name = "stand-in"


def spec(key="parks", texts=("I support this, safer roads", "Against it, waste of money", "When does it start?"), split="dev"):
    labels = [Label("positive", frozenset({"safety"})), Label("negative", frozenset({"cost_and_budget"})),
              Label("neutral", frozenset({"other"}))]
    rows = [EvalRow(i, t, labels[(i - 1) % 3]) for i, t in enumerate(texts, start=1)]
    return EvalSurveySpec(key, f"Test survey {key}", "A proposal.", None, rows, split)


def eval_rows(db):
    # Ordered: without ORDER BY, PostgreSQL may return rows in any order.
    query = select(AnalysisReport).where(AnalysisReport.purpose == AnalysisPurpose.EVALUATION).order_by(AnalysisReport.id)
    return list(db.scalars(query))


# ---------------------------------------------------------------- loading


def test_real_testset_loads_only_when_fully_labeled():
    reports = check_testset()
    if any(r.unlabeled for r in reports):
        with pytest.raises(LabelsNotReadyError):  # e.g. a new held-out survey not labeled yet
            load_testset()
        return
    specs = load_testset()
    assert [len(s.rows) for s in specs] == [15, 15, 15, 15]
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
    dev = report.splits["dev"]
    assert (dev.validity.valid, dev.validity.invalid, dev.validity.excluded_transient) == (1, 0, 1)
    assert dev.validity.rate == 1.0
    assert dev.usage.calls == 1  # the timed-out call's latency isn't the model's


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
    assert (report.provider, report.model, report.prompt_version) == ("stand-in", "fake-keyword-v1", "v1")
    assert report.stale_runs_ignored == 1
    dev = report.splits["dev"]
    assert (dev.validity.valid, dev.validity.invalid) == (2, 2)
    assert dev.validity.rate == 0.5

    [survey] = dev.surveys
    assert survey.successful_runs == 2
    # The keyword model is deterministic: perfectly consistent, whatever its accuracy.
    assert survey.consistency.sentiment_unanimous == 1.0
    assert survey.decision_signal.modal_share == 1.0
    assert survey.agreement.pairs == 6
    assert survey.agreement.sentiment_accuracy == 1.0  # texts were written to match the keywords

    text = format_report(report)
    assert "Schema validity" in text and "advisory" in text and "Cohen's kappa" in text
    paths = write_reports([report], tmp_path)
    assert sorted(p.name for p in paths) == [
        "comparison.md", "stand-in__fake-keyword-v1__v1.json", "stand-in__fake-keyword-v1__v1.md"
    ]
    assert json.loads(paths[1].read_text())["splits"]["dev"]["validity"]["rate"] == 0.5


def test_no_runs_no_reports(db):
    assert build_reports(db, seed_testset(db, [spec()])) == []


def test_prompt_versions_are_reported_separately_and_heldout_never_mixed_with_dev(db):
    seeded = seed_testset(db, [spec("a"), spec("b", split="heldout")])
    quiet = dict(log=lambda _: None)
    run_evaluation(db, seeded, StandInModel(), runs=2, prompt_version="v1", **quiet)
    run_evaluation(db, seeded[1:], StandInModel(), runs=1, prompt_version="v2", **quiet)

    assert sorted(r.prompt_version for r in eval_rows(db)) == ["v1"] * 4 + ["v2"]
    v1, v2 = build_reports(db, seeded)
    assert (v1.prompt_version, v2.prompt_version) == ("v1", "v2")
    assert sorted(v1.splits) == ["dev", "heldout"] and list(v2.splits) == ["heldout"]
    assert [s.key for s in v1.splits["dev"].surveys] == ["a"]
    assert [s.key for s in v1.splits["heldout"].surveys] == ["b"]
    assert v1.splits["heldout"].agreement.pairs == 6  # 2 runs x 3 responses; dev rows not included

    dev_table, heldout_table = format_comparison([v1, v2]).split("## Held-out")
    assert "| v2 |" in heldout_table and "| v2 |" not in dev_table


def test_v2_prompt_is_actually_sent_and_fingerprinted(db):
    from llm.prompt import SYSTEM_PROMPTS

    seeded = seed_testset(db, [spec()])
    model = StandInModel()
    run_evaluation(db, seeded, model, runs=1, prompt_version="v2", log=lambda _: None)
    run_evaluation(db, seeded, model, runs=1, prompt_version="v1", log=lambda _: None)
    assert [c["system"] for c in model.calls] == [SYSTEM_PROMPTS["v2"], SYSTEM_PROMPTS["v1"]]
    v2_row, v1_row = sorted(eval_rows(db), key=lambda r: r.id)
    assert (v2_row.prompt_version, v1_row.prompt_version) == ("v2", "v1")
    assert v2_row.input_hash != v1_row.input_hash


def test_unknown_prompt_version_is_refused(db):
    seeded = seed_testset(db, [spec()])
    with pytest.raises(ValueError, match="Unknown prompt version"):
        run_evaluation(db, seeded, StandInModel(), runs=1, prompt_version="v9", log=lambda _: None)


def test_stops_when_the_provider_stays_unavailable(db):
    seeded = seed_testset(db, [spec("a"), spec("b"), spec("c"), spec("d")])
    quota = LLMTransientError("gemini: provider busy (HTTP 429): quota exceeded", [TransientRetry(429, "quota", 0)])
    model = StandInModel(outputs=[quota] * 20)
    with pytest.raises(EvaluationAbortedError, match="3 surveys in a row"):
        run_evaluation(db, seeded, model, runs=3, sleep=lambda _: None, log=lambda _: None)
    assert len(model.calls) == 6  # 3 surveys x (call + one retry), then it stops


def test_unavailable_streak_resets_after_a_success(db):
    seeded = seed_testset(db, [spec("a"), spec("b"), spec("c")])
    busy = LLMTransientError("busy", [TransientRetry(503, "busy", 0)])
    texts = {s.survey_id: [(rid, row.text) for rid, row in s.rows_by_response_id.items()] for s in seeded}
    # each round: a busy twice, b busy twice (2 unavailable in a row), then c succeeds and resets the streak
    ok_c = json.dumps(build_fake_report(texts[seeded[2].survey_id]))
    model = StandInModel(outputs=[busy, busy, busy, busy, ok_c, busy, busy, busy, busy, ok_c])
    run_evaluation(db, seeded, model, runs=2, sleep=lambda _: None, log=lambda _: None)
    assert len(model.calls) == 10  # never 3 unavailable surveys in a row, so it never stops


def test_top_up_only_makes_the_missing_runs(db):
    seeded = seed_testset(db, [spec("a"), spec("b")])
    quiet = dict(sleep=lambda _: None, log=lambda _: None)
    run_evaluation(db, seeded[:1], StandInModel(), runs=1, **quiet)  # "a" already has 1 successful run
    run_evaluation(db, seeded, StandInModel(), runs=1, prompt_version="v2", **quiet)  # other prompt: doesn't count

    model = StandInModel()
    run_evaluation(db, seeded, model, runs=3, top_up=True, **quiet)
    assert len(model.calls) == 2 + 3  # a needs 2 more, b needs 3
    model = StandInModel()
    run_evaluation(db, seeded, model, runs=3, top_up=True, **quiet)
    assert model.calls == []  # already complete


def test_report_numbers_round_half_up_like_the_evaluation_page():
    # 99 of 120 is exactly 82.5%; the website shows 83%, so the reports must too.
    assert _pct(99 / 120) == "83%"
    assert _pct(0.814) == "81%"
    assert _pct(None) == "n/a"
    assert _num(0.125) == "0.13"
    assert _num(0.745) == "0.74"  # stored as 0.74499..., so it rounds down in JavaScript too
    assert _num(108.17, 1) == "108.2"
    assert _num(-0.125) == "-0.13"
