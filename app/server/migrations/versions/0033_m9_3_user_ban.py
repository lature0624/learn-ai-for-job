"""M9-3 用戶管理：users 增加封禁原因與時間（2026-12-02，PRD 第 5 節 F-ADM 用戶）

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-02 18:20:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0033'
down_revision = '0032'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('ban_reason', sa.String(length=200), server_default='', nullable=False))
    op.add_column('users', sa.Column('banned_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('users', 'banned_at')
    op.drop_column('users', 'ban_reason')
