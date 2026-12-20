"""M7-1 技能卡可見範圍：skill_card_settings（2026-12-02，F-CARD）

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-02 06:30:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0021'
down_revision = '0020'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('skill_card_settings',
    sa.Column('user_id', sa.BigInteger(), nullable=False),
    sa.Column('skill_code', sa.String(length=16), nullable=False),
    sa.Column('employer_visible', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('works_peer_visible', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['skill_code'], ['skills.code'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', 'skill_code')
    )


def downgrade() -> None:
    op.drop_table('skill_card_settings')
