"""M11-4 考試網關 v0：gw_sessions、gw_logs（2026-12-06）

Revision ID: 0040
Revises: 0039
Create Date: 2026-12-06 20:30:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = '0040'
down_revision = '0039'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'gw_sessions',
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column('attempt_id', sa.BigInteger(), sa.ForeignKey('test_attempts.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.BigInteger(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False, unique=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('max_requests', sa.Integer(), nullable=False),
        sa.Column('max_tokens', sa.Integer(), nullable=False),
        sa.Column('used_requests', sa.Integer(), server_default='0', nullable=False),
        sa.Column('used_tokens', sa.Integer(), server_default='0', nullable=False),
        sa.Column('busy_until', sa.DateTime(timezone=True), nullable=True),
        sa.Column('revoked', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('challenges', postgresql.JSONB(), server_default='[]', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_gw_sessions_attempt_id', 'gw_sessions', ['attempt_id'])
    op.create_index('ix_gw_sessions_user_id', 'gw_sessions', ['user_id'])
    op.create_table(
        'gw_logs',
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column('session_id', sa.BigInteger(), sa.ForeignKey('gw_sessions.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.BigInteger(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('attempt_id', sa.BigInteger(), nullable=False),
        sa.Column('model', sa.String(length=64), server_default='', nullable=False),
        sa.Column('provider', sa.String(length=16), server_default='', nullable=False),
        sa.Column('stream', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('status', sa.String(length=12), nullable=False),
        sa.Column('code', sa.String(length=32), server_default='', nullable=False),
        sa.Column('prompt_tokens', sa.Integer(), server_default='0', nullable=False),
        sa.Column('completion_tokens', sa.Integer(), server_default='0', nullable=False),
        sa.Column('latency_ms', sa.Integer(), server_default='0', nullable=False),
        sa.Column('req_text', sa.Text(), server_default='', nullable=False),
        sa.Column('resp_text', sa.Text(), server_default='', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_gw_logs_session_id', 'gw_logs', ['session_id'])
    op.create_index('ix_gw_logs_user_id', 'gw_logs', ['user_id'])
    op.create_index('ix_gw_logs_attempt_id', 'gw_logs', ['attempt_id'])
    op.create_index('ix_gw_logs_created_at', 'gw_logs', ['created_at'])


def downgrade() -> None:
    op.drop_table('gw_logs')
    op.drop_table('gw_sessions')
