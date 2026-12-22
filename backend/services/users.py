"""User business logic, shared by the API routes and the admin CLI script."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models import User
from models.enums import UserRole
from security import hash_password, verify_password


class EmailAlreadyRegisteredError(Exception):
    pass


class UserOwnsSurveysError(Exception):
    pass


def get_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email.lower()))


def create_user(
    db: Session, *, name: str, email: str, password: str, role: UserRole, is_demo: bool = False
) -> User:
    user = User(
        name=name,
        email=email.lower(),
        password_hash=hash_password(password),
        role=role,
        is_demo=is_demo,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        # Rely on the unique index rather than checking first: a check-then-insert
        # has a race when two signups for the same email arrive together.
        if "ix_users_email" in str(exc.orig):
            raise EmailAlreadyRegisteredError(email) from exc
        raise
    db.refresh(user)
    return user


def authenticate(db: Session, email: str, password: str) -> User | None:
    user = get_user_by_email(db, email)
    # verify_password(None) still runs bcrypt, so unknown emails aren't faster.
    if not verify_password(password, user.password_hash if user else None):
        return None
    return user


def change_password(db: Session, user: User, new_password: str) -> None:
    user.password_hash = hash_password(new_password)
    db.commit()


def delete_user(db: Session, user: User) -> None:
    db.delete(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if "surveys_created_by_fkey" in str(exc.orig):
            raise UserOwnsSurveysError(user.id) from exc
        raise
