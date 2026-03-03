"""add_reviewer_user_ids_to_group_bindings

Revision ID: a3e7f1b2c456
Revises: 7b62675e602d
Create Date: 2026-03-02 06:45:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "a3e7f1b2c456"
down_revision: Union[str, None] = "7b62675e602d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "group_bindings",
        sa.Column(
            "reviewer_user_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="绑定的审核员 User ID 列表（空则所有人可见）",
        ),
    )


def downgrade() -> None:
    op.drop_column("group_bindings", "reviewer_user_ids")
