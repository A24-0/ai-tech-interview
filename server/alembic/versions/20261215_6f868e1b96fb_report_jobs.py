"""report_jobs

Revision ID: 6f868e1b96fb
Revises: 2662565972dd
Create Date: 2026-12-15 13:57:48.644472
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '6f868e1b96fb'
down_revision: str | Sequence[str] | None = '2662565972dd'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('report_jobs',
    sa.Column('session_id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('lease_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('failed', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['session_id'], ['interview_sessions.id'], name=op.f('fk_report_jobs_session_id_interview_sessions'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('session_id', name=op.f('pk_report_jobs'))
    )
    op.create_index(op.f('ix_report_jobs_created_at'), 'report_jobs', ['created_at'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_report_jobs_created_at'), table_name='report_jobs')
    op.drop_table('report_jobs')
