"""Analytics: exact participation numbers, AI-label numbers, freshness, overview, drill-down.

Reports are stored directly with hand-chosen labels, so every expected number
below can be checked by hand.
"""

import itertools
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from models import AnalysisReport, Response, Survey, SurveyDecision, User
from models.enums import AnalysisPurpose, AnalysisStatus, DecisionOutcome, SurveyStatus, UserRole
from schemas.analysis import ADVISORY_NOTICE
from services.analysis import prepare_survey_analysis
from services.analytics import label_stats
from tests.factories import login, make_user

_emails = itertools.count()
DAY1 = datetime(2026, 11, 2, 9, 0, tzinfo=UTC)


@pytest.fixture
def gov(db):
    return make_user(db, email="analyst@city.gov", role=UserRole.GOVERNMENT)


@pytest.fixture
def gov_headers(client, gov):
    return login(client, gov.email)


def add_response(db, survey, text, at=None):
    # These citizens never log in, so skip the (deliberately slow) bcrypt hash.
    citizen = User(name="C", email=f"citizen{next(_emails)}@example.com", password_hash="x", role=UserRole.CITIZEN)
    db.add(citizen)
    db.flush()
    response = Response(survey_id=survey.id, citizen_id=citizen.id, response_text=text)
    if at is not None:
        response.submitted_at = at
    db.add(response)
    db.commit()
    return response


def make_survey(db, owner, title="Bike lanes", status=SurveyStatus.OPEN, times=(DAY1, DAY1, DAY1 + timedelta(days=2))):
    survey = Survey(title=title, description="Add bike lanes on Main St.", status=status, creator=owner)
    db.add(survey)
    db.commit()
    responses = [add_response(db, survey, f"Response {i}", at) for i, at in enumerate(times)]
    return survey, responses


def store_report(db, survey, labels, *, purpose=AnalysisPurpose.API, signal="proceed_with_changes"):
    """A successful report whose fingerprint matches the survey's current responses."""
    prepared = prepare_survey_analysis(db, survey)
    row = AnalysisReport(
        survey_id=survey.id,
        purpose=purpose,
        status=AnalysisStatus.SUCCEEDED,
        provider="gemini",
        model="gemini-test",
        prompt_version=prepared.prompt_version,
        schema_version="v1",
        response_ids=prepared.response_ids,
        response_count=len(prepared.response_ids),
        input_hash=prepared.input_hash,
        report={
            "overall_sentiment": "mixed",
            "decision_signal": signal,
            "confidence": "medium",
            "response_labels": [
                {"response_id": rid, "sentiment": s, "topics": list(t)} for rid, (s, t) in labels.items()
            ],
        },
        transient_retries=[],
    )
    db.add(row)
    db.commit()
    return row


@pytest.fixture
def analysed(db, gov):
    """3 responses: positive/safety, negative/cost+safety, neutral/other."""
    survey, (r1, r2, r3) = make_survey(db, gov)
    store_report(
        db,
        survey,
        {
            r1.id: ("positive", ["safety"]),
            r2.id: ("negative", ["cost_and_budget", "safety"]),
            r3.id: ("neutral", ["other"]),
        },
    )
    return survey, (r1, r2, r3)


