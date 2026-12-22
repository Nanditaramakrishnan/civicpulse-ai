"""Phase E: run the model repeatedly on the hand-labeled test set and score it.

Run from backend/ (uses the dev database and LLM_PROVIDER/LLM_MODEL from backend/.env):
    python -m evaluation.run_eval seed              # store the test set in the dev DB (idempotent)
    python -m evaluation.run_eval run --runs 3      # seed, N runs per survey, then report
    python -m evaluation.run_eval report            # score the stored runs again (no model calls)

The test set lives in the database as ordinary closed surveys owned by a
dedicated evaluation account, so runs go through exactly the same code path
officials use (analyze_survey), only with purpose=evaluation. Model output is
matched back to the CSV rows by response text, and only runs whose input
fingerprint matches the current test set are scored.
"""

import argparse
import json
import re
import secrets
import sys
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from functools import cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from evaluation.data import SchemaValidity, ensure_real_provider, evaluation_runs, schema_validity
from evaluation.metrics import (
    Agreement,
    Consistency,
    Disagreement,
    Label,
    RunLabels,
    Stability,
    Usage,
    agreement,
    consistency,
    sentiment_disagreements,
    stability,
    usage,
)
from evaluation.testset import EvalRow, EvalSurveySpec, load_testset
from llm.base import LLMProvider
from models import AnalysisReport, Response, Survey, User
from models.enums import AnalysisErrorType, AnalysisPurpose, AnalysisStatus, SurveyStatus, UserRole
from security import hash_password
from services.analysis import analyze_survey, prepare_survey_analysis

EVAL_OWNER_EMAIL = "eval-owner@example.com"
EVAL_CITIZEN_EMAIL = "eval-citizen-{:03d}@example.com"
RESULTS_DIR = Path(__file__).resolve().parent / "results"
# Errors where the model never answered; their latency says nothing about the model.
NO_ANSWER = {AnalysisErrorType.TRANSIENT, AnalysisErrorType.PROVIDER_ERROR}


class SeededDataMismatchError(RuntimeError):
    pass


class EvaluationAbortedError(RuntimeError):
    pass


# ---------------------------------------------------------------- seeding


@dataclass(frozen=True)
class SeededSurvey:
    spec: EvalSurveySpec
    survey_id: int
    rows_by_response_id: dict[int, EvalRow]


def _get_or_create_user(db: Session, email: str, name: str, role: UserRole, password_hash: Callable[[], str]) -> User:
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(name=name, email=email, password_hash=password_hash(), role=role)
        db.add(user)
        db.flush()
    elif user.role is not role:
        raise SeededDataMismatchError(f"{email} already exists but is a {user.role.value} account")
    return user


def seed_testset(db: Session, specs: list[EvalSurveySpec]) -> list[SeededSurvey]:
    """Store each test survey once (closed, owned by the evaluation account); reuse it after."""

    @cache
    def unusable_password_hash() -> str:
        # A random password that is never shown or stored: nobody can log in as these accounts.
        return hash_password(secrets.token_urlsafe(32))

    owner = _get_or_create_user(db, EVAL_OWNER_EMAIL, "Evaluation owner", UserRole.GOVERNMENT, unusable_password_hash)
    citizens = [
        _get_or_create_user(
            db, EVAL_CITIZEN_EMAIL.format(i), f"Evaluation citizen {i}", UserRole.CITIZEN, unusable_password_hash
        )
        for i in range(1, max(len(s.rows) for s in specs) + 1)
    ]

    seeded = []
    for spec in specs:
        survey = db.scalar(select(Survey).where(Survey.created_by == owner.id, Survey.title == spec.title))
        if survey is None:
            survey = Survey(
                title=spec.title,
                description=spec.description,
                policy_context=spec.policy_context,
                status=SurveyStatus.CLOSED,  # no one can add responses to a test survey
                created_by=owner.id,
            )
            db.add(survey)
            db.flush()
            for row, citizen in zip(spec.rows, citizens):  # CSV order -> ascending response ids
                db.add(Response(survey_id=survey.id, citizen_id=citizen.id, response_text=row.text))
                db.flush()
        elif (survey.description, survey.policy_context) != (spec.description, spec.policy_context):
            raise SeededDataMismatchError(f"Stored survey '{spec.title}' no longer matches surveys.json")

        responses = db.scalars(select(Response).where(Response.survey_id == survey.id)).all()
        by_text = {row.text: row for row in spec.rows}
        if sorted(r.response_text for r in responses) != sorted(by_text):
            raise SeededDataMismatchError(
                f"Stored survey '{spec.title}' no longer matches {spec.key}.csv; "
                "response texts must not change once runs exist"
            )
        seeded.append(SeededSurvey(spec, survey.id, {r.id: by_text[r.response_text] for r in responses}))
    db.commit()
    return seeded


