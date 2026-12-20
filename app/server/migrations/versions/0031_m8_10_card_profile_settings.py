"""M8-10 身份展示開關：card_profile_settings（2026-12-02，F-PTS）

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-02 16:50:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0031'
down_revision = '0030'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('card_profile_settings',
    sa.Column('user_id', sa.BigInteger(), nullable=False),
    sa.Column('badges_employer_visible', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id')
    )


def downgrade() -> None:
    op.drop_table('card_profile_settings')
