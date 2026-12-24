"""Seed the public demo: a read-only official account and sample surveys with ready-made AI reports.

Run from backend/, after `alembic upgrade head`:
    python -m scripts.seed_demo --email demo@civicpulse.example

The demo password is prompted for when the account is first created. The script
uses the configured LLM provider (one AI call per survey) and is safe to run
again: existing accounts, surveys and reports are reused, so a re-run after a
failed AI call only retries the surveys that still have no report.

Response dates are spread over each survey's open period so the daily chart looks
like real participation. Surveys with `responses_after_report` get those responses
only after their report exists, so the demo also shows a stale-report warning.
"""

import argparse
import json
import random
import secrets
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from getpass import getpass
from pathlib import Path

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from llm.base import LLMProvider
from models import Response, Survey, User
from models.enums import AnalysisStatus, SurveyStatus, UserRole
from schemas.response import ResponseText
from schemas.survey import Description, PolicyContext, Title
from schemas.user import UserCreate
from security import hash_password
from services import users as user_service
from services.analysis import analyze_survey, latest_report

DATA_FILE = Path(__file__).resolve().parent.parent / "demo" / "demo_surveys.json"
CITIZEN_EMAIL = "demo-citizen-{:03d}@example.com"


class DemoSeedError(Exception):
    pass


# ---------------------------------------------------------------- data file


@dataclass(frozen=True)
class DemoSurvey:
    title: str
    description: str
    policy_context: str | None
    status: SurveyStatus
    opened_days_ago: int
    closed_days_ago: int | None
    responses: list[str]
    responses_after_report: list[str]


def load_demo_surveys(path: Path = DATA_FILE) -> list[DemoSurvey]:
    """Read the data file and apply the same length rules as the API."""
    surveys = []
    for raw in json.loads(path.read_text(encoding="utf-8"))["surveys"]:
        survey = DemoSurvey(
            title=TypeAdapter(Title).validate_python(raw["title"]),
            description=TypeAdapter(Description).validate_python(raw["description"]),
            policy_context=TypeAdapter(PolicyContext | None).validate_python(raw.get("policy_context")),
            status=SurveyStatus(raw["status"]),
            opened_days_ago=raw["opened_days_ago"],
            closed_days_ago=raw.get("closed_days_ago"),
            responses=[TypeAdapter(ResponseText).validate_python(t) for t in raw["responses"]],
            responses_after_report=[TypeAdapter(ResponseText).validate_python(t) for t in raw.get("responses_after_report", [])],
        )
        if survey.status is SurveyStatus.DRAFT or not survey.responses:
            raise DemoSeedError(f"{survey.title!r}: demo surveys must be open or closed and have responses")
        if (survey.status is SurveyStatus.CLOSED) != (survey.closed_days_ago is not None):
            raise DemoSeedError(f"{survey.title!r}: closed_days_ago must be set exactly when the survey is closed")
        if survey.closed_days_ago is not None and not 0 <= survey.closed_days_ago < survey.opened_days_ago:
            raise DemoSeedError(f"{survey.title!r}: must close after it opens")
        surveys.append(survey)
    texts = [t for s in surveys for t in s.responses + s.responses_after_report]
    if len(texts) != len(set(texts)):
        raise DemoSeedError("Duplicate response texts in the demo data")
    return surveys


def response_times(spec: DemoSurvey, now: datetime, seed: int) -> list[datetime]:
    """Deterministic, front-loaded submission times within the open period, oldest first.

    Most people respond soon after a survey opens, then it tails off.
    """
    start = now - timedelta(days=spec.opened_days_ago)
    end = now - timedelta(days=spec.closed_days_ago or 1)
    span = (end - start).total_seconds()
    rng = random.Random(seed)
    return sorted(start + timedelta(seconds=span * rng.random() ** 1.8) for _ in spec.responses)


# ---------------------------------------------------------------- seeding


@dataclass
class SeedResult:
    demo_user: User
    surveys: list[Survey]
    analysed: list[str]  # titles that got a new AI report in this run
    failed: list[str]  # titles whose AI call failed; run again to retry


def _demo_user(db: Session, email: str, name: str, prompt: Callable[[str], str]) -> User:
    user = user_service.get_user_by_email(db, email)
    if user is not None:
        if not (user.is_demo and user.role is UserRole.GOVERNMENT):
            raise DemoSeedError(f"{email} already exists and is not a demo government account; refusing to touch it")
        return user
    password = prompt("Demo password (shown publicly on the website): ")
    try:
        data = UserCreate(name=name, email=email, password=password)
    except ValidationError as exc:
        raise DemoSeedError("; ".join(f"{e['loc'][0]}: {e['msg']}" for e in exc.errors())) from exc
    return user_service.create_user(
        db, name=data.name, email=data.email, password=data.password, role=UserRole.GOVERNMENT, is_demo=True
    )


