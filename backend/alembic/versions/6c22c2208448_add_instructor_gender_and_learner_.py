"""add_instructor_gender_and_learner_preferences

Revision ID: 6c22c2208448
Revises: e9de060d982d
Create Date: 2026-12-19 18:33:51.983908

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6c22c2208448'
down_revision: Union[str, Sequence[str], None] = 'e9de060d982d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('enquiries', sa.Column('instructor_preference', sa.String(), server_default='no_preference', nullable=False))
    op.add_column('enrollments', sa.Column('instructor_preference', sa.String(), nullable=True))
    op.add_column('learners', sa.Column('instructor_preference', sa.String(), server_default='no_preference', nullable=False))
    op.add_column('schedule_recovery_cases', sa.Column('requires_preference_confirmation', sa.Boolean(), server_default='false', nullable=False))
    op.add_column('schedule_recovery_cases', sa.Column('preference_exception_note', sa.String(), nullable=True))
    op.add_column('scheduled_lessons', sa.Column('instructor_preference_snapshot', sa.String(), server_default='no_preference', nullable=False))
    op.add_column('scheduled_lessons', sa.Column('preference_exception_accepted', sa.Boolean(), server_default='false', nullable=False))
    op.add_column('scheduled_lessons', sa.Column('preference_exception_note', sa.String(), nullable=True))

    op.execute("UPDATE instructors SET gender = 'not_specified' WHERE gender IS NULL OR trim(gender) = ''")
    op.execute("UPDATE instructors SET gender = 'woman' WHERE lower(gender) = 'female'")
    op.execute("UPDATE instructors SET gender = 'man' WHERE lower(gender) = 'male'")
    op.execute("UPDATE instructors SET gender = 'prefer_not_to_disclose' WHERE lower(gender) = 'prefer_not_to_say'")
    op.alter_column(
        'instructors',
        'gender',
        existing_type=sa.VARCHAR(),
        server_default='not_specified',
        nullable=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column(
        'instructors',
        'gender',
        existing_type=sa.VARCHAR(),
        server_default=None,
        nullable=True,
    )
    op.drop_column('scheduled_lessons', 'preference_exception_note')
    op.drop_column('scheduled_lessons', 'preference_exception_accepted')
    op.drop_column('scheduled_lessons', 'instructor_preference_snapshot')
    op.drop_column('schedule_recovery_cases', 'preference_exception_note')
    op.drop_column('schedule_recovery_cases', 'requires_preference_confirmation')
    op.drop_column('learners', 'instructor_preference')
    op.drop_column('enrollments', 'instructor_preference')
    op.drop_column('enquiries', 'instructor_preference')
