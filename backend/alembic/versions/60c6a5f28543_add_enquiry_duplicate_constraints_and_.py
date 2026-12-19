"""add_enquiry_duplicate_constraints_and_reconciliation

Revision ID: 60c6a5f28543
Revises: eec699bebb59
Create Date: 2026-12-19 20:23:14.981273

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '60c6a5f28543'
down_revision: Union[str, Sequence[str], None] = 'eec699bebb59'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "enquiries",
        sa.Column("duplicate_of_enquiry_id", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "enquiries",
        sa.Column(
            "distinct_person_confirmed",
            sa.Boolean(),
            server_default="false",
            nullable=False,
        ),
    )
    # Reconcile any existing active exact duplicates by phone_normalized + course_id
    op.execute(
        """
        WITH ranked AS (
            SELECT
                id,
                FIRST_VALUE(id) OVER (
                    PARTITION BY school_id, phone_normalized, COALESCE(course_id, '00000000-0000-0000-0000-000000000000'::uuid)
                    ORDER BY created ASC, id ASC
                ) AS canonical_id,
                ROW_NUMBER() OVER (
                    PARTITION BY school_id, phone_normalized, COALESCE(course_id, '00000000-0000-0000-0000-000000000000'::uuid)
                    ORDER BY created ASC, id ASC
                ) AS rn
            FROM enquiries
            WHERE phone_normalized IS NOT NULL
              AND duplicate_of_enquiry_id IS NULL
              AND distinct_person_confirmed = false
              AND status NOT IN ('CLOSED', 'NOT_INTERESTED', 'CONVERTED')
        )
        UPDATE enquiries e
        SET status = 'CLOSED',
            duplicate_of_enquiry_id = r.canonical_id,
            notes = COALESCE(e.notes || E'\n', '') || 'Archived during duplicate integrity reconciliation.'
        FROM ranked r
        WHERE e.id = r.id AND r.rn > 1;
        """
    )
    # Reconcile any remaining active exact duplicates by lower(email) + course_id
    op.execute(
        """
        WITH ranked AS (
            SELECT
                id,
                FIRST_VALUE(id) OVER (
                    PARTITION BY school_id, lower(email), COALESCE(course_id, '00000000-0000-0000-0000-000000000000'::uuid)
                    ORDER BY created ASC, id ASC
                ) AS canonical_id,
                ROW_NUMBER() OVER (
                    PARTITION BY school_id, lower(email), COALESCE(course_id, '00000000-0000-0000-0000-000000000000'::uuid)
                    ORDER BY created ASC, id ASC
                ) AS rn
            FROM enquiries
            WHERE email IS NOT NULL
              AND duplicate_of_enquiry_id IS NULL
              AND distinct_person_confirmed = false
              AND status NOT IN ('CLOSED', 'NOT_INTERESTED', 'CONVERTED')
        )
        UPDATE enquiries e
        SET status = 'CLOSED',
            duplicate_of_enquiry_id = r.canonical_id,
            notes = COALESCE(e.notes || E'\n', '') || 'Archived during duplicate integrity reconciliation.'
        FROM ranked r
        WHERE e.id = r.id AND r.rn > 1;
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_enquiries_active_phone_course
        ON enquiries (school_id, phone_normalized, COALESCE(course_id, '00000000-0000-0000-0000-000000000000'::uuid))
        WHERE phone_normalized IS NOT NULL
          AND distinct_person_confirmed = false
          AND duplicate_of_enquiry_id IS NULL
          AND status NOT IN ('CLOSED', 'NOT_INTERESTED', 'CONVERTED');
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_enquiries_active_email_course
        ON enquiries (school_id, lower(email), COALESCE(course_id, '00000000-0000-0000-0000-000000000000'::uuid))
        WHERE email IS NOT NULL
          AND distinct_person_confirmed = false
          AND duplicate_of_enquiry_id IS NULL
          AND status NOT IN ('CLOSED', 'NOT_INTERESTED', 'CONVERTED');
        """
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP INDEX IF EXISTS uq_enquiries_active_email_course;")
    op.execute("DROP INDEX IF EXISTS uq_enquiries_active_phone_course;")
    op.drop_column("enquiries", "distinct_person_confirmed")
    op.drop_column("enquiries", "duplicate_of_enquiry_id")
