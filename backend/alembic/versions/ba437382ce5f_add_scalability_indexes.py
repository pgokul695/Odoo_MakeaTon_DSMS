"""add_scalability_indexes

Revision ID: ba437382ce5f
Revises: 9afef1090108
Create Date: 2026-12-19 15:48:49.745533

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ba437382ce5f'
down_revision: Union[str, Sequence[str], None] = '9afef1090108'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_index("ix_learners_school_created", "learners", ["school_id", "created"], if_not_exists=True)
    op.create_index("ix_enquiries_school_status_created", "enquiries", ["school_id", "status", "created"], if_not_exists=True)
    op.create_index("ix_enrollments_school_status_created", "enrollments", ["school_id", "status", "created"], if_not_exists=True)
    op.create_index("ix_lessons_school_start", "scheduled_lessons", ["school_id", "planned_start_at"], if_not_exists=True)
    op.create_index("ix_lessons_school_status_start", "scheduled_lessons", ["school_id", "status", "planned_start_at"], if_not_exists=True)
    op.create_index("ix_invoices_school_issue_date", "invoices", ["school_id", "issue_date"], if_not_exists=True)
    op.create_index("ix_payments_school_received_at", "payments", ["school_id", "received_at"], if_not_exists=True)
    op.create_index("ix_notifications_user_school_created", "notifications", ["user_id", "school_id", "created"], if_not_exists=True)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_notifications_user_school_created", table_name="notifications", if_exists=True)
    op.drop_index("ix_payments_school_received_at", table_name="payments", if_exists=True)
    op.drop_index("ix_invoices_school_issue_date", table_name="invoices", if_exists=True)
    op.drop_index("ix_lessons_school_status_start", table_name="scheduled_lessons", if_exists=True)
    op.drop_index("ix_lessons_school_start", table_name="scheduled_lessons", if_exists=True)
    op.drop_index("ix_enrollments_school_status_created", table_name="enrollments", if_exists=True)
    op.drop_index("ix_enquiries_school_status_created", table_name="enquiries", if_exists=True)
    op.drop_index("ix_learners_school_created", table_name="learners", if_exists=True)