def _citizens(db: Session, count: int) -> list[User]:
    """Sample citizens nobody can log in as: one shared hash of a random, discarded password."""
    unusable = hash_password(secrets.token_urlsafe(32))
    citizens = []
    for i in range(1, count + 1):
        email = CITIZEN_EMAIL.format(i)
        user = user_service.get_user_by_email(db, email)
        if user is None:
            user = User(name=f"Demo citizen {i}", email=email, password_hash=unusable, role=UserRole.CITIZEN)
            db.add(user)
        citizens.append(user)
    db.commit()
    return citizens


def _survey(db: Session, spec: DemoSurvey, owner: User, citizens: list[User], now: datetime, seed: int) -> Survey:
    survey = db.scalar(select(Survey).where(Survey.title == spec.title, Survey.created_by == owner.id))
    if survey is not None:
        stored = list(db.scalars(select(Response.response_text).where(Response.survey_id == survey.id).order_by(Response.id)))
        expected = spec.responses + spec.responses_after_report
        if stored != expected[: len(stored)] or len(stored) < len(spec.responses):
            raise DemoSeedError(
                f"{spec.title!r} already exists with different responses. Delete the demo surveys before re-seeding "
                "changed data, so old reports are never shown next to new responses."
            )
        return survey

    survey = Survey(
        title=spec.title,
        description=spec.description,
        policy_context=spec.policy_context,
        status=spec.status,
        creator=owner,
        created_at=now - timedelta(days=spec.opened_days_ago),
    )
    db.add(survey)
    db.flush()
    for citizen, text, at in zip(citizens, spec.responses, response_times(spec, now, seed)):
        db.add(Response(survey_id=survey.id, citizen_id=citizen.id, response_text=text, submitted_at=at))
    db.commit()
    return survey


def _add_late_responses(db: Session, spec: DemoSurvey, survey: Survey, citizens: list[User]) -> None:
    """Responses submitted after the report, so the demo shows a stale-report warning."""
    count = db.scalar(select(func.count()).select_from(Response).where(Response.survey_id == survey.id))
    if count > len(spec.responses):
        return  # already added on an earlier run
    late_citizens = citizens[len(spec.responses):]
    for citizen, text in zip(late_citizens, spec.responses_after_report):
        db.add(Response(survey_id=survey.id, citizen_id=citizen.id, response_text=text))  # submitted now
    db.commit()


def seed_demo(
    db: Session,
    provider: LLMProvider,
    *,
    email: str,
    name: str = "Demo Official",
    surveys: Sequence[DemoSurvey] | None = None,
    prompt: Callable[[str], str] = getpass,
    now: datetime | None = None,
    log: Callable[[str], None] = print,
) -> SeedResult:
    now = now or datetime.now(UTC)
    specs = list(surveys) if surveys is not None else load_demo_surveys()
    owner = _demo_user(db, email.lower(), name, prompt)
    citizens = _citizens(db, max(len(s.responses) + len(s.responses_after_report) for s in specs))

    result = SeedResult(owner, [], [], [])
    for seed, spec in enumerate(specs):
        survey = _survey(db, spec, owner, citizens, now, seed)
        result.surveys.append(survey)
        if latest_report(db, survey.id) is None:
            log(f"Analysing {spec.title!r} ({len(spec.responses)} responses)...")
            # The seed is an admin action, so the officials' daily limit doesn't apply.
            outcome = analyze_survey(db, survey.id, owner, provider, daily_limit=None)
            last = outcome.rows[-1]
            if last.status is not AnalysisStatus.SUCCEEDED:
                log(f"  failed ({last.error_type.value}): {last.error}")
                result.failed.append(spec.title)
                continue
            result.analysed.append(spec.title)
        if spec.responses_after_report:
            _add_late_responses(db, spec, survey, citizens)
    return result


# ---------------------------------------------------------------- CLI


def main(
    argv: Sequence[str] | None = None,
    *,
    session_factory: Callable[[], Session] | None = None,
    provider: LLMProvider | None = None,
    prompt: Callable[[str], str] = getpass,
) -> int:
    parser = argparse.ArgumentParser(description="Seed the read-only demo account and sample surveys.")
    parser.add_argument("--email", required=True, help="email of the demo account (shown on the website)")
    parser.add_argument("--name", default="Demo Official")
    args = parser.parse_args(argv)

    if provider is None:
        from llm.factory import LLMConfigError, get_provider

        try:
            provider = get_provider()
        except LLMConfigError as exc:
            print(f"AI provider is not configured: {exc}", file=sys.stderr)
            return 1
    if session_factory is None:
        from database import SessionLocal

        session_factory = SessionLocal

    with session_factory() as db:
        try:
            result = seed_demo(db, provider, email=args.email, name=args.name, prompt=prompt)
        except DemoSeedError as exc:
            print(exc, file=sys.stderr)
            return 1
        # Read it while the session is open: closing it detaches the user, and its
        # attributes were expired by the last commit, so they can't be loaded later.
        demo_email = result.demo_user.email

    print(f"Demo account: {demo_email} (read-only)")
    print(f"Surveys: {len(result.surveys)}; new reports: {len(result.analysed)}")
    if result.failed:
        print(f"No report yet for {len(result.failed)} survey(s); run the script again to retry.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
