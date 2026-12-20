"""M13-4 學習鏈接來源欄 source（user 用戶推薦／platform 平台初始推荐）（2026-12-12）

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-12 03:10:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0048'
down_revision = '0047'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('learn_links', sa.Column('source', sa.String(length=12), server_default='user', nullable=False))


def downgrade() -> None:
    op.drop_column('learn_links', 'source')
