"""M20 我的作品：profile_entries 加 skill_code（作品對應的技能，選填）（2026-12-28）

Revision ID: 0058
Revises: 0057
Create Date: 2026-12-28 23:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0058'
down_revision = '0057'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('profile_entries', sa.Column('skill_code', sa.String(length=16), server_default='', nullable=False))


def downgrade() -> None:
    op.drop_column('profile_entries', 'skill_code')
