"""add_prompt_templates_table

Revision ID: 7b62675e602d
Revises: 5768db778f7a
Create Date: 2026-02-28 03:39:55.876362
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '7b62675e602d'
down_revision: Union[str, None] = '5768db778f7a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'prompt_templates',
        sa.Column('id', postgresql.UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('merchant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('group_binding_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('prompt_type', sa.String(50), nullable=False),
        sa.Column('content', sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['merchant_id'], ['merchants.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['group_binding_id'], ['group_bindings.id'], ondelete='SET NULL'),
    )
    op.create_index('idx_prompt_templates_merchant', 'prompt_templates', ['merchant_id'])
    op.create_index('idx_prompt_templates_group', 'prompt_templates', ['group_binding_id'])


def downgrade() -> None:
    op.drop_index('idx_prompt_templates_group', table_name='prompt_templates')
    op.drop_index('idx_prompt_templates_merchant', table_name='prompt_templates')
    op.drop_table('prompt_templates')
