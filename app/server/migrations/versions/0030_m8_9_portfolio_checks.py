"""M8-9 工作身份驗證③作品主頁驗證碼：identity_portfolio_checks（2026-12-02，PRD 4.9 F-IDV）

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-02 13:00:00
"""
from alembic import op
import sqlalchemy as sa

revision = '0030'
down_revision = '0029'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'identity_portfolio_checks',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('identity_id', sa.BigInteger(), nullable=True),
        sa.Column('platform', sa.String(length=16), nullable=False),
        sa.Column('account', sa.String(length=120), nullable=False),
        sa.Column('profile_url', sa.String(length=300), nullable=False),
        sa.Column('code', sa.String(length=16), nullable=False),
        sa.Column('stage', sa.String(length=12), server_default='waiting', nullable=False),
        sa.Column('checks', sa.Integer(), server_default='0', nullable=False),
        sa.Column('last_result', sa.String(length=16), server_default='', nullable=False),
        sa.Column('last_check_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('note', sa.String(length=200), server_default='', nullable=False),
        sa.Column('decided_by', sa.String(length=48), server_default='', nullable=False),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('manual_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['identity_id'], ['work_identities.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_identity_portfolio_checks_user_id', 'identity_portfolio_checks', ['user_id'])
    op.create_index('ix_identity_portfolio_checks_identity_id', 'identity_portfolio_checks', ['identity_id'])
    op.create_index('ix_identity_portfolio_checks_account', 'identity_portfolio_checks', ['account'])
    op.create_index('ix_identity_portfolio_checks_stage', 'identity_portfolio_checks', ['stage'])


def downgrade() -> None:
    op.drop_table('identity_portfolio_checks')
