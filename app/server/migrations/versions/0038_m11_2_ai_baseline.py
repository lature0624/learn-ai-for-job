"""M11-2 純 AI 基線（2026-12-06）：questions 加 ai_baseline（基線記錄）、practice_only（基線達到通過線自動降為練習題）

Revision ID: 0038
Revises: 0037
Create Date: 2026-12-06 18:30:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = '0038'
down_revision = '0037'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('questions', sa.Column('ai_baseline', postgresql.JSONB(astext_type=sa.Text()),
                                         server_default='{}', nullable=False))
    op.add_column('questions', sa.Column('practice_only', sa.Boolean(), server_default='false', nullable=False))


def downgrade() -> None:
    op.drop_column('questions', 'practice_only')
    op.drop_column('questions', 'ai_baseline')
