"""M11-3 AI 協作記錄 test_ai_logs（2026-12-06，作答可選上傳 AI 對話記錄，技能卡「AI 協作方式」）

Revision ID: 0039
Revises: 0038
Create Date: 2026-12-06 19:30:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = '0039'
down_revision = '0038'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'test_ai_logs',
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column('attempt_id', sa.BigInteger(), sa.ForeignKey('test_attempts.id', ondelete='CASCADE'),
                  nullable=False, unique=True),
        sa.Column('user_id', sa.BigInteger(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('tools', postgresql.JSONB(), server_default='[]', nullable=False),
        sa.Column('rounds', sa.Integer(), nullable=True),
        sa.Column('human_fix', sa.String(length=300), server_default='', nullable=False),
        sa.Column('log_text', sa.Text(), server_default='', nullable=False),
        sa.Column('shots', postgresql.JSONB(), server_default='[]', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_test_ai_logs_user_id', 'test_ai_logs', ['user_id'])


def downgrade() -> None:
    op.drop_table('test_ai_logs')
