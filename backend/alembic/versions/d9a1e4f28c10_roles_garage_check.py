"""roles garage check

Revision ID: d9a1e4f28c10
Revises: 080c3f777da7
Create Date: 2026-12-19 13:18:00.000000

"""

from typing import Sequence, Union

from alembic import op

revision: str = "d9a1e4f28c10"
down_revision: Union[str, Sequence[str], None] = "080c3f777da7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE roles DROP CONSTRAINT IF EXISTS roles_role_check")
    op.execute("ALTER TABLE roles DROP CONSTRAINT IF EXISTS ck_roles_role")
    op.create_check_constraint(
        "ck_roles_role",
        "roles",
        "role in ('owner','admin','office','instructor','student','parent','mechanic','garage_manager')",
    )


def downgrade() -> None:
    op.execute("ALTER TABLE roles DROP CONSTRAINT IF EXISTS ck_roles_role")
    op.create_check_constraint(
        "roles_role_check",
        "roles",
        "role in ('owner','admin','office','instructor','student','parent')",
    )
