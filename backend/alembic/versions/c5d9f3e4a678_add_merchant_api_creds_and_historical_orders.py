"""add_merchant_api_creds_and_historical_orders

Revision ID: c5d9f3e4a678
Revises: b4f8e2d3a567
Create Date: 2026-03-02 23:35:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB


# revision identifiers, used by Alembic.
revision: str = "c5d9f3e4a678"
down_revision: Union[str, None] = "b4f8e2d3a567"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add gm_appid and gm_secret to merchants
    op.add_column("merchants", sa.Column("gm_appid", sa.String(200), nullable=True))
    op.add_column("merchants", sa.Column("gm_secret", sa.String(200), nullable=True))

    # Create historical_orders table
    op.create_table(
        "historical_orders",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("merchant_id", UUID(as_uuid=True), sa.ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("gm_order_id", sa.String(100), nullable=False),
        sa.Column("customer_id", sa.String(100), nullable=True),
        sa.Column("customer_name", sa.String(255), nullable=True),
        sa.Column("order_data", JSONB, nullable=True),
        sa.Column("order_details", JSONB, nullable=True),
        sa.Column("total_price", sa.Float, nullable=True),
        sa.Column("status", sa.Integer, nullable=True),
        sa.Column("receive_date", sa.String(20), nullable=True),
        sa.Column("order_created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
    )
    op.create_index(
        "ix_historical_orders_merchant_gm",
        "historical_orders",
        ["merchant_id", "gm_order_id"],
        unique=True,
    )
    op.create_index(
        "ix_historical_orders_receive_date",
        "historical_orders",
        ["merchant_id", "receive_date"],
    )


def downgrade() -> None:
    op.drop_index("ix_historical_orders_receive_date", table_name="historical_orders")
    op.drop_index("ix_historical_orders_merchant_gm", table_name="historical_orders")
    op.drop_table("historical_orders")
    op.drop_column("merchants", "gm_secret")
    op.drop_column("merchants", "gm_appid")
