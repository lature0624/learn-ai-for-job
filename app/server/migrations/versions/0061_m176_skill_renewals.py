"""M17-6 勳章補新：skill_renewals（2026-12-29）

Revision ID: 0061
Revises: 0060
Create Date: 2026-12-29 02:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0061'
down_revision = '0060'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'skill_renewals',
        sa.Column('user_id', sa.BigInteger(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('skill_code', sa.String(length=16), sa.ForeignKey('skills.code'), primary_key=True),
        sa.Column('version', sa.String(length=20), primary_key=True),
        sa.Column('tries', sa.Integer(), server_default='0', nullable=False),
        sa.Column('window_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('passed_at', sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table('skill_renewals')
