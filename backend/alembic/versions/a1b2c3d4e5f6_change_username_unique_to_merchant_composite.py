"""change username unique to merchant_username composite

Revision ID: a1b2c3d4e5f6
Revises: f0a1b2c3d4e5
Create Date: 2026-03-06 22:40:00.000000

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, None] = 'f0a1b2c3d4e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Drop the old global unique constraint on username
    op.drop_constraint('users_username_key', 'users', type_='unique')
    # Add composite unique constraint (merchant_id, username)
    op.create_unique_constraint('uq_users_merchant_username', 'users', ['merchant_id', 'username'])


def downgrade() -> None:
    op.drop_constraint('uq_users_merchant_username', 'users', type_='unique')
    op.create_unique_constraint('users_username_key', 'users', ['username'])
