"""Shared FastAPI dependencies: database session, current user, role checks."""

from collections.abc import Callable
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from database import get_db
from models import User
from models.enums import UserRole
from security import decode_access_token

# tokenUrl powers the "Authorize" button in the interactive /docs page.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")

DbSession = Annotated[Session, Depends(get_db)]

_credentials_error = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Could not validate credentials",
    headers={"WWW-Authenticate": "Bearer"},
)


def get_current_user(token: Annotated[str, Depends(oauth2_scheme)], db: DbSession) -> User:
    try:
        user_id = decode_access_token(token)
    except jwt.InvalidTokenError:
        raise _credentials_error
    user = db.get(User, user_id)
    if user is None:  # account deleted after the token was issued
        raise _credentials_error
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


GovernmentUser = Annotated[User, Depends(require_role(UserRole.GOVERNMENT))]
CitizenUser = Annotated[User, Depends(require_role(UserRole.CITIZEN))]
