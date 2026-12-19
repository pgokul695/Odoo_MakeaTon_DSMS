"""add_payroll_tables

Revision ID: d8f9cf937b97
Revises: bbf501d063ff
Create Date: 2026-12-19 21:08:39.879412

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd8f9cf937b97'
down_revision: Union[str, Sequence[str], None] = 'bbf501d063ff'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "staff_payroll_profiles",
        sa.Column("school_id", sa.Uuid(), nullable=False),
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=True),
        sa.Column("employment_type", sa.String(), server_default="full_time", nullable=False),
        sa.Column("base_salary_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("per_lesson_bonus_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("base_salary_paise >= 0"),
        sa.ForeignKeyConstraint(["school_id", "member_id"], ["memberships.school_id", "memberships.id"]),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("school_id", "member_id"),
    )
    op.create_table(
        "payroll_runs",
        sa.Column("school_id", sa.Uuid(), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("status", sa.String(), server_default="DRAFT", nullable=False),
        sa.Column("total_gross_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_by_member_id", sa.Uuid(), nullable=False),
        sa.Column("approved_by_member_id", sa.Uuid(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status in ('DRAFT','APPROVED','PAID')"),
        sa.ForeignKeyConstraint(["school_id", "approved_by_member_id"], ["memberships.school_id", "memberships.id"]),
        sa.ForeignKeyConstraint(["school_id", "created_by_member_id"], ["memberships.school_id", "memberships.id"]),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("school_id", "id"),
        sa.UniqueConstraint("school_id", "period_start", "period_end"),
    )
    op.create_table(
        "payroll_line_items",
        sa.Column("school_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=True),
        sa.Column("base_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("lesson_earnings_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("deductions_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("net_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("status", sa.String(), server_default="PENDING", nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["school_id", "member_id"], ["memberships.school_id", "memberships.id"]),
        sa.ForeignKeyConstraint(["school_id", "run_id"], ["payroll_runs.school_id", "payroll_runs.id"]),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("school_id", "run_id", "member_id"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("payroll_line_items")
    op.drop_table("payroll_runs")
    op.drop_table("staff_payroll_profiles")
