"""reports

Revision ID: 2662565972dd
Revises: d0b71fc43341
Create Date: 2026-12-15 13:12:27.864246
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '2662565972dd'
down_revision: str | Sequence[str] | None = 'd0b71fc43341'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('reports',
    sa.Column('session_id', sa.Uuid(), nullable=False),
    sa.Column('score', sa.Double(), nullable=True),
    sa.Column('body', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['session_id'], ['interview_sessions.id'], name=op.f('fk_reports_session_id_interview_sessions'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('session_id', name=op.f('pk_reports'))
    )
    op.add_column('questions', sa.Column('criterion', sa.Text(), server_default='Корректность и полнота ответа', nullable=False))


def downgrade() -> None:
    op.drop_column('questions', 'criterion')
    op.drop_table('reports')
