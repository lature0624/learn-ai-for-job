"""M10-1 登錄時記錄同意的協議／政策版本與時間、出境單獨同意時間（2026-12-02）

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-02 01:20:00
"""
from alembic import op
import sqlalchemy as sa

revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('legal_version', sa.String(length=16), server_default='', nullable=False))
    op.add_column('users', sa.Column('legal_agreed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('users', sa.Column('xborder_agreed_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('users', 'xborder_agreed_at')
    op.drop_column('users', 'legal_agreed_at')
    op.drop_column('users', 'legal_version')
