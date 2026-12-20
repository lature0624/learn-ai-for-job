"""M17-2 工具包核對結果 toolkit_checks；skills 去掉 software、uses_ai_tools（工具改由 toolkits.json 管）（2026-12-20）

Revision ID: 0052
Revises: 0051
Create Date: 2026-12-20 08:30:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = '0052'
down_revision = '0051'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'toolkit_checks',
        sa.Column('key', sa.String(length=40), nullable=False),
        sa.Column('version', sa.String(length=40), nullable=True),
        sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('fails', sa.Integer(), server_default='0', nullable=False),
        sa.Column('failed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('error', sa.String(length=240), nullable=True),
        sa.PrimaryKeyConstraint('key'),
    )
    op.drop_column('skills', 'software')
    op.drop_column('skills', 'uses_ai_tools')


def downgrade() -> None:
    # 兩欄的內容要用舊版 skill_seed 重跑才會回來
    op.add_column('skills', sa.Column('uses_ai_tools', sa.Boolean(), server_default='false', nullable=False))
    op.add_column('skills', sa.Column('software', JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False))
    op.drop_table('toolkit_checks')
