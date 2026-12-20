"""M12-2 實力勳章：honor_rarity、honor_pioneers、user_titles（2026-12-07）

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-07 02:10:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0041'
down_revision = '0040'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'honor_rarity',
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('skill_code', sa.String(length=16), nullable=False),
        sa.Column('stage', sa.String(length=24), nullable=False),
        sa.Column('route', sa.String(length=1), nullable=False),
        sa.Column('holders', sa.Integer(), server_default='0', nullable=False),
        sa.Column('base', sa.Integer(), server_default='0', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint('day', 'skill_code', 'stage'),
    )
    op.create_index('ix_honor_rarity_route', 'honor_rarity', ['route'])
    op.create_table(
        'honor_pioneers',
        sa.Column('route', sa.String(length=1), nullable=False),
        sa.Column('user_id', sa.BigInteger(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('verified_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('awarded_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint('route', 'user_id'),
    )
    op.create_index('ix_honor_pioneers_user_id', 'honor_pioneers', ['user_id'])
    op.create_table(
        'user_titles',
        sa.Column('user_id', sa.BigInteger(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('title_key', sa.String(length=32), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table('user_titles')
    op.drop_index('ix_honor_pioneers_user_id', table_name='honor_pioneers')
    op.drop_table('honor_pioneers')
    op.drop_index('ix_honor_rarity_route', table_name='honor_rarity')
    op.drop_table('honor_rarity')
