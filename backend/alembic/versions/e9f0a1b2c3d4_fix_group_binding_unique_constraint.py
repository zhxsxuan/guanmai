"""fix group_binding unique constraint for multi-merchant

Revision ID: e9f0a1b2c3d4
Revises: d8e4f5g6h7i8
Create Date: 2026-03-05 02:10:00.000000

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'e9f0a1b2c3d4'
down_revision: Union[str, None] = 'd8e4f5g6h7i8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Drop old unique index on wx_group_id alone
    op.drop_index('idx_group_bindings_wx_group', table_name='group_bindings')
    # Create new composite unique index (merchant_id, wx_group_id)
    op.create_index(
        'uq_group_bindings_merchant_wx_group',
        'group_bindings',
        ['merchant_id', 'wx_group_id'],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index('uq_group_bindings_merchant_wx_group', table_name='group_bindings')
    op.create_index(
        'idx_group_bindings_wx_group',
        'group_bindings',
        ['wx_group_id'],
        unique=True,
    )
