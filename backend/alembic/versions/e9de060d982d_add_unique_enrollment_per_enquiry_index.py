"""add unique enrollment per enquiry index

Revision ID: e9de060d982d
Revises: 79f867e26e0d
Create Date: 2026-12-19 18:12:00.804922

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e9de060d982d'
down_revision: Union[str, Sequence[str], None] = '79f867e26e0d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_index(
        "uq_enrollments_school_enquiry",
        "enrollments",
        ["school_id", "enquiry_id"],
        unique=True,
        postgresql_where=sa.text("enquiry_id IS NOT NULL"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("uq_enrollments_school_enquiry", table_name="enrollments")
