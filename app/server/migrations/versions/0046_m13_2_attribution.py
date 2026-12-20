"""M13-2 引用題：questions 加 attribution（來源、作者、許可、原鏈接、原句、修改說明），2026-12-11

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-11 19:10:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = '0046'
down_revision = '0045'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('questions', sa.Column('attribution', postgresql.JSONB(astext_type=sa.Text()),
                                         server_default='{}', nullable=False))


def downgrade() -> None:
    op.drop_column('questions', 'attribution')
