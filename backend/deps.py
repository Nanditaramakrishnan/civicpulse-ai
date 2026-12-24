"""Shared FastAPI dependencies: database session, current user, role checks."""

from collections.abc import Callable
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from config import get_settings
from database import get_db
from llm.base import LLMProvider
from llm.factory import LLMConfigError, get_provider
from models import User
from models.enums import UserRole
from security import decode_access_token
from services.rate_limit import SlidingWindowLimiter
from services.visitors import VisitorLimits

# tokenUrl powers the "Authorize" button in the interactive /docs page.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")

DbSession = Annotated[Session, Depends(get_db)]

_credentials_error = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Could not validate credentials",
    headers={"WWW-Authenticate": "Bearer"},
)


# Methods that never change data. Anything else from a demo account is refused,
# except the writes below.
READ_ONLY_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# The demo official may run an analysis and record a decision, so visitors can try
# the official's side. Each endpoint limits the demo account to its own surveys.
DEMO_ALLOWED_WRITES = frozenset(
    {
        ("POST", "/surveys/{survey_id}/analysis"),
        ("POST", "/surveys/{survey_id}/decisions"),
    }
)


def get_current_user(request: Request, token: Annotated[str, Depends(oauth2_scheme)], db: DbSession) -> User:
    try:
        user_id = decode_access_token(token)
    except jwt.InvalidTokenError:
        raise _credentials_error
    user = db.get(User, user_id)
    if user is None:  # account deleted after the token was issued
        raise _credentials_error
    # The demo credentials are public, so the demo account is read-only. Checked
    # here, in the one dependency every authenticated endpoint uses, so new
    # endpoints are covered without remembering to add a check.
    if user.is_demo and request.method not in READ_ONLY_METHODS:
        route = getattr(request.scope.get("route"), "path", None)  # e.g. "/surveys/{survey_id}/analysis"
        if (request.method, route) not in DEMO_ALLOWED_WRITES:
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="The demo account is read-only")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_role(*roles: UserRole) -> Callable[[User], User]:
    """Dependency factory: `Depends(require_role(UserRole.GOVERNMENT))`.

    401 = not logged in (handled by get_current_user); 403 = logged in, wrong role.
    """

    def checker(user: CurrentUser) -> User:
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action",
            )
        return user

    return checker


def get_llm_provider() -> LLMProvider:
    """The configured LLM provider. Tests override this dependency."""
    try:
        return get_provider()
    except LLMConfigError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"AI analysis is not configured: {exc}")


LLMProviderDep = Annotated[LLMProvider, Depends(get_llm_provider)]


def get_analysis_daily_limit() -> int | None:
    """ANALYSIS_DAILY_LIMIT setting. Tests override this dependency."""
    return get_settings().analysis_daily_limit


AnalysisDailyLimit = Annotated[int | None, Depends(get_analysis_daily_limit)]

GovernmentUser = Annotated[User, Depends(require_role(UserRole.GOVERNMENT))]
CitizenUser = Annotated[User, Depends(require_role(UserRole.CITIZEN))]


# ---------------------------------------------------------------- demo visitors


def client_ip(request: Request) -> str:
    """The caller's address, for per-visitor limits.

    Only a header set by a trusted proxy is used (CLIENT_IP_HEADER); never one the
    caller could write themselves. Without it, the direct connection address.
    """
    header = get_settings().client_ip_header
    if header and (value := request.headers.get(header, "").strip()):
        return value
    return request.client.host if request.client else "unknown"


ClientIP = Annotated[str, Depends(client_ip)]

_guest_limiter: SlidingWindowLimiter | None = None


def get_guest_limiter() -> SlidingWindowLimiter:
    """New guest accounts per client address per hour. Tests override this dependency."""
    global _guest_limiter
    if _guest_limiter is None:
        _guest_limiter = SlidingWindowLimiter(get_settings().guest_accounts_per_ip_per_hour, 3600)
    return _guest_limiter


def get_visitor_limits() -> VisitorLimits:
    """Daily caps and answer length for demo visitors. Tests override this dependency."""
    s = get_settings()
    return VisitorLimits(
        accounts_per_day=s.guest_accounts_per_day,
        responses_per_day=s.visitor_responses_per_day,
        max_chars=s.visitor_text_max_chars,
    )


GuestLimiter = Annotated[SlidingWindowLimiter, Depends(get_guest_limiter)]
VisitorLimitsDep = Annotated[VisitorLimits, Depends(get_visitor_limits)]
