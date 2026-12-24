"""Daily reset of the public demo to its seeded state."""

import contextlib
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text, update

from database import engine
from llm.base import LLMProviderError
from llm.providers.fake import FakeProvider
from models import AnalysisReport, Response, Survey, SurveyDecision, User
from models.enums import AnalysisPurpose, DecisionOutcome, SurveyStatus, UserRole
from services.analysis import analyze_survey, latest_report
from services.demo_cleanup import _LOCK_KEY, CleanupResult, DailyDemoReset, reset_demo
from tests.factories import make_user

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
YESTERDAY = NOW - timedelta(days=1)


def _user(db, email, *, role=UserRole.CITIZEN, is_guest=False, created_at=YESTERDAY):
    # These users never log in, so skip the (deliberately slow) bcrypt hash.
    user = User(name="U", email=email, password_hash="x", role=role, is_guest=is_guest, created_at=created_at)
    db.add(user)
    db.flush()
    return user


def _answer(db, survey, citizen, text, at=YESTERDAY):
    response = Response(survey_id=survey.id, citizen_id=citizen.id, response_text=text, submitted_at=at)
    db.add(response)
    db.commit()
    return response


def _analyse(db, survey, owner, at, provider=None, purpose=AnalysisPurpose.API):
    row = analyze_survey(db, survey.id, owner, provider or FakeProvider(), daily_limit=None, purpose=purpose).rows[-1]
    db.execute(update(AnalysisReport).where(AnalysisReport.id == row.id).values(created_at=at))
    db.commit()
    return row


def _decide(db, survey, owner, at):
    decision = SurveyDecision(survey_id=survey.id, decided_by=owner.id, outcome=DecisionOutcome.REJECT, reason="No.", decided_at=at)
    db.add(decision)
    db.commit()
    return decision


@pytest.fixture
def world(db):
    """A demo survey after a day of visitors, plus a real official's survey for contrast."""
    demo = make_user(db, email="demo@civicpulse.example", role=UserRole.GOVERNMENT, is_demo=True)
    survey = Survey(title="Rentals", description="Limit rentals.", status=SurveyStatus.OPEN, creator=demo)
    db.add(survey)
    db.flush()
    # The seed: sample citizens, the first report, then late sample answers.
    sample = [_user(db, f"citizen-{i}@demo.civicpulse.example") for i in range(3)]
    for c in sample[:2]:
        _answer(db, survey, c, "Sample answer.", YESTERDAY - timedelta(hours=6))
    seeded = _analyse(db, survey, demo, YESTERDAY - timedelta(hours=5))
    _answer(db, survey, sample[2], "Late sample answer.", YESTERDAY - timedelta(hours=4))

    # Yesterday's visitors.
    old_guest = _user(db, "guest-old@guest.civicpulse.example", is_guest=True)
    _answer(db, survey, old_guest, "Visitor answer.")
    idle_guest = _user(db, "guest-idle@guest.civicpulse.example", is_guest=True)  # never answered
    _analyse(db, survey, demo, YESTERDAY + timedelta(minutes=1), FakeProvider(outputs=[LLMProviderError("x")]))
    _analyse(db, survey, demo, YESTERDAY + timedelta(minutes=5))
    _decide(db, survey, demo, YESTERDAY + timedelta(minutes=6))
    eval_row = _analyse(db, survey, demo, YESTERDAY + timedelta(minutes=7), purpose=AnalysisPurpose.EVALUATION)

    # Today's visitors (after midnight UTC).
    new_guest = _user(db, "guest-new@guest.civicpulse.example", is_guest=True, created_at=NOW - timedelta(hours=1))
    _answer(db, survey, new_guest, "Today's visitor answer.", NOW - timedelta(hours=1))
    todays_report = _analyse(db, survey, demo, NOW - timedelta(minutes=30))
    todays_decision = _decide(db, survey, demo, NOW - timedelta(minutes=20))

    # A real official's survey, with later reports and a decision from yesterday.
    official = _user(db, "official@city.gov", role=UserRole.GOVERNMENT)
    real = Survey(title="Real", description="Real survey.", status=SurveyStatus.OPEN, creator=official)
    db.add(real)
    db.flush()
    _answer(db, real, _user(db, "resident@example.com"), "Real answer.", YESTERDAY - timedelta(hours=6))
    real_reports = [_analyse(db, real, official, YESTERDAY - timedelta(hours=5))]
    # A new answer, so the second analysis is a new report rather than a reused one.
    _answer(db, real, _user(db, "resident-2@example.com"), "Another real answer.", YESTERDAY - timedelta(hours=2))
    real_reports.append(_analyse(db, real, official, YESTERDAY - timedelta(hours=1)))
    real_decision = _decide(db, real, official, YESTERDAY)
    return dict(
        survey=survey, sample=sample, seeded=seeded, old_guest=old_guest, idle_guest=idle_guest, eval_row=eval_row,
        new_guest=new_guest, todays_report=todays_report, todays_decision=todays_decision,
        real=real, real_reports=real_reports, real_decision=real_decision,
    )


