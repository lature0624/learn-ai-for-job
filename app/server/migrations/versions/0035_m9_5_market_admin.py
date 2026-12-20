"""M9-5 市場數據後台：判讀更正 market_overrides、招聘原句隱藏 quote_hidden（2026-12-02，PRD 第 5 節 F-ADM 市場數據）

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-02 19:30:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0035'
down_revision = '0034'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 獨立於鏡像表：jobsync 完全鏡像重寫 src_* 時更正不丟失
    op.create_table(
        'market_overrides',
        sa.Column('key', sa.Text(), primary_key=True),
        sa.Column('ai_level', sa.String(length=8), nullable=True),
        sa.Column('family', sa.String(length=16), nullable=True),
        sa.Column('level', sa.String(length=8), nullable=True),
        sa.Column('exclude', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('reason', sa.String(length=200), server_default='', nullable=False),
        sa.Column('updated_by', sa.String(length=48), server_default='', nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        'quote_hidden',
        sa.Column('key', sa.Text(), primary_key=True),
        sa.Column('qhash', sa.String(length=32), primary_key=True),  # 原句 md5；"*"＝該職缺全部原句
        sa.Column('reason', sa.String(length=200), server_default='', nullable=False),
        sa.Column('created_by', sa.String(length=48), server_default='', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table('quote_hidden')
    op.drop_table('market_overrides')
