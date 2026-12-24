"""Demo visitors: one-click guest citizens and the rules their answers follow."""

import jwt
import pytest
from sqlalchemy import select

import deps
from config import get_settings
from main import app
from models import Survey, User
from models.enums import SurveyStatus, UserRole
from services.rate_limit import SlidingWindowLimiter
from services.visitors import VisitorLimits, VisitorTextRejectedError, check_visitor_text
from tests.factories import login, make_user

LIMITS = VisitorLimits(accounts_per_day=300, responses_per_day=100, max_chars=500)


@pytest.fixture(autouse=True)
def fresh_limits():
    # A new limiter per test, so tests don't share each other's counts.
    app.dependency_overrides[deps.get_guest_limiter] = lambda: limiter
    app.dependency_overrides[deps.get_visitor_limits] = lambda: limits["value"]
    limiter = SlidingWindowLimiter(3, 3600)
    limits = {"value": LIMITS}
    yield limits
    app.dependency_overrides.pop(deps.get_guest_limiter, None)
    app.dependency_overrides.pop(deps.get_visitor_limits, None)


def _survey(db, owner, title="Bike lanes"):
    survey = Survey(title=title, description="Add bike lanes on Main St.", status=SurveyStatus.OPEN, creator=owner)
    db.add(survey)
    db.commit()
    return survey


@pytest.fixture
def demo_official(db):
    return make_user(db, email="demo@civicpulse.example", role=UserRole.GOVERNMENT, is_demo=True)


@pytest.fixture
def demo_survey(db, demo_official):
    return _survey(db, demo_official)


@pytest.fixture
def real_survey(db):
    return _survey(db, make_user(db, email="official@city.gov", role=UserRole.GOVERNMENT), title="Real survey")


def guest_headers(client, **kwargs):
    response = client.post("/auth/guest", **kwargs)
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def answer(client, headers, survey, text="More buses in the evening, please."):
    return client.post(f"/surveys/{survey.id}/responses", json={"response_text": text}, headers=headers)


# ---------------------------------------------------------------- guest accounts


