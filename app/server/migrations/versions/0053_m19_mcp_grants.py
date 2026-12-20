"""M19 MCP 連接 mcp_grants（2026-12-20）

Revision ID: 0053
Revises: 0052
Create Date: 2026-12-20 17:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0053'
down_revision = '0052'
branch_labels = None
depends_on = None


def upgrade() -> None:
    ts = lambda n, **k: sa.Column(n, sa.DateTime(timezone=True), **k)  # noqa: E731
    op.create_table(
        'mcp_grants',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('client', sa.String(length=60), nullable=False),
        sa.Column('client_digest', sa.String(length=64), nullable=False),
        sa.Column('code_digest', sa.String(length=64), nullable=True),
        ts('code_expires_at', nullable=True),
        sa.Column('challenge', sa.String(length=64), nullable=True),
        sa.Column('redirect_uri', sa.String(length=500), nullable=True),
        sa.Column('access_digest', sa.String(length=64), nullable=True),
        ts('access_expires_at', nullable=True),
        sa.Column('refresh_digest', sa.String(length=64), nullable=True),
        ts('refresh_expires_at', nullable=True),
        ts('created_at', server_default=sa.text('now()'), nullable=False),
        ts('last_used_at', nullable=True),
        ts('revoked_at', nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    for c in ('user_id', 'code_digest', 'access_digest', 'refresh_digest'):
        op.create_index(op.f(f'ix_mcp_grants_{c}'), 'mcp_grants', [c], unique=False)


def downgrade() -> None:
    op.drop_table('mcp_grants')
