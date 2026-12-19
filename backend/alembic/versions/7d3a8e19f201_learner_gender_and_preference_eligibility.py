"""learner_gender_and_preference_eligibility

Revision ID: 7d3a8e19f201
Revises: 6c22c2208448
Create Date: 2026-12-19 19:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '7d3a8e19f201'
down_revision: Union[str, Sequence[str], None] = '6c22c2208448'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'instructors',
        sa.Column('accommodation_participating', sa.Boolean(), server_default='true', nullable=False),
    )
    op.add_column(
        'learners',
        sa.Column('gender', sa.String(), server_default='not_specified', nullable=False),
    )
    op.add_column(
        'learners',
        sa.Column('preference_review_required', sa.Boolean(), server_default='false', nullable=False),
    )
    op.add_column(
        'enquiries',
        sa.Column('gender', sa.String(), server_default='not_specified', nullable=False),
    )
    # Audit/flag any historical inconsistent preferences without modifying confirmed lessons
    op.execute(
        "UPDATE learners SET preference_review_required = true "
        "WHERE instructor_preference IN ('prefer_woman', 'woman_only') AND gender != 'woman'"
    )


def downgrade() -> None:
    op.drop_column('enquiries', 'gender')
    op.drop_column('learners', 'preference_review_required')
    op.drop_column('learners', 'gender')
    op.drop_column('instructors', 'accommodation_participating')
