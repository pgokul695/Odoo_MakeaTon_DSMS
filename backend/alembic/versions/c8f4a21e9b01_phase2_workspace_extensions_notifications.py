"""phase2 workspace extensions notifications

Revision ID: c8f4a21e9b01
Revises: 73b66f6123e3
Create Date: 2026-12-19 12:10:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c8f4a21e9b01"
down_revision: Union[str, Sequence[str], None] = "73b66f6123e3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "preferences",
        sa.Column(
            "density",
            sa.String(),
            server_default="comfortable",
            nullable=False,
        ),
    )
    op.add_column(
        "preferences",
        sa.Column(
            "reduced_motion",
            sa.String(),
            server_default="system",
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_preferences_density",
        "preferences",
        "density in ('comfortable','compact')",
    )
    op.create_check_constraint(
        "ck_preferences_reduced_motion",
        "preferences",
        "reduced_motion in ('system','reduce','no-preference')",
    )

    op.create_table(
        "workspace_preferences",
        sa.Column("school_id", sa.Uuid(), nullable=False),
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("pinned_actions", sa.JSON(), nullable=True),
        sa.Column("widget_order", sa.JSON(), nullable=True),
        sa.Column("hidden_widgets", sa.JSON(), nullable=False),
        sa.Column(
            "sidebar_collapsed",
            sa.Boolean(),
            server_default="false",
            nullable=False,
        ),
        sa.Column("default_destination", sa.String(), nullable=True),
        sa.Column("recent_destinations", sa.JSON(), nullable=False),
        sa.Column(
            "updated",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"]),
        sa.ForeignKeyConstraint(
            ["school_id", "member_id"],
            ["memberships.school_id", "memberships.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("school_id", "member_id"),
    )
    op.create_index(
        op.f("ix_workspace_preferences_school_id"),
        "workspace_preferences",
        ["school_id"],
        unique=False,
    )

    op.create_table(
        "school_extensions",
        sa.Column("school_id", sa.Uuid(), nullable=False),
        sa.Column("extension_id", sa.String(), nullable=False),
        sa.Column(
            "enabled",
            sa.Boolean(),
            server_default="false",
            nullable=False,
        ),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column(
            "config_version",
            sa.Integer(),
            server_default="1",
            nullable=False,
        ),
        sa.Column(
            "updated",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("school_id", "extension_id"),
    )
    op.create_index(
        op.f("ix_school_extensions_school_id"),
        "school_extensions",
        ["school_id"],
        unique=False,
    )

    op.create_table(
        "notifications",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("school_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("body", sa.String(), nullable=False),
        sa.Column("route", sa.String(), nullable=True),
        sa.Column("entity_type", sa.String(), nullable=True),
        sa.Column("entity_id", sa.Uuid(), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_notifications_school_id"),
        "notifications",
        ["school_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_notifications_user_id"),
        "notifications",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_notifications_user_id"), table_name="notifications")
    op.drop_index(op.f("ix_notifications_school_id"), table_name="notifications")
    op.drop_table("notifications")

    op.drop_index(op.f("ix_school_extensions_school_id"), table_name="school_extensions")
    op.drop_table("school_extensions")

    op.drop_index(
        op.f("ix_workspace_preferences_school_id"),
        table_name="workspace_preferences",
    )
    op.drop_table("workspace_preferences")

    op.drop_constraint("ck_preferences_reduced_motion", "preferences", type_="check")
    op.drop_constraint("ck_preferences_density", "preferences", type_="check")
    op.drop_column("preferences", "reduced_motion")
    op.drop_column("preferences", "density")
