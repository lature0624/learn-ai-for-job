"""M19-4 協作題練習 mcp_practices（2026-12-20）

Revision ID: 0056
Revises: 0055
Create Date: 2026-12-20 20:10:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = '0056'
down_revision = '0055'
branch_labels = None
depends_on = None


def upgrade() -> None:
    ts = lambda n: sa.Column(n, sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False)  # noqa: E731
    op.create_table(
        'mcp_practices',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('skill_code', sa.String(length=16), nullable=False),
        sa.Column('task', sa.String(length=40), nullable=False),
        sa.Column('status', sa.String(length=12), server_default='active', nullable=False),
        sa.Column('answers', postgresql.JSONB(), server_default='{}', nullable=False),
        sa.Column('result', postgresql.JSONB(), nullable=True),
        ts('created_at'),
        ts('updated_at'),
        sa.ForeignKeyConstraint(['skill_code'], ['skills.code']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_mcp_practices_user_id'), 'mcp_practices', ['user_id'], unique=False)


def downgrade() -> None:
    op.drop_table('mcp_practices')
