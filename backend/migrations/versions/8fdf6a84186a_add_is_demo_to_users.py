"""add is_demo to users

Revision ID: 8fdf6a84186a
Revises: 00dd7d63b90c
Create Date: 2026-12-22 14:59:20.080922

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8fdf6a84186a'
down_revision: Union[str, Sequence[str], None] = '00dd7d63b90c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Existing accounts get false from the server default, so no backfill is needed.
    op.add_column('users', sa.Column('is_demo', sa.Boolean(), server_default=sa.text('false'), nullable=False))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('users', 'is_demo')
