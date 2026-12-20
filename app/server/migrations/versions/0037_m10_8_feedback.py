"""M10-8 內測意見反饋 feedbacks（2026-12-05，「我的」意見反饋＋後台運營頁處理）

Revision ID: 0037
Revises: 0036
Create Date: 2026-12-05 02:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0037'
down_revision = '0036'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'feedbacks',
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column('user_id', sa.BigInteger(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('category', sa.String(length=12), server_default='other', nullable=False),
        sa.Column('body', sa.Text(), server_default='', nullable=False),
        sa.Column('page', sa.String(length=100), server_default='', nullable=False),
        sa.Column('shot_rel', sa.String(length=120), server_default='', nullable=False),
        sa.Column('shot_deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('status', sa.String(length=8), server_default='open', nullable=False),
        sa.Column('admin_note', sa.String(length=200), server_default='', nullable=False),
        sa.Column('handled_by', sa.String(length=48), server_default='', nullable=False),
        sa.Column('handled_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_feedbacks_user_id', 'feedbacks', ['user_id'])
    op.create_index('ix_feedbacks_status', 'feedbacks', ['status'])
    op.create_index('ix_feedbacks_created_at', 'feedbacks', ['created_at'])


def downgrade() -> None:
    op.drop_table('feedbacks')
