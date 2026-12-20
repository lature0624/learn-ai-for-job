"""M4-7 題內生成結果保留期：test_generations 加 keep_best、evicted_at（2026-12-01）

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-01 21:40:00
"""
from alembic import op
import sqlalchemy as sa

revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('test_generations', sa.Column('keep_best', sa.Boolean(), server_default='false', nullable=False))
    op.add_column('test_generations', sa.Column('evicted_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f('ix_test_generations_keep_best'), 'test_generations', ['keep_best'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_test_generations_keep_best'), table_name='test_generations')
    op.drop_column('test_generations', 'evicted_at')
    op.drop_column('test_generations', 'keep_best')
