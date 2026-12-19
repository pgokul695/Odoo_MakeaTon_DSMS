"""add_multi_branch_tables_and_columns

Revision ID: 2b136405caaa
Revises: d8f9cf937b97
Create Date: 2026-12-19 21:13:50.875304

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2b136405caaa'
down_revision: Union[str, Sequence[str], None] = 'd8f9cf937b97'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


import uuid


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "branches",
        sa.Column("school_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("is_primary", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("address", sa.String(), nullable=True),
        sa.Column("lat", sa.Float(), nullable=True),
        sa.Column("lon", sa.Float(), nullable=True),
        sa.Column("phone", sa.String(), nullable=True),
        sa.Column("email", sa.String(), nullable=True),
        sa.Column("operating_hours", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("service_areas", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("available_categories", sa.JSON(), nullable=False, server_default='["car","two_wheeler"]'),
        sa.Column("manager_member_id", sa.Uuid(), nullable=True),
        sa.Column("active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["school_id", "manager_member_id"], ["memberships.school_id", "memberships.id"]),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("school_id", "code"),
        sa.UniqueConstraint("school_id", "id"),
    )
    op.create_table(
        "branch_memberships",
        sa.Column("school_id", sa.Uuid(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("is_primary", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("branch_role", sa.String(), server_default="office", nullable=False),
        sa.Column("active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["school_id", "branch_id"], ["branches.school_id", "branches.id"]),
        sa.ForeignKeyConstraint(["school_id", "member_id"], ["memberships.school_id", "memberships.id"]),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("school_id", "branch_id", "member_id"),
    )
    op.create_table(
        "vehicle_branch_transfers",
        sa.Column("school_id", sa.Uuid(), nullable=False),
        sa.Column("vehicle_id", sa.Uuid(), nullable=False),
        sa.Column("from_branch_id", sa.Uuid(), nullable=True),
        sa.Column("to_branch_id", sa.Uuid(), nullable=False),
        sa.Column("transferred_by_member_id", sa.Uuid(), nullable=False),
        sa.Column("odometer_km", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(), server_default="COMPLETED", nullable=False),
        sa.Column("notes", sa.String(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["school_id", "from_branch_id"], ["branches.school_id", "branches.id"]),
        sa.ForeignKeyConstraint(["school_id", "to_branch_id"], ["branches.school_id", "branches.id"]),
        sa.ForeignKeyConstraint(["school_id", "transferred_by_member_id"], ["memberships.school_id", "memberships.id"]),
        sa.ForeignKeyConstraint(["school_id", "vehicle_id"], ["vehicles.school_id", "vehicles.id"]),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    branch_tables = (
        "instructors",
        "enquiries",
        "enrollments",
        "vehicles",
        "vehicle_expenses",
        "scheduled_lessons",
        "invoices",
        "payments",
        "interest_forms",
    )
    for tbl in branch_tables:
        op.add_column(tbl, sa.Column("branch_id", sa.Uuid(), nullable=True))
    op.add_column(
        "workspace_preferences",
        sa.Column("selected_branch_id", sa.Uuid(), nullable=True),
    )

    # Non-destructive default primary branch backfill for existing schools
    conn = op.get_bind()
    schools = conn.execute(sa.text("SELECT id, name FROM schools")).fetchall()
    for sid, sname in schools:
        bid = uuid.uuid4()
        conn.execute(
            sa.text(
                "INSERT INTO branches (id, school_id, code, name, is_primary, operating_hours, service_areas, available_categories, active) "
                "VALUES (:id, :sid, 'MAIN', :name, true, '{}', '[]', '[\"car\",\"two_wheeler\"]', true)"
            ),
            {"id": bid, "sid": sid, "name": f"{sname} — Main Branch"},
        )
        for tbl in (*branch_tables, "simulator_bays"):
            conn.execute(
                sa.text(f"UPDATE {tbl} SET branch_id = :bid WHERE school_id = :sid AND branch_id IS NULL"),
                {"bid": bid, "sid": sid},
            )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("workspace_preferences", "selected_branch_id")
    for tbl in (
        "interest_forms",
        "payments",
        "invoices",
        "scheduled_lessons",
        "vehicle_expenses",
        "vehicles",
        "enrollments",
        "enquiries",
        "instructors",
    ):
        op.drop_column(tbl, "branch_id")
    op.drop_table("vehicle_branch_transfers")
    op.drop_table("branch_memberships")
    op.drop_table("branches")