# ---------------------------------------------------------------- running


def run_evaluation(
    db: Session,
    seeded: list[SeededSurvey],
    provider: LLMProvider,
    *,
    runs: int,
    delay_seconds: float = 0.0,
    transient_retries: int = 1,
    transient_delay_seconds: float = 30.0,
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = print,
) -> None:
    """Analyse every test survey `runs` times. Every attempt is stored (purpose=evaluation).

    A call that ends transient (server busy through all its retries, or timed out)
    is tried again after a pause, up to `transient_retries` times, so a slow
    moment on the provider doesn't leave a run missing. The failed call stays
    recorded as transient, which never counts against the model. Officials'
    requests don't do this: they get a "try again later" answer instead.
    """
    ensure_real_provider(provider)
    calls = 0
    for n in range(1, runs + 1):
        for s in seeded:
            for attempt in range(transient_retries + 1):
                if attempt:
                    sleep(transient_delay_seconds)
                elif calls and delay_seconds:
                    sleep(delay_seconds)  # stay under free-tier per-minute limits
                outcome = analyze_survey(db, s.survey_id, None, provider, purpose=AnalysisPurpose.EVALUATION)
                calls += 1
                for row in outcome.rows:
                    result = row.status.value if row.error_type is None else f"failed ({row.error_type.value})"
                    busy = f", {len(row.transient_retries)} busy retries" if row.transient_retries else ""
                    log(f"run {n}/{runs}  {s.spec.key:15} {result:28} {row.latency_ms / 1000:6.1f}s{busy}")
                last = outcome.rows[-1]
                if last.error_type is AnalysisErrorType.PROVIDER_ERROR:
                    # Auth or quota problems: every further call would fail the same way.
                    raise EvaluationAbortedError(f"Provider error, stopping: {last.error}")
                if last.error_type is not AnalysisErrorType.TRANSIENT:
                    break
                if attempt < transient_retries:
                    log(f"           {s.spec.key:15} busy or timed out; trying again in {transient_delay_seconds:.0f}s")


# ---------------------------------------------------------------- scoring


@dataclass
class SurveyEvaluation:
    key: str
    title: str
    responses: int
    validity: SchemaValidity
    successful_runs: int
    agreement: Agreement | None
    consistency: Consistency
    decision_signal: Stability | None
    overall_sentiment: Stability | None
    confidence: Stability | None
    disagreements: list[Disagreement]
    usage: Usage


@dataclass
class EvaluationReport:
    provider: str
    model: str
    validity: SchemaValidity
    agreement: Agreement | None
    consistency: Consistency
    usage: Usage
    surveys: list[SurveyEvaluation] = field(default_factory=list)
    stale_runs_ignored: int = 0


def _run_labels(report: dict, rows_by_response_id: dict[int, EvalRow]) -> RunLabels:
    labels = {
        rows_by_response_id[l["response_id"]].row_id: Label(l["sentiment"], frozenset(l["topics"]))
        for l in report["response_labels"]
    }
    return RunLabels(labels, report["decision_signal"], report["overall_sentiment"], report["confidence"])


def _usage(runs: list[AnalysisReport]) -> Usage:
    answered = [r for r in runs if r.error_type not in NO_ANSWER]
    return usage(
        [r.latency_ms for r in answered],
        [r.input_tokens for r in answered],
        [r.output_tokens for r in answered],
    )


