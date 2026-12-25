"""Analytics for officials: database facts plus numbers counted from AI labels.

Two kinds of numbers, kept apart on purpose:
- Participation (counts, dates) comes straight from the database and is exact.
- Sentiment and topic numbers are counted in code from the per-response labels
  of the latest successful report, never taken from the model's own summary.
  They describe the responses that report analysed, which may no longer match
  the survey's current responses; `ReportFreshness` says whether they do.
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from llm.analyzer import AnalysisInputError
from models import AnalysisReport, Response, Survey, SurveyDecision, User
from models.enums import DecisionOutcome, SurveyStatus
from schemas.report import Sentiment, Topic
from services.analysis import latest_report, prepare_survey_analysis


class NotAnalysedError(Exception):
    pass


# ---------------------------------------------------------------- building blocks


def _pct(count: int, total: int) -> float:
    return round(100 * count / total, 1) if total else 0.0


def _utc_day(ts: datetime) -> date:
    return ts.astimezone(UTC).date()


@dataclass
class ReportFreshness:
    report_id: int
    analysed_at: datetime
    provider: str
    model: str
    prompt_version: str
    analysed_responses: int
    current_responses: int
    new_since: int  # responses submitted after the report
    removed_since: int  # analysed responses that were withdrawn since
    # True only if the report's exact input still matches today's responses, so
    # additions, withdrawals AND edits all make it False.
    is_current: bool


def report_freshness(db: Session, survey: Survey, report: AnalysisReport) -> ReportFreshness:
    current_ids = set(db.scalars(select(Response.id).where(Response.survey_id == survey.id)))
    analysed_ids = set(report.response_ids)
    try:
        is_current = prepare_survey_analysis(db, survey, report.prompt_version).input_hash == report.input_hash
    except (AnalysisInputError, ValueError):
        is_current = False  # no responses left, over the cap, or a retired prompt version
    return ReportFreshness(
        report_id=report.id,
        analysed_at=report.created_at,
        provider=report.provider,
        model=report.model,
        prompt_version=report.prompt_version,
        analysed_responses=len(analysed_ids),
        current_responses=len(current_ids),
        new_since=len(current_ids - analysed_ids),
        removed_since=len(analysed_ids - current_ids),
        is_current=is_current,
    )


# ---------------------------------------------------------------- one survey


@dataclass
class DailyCount:
    date: date
    responses: int


@dataclass
class Participation:
    responses: int
    first_response_at: datetime | None
    last_response_at: datetime | None
    per_day: list[DailyCount]  # every UTC day from first to last response, zeros included


def participation(db: Session, survey_id: int) -> Participation:
    times = list(db.scalars(select(Response.submitted_at).where(Response.survey_id == survey_id)))
    if not times:
        return Participation(0, None, None, [])
    by_day = Counter(_utc_day(t) for t in times)
    first, last = min(by_day), max(by_day)
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    return Participation(
        responses=len(times),
        first_response_at=min(times),
        last_response_at=max(times),
        per_day=[DailyCount(d, by_day.get(d, 0)) for d in days],
    )


@dataclass
class SentimentShare:
    count: int
    percent: float


@dataclass
class TopicStats:
    topic: str
    responses: int
    percent: float  # of analysed responses that mention this topic
    sentiment: dict[str, int]  # sentiment split among those responses


@dataclass
class AILabelStats:
    labeled_responses: int
    sentiment: dict[str, SentimentShare]
    topics: list[TopicStats]  # most mentioned first; topics never mentioned are omitted
    overall_sentiment: str
    decision_signal: str
    confidence: str


def label_stats(report: dict) -> AILabelStats:
    labels = report["response_labels"]
    total = len(labels)
    sentiments = Counter(label["sentiment"] for label in labels)
    by_topic: dict[str, Counter[str]] = {}
    for label in labels:
        for topic in label["topics"]:
            by_topic.setdefault(topic, Counter())[label["sentiment"]] += 1
    topic_order = [t.value for t in Topic]
    topics = sorted(by_topic.items(), key=lambda item: (-item[1].total(), topic_order.index(item[0])))
    return AILabelStats(
        labeled_responses=total,
        sentiment={s.value: SentimentShare(sentiments[s.value], _pct(sentiments[s.value], total)) for s in Sentiment},
        topics=[
            TopicStats(
                topic=topic,
                responses=counts.total(),
                percent=_pct(counts.total(), total),
                sentiment={s.value: counts[s.value] for s in Sentiment},
            )
            for topic, counts in topics
        ],
        overall_sentiment=report["overall_sentiment"],
        decision_signal=report["decision_signal"],
        confidence=report["confidence"],
    )


@dataclass
class SurveyAnalytics:
    survey_id: int
    title: str
    status: SurveyStatus
    participation: Participation
    freshness: ReportFreshness | None = None
    ai: AILabelStats | None = None


def survey_analytics(db: Session, survey: Survey) -> SurveyAnalytics:
    result = SurveyAnalytics(survey.id, survey.title, survey.status, participation(db, survey.id))
    report = latest_report(db, survey.id)  # officials' reports only; evaluation runs excluded
    if report is not None:
        result.freshness = report_freshness(db, survey, report)
        result.ai = label_stats(report.report)
    return result


# ---------------------------------------------------------------- drill-down


@dataclass
class LabelFilter:
    response_ids: list[int]
    freshness: ReportFreshness


def responses_matching(
    db: Session, survey: Survey, *, topic: Topic | None, sentiment: Sentiment | None
) -> LabelFilter:
    """Ids of responses whose latest-report label matches; withdrawn ones drop out naturally."""
    report = latest_report(db, survey.id)
    if report is None:
        raise NotAnalysedError(survey.id)
    ids = [
        label["response_id"]
        for label in report.report["response_labels"]
        if (topic is None or topic.value in label["topics"])
        and (sentiment is None or label["sentiment"] == sentiment.value)
    ]
    return LabelFilter(ids, report_freshness(db, survey, report))


# ---------------------------------------------------------------- overview


@dataclass
class SurveySummary:
    survey_id: int
    title: str
    status: SurveyStatus
    created_by_me: bool
    responses: int
    last_response_at: datetime | None
    analysed_at: datetime | None = None
    overall_sentiment: str | None = None
    decision_signal: str | None = None
    analysis_is_current: bool | None = None
    decision: DecisionOutcome | None = None
    decided_at: datetime | None = None


@dataclass
class Overview:
    surveys_by_status: dict[str, int]
    total_responses: int
    responses_last_7_days: int
    responses_last_30_days: int
    surveys: list[SurveySummary] = field(default_factory=list)


def overview(
    db: Session, user: User, *, mine: bool = False, limit: int = 50, offset: int = 0, now: datetime | None = None
) -> Overview:
    """Totals cover every matching survey; the per-survey rows are paginated (newest first)."""
    now = now or datetime.now(UTC)
    scope = select(Survey.id)
    if mine:
        scope = scope.where(Survey.created_by == user.id)
    scope = scope.scalar_subquery()

    def responses_since(start: datetime | None) -> int:
        query = select(func.count()).select_from(Response).where(Response.survey_id.in_(scope))
        if start is not None:
            query = query.where(Response.submitted_at >= start)
        return db.scalar(query)

    by_status = dict(db.execute(select(Survey.status, func.count()).where(Survey.id.in_(scope)).group_by(Survey.status)).all())
    result = Overview(
        surveys_by_status={s.value: by_status.get(s, 0) for s in SurveyStatus},
        total_responses=responses_since(None),
        responses_last_7_days=responses_since(now - timedelta(days=7)),
        responses_last_30_days=responses_since(now - timedelta(days=30)),
    )

    page = list(
        db.scalars(
            select(Survey)
            .where(Survey.id.in_(scope))
            .order_by(Survey.created_at.desc(), Survey.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    per_survey = {
        survey_id: (count, last)
        for survey_id, count, last in db.execute(
            select(Response.survey_id, func.count(), func.max(Response.submitted_at))
            .where(Response.survey_id.in_([s.id for s in page]))
            .group_by(Response.survey_id)
        )
    }
    # The newest official decision per survey, in one query (PostgreSQL DISTINCT ON).
    latest_decisions = {
        d.survey_id: d
        for d in db.scalars(
            select(SurveyDecision)
            .where(SurveyDecision.survey_id.in_([s.id for s in page]))
            .order_by(SurveyDecision.survey_id, SurveyDecision.decided_at.desc(), SurveyDecision.id.desc())
            .ext(distinct_on(SurveyDecision.survey_id))
        )
    }
    for survey in page:
        count, last = per_survey.get(survey.id, (0, None))
        summary = SurveySummary(survey.id, survey.title, survey.status, survey.created_by == user.id, count, last)
        report = latest_report(db, survey.id)
        if report is not None:
            summary.analysed_at = report.created_at
            summary.overall_sentiment = report.report["overall_sentiment"]
            summary.decision_signal = report.report["decision_signal"]
            summary.analysis_is_current = report_freshness(db, survey, report).is_current
        if (decision := latest_decisions.get(survey.id)) is not None:
            summary.decision, summary.decided_at = decision.outcome, decision.decided_at
        result.surveys.append(summary)
    return result
