"""M12-5（c）每週挑戰：xp_events 加 skill_code（按技能路線分組週榜），並從來源回填（2026-12-07）

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-07 05:50:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0045'
down_revision = '0044'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('xp_events', sa.Column('skill_code', sa.String(length=16), nullable=True))
    op.create_index('ix_xp_events_skill_day', 'xp_events', ['skill_code', 'day'])
    # 回填：ref 前綴 a: 交卷、r: 評審、p: 帖子、c: 回覆（取所屬帖子技能）、l: 學習鏈接
    op.execute("""
        UPDATE xp_events x SET skill_code = t.skill_code FROM test_attempts t
         WHERE x.ref = 'a:' || t.id AND x.kind IN ('test_micro', 'test_work');
        UPDATE xp_events x SET skill_code = r.skill_code FROM review_assignments r
         WHERE x.ref = 'r:' || r.id AND x.kind = 'review';
        UPDATE xp_events x SET skill_code = p.skill_code FROM community_posts p
         WHERE x.ref = 'p:' || p.id AND x.kind = 'post';
        UPDATE xp_events x SET skill_code = p.skill_code FROM community_replies c JOIN community_posts p ON p.id = c.post_id
         WHERE x.ref = 'c:' || c.id AND x.kind = 'reply';
        UPDATE xp_events x SET skill_code = l.skill_code FROM learn_links l
         WHERE x.ref = 'l:' || l.id AND x.kind = 'link';
    """)


def downgrade() -> None:
    op.drop_index('ix_xp_events_skill_day', table_name='xp_events')
    op.drop_column('xp_events', 'skill_code')
