"""M16-5 訓練場成績 arena_plays（每局一行；今日挑戰帶日期）（2026-12-13）

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-13 15:42:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0049'
down_revision = '0048'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'arena_plays',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('token', sa.String(length=32), nullable=False),
        sa.Column('sim', sa.String(length=16), nullable=False),
        sa.Column('daily', sa.Date(), nullable=True),
        sa.Column('score', sa.Integer(), nullable=False),
        sa.Column('passed', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'token', name='uq_arena_plays_user_token'),
    )
    op.create_index('ix_arena_plays_daily', 'arena_plays', ['daily'])


def downgrade() -> None:
    op.drop_table('arena_plays')
