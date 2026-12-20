"""M17-12 技能複核 skill_rechecks；test_attempts.recheck_id（複核作答不佔測試次數）（2026-12-13）

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-13 18:50:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = '0050'
down_revision = '0049'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'skill_rechecks',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('skill_code', sa.String(length=16), nullable=False),
        sa.Column('reason', sa.String(length=12), nullable=False),
        sa.Column('status', sa.String(length=8), server_default='open', nullable=False),
        sa.Column('prior_stage', sa.String(length=24), nullable=False),
        sa.Column('evidence', JSONB(), server_default='{}', nullable=False),
        sa.Column('note', sa.String(length=300), server_default='', nullable=False),
        sa.Column('closed_by', sa.String(length=8), server_default='', nullable=False),
        sa.Column('opened_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('closed_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['skill_code'], ['skills.code']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_skill_rechecks_user_id', 'skill_rechecks', ['user_id'])
    # 同一用戶同一技能同時只有一條未結束的複核
    op.create_index('uq_skill_rechecks_active', 'skill_rechecks', ['user_id', 'skill_code'], unique=True,
                    postgresql_where=sa.text("status <> 'passed'"))
    op.add_column('test_attempts', sa.Column('recheck_id', sa.BigInteger(), nullable=True))
    op.create_foreign_key('fk_test_attempts_recheck', 'test_attempts', 'skill_rechecks', ['recheck_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    op.drop_constraint('fk_test_attempts_recheck', 'test_attempts', type_='foreignkey')
    op.drop_column('test_attempts', 'recheck_id')
    op.drop_table('skill_rechecks')
