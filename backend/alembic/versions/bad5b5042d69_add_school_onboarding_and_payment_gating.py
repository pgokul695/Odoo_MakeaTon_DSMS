"""add_school_onboarding_and_payment_gating

Revision ID: bad5b5042d69
Revises: bfc889584504
Create Date: 2026-12-20 03:28:30.301098

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'bad5b5042d69'
down_revision: Union[str, Sequence[str], None] = 'bfc889584504'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('school_billing_configs', sa.Column('online_payments_enabled', sa.Boolean(), server_default='false', nullable=False))
    op.execute("UPDATE school_billing_configs SET online_payments_enabled = true")

    op.add_column('schools', sa.Column('active', sa.Boolean(), server_default='true', nullable=False))
    op.add_column('schools', sa.Column('contact_email', sa.String(), nullable=True))
    op.add_column('schools', sa.Column('contact_phone', sa.String(), nullable=True))
    op.add_column('schools', sa.Column('address', sa.String(), nullable=True))
    op.add_column('schools', sa.Column('city', sa.String(), nullable=True))
    op.add_column('schools', sa.Column('state', sa.String(), nullable=True))
    op.add_column('schools', sa.Column('country', sa.String(), nullable=True))
    op.add_column('schools', sa.Column('registration_reference', sa.String(), nullable=True))
    op.add_column('schools', sa.Column('terms_accepted_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('schools', sa.Column('onboarding_dismissed', sa.Boolean(), server_default='false', nullable=False))
    op.add_column('schools', sa.Column('operating_hours_configured', sa.Boolean(), server_default='false', nullable=False))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('schools', 'operating_hours_configured')
    op.drop_column('schools', 'onboarding_dismissed')
    op.drop_column('schools', 'terms_accepted_at')
    op.drop_column('schools', 'registration_reference')
    op.drop_column('schools', 'country')
    op.drop_column('schools', 'state')
    op.drop_column('schools', 'city')
    op.drop_column('schools', 'address')
    op.drop_column('schools', 'contact_phone')
    op.drop_column('schools', 'contact_email')
    op.drop_column('schools', 'active')
    op.drop_column('school_billing_configs', 'online_payments_enabled')
