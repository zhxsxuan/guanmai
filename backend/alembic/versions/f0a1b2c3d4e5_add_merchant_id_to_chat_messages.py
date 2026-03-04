"""add merchant_id to chat_messages

Revision ID: f0a1b2c3d4e5
Revises: e9f0a1b2c3d4
Create Date: 2026-03-05 02:12:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'f0a1b2c3d4e5'
down_revision: Union[str, None] = 'e9f0a1b2c3d4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('chat_messages', sa.Column(
        'merchant_id',
        postgresql.UUID(as_uuid=True),
        nullable=True,
        comment='所属商户 ID',
    ))
    # Drop old index and create new composite one
    op.drop_index('idx_chat_group_user', table_name='chat_messages')
    op.create_index('idx_chat_merchant_group_user', 'chat_messages', ['merchant_id', 'group_id', 'user_id'])


def downgrade() -> None:
    op.drop_index('idx_chat_merchant_group_user', table_name='chat_messages')
    op.create_index('idx_chat_group_user', 'chat_messages', ['group_id', 'user_id'])
    op.drop_column('chat_messages', 'merchant_id')
