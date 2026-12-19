"""billing_partial_payment_policy

Revision ID: 8f2b1c4d9a10
Revises: 7d3a8e19f201
Create Date: 2026-12-19 19:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '8f2b1c4d9a10'
down_revision: Union[str, Sequence[str], None] = '7d3a8e19f201'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'school_billing_configs',
        sa.Column('allow_partial_payments', sa.Boolean(), server_default='true', nullable=False),
    )
    op.add_column(
        'school_billing_configs',
        sa.Column('min_installment_paise', sa.Integer(), server_default='100', nullable=False),
    )
    op.add_column(
        'school_billing_configs',
        sa.Column(
            'require_full_payment_before_training',
            sa.Boolean(),
            server_default='false',
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column('school_billing_configs', 'require_full_payment_before_training')
    op.drop_column('school_billing_configs', 'min_installment_paise')
    op.drop_column('school_billing_configs', 'allow_partial_payments')
