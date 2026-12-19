"""add_enrollment_approval_policy_to_billing_config

Revision ID: eec699bebb59
Revises: 2e5b9eaa60c2
Create Date: 2026-12-19 20:04:10.781408

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'eec699bebb59'
down_revision: Union[str, Sequence[str], None] = '2e5b9eaa60c2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "school_billing_configs",
        sa.Column(
            "enrollment_approval_policy",
            sa.String(),
            server_default="manual",
            nullable=False,
        ),
    )
    op.add_column(
        "school_billing_configs",
        sa.Column(
            "min_activation_payment_paise",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("school_billing_configs", "min_activation_payment_paise")
    op.drop_column("school_billing_configs", "enrollment_approval_policy")
