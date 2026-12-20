"""M12-3 榮耀分享與公開驗證：honor_assertions（2026-12-07）

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-07 02:40:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0042'
down_revision = '0041'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'honor_assertions',
        sa.Column('id', sa.BigInteger(), autoincrement=True, primary_key=True),
        sa.Column('token', sa.String(length=32), nullable=False, unique=True),
        sa.Column('user_id', sa.BigInteger(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(length=12), nullable=False),
        sa.Column('ref', sa.String(length=16), nullable=False),
        sa.Column('level', sa.String(length=24), nullable=False),
        sa.Column('issued_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint('user_id', 'kind', 'ref'),
    )
    op.create_index('ix_honor_assertions_user_id', 'honor_assertions', ['user_id'])


def downgrade() -> None:
    op.drop_index('ix_honor_assertions_user_id', table_name='honor_assertions')
    op.drop_table('honor_assertions')
