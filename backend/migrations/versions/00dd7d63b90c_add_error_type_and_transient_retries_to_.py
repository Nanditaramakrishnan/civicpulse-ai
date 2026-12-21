"""add error_type and transient_retries to analysis_reports

Revision ID: 00dd7d63b90c
Revises: d25edc7f738f
Create Date: 2026-12-21 16:31:25.768664

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '00dd7d63b90c'
down_revision: Union[str, Sequence[str], None] = 'd25edc7f738f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('analysis_reports', sa.Column('error_type', sa.String(length=20), nullable=True))
    op.add_column(
        'analysis_reports',
        sa.Column('transient_retries', postgresql.JSONB(astext_type=sa.Text()),
                  server_default=sa.text("'[]'::jsonb"), nullable=False),
    )
    # Backfill existing failed runs before the "failed => error_type" rule applies.
    op.execute(
        "UPDATE analysis_reports SET error_type = CASE "
        "WHEN error LIKE 'invalid report%' THEN 'invalid_output' "
        "WHEN error = 'model refused the request' THEN 'refusal' "
        "ELSE 'provider_error' END "
        "WHERE status = 'failed'"
    )
    # Autogenerate does not emit CHECK constraints for added columns; written by hand.
    op.create_check_constraint(
        op.f('ck_analysis_reports_error_type'), 'analysis_reports',
        "error_type IN ('invalid_output', 'refusal', 'transient', 'provider_error')",
    )
    op.create_check_constraint(
        op.f('ck_analysis_reports_error_type_matches_status'), 'analysis_reports',
        "(status = 'failed') = (error_type IS NOT NULL)",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f('ck_analysis_reports_error_type_matches_status'), 'analysis_reports', type_='check')
    op.drop_constraint(op.f('ck_analysis_reports_error_type'), 'analysis_reports', type_='check')
    op.drop_column('analysis_reports', 'transient_retries')
    op.drop_column('analysis_reports', 'error_type')
