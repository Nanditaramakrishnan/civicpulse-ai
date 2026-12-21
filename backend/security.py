"""Password hashing and JWT access tokens."""

from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from config import get_settings

# bcrypt only uses the first 72 bytes of a password; longer input is rejected
# at the API boundary (see schemas.user) rather than silently truncated.
BCRYPT_MAX_BYTES = 72

# Hash of a random password, used so that logins for unknown emails take as
# long as logins with a wrong password (prevents discovering accounts by timing).
_DUMMY_HASH = bcrypt.hashpw(b"not-a-real-password", bcrypt.gensalt()).decode()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str | None) -> bool:
    """Check a password. Pass None for unknown users to keep timing constant."""
    candidate = password.encode()[:BCRYPT_MAX_BYTES]
    if password_hash is None:
        bcrypt.checkpw(candidate, _DUMMY_HASH.encode())
        return False
    return bcrypt.checkpw(candidate, password_hash.encode())


def create_access_token(user_id: int, *, expires_delta: timedelta | None = None) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    expire = now + (expires_delta or timedelta(minutes=settings.jwt_expire_minutes))
    # Only the user id goes in the token. The role is looked up from the database on
    # every request, so a role change or account deletion takes effect immediately.
    payload = {"sub": str(user_id), "iat": now, "exp": expire}
    return jwt.encode(
        payload,
        settings.jwt_secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str) -> int:
    """Return the user id from a valid token. Raises jwt.InvalidTokenError otherwise."""
    settings = get_settings()
    payload = jwt.decode(
        token,
        settings.jwt_secret_key.get_secret_value(),
        algorithms=[settings.jwt_algorithm],  # pinned: never trust the token's own "alg"
        options={"require": ["sub", "exp", "iat"]},
    )
    try:
        return int(payload["sub"])
    except (TypeError, ValueError) as exc:
        raise jwt.InvalidTokenError("Invalid subject") from exc
