"""add_store_mappings_and_json_order_ids

Revision ID: c1d4a9f9b234
Revises: 9ba3154bec6c
Create Date: 2026-02-24 16:20:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "c1d4a9f9b234"
down_revision: Union[str, None] = "9ba3154bec6c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "group_bindings",
        sa.Column(
            "store_mappings",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="门店别名到观麦客户ID映射",
        ),
    )

    op.execute(
        """
        ALTER TABLE order_tasks
        ALTER COLUMN openapi_order_id TYPE JSONB
        USING CASE
          WHEN openapi_order_id IS NULL OR openapi_order_id = '' THEN NULL
          ELSE to_jsonb(openapi_order_id)
        END
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE order_tasks
        ALTER COLUMN openapi_order_id TYPE VARCHAR(100)
        USING CASE
          WHEN openapi_order_id IS NULL THEN NULL
          WHEN jsonb_typeof(openapi_order_id) = 'string' THEN trim(both '"' from openapi_order_id::text)
          ELSE NULL
        END
        """
    )

    op.drop_column("group_bindings", "store_mappings")
