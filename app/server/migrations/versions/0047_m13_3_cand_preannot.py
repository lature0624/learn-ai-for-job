"""M13-3 找錯題候選加 AI 預標註欄 ai_preannot（2026-12-12）

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-12 01:10:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = '0047'
down_revision = '0046'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('question_candidates', sa.Column('ai_preannot', postgresql.JSONB(astext_type=sa.Text()),
                                                   server_default='{}', nullable=False))


def downgrade() -> None:
    op.drop_column('question_candidates', 'ai_preannot')
