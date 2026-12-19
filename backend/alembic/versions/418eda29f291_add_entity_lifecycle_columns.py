"""add entity lifecycle columns

Revision ID: 418eda29f291
Revises: 60c6a5f28543
Create Date: 2026-12-19 22:30:40.742494

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '418eda29f291'
down_revision: Union[str, Sequence[str], None] = '60c6a5f28543'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('courses', sa.Column('lifecycle_status', sa.String(), server_default='active', nullable=False))
    op.execute("UPDATE courses SET lifecycle_status = CASE WHEN active THEN 'active' ELSE 'paused' END")

    op.add_column('instructors', sa.Column('status_reason', sa.String(), nullable=True))
    op.add_column('instructors', sa.Column('status_effective_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('instructors', sa.Column('status_notes', sa.String(), nullable=True))

    op.add_column('learners', sa.Column('lifecycle_status', sa.String(), server_default='active', nullable=False))
    op.add_column('learners', sa.Column('status_reason', sa.String(), nullable=True))
    op.add_column('learners', sa.Column('status_effective_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('learners', sa.Column('status_notes', sa.String(), nullable=True))

    op.add_column('memberships', sa.Column('status', sa.String(), server_default='active', nullable=False))
    op.execute("UPDATE memberships SET status = CASE WHEN active THEN 'active' ELSE 'suspended' END")

    op.add_column('vehicles', sa.Column('status_reason', sa.String(), nullable=True))
    op.add_column('vehicles', sa.Column('status_effective_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('vehicles', sa.Column('status_notes', sa.String(), nullable=True))
    op.add_column('vehicles', sa.Column('disposal_date', sa.Date(), nullable=True))
    op.add_column('vehicles', sa.Column('disposal_notes', sa.String(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('vehicles', 'disposal_notes')
    op.drop_column('vehicles', 'disposal_date')
    op.drop_column('vehicles', 'status_notes')
    op.drop_column('vehicles', 'status_effective_at')
    op.drop_column('vehicles', 'status_reason')
    op.drop_column('memberships', 'status')
    op.drop_column('learners', 'status_notes')
    op.drop_column('learners', 'status_effective_at')
    op.drop_column('learners', 'status_reason')
    op.drop_column('learners', 'lifecycle_status')
    op.drop_column('instructors', 'status_notes')
    op.drop_column('instructors', 'status_effective_at')
    op.drop_column('instructors', 'status_reason')
    op.drop_column('courses', 'lifecycle_status')
