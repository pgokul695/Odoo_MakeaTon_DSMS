"""merge entity lifecycle and extended operations migrations

Revision ID: 9aff8605d072
Revises: 418eda29f291, f30c3a348882
Create Date: 2026-12-19 22:45:34.542400

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9aff8605d072'
down_revision: Union[str, Sequence[str], None] = ('418eda29f291', 'f30c3a348882')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
