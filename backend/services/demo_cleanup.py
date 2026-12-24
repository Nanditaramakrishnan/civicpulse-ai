"""Daily reset of the public demo to its seeded state.

Removes what visitors added before today (UTC): guest accounts with their
answers, decisions on demo surveys, and AI reports on demo surveys made after
the seeded one. Sample citizens, their answers and the seeded report are never
touched, and nothing outside the demo account's surveys is.

Runs on the first request of each UTC day (see main.py), so the free server
needs no scheduler. A database lock keeps two simultaneous requests from both
running it, and running it twice is harmless.
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from models import AnalysisReport, Response, Survey, SurveyDecision, User
from models.enums import AnalysisPurpose, AnalysisStatus

log = logging.getLogger("civicpulse.demo")

# Any fixed number, the same in every process: pg_try_advisory_xact_lock takes an
# app-chosen key, and only one transaction at a time can hold it.
_LOCK_KEY = 74_210_901
RETRY_AFTER_FAILURE_SECONDS = 300


@dataclass(frozen=True)
class CleanupResult:
    guests: int
    responses: int
    decisions: int
    reports: int


def _start_of_utc_day(now: datetime) -> datetime:
    return now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def reset_demo(db: Session, now: datetime | None = None) -> CleanupResult | None:
    """Remove visitor activity from before today. None if another process holds the lock."""
    before = _start_of_utc_day(now or datetime.now(UTC))
    if not db.scalar(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": _LOCK_KEY}):
        db.rollback()
        return None

    demo_surveys = select(Survey.id).join(User, Survey.created_by == User.id).where(User.is_demo)

    decisions = db.execute(
        delete(SurveyDecision).where(SurveyDecision.survey_id.in_(demo_surveys), SurveyDecision.decided_at < before)
    ).rowcount

    # The seeded report is each demo survey's first successful officials' report.
    seeded = (
        select(AnalysisReport.survey_id, func.min(AnalysisReport.id).label("seeded_id"))
        .where(
            AnalysisReport.survey_id.in_(demo_surveys),
            AnalysisReport.purpose == AnalysisPurpose.API,
            AnalysisReport.status == AnalysisStatus.SUCCEEDED,
        )
        .group_by(AnalysisReport.survey_id)
        .subquery()
    )
    reports = db.execute(
        delete(AnalysisReport).where(
            AnalysisReport.purpose == AnalysisPurpose.API,
            AnalysisReport.created_at < before,
            AnalysisReport.survey_id == seeded.c.survey_id,
            AnalysisReport.id > seeded.c.seeded_id,
        )
    ).rowcount

    old_guests = select(User.id).where(User.is_guest, User.created_at < before)
    responses = db.execute(delete(Response).where(Response.citizen_id.in_(old_guests))).rowcount
    guests = db.execute(delete(User).where(User.is_guest, User.created_at < before)).rowcount

    db.commit()  # also releases the lock
    return CleanupResult(guests=guests, responses=responses, decisions=decisions, reports=reports)


class DailyDemoReset:
    """Runs reset_demo at most once per UTC day per process, without failing requests."""

    def __init__(self, session_factory: Callable[[], Session], clock: Callable[[], datetime] | None = None) -> None:
        self._session_factory = session_factory
        self._clock = clock or (lambda: datetime.now(UTC))
        self._done_for: date | None = None
        self._retry_at = 0.0
        self._lock = threading.Lock()

    def __call__(self) -> None:
        today = self._clock().date()
        if self._done_for == today or time.monotonic() < self._retry_at:
            return  # the usual case: nothing to do, no database access
        with self._lock:
            if self._done_for == today:
                return
            try:
                with self._session_factory() as db:
                    result = reset_demo(db, self._clock())
            except Exception:
                # A failed cleanup must not break the visitor's request; try again later.
                log.exception("Daily demo cleanup failed; retrying in %s s", RETRY_AFTER_FAILURE_SECONDS)
                self._retry_at = time.monotonic() + RETRY_AFTER_FAILURE_SECONDS
                return
            self._done_for = today
            if result is not None:
                log.info("Daily demo cleanup: %s", result)
