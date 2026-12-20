"""M17-1 前沿技能雷達每週快照 radar_weeks、radar_items（2026-12-20）

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-20 05:20:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = '0051'
down_revision = '0050'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'radar_weeks',
        sa.Column('week', sa.Date(), nullable=False),
        sa.Column('as_of', sa.Date(), nullable=False),
        sa.Column('collect_from', sa.Date(), nullable=False),
        sa.Column('jobs', JSONB(), nullable=False),
        sa.Column('jobs_28', JSONB(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('week'),
    )
    op.create_table(
        'radar_items',
        sa.Column('week', sa.Date(), nullable=False),
        sa.Column('kind', sa.String(length=4), nullable=False),
        sa.Column('route', sa.String(length=1), nullable=False),
        sa.Column('name', sa.String(length=64), nullable=False),
        sa.Column('jobs', sa.Integer(), nullable=False),
        sa.Column('firms', sa.Integer(), nullable=False),
        sa.Column('quotes', sa.Integer(), nullable=False),
        sa.Column('jobs_28', sa.Integer(), nullable=False),
        sa.Column('markets', JSONB(), nullable=False),
        sa.Column('routes', JSONB(), nullable=False),
        sa.Column('evidence', JSONB(), nullable=False),
        sa.Column('codes', JSONB(), nullable=False),
        sa.Column('state', sa.String(length=8), nullable=False),
        sa.Column('state_since', sa.Date(), nullable=False),
        sa.Column('low_weeks', sa.Integer(), server_default='0', nullable=False),
        sa.Column('is_new', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('trend', sa.String(length=4), nullable=True),
        sa.ForeignKeyConstraint(['week'], ['radar_weeks.week'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('week', 'kind', 'route', 'name'),
    )


def downgrade() -> None:
    op.drop_table('radar_items')
    op.drop_table('radar_weeks')
