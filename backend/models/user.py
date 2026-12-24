from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Enum, String, false, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base
from models.enums import UserRole, enum_values

if TYPE_CHECKING:
    from models.response import Response
    from models.survey import Survey


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        index=True,
        nullable=False,
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    # Stored as VARCHAR + CHECK constraint (not a native Postgres ENUM type),
    # so adding a role later is a simple constraint change.
    role: Mapped[UserRole] = mapped_column(
        Enum(
            UserRole,
            native_enum=False,
            create_constraint=True,
            length=20,
            name="role",
            values_callable=enum_values,
        ),
        nullable=False,
    )
    # Shared public demo account: may read everything a government user can,
    # but every write is refused (see deps.get_current_user).
    is_demo: Mapped[bool] = mapped_column(Boolean, server_default=false(), nullable=False)
    # Temporary citizen created for a demo visitor (POST /auth/guest). No usable
    # password; deleted with its responses by the daily demo cleanup.
    is_guest: Mapped[bool] = mapped_column(Boolean, server_default=false(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Government users own surveys; the DB blocks deleting a user who still owns any.
    surveys: Mapped[list[Survey]] = relationship(
        back_populates="creator",
        passive_deletes="all",
    )
    # Responses are owned by the citizen: deleted with them. Loaded ones are deleted
    # by the ORM; unloaded ones by the DB (ON DELETE CASCADE) without loading them.
    responses: Mapped[list[Response]] = relationship(
        back_populates="citizen",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
