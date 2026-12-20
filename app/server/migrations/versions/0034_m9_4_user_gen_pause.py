"""M9-4 用量與費用：users 增加用戶級暫停模型生成（2026-12-02，PRD 第 5 節 F-ADM 用量）

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-02 18:50:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0034'
down_revision = '0033'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('gen_paused_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('users', sa.Column('gen_pause_reason', sa.String(length=200), server_default='', nullable=False))


def downgrade() -> None:
    op.drop_column('users', 'gen_pause_reason')
    op.drop_column('users', 'gen_paused_at')
