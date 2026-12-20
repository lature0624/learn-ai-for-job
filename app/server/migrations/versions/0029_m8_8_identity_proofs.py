"""M8-8 工作身份驗證②社保／強積金證明：identity_proofs（2026-12-02，PRD 4.9 F-IDV）

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-02 12:30:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0029'
down_revision = '0028'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'identity_proofs',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('identity_id', sa.BigInteger(), nullable=True),
        sa.Column('kind', sa.String(length=12), server_default='', nullable=False),
        sa.Column('company', sa.String(length=60), server_default='', nullable=False),
        sa.Column('title', sa.String(length=30), server_default='', nullable=False),
        sa.Column('files', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
        sa.Column('stage', sa.String(length=12), server_default='draft', nullable=False),
        sa.Column('ai_status', sa.String(length=12), server_default='none', nullable=False),
        sa.Column('ai_tries', sa.Integer(), server_default='0', nullable=False),
        sa.Column('ai_result', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('note', sa.String(length=200), server_default='', nullable=False),
        sa.Column('decided_by', sa.String(length=48), server_default='', nullable=False),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('submitted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('files_deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['identity_id'], ['work_identities.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_identity_proofs_user_id', 'identity_proofs', ['user_id'])
    op.create_index('ix_identity_proofs_identity_id', 'identity_proofs', ['identity_id'])
    op.create_index('ix_identity_proofs_stage', 'identity_proofs', ['stage'])
    op.create_index('ix_identity_proofs_ai_status', 'identity_proofs', ['ai_status'])


def downgrade() -> None:
    op.drop_table('identity_proofs')
