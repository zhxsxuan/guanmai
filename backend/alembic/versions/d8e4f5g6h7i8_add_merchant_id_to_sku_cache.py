"""add merchant_id to sku_cache

Revision ID: d8e4f5g6h7i8
Revises: c5d9f3e4a678
Create Date: 2026-03-03 16:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'd8e4f5g6h7i8'
down_revision: Union[str, None] = 'c5d9f3e4a678'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add merchant_id column (nullable for backward compat with existing data)
    op.add_column('sku_cache', sa.Column(
        'merchant_id',
        postgresql.UUID(as_uuid=True),
        nullable=True,
        comment='所属商户 ID',
    ))
    op.create_index('idx_sku_cache_merchant', 'sku_cache', ['merchant_id'])

    # Drop old unique index and create new one with merchant_id
    op.drop_index('uq_sku_cache_sku_customer', table_name='sku_cache')
    op.create_index(
        'uq_sku_cache_sku_customer_merchant',
        'sku_cache',
        ['gm_sku_id', 'gm_customer_id', 'merchant_id'],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index('uq_sku_cache_sku_customer_merchant', table_name='sku_cache')
    op.create_index(
        'uq_sku_cache_sku_customer',
        'sku_cache',
        ['gm_sku_id', 'gm_customer_id'],
        unique=True,
    )
    op.drop_index('idx_sku_cache_merchant', table_name='sku_cache')
    op.drop_column('sku_cache', 'merchant_id')