def _ids(db, column, *where):
    return set(db.scalars(select(column).where(*where)))


def test_cleanup_restores_the_seeded_state_and_keeps_today(db, world):
    result = reset_demo(db, NOW)
    assert result == CleanupResult(guests=2, responses=1, decisions=1, reports=2)

    db.expire_all()
    survey = world["survey"]
    texts = sorted(db.scalars(select(Response.response_text).where(Response.survey_id == survey.id)))
    assert texts == ["Late sample answer.", "Sample answer.", "Sample answer.", "Today's visitor answer."]
    assert _ids(db, User.id, User.is_guest) == {world["new_guest"].id}
    assert all(db.get(User, c.id) for c in world["sample"])
    assert _ids(db, AnalysisReport.id, AnalysisReport.survey_id == survey.id) == {
        world["seeded"].id,
        world["eval_row"].id,  # evaluation runs are never demo activity
        world["todays_report"].id,
    }
    assert _ids(db, SurveyDecision.id, SurveyDecision.survey_id == survey.id) == {world["todays_decision"].id}


def test_real_surveys_are_never_touched(db, world):
    assert len({r.id for r in world["real_reports"]}) == 2  # the setup really has a later report to protect
    reset_demo(db, NOW)
    db.expire_all()
    real = world["real"]
    assert _ids(db, AnalysisReport.id, AnalysisReport.survey_id == real.id) == {r.id for r in world["real_reports"]}
    assert _ids(db, SurveyDecision.id, SurveyDecision.survey_id == real.id) == {world["real_decision"].id}
    assert db.scalar(select(Response.id).where(Response.survey_id == real.id)) is not None


def test_after_a_quiet_day_the_seeded_report_is_the_latest_again(db, world):
    reset_demo(db, NOW + timedelta(days=1))  # everything above is now from before "today"
    db.expire_all()
    assert latest_report(db, world["survey"].id).id == world["seeded"].id
    assert db.scalar(select(User.id).where(User.is_guest)) is None


def test_running_it_twice_is_harmless(db, world):
    reset_demo(db, NOW)
    assert reset_demo(db, NOW) == CleanupResult(guests=0, responses=0, decisions=0, reports=0)


def test_only_one_process_cleans_at_a_time(db, world):
    with engine.connect() as other:
        other.execute(text("SELECT pg_advisory_lock(:key)"), {"key": _LOCK_KEY})
        try:
            assert reset_demo(db, NOW) is None
        finally:
            other.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": _LOCK_KEY})
    db.expire_all()
    assert db.get(User, world["old_guest"].id) is not None  # nothing was deleted


# ---------------------------------------------------------------- once a day


class Sessions:
    def __init__(self, db, fail=False):
        self.db, self.fail, self.opened = db, fail, 0

    def __call__(self):
        self.opened += 1
        if self.fail:
            raise RuntimeError("database unavailable")
        return contextlib.nullcontext(self.db)


def test_runs_once_per_utc_day(db, world):
    clock = {"now": NOW}
    sessions = Sessions(db)
    reset = DailyDemoReset(sessions, clock=lambda: clock["now"])
    reset()
    reset()
    assert sessions.opened == 1  # later requests that day don't touch the database
    clock["now"] = NOW + timedelta(days=1)
    reset()
    assert sessions.opened == 2


def test_a_failed_cleanup_doesnt_break_the_request_and_is_retried_later(db, monkeypatch):
    sessions = Sessions(db, fail=True)
    reset = DailyDemoReset(sessions, clock=lambda: NOW)
    reset()  # logged, not raised
    reset()
    assert sessions.opened == 1  # waits before trying again
    monkeypatch.setattr("services.demo_cleanup.time.monotonic", lambda: 10**9)
    sessions.fail = False
    reset()
    assert sessions.opened == 2
