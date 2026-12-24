from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, field_validator

from models.enums import UserRole
from security import BCRYPT_MAX_BYTES


def _check_password_bytes(value: str) -> str:
    if len(value.encode()) > BCRYPT_MAX_BYTES:
        raise ValueError(f"Password must be at most {BCRYPT_MAX_BYTES} bytes")
    return value


Password = Annotated[
    str,
    Field(min_length=8, max_length=BCRYPT_MAX_BYTES),
    AfterValidator(_check_password_bytes),
]
Name = Annotated[str, Field(min_length=1, max_length=100)]


class UserCreate(BaseModel):
    """Public signup. There is deliberately no `role` field: signups are citizens."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Name
    email: EmailStr
    password: Password

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.lower()


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Name


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str
    new_password: Password


class UserRead(BaseModel):
    """What the API returns about a user. Never includes password_hash."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: EmailStr
    role: UserRole
    is_demo: bool
    is_guest: bool
    created_at: datetime
