from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from deps import CurrentUser, DbSession, GovernmentUser
from models import User
from models.enums import UserRole
from schemas.user import PasswordChange, UserRead, UserUpdate
from security import verify_password
from services import users as user_service

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserRead)
def read_me(user: CurrentUser):
    return user


@router.patch("/me", response_model=UserRead)
def update_me(payload: UserUpdate, user: CurrentUser, db: DbSession):
    user.name = payload.name
    db.commit()
    db.refresh(user)
    return user


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
def change_my_password(payload: PasswordChange, user: CurrentUser, db: DbSession):
    # Require the current password so a stolen token alone can't take over the account.
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    user_service.change_password(db, user, payload.new_password)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_me(user: CurrentUser, db: DbSession):
    """Delete your account. A citizen's responses are deleted with it (ON DELETE CASCADE)."""
    try:
        user_service.delete_user(db, user)
    except user_service.UserOwnsSurveysError:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="Delete or reassign your surveys before deleting your account",
        )


@router.get("", response_model=list[UserRead])
def list_users(
    _: GovernmentUser,
    db: DbSession,
    role: UserRole | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """Government only."""
    query = select(User).order_by(User.id).limit(limit).offset(offset)
    if role is not None:
        query = query.where(User.role == role)
    return db.scalars(query).all()


@router.get("/{user_id}", response_model=UserRead)
def read_user(user_id: int, current: CurrentUser, db: DbSession):
    """Government users can view anyone; citizens only themselves."""
    if current.role is not UserRole.GOVERNMENT and current.id != user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="You can only view your own account")
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="User not found")
    return user
