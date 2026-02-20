"""add_submitted_status_to_order_tasks

Revision ID: b89addf452cb
Revises: 41f624b2a023
Create Date: 2026-02-19 10:52:53.322176
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b89addf452cb'
down_revision: Union[str, None] = '41f624b2a023'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # TaskStatus uses native_enum=False (VARCHAR column), so adding a new
    # enum value ('submitted') requires no DDL — just a code-level change.
    pass


def downgrade() -> None:
    # PostgreSQL does not support removing enum values directly.
    # A full enum recreation would be needed; skipping for simplicity.
    pass
