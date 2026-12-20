"""M19-12 教育背景 education_records；郵箱驗證碼和證明表加 edu_id（2026-12-20）

Revision ID: 0054
Revises: 0053
Create Date: 2026-12-20 18:30:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0054'
down_revision = '0053'
branch_labels = None
depends_on = None


def upgrade() -> None:
    ts = lambda n, **k: sa.Column(n, sa.DateTime(timezone=True), **k)  # noqa: E731
    op.create_table(
        'education_records',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('school', sa.String(length=60), nullable=False),
        sa.Column('major', sa.String(length=40), nullable=False),
        sa.Column('degree', sa.String(length=12), nullable=False),
        sa.Column('studying', sa.Boolean(), nullable=False),
        sa.Column('start_year', sa.Integer(), nullable=False),
        sa.Column('end_year', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=12), server_default='self', nullable=False),
        sa.Column('method', sa.String(length=16), server_default='', nullable=False),
        sa.Column('detail', sa.String(length=120), server_default='', nullable=False),
        sa.Column('note', sa.String(length=200), server_default='', nullable=False),
        ts('verified_at', nullable=True),
        ts('created_at', server_default=sa.text('now()'), nullable=False),
        ts('updated_at', server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_education_records_user_id'), 'education_records', ['user_id'], unique=False)
    op.create_index(op.f('ix_education_records_status'), 'education_records', ['status'], unique=False)
    for t in ('identity_email_codes', 'identity_proofs'):
        op.add_column(t, sa.Column('edu_id', sa.BigInteger(), nullable=True))
        op.create_foreign_key(f'fk_{t}_edu_id', t, 'education_records', ['edu_id'], ['id'], ondelete='CASCADE')
        op.create_index(op.f(f'ix_{t}_edu_id'), t, ['edu_id'], unique=False)


def downgrade() -> None:
    for t in ('identity_email_codes', 'identity_proofs'):
        op.execute(f'delete from {t} where edu_id is not null')
        op.drop_column(t, 'edu_id')
    op.drop_table('education_records')
