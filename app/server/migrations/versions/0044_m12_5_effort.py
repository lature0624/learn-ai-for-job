"""M12-5 努力線：xp_events（XP 流水，只增不減）、effort_prefs（每日目標）（2026-12-07）

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-07 04:40:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0044'
down_revision = '0043'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'xp_events',
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column('user_id', sa.BigInteger(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(length=24), nullable=False),
        sa.Column('ref', sa.String(length=48), nullable=False),
        sa.Column('xp', sa.Integer(), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.UniqueConstraint('user_id', 'kind', 'ref', name='uq_xp_events_user_kind_ref'),
    )
    op.create_index('ix_xp_events_user_day', 'xp_events', ['user_id', 'day'])
    op.create_table(
        'effort_prefs',
        sa.Column('user_id', sa.BigInteger(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('daily_goal', sa.Integer(), server_default='10', nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    )


def downgrade() -> None:
    op.drop_table('effort_prefs')
    op.drop_index('ix_xp_events_user_day', table_name='xp_events')
    op.drop_table('xp_events')
