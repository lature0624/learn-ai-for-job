"""M21 作品發佈：community_posts 加 entry_id、url、author；學生基本信息表 profile_basics（2026-12-28）

Revision ID: 0059
Revises: 0058
Create Date: 2026-12-28 23:55:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0059'
down_revision = '0058'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('community_posts', sa.Column('entry_id', sa.BigInteger(), nullable=True))
    op.add_column('community_posts', sa.Column('url', sa.String(length=300), server_default='', nullable=False))
    op.add_column('community_posts', sa.Column('author', sa.String(length=20), server_default='', nullable=False))
    op.create_unique_constraint('community_posts_entry_id_key', 'community_posts', ['entry_id'])
    op.create_foreign_key('community_posts_entry_id_fkey', 'community_posts', 'profile_entries', ['entry_id'], ['id'], ondelete='CASCADE')
    op.create_table(
        'profile_basics',
        sa.Column('user_id', sa.BigInteger(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('nickname', sa.String(length=20), server_default='', nullable=False),
        sa.Column('city', sa.String(length=20), server_default='', nullable=False),
        sa.Column('seeking', sa.String(length=12), server_default='', nullable=False),
        sa.Column('intro', sa.String(length=200), server_default='', nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table('profile_basics')
    op.execute("DELETE FROM community_posts WHERE kind = 'work'")
    for c in ('entry_id', 'url', 'author'):
        op.drop_column('community_posts', c)