def build_reports(db: Session, seeded: list[SeededSurvey]) -> list[EvaluationReport]:
    """One report per (provider, model) found among the stored evaluation runs."""
    grouped: dict[tuple[str, str], dict[int, list[AnalysisReport]]] = defaultdict(lambda: defaultdict(list))
    stale = 0
    for s in seeded:
        current_hash = prepare_survey_analysis(db, db.get(Survey, s.survey_id)).input_hash
        for run in evaluation_runs(db, survey_id=s.survey_id):  # never includes the fake provider
            if run.input_hash != current_hash:
                stale += 1  # different prompt, schema or test set: not comparable
                continue
            grouped[(run.provider, run.model)][s.survey_id].append(run)

    reports = []
    for (provider, model), by_survey in sorted(grouped.items()):
        all_runs: list[AnalysisReport] = []
        all_pairs: list[tuple[Label, Label]] = []
        all_rows: dict[tuple[str, int], list[Label]] = {}
        surveys = []
        for s in seeded:
            runs = by_survey.get(s.survey_id, [])
            if not runs:
                continue
            all_runs += runs
            gold = {row.row_id: row.gold for row in s.spec.rows}
            labeled = [
                _run_labels(r.report, s.rows_by_response_id) for r in runs if r.status is AnalysisStatus.SUCCEEDED
            ]
            pairs = [(gold[i], run.labels[i]) for run in labeled for i in gold]
            per_row = {i: [run.labels[i] for run in labeled] for i in gold}
            all_pairs += pairs
            all_rows |= {(s.spec.key, i): labels for i, labels in per_row.items()}
            surveys.append(
                SurveyEvaluation(
                    key=s.spec.key,
                    title=s.spec.title,
                    responses=len(gold),
                    validity=schema_validity(runs),
                    successful_runs=len(labeled),
                    agreement=agreement(pairs) if pairs else None,
                    consistency=consistency(per_row),
                    decision_signal=stability([r.decision_signal for r in labeled]),
                    overall_sentiment=stability([r.overall_sentiment for r in labeled]),
                    confidence=stability([r.confidence for r in labeled]),
                    disagreements=sentiment_disagreements(gold, labeled),
                    usage=_usage(runs),
                )
            )
        reports.append(
            EvaluationReport(
                provider=provider,
                model=model,
                validity=schema_validity(all_runs),
                agreement=agreement(all_pairs) if all_pairs else None,
                consistency=consistency(all_rows),
                usage=_usage(all_runs),
                surveys=surveys,
                stale_runs_ignored=stale,
            )
        )
    return reports


# ---------------------------------------------------------------- output


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.0%}"


def _num(x: float | None, digits: int = 2) -> str:
    return "n/a" if x is None else f"{x:.{digits}f}"


def _stability(s: Stability | None) -> str:
    if s is None:
        return "n/a"
    values = ", ".join(f"{k} x{v}" for k, v in s.counts.items())
    return f"{_pct(s.modal_share)} same ({values})"


