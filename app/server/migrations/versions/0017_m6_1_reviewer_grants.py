"""M6-1 同行評審員資格表 reviewer_grants（2026-12-02，F-REV-1／2／7）

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-02 02:38:21.263091
"""
from alembic import op
import sqlalchemy as sa


revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('reviewer_grants',
    sa.Column('user_id', sa.BigInteger(), nullable=False),
    sa.Column('skill_code', sa.String(length=16), nullable=False),
    sa.Column('source', sa.String(length=8), nullable=False),
    sa.Column('status', sa.String(length=12), server_default='calibrating', nullable=False),
    sa.Column('senior', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('quality', sa.Float(), nullable=True),
    sa.Column('note', sa.String(length=200), server_default='', nullable=False),
    sa.Column('granted_by', sa.String(length=48), server_default='', nullable=False),
    sa.Column('calibrated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('status_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['skill_code'], ['skills.code'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', 'skill_code')
    )
    op.create_index(op.f('ix_reviewer_grants_skill_code'), 'reviewer_grants', ['skill_code'], unique=False)
    op.create_index(op.f('ix_reviewer_grants_status'), 'reviewer_grants', ['status'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_reviewer_grants_status'), table_name='reviewer_grants')
    op.drop_index(op.f('ix_reviewer_grants_skill_code'), table_name='reviewer_grants')
    op.drop_table('reviewer_grants')
