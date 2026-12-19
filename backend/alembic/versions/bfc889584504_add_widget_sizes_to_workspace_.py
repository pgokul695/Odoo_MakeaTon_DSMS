"""add widget_sizes to workspace_preferences

Revision ID: bfc889584504
Revises: 9aff8605d072
Create Date: 2026-12-19 22:53:23.325970

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'bfc889584504'
down_revision: Union[str, Sequence[str], None] = '9aff8605d072'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'workspace_preferences',
        sa.Column('widget_sizes', sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('workspace_preferences', 'widget_sizes')