def test_guest_is_a_signed_in_citizen_with_a_short_token(client):
    response = client.post("/auth/guest")
    assert response.status_code == 201
    token = response.json()["access_token"]
    claims = jwt.decode(token, options={"verify_signature": False})
    assert claims["exp"] - claims["iat"] == get_settings().guest_token_minutes * 60

    me = client.get("/users/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert me["role"] == "citizen"
    assert me["is_guest"] is True and me["is_demo"] is False
    assert me["email"].endswith("@guest.civicpulse.example")


def test_nobody_can_sign_in_as_a_guest_with_a_password(client, db):
    guest_headers(client)
    guest = db.scalar(select(User).where(User.is_guest))
    for password in ["", "password", guest.email]:
        assert client.post("/auth/login", data={"username": guest.email, "password": password}).status_code in (401, 422)


def test_guest_accounts_per_address_are_limited(client):
    for _ in range(3):
        assert client.post("/auth/guest").status_code == 201
    refused = client.post("/auth/guest")
    assert refused.status_code == 429
    assert refused.headers["Retry-After"] == "3600"


def test_behind_the_proxy_only_its_header_counts(client, monkeypatch):
    settings = get_settings().model_copy(update={"client_ip_header": "cf-connecting-ip"})
    monkeypatch.setattr(deps, "get_settings", lambda: settings)
    # The proxy overwrites its header, so it always holds the real address. Forging
    # X-Forwarded-For (which proxies pass through) gets the visitor nothing.
    for forged in ["1.1.1.1", "2.2.2.2", "3.3.3.3", "4.4.4.4"]:
        expected = 201 if forged != "4.4.4.4" else 429
        sent = {"CF-Connecting-IP": "9.9.9.9", "X-Forwarded-For": f"{forged}, 7.7.7.7"}
        assert client.post("/auth/guest", headers=sent).status_code == expected
    # A different real address has its own allowance.
    assert client.post("/auth/guest", headers={"CF-Connecting-IP": "8.8.8.8"}).status_code == 201


def test_without_the_setting_headers_are_ignored(client):
    # Locally nothing sets a trusted header, so a sent one must not change the address.
    for value in ["1.1.1.1", "2.2.2.2", "3.3.3.3"]:
        assert client.post("/auth/guest", headers={"CF-Connecting-IP": value, "X-Forwarded-For": value}).status_code == 201
    assert client.post("/auth/guest", headers={"CF-Connecting-IP": "4.4.4.4"}).status_code == 429


def test_site_wide_daily_cap_on_guest_accounts(client, fresh_limits):
    fresh_limits["value"] = VisitorLimits(accounts_per_day=1, responses_per_day=100, max_chars=500)
    assert client.post("/auth/guest").status_code == 201
    refused = client.post("/auth/guest")
    assert refused.status_code == 429
    assert "try again tomorrow" in refused.json()["detail"]


# ---------------------------------------------------------------- answering


def test_guest_answer_counts_and_is_tagged_as_a_visitor_response(client, db, demo_official, demo_survey):
    citizen = make_user(db, email="citizen@example.com")
    assert answer(client, login(client, citizen.email), demo_survey, "Seeded-style answer.").status_code == 201
    created = answer(client, guest_headers(client), demo_survey)
    assert created.status_code == 201
    assert created.json()["from_visitor"] is True

    listed = client.get(f"/surveys/{demo_survey.id}/responses", headers=login(client, demo_official.email)).json()
    assert [r["from_visitor"] for r in listed] == [False, True]
    assert all("citizen_id" not in r for r in listed)


def test_guests_answer_once_per_survey_like_any_citizen(client, demo_survey):
    headers = guest_headers(client)
    assert answer(client, headers, demo_survey).status_code == 201
    assert answer(client, headers, demo_survey).status_code == 409


def test_guests_can_only_answer_demo_surveys(client, db, real_survey):
    refused = answer(client, guest_headers(client), real_survey)
    assert refused.status_code == 403
    assert refused.json()["detail"] == "Demo visitors can only answer demo surveys"
    citizen = make_user(db, email="citizen@example.com")
    assert answer(client, login(client, citizen.email), real_survey).status_code == 201


def test_guest_answers_are_capped_at_500_characters(client, db, demo_survey):
    assert answer(client, guest_headers(client), demo_survey, "a" * 501).status_code == 422
    assert answer(client, guest_headers(client), demo_survey, "a" * 500).status_code == 201
    # Registered citizens keep the normal limit.
    citizen = make_user(db, email="citizen@example.com")
    assert answer(client, login(client, citizen.email), demo_survey, "a" * 2000).status_code == 201


def test_site_wide_daily_cap_on_visitor_answers(client, demo_survey, fresh_limits):
    fresh_limits["value"] = VisitorLimits(accounts_per_day=300, responses_per_day=1, max_chars=500)
    first = guest_headers(client)
    assert answer(client, first, demo_survey).status_code == 201
    refused = answer(client, guest_headers(client), demo_survey)
    assert refused.status_code == 429
    # Editing an existing answer isn't a new answer, so it's still allowed.
    edit = client.put(f"/surveys/{demo_survey.id}/responses/me", json={"response_text": "Changed my mind."}, headers=first)
    assert edit.status_code == 200


def test_edits_follow_the_same_rules(client, demo_survey):
    headers = guest_headers(client)
    assert answer(client, headers, demo_survey).status_code == 201
    edit = client.put(f"/surveys/{demo_survey.id}/responses/me", json={"response_text": "See www.spam.example"}, headers=headers)
    assert edit.status_code == 422
    assert edit.json()["detail"] == "Links and email addresses aren't allowed in the demo."


# ---------------------------------------------------------------- text rules


@pytest.mark.parametrize(
    "text",
    [
        "Details at https://example.org/page",
        "visit www.cheap-stuff.example",
        "email me: someone@example.org",
        "best deals at buy-now.shop",
    ],
)
def test_links_and_email_addresses_are_refused(text):
    with pytest.raises(VisitorTextRejectedError, match="Links and email addresses"):
        check_visitor_text(text, LIMITS)


@pytest.mark.parametrize(
    "text",
    ["This plan is bullshit.", "What the FUCKING hell", "total sh1t", "you b1tches", "motherfuckers everywhere"],
)
def test_obviously_offensive_words_are_refused(text):
    with pytest.raises(VisitorTextRejectedError, match="keep it civil"):
        check_visitor_text(text, LIMITS)


@pytest.mark.parametrize(
    "text",
    [
        "Route 4 at 5 p.m. is too busy, e.g. near the station.",
        "Scunthorpe and Middlesex councils tried this.",
        "Mr Spicer runs the spiced-bun bakery on Dickens Road.",
        "A classic assessment of the cockpit of the city's economy.",
        "I'd pay 3.50 more per hour for parking; that's fine.",
    ],
)
def test_ordinary_answers_pass(text):
    check_visitor_text(text, LIMITS)


def test_surveys_say_whether_they_belong_to_the_demo(client, demo_survey, real_survey):
    listed = client.get("/surveys", params={"status": "open"}, headers=guest_headers(client)).json()
    assert {s["title"]: s["is_demo"] for s in listed} == {demo_survey.title: True, real_survey.title: False}
