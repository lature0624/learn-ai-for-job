"""M19-8 協作題交文件 mcp_files（2026-12-21）

Revision ID: 0057
Revises: 0056
Create Date: 2026-12-21 10:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0057'
down_revision = '0056'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'mcp_files',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('attempt_id', sa.BigInteger(), nullable=True),
        sa.Column('practice_id', sa.BigInteger(), nullable=True),
        sa.Column('ticket', sa.String(length=32), nullable=True),
        sa.Column('via', sa.String(length=60), server_default='', nullable=False),
        sa.Column('orig_name', sa.String(length=120), server_default='', nullable=False),
        sa.Column('ftype', sa.String(length=8), nullable=False),
        sa.Column('media', sa.String(length=8), nullable=False),
        sa.Column('file_rel', sa.String(length=200), server_default='', nullable=False),
        sa.Column('size_bytes', sa.BigInteger(), nullable=False),
        sa.Column('sha256', sa.String(length=64), nullable=False),
        sa.Column('width', sa.Integer(), server_default='0', nullable=False),
        sa.Column('height', sa.Integer(), server_default='0', nullable=False),
        sa.Column('duration_sec', sa.Float(), server_default='0', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['attempt_id'], ['test_attempts.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['practice_id'], ['mcp_practices.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('ticket'),
    )
    for c in ('user_id', 'attempt_id', 'practice_id'):
        op.create_index(op.f(f'ix_mcp_files_{c}'), 'mcp_files', [c], unique=False)


def downgrade() -> None:
    op.drop_table('mcp_files')