def format_report(r: EvaluationReport) -> str:
    v = r.validity
    lines = [
        f"# Evaluation: {r.provider} / {r.model}",
        "",
        "## Schema validity",
        f"- Valid reports: {v.valid} of {v.valid + v.invalid} model answers ({_pct(v.rate)})",
        f"- Refusals: {v.refusals}",
        f"- Not counted (model never answered): {v.excluded_transient} busy-server failures, "
        f"{v.excluded_provider_error} provider errors; {v.transient_retries} busy-server retries in total",
    ]
    if r.stale_runs_ignored:
        lines.append(f"- Ignored {r.stale_runs_ignored} older run(s) made with a different prompt, schema or test set")

    a = r.agreement
    lines += ["", "## Agreement with hand labels (all surveys, every run)"]
    if a is None:
        lines.append("No successful runs yet.")
    else:
        lines += [
            f"- Sentiment: accuracy {_pct(a.sentiment_accuracy)}, Cohen's kappa {_num(a.sentiment_kappa)} "
            f"({a.pairs} response labels)",
            f"- Topics: micro-F1 {_num(a.topic_micro_f1)}, macro-F1 {_num(a.topic_macro_f1)}, "
            f"exact set match {_pct(a.topic_exact_match)}, mean overlap (Jaccard) {_num(a.topic_mean_jaccard)}",
            "",
            "Sentiment confusion (rows = hand label, columns = model):",
            "",
        ]
        classes = sorted({c for g, preds in a.confusion.items() for c in (g, *preds)})
        lines.append("| hand \\ model | " + " | ".join(classes) + " |")
        lines.append("|---" * (len(classes) + 1) + "|")
        for g in classes:
            lines.append(f"| {g} | " + " | ".join(str(a.confusion.get(g, {}).get(c, 0)) for c in classes) + " |")
        lines += ["", "| topic | precision | recall | F1 | hand-labeled | model-labeled |", "|---|---|---|---|---|---|"]
        for topic, t in a.per_topic.items():
            lines.append(
                f"| {topic} | {_num(t.precision)} | {_num(t.recall)} | {_num(t.f1)} | {t.support} | {t.predicted} |"
            )

    c = r.consistency
    lines += [
        "",
        "## Consistency across repeated runs (same input)",
        f"- Sentiment identical in every run: {_pct(c.sentiment_unanimous)} of responses "
        f"(pairwise agreement {_pct(c.sentiment_pairwise)})",
        f"- Topic set identical in every run: {_pct(c.topics_unanimous)} "
        f"(pairwise overlap {_num(c.topics_pairwise_jaccard)})",
        "",
        "## Per survey",
        "",
        "| survey | ok runs | valid | sentiment acc. | kappa | topic micro-F1 | sentiment stable | "
        "decision_signal (advisory) | overall_sentiment | confidence |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in r.surveys:
        sa = s.agreement
        lines.append(
            f"| {s.key} | {s.successful_runs} | {_pct(s.validity.rate)} | {_pct(sa and sa.sentiment_accuracy)} | "
            f"{_num(sa and sa.sentiment_kappa)} | {_num(sa and sa.topic_micro_f1)} | "
            f"{_pct(s.consistency.sentiment_unanimous)} | {_stability(s.decision_signal)} | "
            f"{_stability(s.overall_sentiment)} | {_stability(s.confidence)} |"
        )

    lines += ["", "## Responses where the model's usual sentiment differs from the hand label", ""]
    found = [(s.key, d) for s in r.surveys for d in s.disagreements]
    if not found:
        lines.append("None.")
    for key, d in found:
        votes = ", ".join(f"{k} x{n}" for k, n in d.predicted.items())
        lines.append(f"- {key} #{d.row_id}: hand label {d.gold}; model {votes}")
    unstable = [f"{s.key} #{i}" for s in r.surveys for i in s.consistency.unstable_rows]
    lines.append("")
    lines.append(f"Sentiment changed between runs for: {', '.join(unstable) if unstable else 'none'}")

    u = r.usage
    lines += [
        "",
        "## Speed and tokens (model answers only)",
        f"- {u.calls} calls; latency median {_num(u.latency_ms_median and u.latency_ms_median / 1000, 1)}s, "
        f"max {_num(u.latency_ms_max and u.latency_ms_max / 1000, 1)}s",
        f"- Tokens per call: {_num(u.input_tokens_mean, 0)} in, {_num(u.output_tokens_mean, 0)} out; "
        f"{u.total_tokens} total",
        "",
    ]
    return "\n".join(lines)


def _report_json(r: EvaluationReport) -> dict:
    data = asdict(r)
    data["validity"]["rate"] = r.validity.rate
    for s_data, s in zip(data["surveys"], r.surveys):
        s_data["validity"]["rate"] = s.validity.rate
    return data


def write_reports(reports: list[EvaluationReport], directory: Path = RESULTS_DIR) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for r in reports:
        stem = "__".join(re.sub(r"[^A-Za-z0-9.-]+", "_", part) for part in (r.provider, r.model))
        md, js = directory / f"{stem}.md", directory / f"{stem}.json"
        md.write_text(format_report(r), encoding="utf-8")
        js.write_text(json.dumps(_report_json(r), indent=2, default=str) + "\n", encoding="utf-8")
        written += [md, js]
    return written


# ---------------------------------------------------------------- command line


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate the AI analysis on the hand-labeled test set.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("seed", help="store the test set in the database (safe to repeat)")
    run_p = sub.add_parser("run", help="seed, analyse each test survey N times, then report")
    run_p.add_argument("--runs", type=int, default=3, help="runs per survey (default 3; 2+ to measure consistency)")
    run_p.add_argument("--delay", type=float, default=5.0, help="seconds between calls (default 5)")
    sub.add_parser("report", help="score the stored runs (no model calls)")
    args = parser.parse_args(argv)
    if args.command == "run" and args.runs < 1:
        parser.error("--runs must be at least 1")

    from database import SessionLocal  # imported late so tests can import this module freely
    from llm.factory import get_provider

    specs = load_testset()  # raises LabelsNotReadyError
    aborted = False
    with SessionLocal() as db:
        if args.command == "run":
            provider = get_provider()
            ensure_real_provider(provider)  # check before writing anything
            seeded = seed_testset(db, specs)
            print(f"Evaluating {provider.name} / {provider.model}: {args.runs} run(s) x {len(seeded)} surveys")
            try:
                run_evaluation(db, seeded, provider, runs=args.runs, delay_seconds=args.delay)
            except EvaluationAbortedError as exc:
                print(exc, file=sys.stderr)
                aborted = True  # still report what was stored, but exit non-zero
        else:
            seeded = seed_testset(db, specs)
            if args.command == "seed":
                for s in seeded:
                    print(f"{s.spec.key:15} survey id {s.survey_id}, {len(s.rows_by_response_id)} responses")
                return 0

        reports = build_reports(db, seeded)
    if not reports:
        print("No evaluation runs from a real model yet. Try: python -m evaluation.run_eval run")
        return 1
    for r in reports:
        print(format_report(r))
    for path in write_reports(reports):
        print(f"Wrote {path.relative_to(Path.cwd()) if path.is_relative_to(Path.cwd()) else path}")
    return 1 if aborted else 0


if __name__ == "__main__":
    sys.exit(main())
