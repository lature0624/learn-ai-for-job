"""M9-6 技能樹與題庫後台：技能／題目模板改動版本 catalog_versions（2026-12-02，PRD 第 5 節 F-ADM 技能樹與題庫）

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-02 19:50:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = '0036'
down_revision = '0035'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 每次後台改動存一個版本（改動後的完整快照＋改了哪些欄位）；首次改動前自動補存 v1＝原始內容
    op.create_table(
        'catalog_versions',
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column('kind', sa.String(length=12), nullable=False),  # skill／template
        sa.Column('code', sa.String(length=48), nullable=False),
        sa.Column('version_no', sa.Integer(), nullable=False),
        sa.Column('snapshot', JSONB(), nullable=False),
        sa.Column('changed', JSONB(), server_default='[]', nullable=False),
        sa.Column('reason', sa.String(length=200), server_default='', nullable=False),
        sa.Column('created_by', sa.String(length=48), server_default='', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint('kind', 'code', 'version_no', name='uq_catalog_versions_kind_code_no'),
    )
    op.create_index('ix_catalog_versions_kind_code', 'catalog_versions', ['kind', 'code'])


def downgrade() -> None:
    op.drop_index('ix_catalog_versions_kind_code', table_name='catalog_versions')
    op.drop_table('catalog_versions')
