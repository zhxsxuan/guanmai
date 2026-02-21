"""sku_cache_per_customer_unique

Revision ID: 38035c268c22
Revises: b89addf452cb
Create Date: 2026-02-21 08:33:05.077418
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '38035c268c22'
down_revision: Union[str, None] = 'b89addf452cb'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # First: convert existing NULLs to empty string
    op.execute("UPDATE sku_cache SET gm_customer_id = '' WHERE gm_customer_id IS NULL")
    # Then: alter column to NOT NULL with server default
    op.alter_column('sku_cache', 'gm_customer_id',
               existing_type=sa.VARCHAR(length=100),
               nullable=False,
               server_default=sa.text("''"),
               comment='所属客户 ID (sid), 空字符串=全局',
               existing_comment='所属客户 ID (sid)')
    op.drop_constraint(op.f('sku_cache_gm_sku_id_key'), 'sku_cache', type_='unique')
    op.create_index('uq_sku_cache_sku_customer', 'sku_cache', ['gm_sku_id', 'gm_customer_id'], unique=True)


def downgrade() -> None:
    op.drop_index('uq_sku_cache_sku_customer', table_name='sku_cache')
    op.create_unique_constraint(op.f('sku_cache_gm_sku_id_key'), 'sku_cache', ['gm_sku_id'], postgresql_nulls_not_distinct=False)
    op.alter_column('sku_cache', 'gm_customer_id',
               existing_type=sa.VARCHAR(length=100),
               nullable=True,
               server_default=None,
               comment='所属客户 ID (sid)',
               existing_comment='所属客户 ID (sid), 空字符串=全局')
    op.execute("UPDATE sku_cache SET gm_customer_id = NULL WHERE gm_customer_id = ''")
