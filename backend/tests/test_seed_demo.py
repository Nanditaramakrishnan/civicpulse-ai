"""The demo seed script: read-only account, sample surveys, ready-made reports, safe re-runs."""

import contextlib
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from evaluation.testset import load_testset
from llm.base import LLMProviderError
from llm.providers.fake import FakeProvider
from models import AnalysisReport, Response, Survey
from models.enums import SurveyStatus, UserRole
from scripts import seed_demo as seed_module
from scripts.seed_demo import DemoSeedError, DemoSurvey, load_demo_surveys, seed_demo
from services.analytics import survey_analytics
from tests.factories import DEFAULT_PASSWORD, make_user

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
EMAIL = "demo@civicpulse.example"


def spec(title="Bus hours", *, status=SurveyStatus.CLOSED, after=(), n=4, opened=20, closed=10):
    return DemoSurvey(
        title=title,
        description="A proposal.",
        policy_context=None,
        status=status,
        opened_days_ago=opened,
        closed_days_ago=closed if status is SurveyStatus.CLOSED else None,
        responses=[f"{title} view {i}" for i in range(n)],
        responses_after_report=list(after),
    )


SPECS = [spec("Bus hours"), spec("Rentals", status=SurveyStatus.OPEN, after=["late one", "late two"])]


def seed(db, provider=None, specs=SPECS, **kw):
    return seed_demo(db, provider or FakeProvider(), email=EMAIL, surveys=specs,
                     prompt=lambda _: DEFAULT_PASSWORD, now=NOW, log=lambda _: None, **kw)


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def test_real_demo_data_loads_and_is_separate_from_the_evaluation_set():
    surveys = load_demo_surveys()
    assert [len(s.responses) for s in surveys] == [33, 28, 30]
    assert [len(s.responses_after_report) for s in surveys] == [0, 0, 4]
    demo_texts = {t for s in surveys for t in s.responses + s.responses_after_report}
    eval_texts = {row.text for s in load_testset() for row in s.rows}
    assert demo_texts.isdisjoint(eval_texts)


def test_seed_creates_read_only_account_surveys_and_reports(db):
    provider = FakeProvider()
    result = seed(db, provider)

    assert result.demo_user.is_demo and result.demo_user.role is UserRole.GOVERNMENT
    assert [s.title for s in result.surveys] == ["Bus hours", "Rentals"]
    assert [s.status for s in result.surveys] == [SurveyStatus.CLOSED, SurveyStatus.OPEN]
    assert result.analysed == ["Bus hours", "Rentals"] and result.failed == []
    assert len(provider.calls) == 1 * 2  # one AI call per survey

    bus, rentals = (survey_analytics(db, s) for s in result.surveys)
    assert bus.freshness.is_current and bus.participation.responses == 4
    # Late responses arrive after the report, so the demo shows the stale warning.
    assert not rentals.freshness.is_current
    assert (rentals.freshness.analysed_responses, rentals.freshness.new_since) == (4, 2)


def test_responses_fall_inside_the_open_period(db):
    result = seed(db)
    bus = result.surveys[0]
    times = list(db.scalars(select(Response.submitted_at).where(Response.survey_id == bus.id).order_by(Response.id)))
    assert times == sorted(times)
    assert NOW - timedelta(days=20) <= times[0] and times[-1] <= NOW - timedelta(days=10)
    assert bus.created_at == NOW - timedelta(days=20)


def test_running_again_adds_nothing_and_calls_no_ai(db):
    seed(db)
    before = (count(db, Survey), count(db, Response), count(db, AnalysisReport))
    provider = FakeProvider()
    again = seed(db, provider)
    assert (count(db, Survey), count(db, Response), count(db, AnalysisReport)) == before
    assert provider.calls == [] and again.analysed == []


def test_failed_ai_call_is_retried_on_the_next_run_only_for_that_survey(db):
    class FailsFirst(FakeProvider):
        def generate(self, **kwargs):
            if not self.calls:
                self.calls.append(kwargs)
                raise LLMProviderError("provider down")
            return super().generate(**kwargs)

    first = seed(db, FailsFirst())
    assert first.failed == ["Bus hours"] and first.analysed == ["Rentals"]

    provider = FakeProvider()
    second = seed(db, provider)
    assert second.analysed == ["Bus hours"] and len(provider.calls) == 1


def test_late_responses_wait_until_the_report_exists(db):
    seed(db, FakeProvider(outputs=[LLMProviderError("down")] * 2), specs=[SPECS[1]])
    rentals = db.scalar(select(Survey).where(Survey.title == "Rentals"))
    assert db.scalar(select(func.count()).select_from(Response).where(Response.survey_id == rentals.id)) == 4


def test_refuses_to_turn_an_existing_real_account_into_the_demo(db):
    make_user(db, email=EMAIL, role=UserRole.GOVERNMENT)
    with pytest.raises(DemoSeedError, match="not a demo government account"):
        seed(db)


def test_refuses_changed_data_for_an_existing_survey(db):
    seed(db)
    changed = spec("Bus hours", n=5)
    with pytest.raises(DemoSeedError, match="different responses"):
        seed(db, specs=[changed])


def test_cli_exit_codes(db, monkeypatch):
    monkeypatch.setattr(seed_module, "load_demo_surveys", lambda: SPECS)
    run = dict(session_factory=lambda: contextlib.nullcontext(db), prompt=lambda _: DEFAULT_PASSWORD)
    assert seed_module.main(["--email", "other@civicpulse.example"], provider=FakeProvider(outputs=[LLMProviderError("x")] * 4), **run) == 1
    assert seed_module.main(["--email", "other@civicpulse.example"], provider=FakeProvider(), **run) == 0
    assert seed_module.main(["--email", "weak@civicpulse.example"], provider=FakeProvider(), session_factory=run["session_factory"],
                            prompt=lambda _: "short") == 1


def test_cli_prints_its_summary_after_the_session_is_closed(db, monkeypatch, capsys):
    # A real SessionLocal session is closed when the `with` block ends, which detaches
    # everything loaded through it. The summary must not read from those objects then.
    monkeypatch.setattr(seed_module, "load_demo_surveys", lambda: SPECS)

    @contextlib.contextmanager
    def closing_session():
        try:
            yield db
        finally:
            db.close()

    code = seed_module.main(
        ["--email", "closed@civicpulse.example"], provider=FakeProvider(), session_factory=closing_session, prompt=lambda _: DEFAULT_PASSWORD
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "Demo account: closed@civicpulse.example (read-only)" in out
    assert f"Surveys: {len(SPECS)}; new reports: {len(SPECS)}" in out
