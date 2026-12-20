"""M19-13 個人資料 profile_entries；技能卡設置加 profile_employer_visible（2026-12-20）

Revision ID: 0055
Revises: 0054
Create Date: 2026-12-20 19:20:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0055'
down_revision = '0054'
branch_labels = None
depends_on = None


def upgrade() -> None:
    ts = lambda n: sa.Column(n, sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False)  # noqa: E731
    op.create_table(
        'profile_entries',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('kind', sa.String(length=12), nullable=False),
        sa.Column('name', sa.String(length=60), nullable=False),
        sa.Column('role', sa.String(length=30), server_default='', nullable=False),
        sa.Column('start_ym', sa.String(length=7), nullable=False),
        sa.Column('end_ym', sa.String(length=7), server_default='', nullable=False),
        sa.Column('summary', sa.String(length=300), server_default='', nullable=False),
        sa.Column('url', sa.String(length=300), server_default='', nullable=False),
        ts('created_at'),
        ts('updated_at'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_profile_entries_user_id'), 'profile_entries', ['user_id'], unique=False)
    op.add_column('card_profile_settings', sa.Column('profile_employer_visible', sa.Boolean(), server_default='false', nullable=False))


def downgrade() -> None:
    op.drop_column('card_profile_settings', 'profile_employer_visible')
    op.drop_table('profile_entries')
