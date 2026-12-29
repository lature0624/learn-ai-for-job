"""M17-5 學習鏈接加核實日期：learn_links.verified_at（2026-12-29）；已檢查且沒有失效記錄的，沿用上次檢查時間

Revision ID: 0060
Revises: 0059
Create Date: 2026-12-29 01:40:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0060'
down_revision = '0059'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('learn_links', sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE learn_links SET verified_at = checked_at WHERE NOT dead AND dead_checks = 0")


def downgrade() -> None:
    op.drop_column('learn_links', 'verified_at')
