"""Demo visitors: throwaway guest citizens and the rules their answers follow.

Anyone can become a guest with one click, and every visitor sees the shared demo,
so guest answers are held to stricter rules than a registered citizen's:
demo surveys only, a short length cap, no links, no obviously offensive words,
and site-wide daily caps.
"""

import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models import Response, Survey, User
from models.enums import UserRole
from security import hash_password

BLOCKED_WORDS_FILE = Path(__file__).resolve().parents[1] / "demo" / "blocked_words.txt"
GUEST_EMAIL_DOMAIN = "guest.civicpulse.example"  # reserved: can never be a real address
GUEST_NAME = "Demo visitor"


@dataclass(frozen=True)
class VisitorLimits:
    accounts_per_day: int
    responses_per_day: int
    max_chars: int


class VisitorLimitReachedError(Exception):
    """A site-wide daily cap is used up. The message is safe to show."""


class VisitorTextRejectedError(Exception):
    """The answer breaks a visitor rule. The message is safe to show."""


class NotADemoSurveyError(Exception):
    pass


def _start_of_utc_day(now: datetime) -> datetime:
    return now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


@cache
def _unusable_password_hash() -> str:
    # One hash of a random, immediately discarded password: nobody can sign in
    # as a guest, and creating one doesn't pay for a bcrypt hash each time.
    return hash_password(secrets.token_urlsafe(32))


def create_guest(db: Session, limits: VisitorLimits, now: datetime | None = None) -> User:
    now = now or datetime.now(UTC)
    created_today = db.scalar(
        select(func.count()).select_from(User).where(User.is_guest, User.created_at >= _start_of_utc_day(now))
    )
    if created_today >= limits.accounts_per_day:
        raise VisitorLimitReachedError("The demo has had a lot of visitors today. Please try again tomorrow.")
    guest = User(
        name=GUEST_NAME,
        email=f"guest-{secrets.token_hex(8)}@{GUEST_EMAIL_DOMAIN}",
        password_hash=_unusable_password_hash(),
        role=UserRole.CITIZEN,
        is_guest=True,
    )
    db.add(guest)
    db.commit()
    db.refresh(guest)
    return guest


# ---------------------------------------------------------------- answer rules

_LINK = re.compile(
    r"https?://|www\.|\S+@\S+\.\S+"
    r"|\b[a-z0-9-]+\.(?:com|net|org|info|biz|io|co|ru|cn|xyz|top|ly|me|app|dev|site|online|shop|link)\b",
    re.IGNORECASE,
)
_LEET = str.maketrans("013457@$", "oieastas")
# Endings removed before matching. Words shorter than 5 letters only lose a plural
# "s": stripping more makes innocent words match (e.g. "spiced", "Spicer").
_ENDINGS = ("ing", "es", "ed", "s")


@cache
def _blocked_words() -> tuple[frozenset[str], tuple[str, ...]]:
    whole, anywhere = set(), []
    for line in BLOCKED_WORDS_FILE.read_text(encoding="utf-8").splitlines():
        word = line.strip().lower()
        if not word or word.startswith("#"):
            continue
        if word.startswith("*"):
            anywhere.append(word[1:])
        else:
            whole.add(word)
    return frozenset(whole), tuple(anywhere)


def _is_offensive(text: str) -> bool:
    whole, anywhere = _blocked_words()
    for token in re.findall(r"[a-z]+", text.lower().translate(_LEET)):
        if token in whole or any(stem in token for stem in anywhere):
            return True
        for ending in _ENDINGS:
            stem = token[: -len(ending)]
            if token.endswith(ending) and stem in whole and (len(stem) >= 5 or ending == "s"):
                return True
    return False


def check_visitor_text(text: str, limits: VisitorLimits) -> None:
    if len(text) > limits.max_chars:
        raise VisitorTextRejectedError(f"Demo answers can be at most {limits.max_chars} characters.")
    if _LINK.search(text):
        raise VisitorTextRejectedError("Links and email addresses aren't allowed in demo answers.")
    if _is_offensive(text):
        raise VisitorTextRejectedError("Please keep it civil: your answer contains a word the demo doesn't accept.")


# ---------------------------------------------------------------- submitting


def check_guest_answer(
    db: Session, survey_id: int, text: str, limits: VisitorLimits, *, new: bool, now: datetime | None = None
) -> None:
    """Rules for a guest's new or edited answer. Raises one of this module's errors.

    A survey that doesn't exist is left for the normal response rules to report.
    """
    survey = db.get(Survey, survey_id)
    if survey is not None and not survey.creator.is_demo:
        raise NotADemoSurveyError(survey_id)
    check_visitor_text(text, limits)
    if new:
        now = now or datetime.now(UTC)
        today = db.scalar(
            select(func.count())
            .select_from(Response)
            .join(User, Response.citizen_id == User.id)
            .where(User.is_guest, Response.submitted_at >= _start_of_utc_day(now))
        )
        if today >= limits.responses_per_day:
            raise VisitorLimitReachedError("The demo has collected enough visitor answers today. Please try again tomorrow.")

