from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm

from deps import DbSession
from models.enums import UserRole
from schemas.auth import Token
from schemas.user import UserCreate, UserRead
from security import create_access_token
from services import users as user_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register(payload: UserCreate, db: DbSession):
    """Public signup. Always creates a citizen; government accounts come from the admin script."""
    try:
        return user_service.create_user(
            db,
            name=payload.name,
            email=payload.email,
            password=payload.password,
            role=UserRole.CITIZEN,
        )
    except user_service.EmailAlreadyRegisteredError:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Email is already registered")


@router.post("/login", response_model=Token)
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], db: DbSession):
    """OAuth2 password flow. The form field is called `username`; send the email in it."""
    user = user_service.authenticate(db, form.username, form.password)
    if user is None:
        # Same message for unknown email and wrong password: don't reveal which.
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return Token(access_token=create_access_token(user.id))
