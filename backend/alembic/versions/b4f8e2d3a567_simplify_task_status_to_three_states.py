"""simplify_task_status_to_three_states

Revision ID: b4f8e2d3a567
Revises: a3e7f1b2c456
Create Date: 2026-03-02 22:40:00.000000
"""

from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "b4f8e2d3a567"
down_revision: Union[str, None] = "a3e7f1b2c456"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Migrate existing data: map old statuses to new ones
    # pending_manual_sku, pending_manual_store, reviewing → pending
    # submitted → done
    op.execute("""
        UPDATE order_tasks SET status = 'PENDING'
        WHERE status IN ('PENDING_MANUAL_SKU', 'PENDING_MANUAL_STORE', 'REVIEWING',
                          'pending_manual_sku', 'pending_manual_store', 'reviewing')
    """)
    op.execute("""
        UPDATE order_tasks SET status = 'DONE'
        WHERE status IN ('SUBMITTED', 'submitted')
    """)


def downgrade() -> None:
    # Cannot perfectly reverse since we lost the distinction
    pass
