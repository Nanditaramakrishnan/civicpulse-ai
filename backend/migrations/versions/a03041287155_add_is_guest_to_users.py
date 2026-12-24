"""add is_guest to users

Revision ID: a03041287155
Revises: 8fdf6a84186a
Create Date: 2026-12-24 13:51:07.259255

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a03041287155'
down_revision: Union[str, Sequence[str], None] = '8fdf6a84186a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Existing accounts get false from the server default, so no backfill is needed.
    op.add_column('users', sa.Column('is_guest', sa.Boolean(), server_default=sa.text('false'), nullable=False))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('users', 'is_guest')
