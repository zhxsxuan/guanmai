"""add yjy fields to merchants

Revision ID: 34336278442e
Revises: a1b2c3d4e5f6
Create Date: 2026-03-08 10:37:14.930835
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '34336278442e'
down_revision: Union[str, None] = 'a1b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('merchants', sa.Column('yjy_access_key', sa.String(length=200), nullable=True, comment='有机云账号 (accessKey)'))
    op.add_column('merchants', sa.Column('yjy_access_secret', sa.String(length=200), nullable=True, comment='有机云密码 (accessSecret)'))
    op.add_column('merchants', sa.Column('yjy_robot_key', sa.String(length=200), nullable=True, comment='有机云机器人 robotKey'))


def downgrade() -> None:
    op.drop_column('merchants', 'yjy_robot_key')
    op.drop_column('merchants', 'yjy_access_secret')
    op.drop_column('merchants', 'yjy_access_key')