def analytics(client, headers, survey_id):
    response = client.get(f"/surveys/{survey_id}/analytics", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------- one survey


def test_participation_before_any_analysis(client, db, gov, gov_headers):
    survey, _ = make_survey(db, gov)
    data = analytics(client, gov_headers, survey.id)

    p = data["participation"]
    assert p["responses"] == 3
    assert p["first_response_at"].startswith("2026-11-02") and p["last_response_at"].startswith("2026-11-04")
    # Days without responses are included as zeros, so charts have no gaps.
    assert p["per_day"] == [
        {"date": "2026-11-02", "responses": 2},
        {"date": "2026-11-03", "responses": 0},
        {"date": "2026-11-04", "responses": 1},
    ]
    assert data["freshness"] is None and data["ai"] is None


def test_survey_without_responses(client, db, gov, gov_headers):
    survey, _ = make_survey(db, gov, status=SurveyStatus.DRAFT, times=())
    p = analytics(client, gov_headers, survey.id)["participation"]
    assert p == {"responses": 0, "first_response_at": None, "last_response_at": None, "per_day": []}


def test_ai_numbers_are_counted_from_labels(client, gov_headers, analysed):
    survey, _ = analysed
    ai = analytics(client, gov_headers, survey.id)["ai"]

    assert ai["labeled_responses"] == 3
    assert ai["sentiment"]["positive"] == {"count": 1, "percent": 33.3}
    assert ai["sentiment"]["mixed"] == {"count": 0, "percent": 0.0}
    # Most mentioned first; a response can count toward several topics.
    assert [(t["topic"], t["responses"], t["percent"]) for t in ai["topics"]] == [
        ("safety", 2, 66.7),
        ("cost_and_budget", 1, 33.3),
        ("other", 1, 33.3),
    ]
    safety = ai["topics"][0]
    assert safety["sentiment"] == {"positive": 1, "negative": 1, "neutral": 0, "mixed": 0}
    assert (ai["decision_signal"], ai["confidence"], ai["advisory_notice"]) == (
        "proceed_with_changes", "medium", ADVISORY_NOTICE
    )


def test_fresh_report(client, gov_headers, analysed):
    survey, _ = analysed
    f = analytics(client, gov_headers, survey.id)["freshness"]
    assert (f["analysed_responses"], f["current_responses"], f["new_since"], f["removed_since"]) == (3, 3, 0, 0)
    assert f["is_current"] is True
    assert (f["provider"], f["model"], f["prompt_version"]) == ("gemini", "gemini-test", "v1")


def test_new_response_makes_report_stale(client, db, gov_headers, analysed):
    survey, _ = analysed
    add_response(db, survey, "A late response")
    data = analytics(client, gov_headers, survey.id)
    f = data["freshness"]
    assert (f["analysed_responses"], f["current_responses"], f["new_since"], f["is_current"]) == (3, 4, 1, False)
    assert data["participation"]["responses"] == 4  # participation is always live
    assert data["ai"]["labeled_responses"] == 3  # AI numbers describe what was analysed


def test_withdrawn_response_makes_report_stale(client, db, gov_headers, analysed):
    survey, (r1, _, _) = analysed
    db.delete(r1)
    db.commit()
    f = analytics(client, gov_headers, survey.id)["freshness"]
    assert (f["removed_since"], f["new_since"], f["is_current"]) == (1, 0, False)


def test_edited_response_makes_report_stale(client, db, gov_headers, analysed):
    survey, (r1, _, _) = analysed
    r1.response_text = "Changed my mind entirely"
    db.commit()
    f = analytics(client, gov_headers, survey.id)["freshness"]
    # Same ids, so only the fingerprint can tell.
    assert (f["new_since"], f["removed_since"], f["is_current"]) == (0, 0, False)


def test_all_responses_withdrawn(client, db, gov_headers, analysed):
    survey, responses = analysed
    for r in responses:
        db.delete(r)
    db.commit()
    data = analytics(client, gov_headers, survey.id)
    assert data["freshness"]["is_current"] is False and data["freshness"]["current_responses"] == 0


def test_latest_report_is_used(client, db, gov_headers, analysed):
    survey, (r1, r2, r3) = analysed
    store_report(db, survey, {r.id: ("negative", ["safety"]) for r in (r1, r2, r3)}, signal="reconsider")
    ai = analytics(client, gov_headers, survey.id)["ai"]
    assert ai["sentiment"]["negative"]["count"] == 3 and ai["decision_signal"] == "reconsider"


def test_evaluation_runs_are_never_shown(client, db, gov, gov_headers):
    survey, rs = make_survey(db, gov)
    store_report(db, survey, {r.id: ("positive", ["safety"]) for r in rs}, purpose=AnalysisPurpose.EVALUATION)
    data = analytics(client, gov_headers, survey.id)
    assert data["ai"] is None and data["freshness"] is None


def test_topic_ties_follow_the_fixed_topic_order():
    report = {
        "overall_sentiment": "neutral", "decision_signal": "proceed", "confidence": "low",
        "response_labels": [
            {"response_id": 1, "sentiment": "neutral", "topics": ["housing"]},
            {"response_id": 2, "sentiment": "neutral", "topics": ["safety"]},
        ],
    }
    assert [t.topic for t in label_stats(report).topics] == ["safety", "housing"]


# ---------------------------------------------------------------- access


def test_any_government_user_can_see_analytics(client, db, analysed):
    survey, _ = analysed
    other = make_user(db, email="other@city.gov", role=UserRole.GOVERNMENT)
    assert client.get(f"/surveys/{survey.id}/analytics", headers=login(client, other.email)).status_code == 200


def test_citizens_and_anonymous_users_cannot_see_analytics(client, db, analysed):
    survey, _ = analysed
    citizen = make_user(db, email="citizen@example.com")
    headers = login(client, citizen.email)
    for path in (f"/surveys/{survey.id}/analytics", "/analytics/overview"):
        assert client.get(path, headers=headers).status_code == 403
        assert client.get(path).status_code == 401


def test_missing_survey_is_404(client, gov_headers):
    assert client.get("/surveys/999999/analytics", headers=gov_headers).status_code == 404


# ---------------------------------------------------------------- overview


def test_overview_totals_and_rows(client, db, gov, gov_headers, analysed):
    now = datetime.now(UTC)
    other_gov = make_user(db, email="planner@city.gov", role=UserRole.GOVERNMENT)
    recent, _ = make_survey(db, other_gov, title="Recent", times=(now - timedelta(days=2), now - timedelta(days=20)))
    make_survey(db, gov, title="Draft", status=SurveyStatus.DRAFT, times=())

    data = client.get("/analytics/overview", headers=gov_headers).json()
    assert data["surveys_by_status"] == {"draft": 1, "open": 2, "closed": 0}
    assert data["total_responses"] == 5
    assert (data["responses_last_7_days"], data["responses_last_30_days"]) == (1, 2)  # DAY1 responses are older
    assert data["advisory_notice"] == ADVISORY_NOTICE

    rows = {row["title"]: row for row in data["surveys"]}
    assert [row["title"] for row in data["surveys"]] == ["Draft", "Recent", "Bike lanes"]  # newest first
    assert rows["Bike lanes"]["created_by_me"] is True and rows["Recent"]["created_by_me"] is False
    assert (rows["Bike lanes"]["responses"], rows["Bike lanes"]["decision_signal"]) == (3, "proceed_with_changes")
    assert rows["Bike lanes"]["analysis_is_current"] is True
    assert rows["Recent"]["analysed_at"] is None and rows["Recent"]["analysis_is_current"] is None
    assert rows["Draft"]["responses"] == 0 and rows["Draft"]["last_response_at"] is None


def test_overview_mine_and_pagination(client, db, gov, gov_headers, analysed):
    other_gov = make_user(db, email="planner@city.gov", role=UserRole.GOVERNMENT)
    make_survey(db, other_gov, title="Not mine")
    make_survey(db, gov, title="Mine too", times=())

    mine = client.get("/analytics/overview?mine=true", headers=gov_headers).json()
    assert sorted(row["title"] for row in mine["surveys"]) == ["Bike lanes", "Mine too"]
    assert mine["total_responses"] == 3

    page = client.get("/analytics/overview?limit=1&offset=1", headers=gov_headers).json()
    assert [row["title"] for row in page["surveys"]] == ["Not mine"]
    assert page["total_responses"] == 6  # totals always cover every survey, not just the page
    assert sum(page["surveys_by_status"].values()) == 3


def test_overview_shows_each_surveys_latest_decision(client, db, gov, gov_headers, analysed):
    survey, _ = analysed
    pending, _ = make_survey(db, gov, title="Pending")
    for outcome, at in [
        (DecisionOutcome.REJECT, DAY1 + timedelta(days=3)),
        (DecisionOutcome.APPROVE_WITH_CHANGES, DAY1 + timedelta(days=5)),  # the newest one wins
        (DecisionOutcome.APPROVE, DAY1 + timedelta(days=4)),
    ]:
        db.add(SurveyDecision(survey_id=survey.id, decided_by=gov.id, outcome=outcome, reason="Because.", decided_at=at))
    db.commit()

    rows = {row["title"]: row for row in client.get("/analytics/overview", headers=gov_headers).json()["surveys"]}
    assert rows["Bike lanes"]["decision"] == "approve_with_changes"
    assert datetime.fromisoformat(rows["Bike lanes"]["decided_at"]) == DAY1 + timedelta(days=5)
    assert (rows["Pending"]["decision"], rows["Pending"]["decided_at"]) == (None, None)


# ---------------------------------------------------------------- drill-down


def responses(client, headers, survey_id, query=""):
    return client.get(f"/surveys/{survey_id}/responses{query}", headers=headers)


def test_drill_down_by_topic_and_sentiment(client, gov_headers, analysed):
    survey, (r1, r2, r3) = analysed

    by_topic = responses(client, gov_headers, survey.id, "?topic=safety")
    assert by_topic.status_code == 200
    assert [r["id"] for r in by_topic.json()] == [r1.id, r2.id]
    assert "citizen_id" not in by_topic.json()[0]  # still anonymous
    assert by_topic.headers["x-analysis-current"] == "true"
    assert by_topic.headers["x-analysis-report-id"].isdigit()

    both = responses(client, gov_headers, survey.id, "?topic=safety&sentiment=negative")
    assert [r["id"] for r in both.json()] == [r2.id]
    assert responses(client, gov_headers, survey.id, "?sentiment=mixed").json() == []


def test_drill_down_excludes_responses_the_report_never_saw(client, db, gov_headers, analysed):
    survey, (r1, r2, _) = analysed
    add_response(db, survey, "Safety matters, but later")
    result = responses(client, gov_headers, survey.id, "?topic=safety")
    assert [r["id"] for r in result.json()] == [r1.id, r2.id]
    assert result.headers["x-analysis-current"] == "false"


def test_drill_down_needs_an_analysis(client, db, gov, gov_headers):
    survey, _ = make_survey(db, gov)
    assert responses(client, gov_headers, survey.id, "?topic=safety").status_code == 409
    unfiltered = responses(client, gov_headers, survey.id)
    assert len(unfiltered.json()) == 3 and "x-analysis-current" not in unfiltered.headers


def test_drill_down_rejects_unknown_labels(client, gov_headers, analysed):
    survey, _ = analysed
    assert responses(client, gov_headers, survey.id, "?topic=parking").status_code == 422
    assert responses(client, gov_headers, survey.id, "?sentiment=angry").status_code == 422
