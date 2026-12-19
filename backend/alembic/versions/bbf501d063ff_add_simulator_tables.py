"""add_simulator_tables

Revision ID: bbf501d063ff
Revises: 60c6a5f28543
Create Date: 2026-12-19 21:06:35.979317

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'bbf501d063ff'
down_revision: Union[str, Sequence[str], None] = '60c6a5f28543'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "simulator_bays",
        sa.Column("school_id", sa.Uuid(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=True),
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("vehicle_category", sa.String(), server_default="car", nullable=False),
        sa.Column("status", sa.String(), server_default="ACTIVE", nullable=False),
        sa.Column("notes", sa.String(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status in ('ACTIVE','MAINTENANCE','INACTIVE')"),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("school_id", "code"),
        sa.UniqueConstraint("school_id", "id"),
    )
    op.create_index("ix_simulator_bays_school_id", "simulator_bays", ["school_id"])

    op.create_table(
        "simulator_sessions",
        sa.Column("school_id", sa.Uuid(), nullable=False),
        sa.Column("bay_id", sa.Uuid(), nullable=False),
        sa.Column("learner_id", sa.Uuid(), nullable=False),
        sa.Column("enrollment_id", sa.Uuid(), nullable=True),
        sa.Column("instructor_id", sa.Uuid(), nullable=True),
        sa.Column("scheduled_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scheduled_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(), server_default="SCHEDULED", nullable=False),
        sa.Column("competency_score", sa.Integer(), nullable=True),
        sa.Column("notes", sa.String(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status in ('SCHEDULED','COMPLETED','CANCELLED','NO_SHOW')"),
        sa.CheckConstraint("scheduled_end > scheduled_start"),
        sa.ForeignKeyConstraint(["school_id", "bay_id"], ["simulator_bays.school_id", "simulator_bays.id"]),
        sa.ForeignKeyConstraint(["school_id", "enrollment_id"], ["enrollments.school_id", "enrollments.id"]),
        sa.ForeignKeyConstraint(["school_id", "instructor_id"], ["instructors.school_id", "instructors.member_id"]),
        sa.ForeignKeyConstraint(["school_id", "learner_id"], ["learners.school_id", "learners.member_id"]),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_simulator_sessions_school_id", "simulator_sessions", ["school_id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_simulator_sessions_school_id", table_name="simulator_sessions")
    op.drop_table("simulator_sessions")
    op.drop_index("ix_simulator_bays_school_id", table_name="simulator_bays")
    op.drop_table("simulator_bays")
