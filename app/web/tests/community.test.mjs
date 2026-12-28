// M8-3 社群前端純函數測試（2026-12-02）：校驗、列表項、詳情、查詢串、技能選項、常見問題。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  KINDS, REPORT_REASONS, detailUrl, detailView, excerpt, faqView, hasMore, listQuery, postItem, postUrl,
  skillOptions, statusNote, validatePost, validateReply,
} from '../src/utils/community.js'

test('類型與舉報原因和後端一致', () => {
  const src = readFileSync(new URL('../../server/pathpilot/community.py', import.meta.url), 'utf8')
  const kinds = src.match(/^KINDS = \((.*)\)/m)[1].match(/"(\w+)"/g).map((x) => x.slice(1, -1))
  const reasons = src.match(/^REPORT_REASONS = \((.*)\)/m)[1].match(/"(\w+)"/g).map((x) => x.slice(1, -1))
  assert.deepEqual(KINDS.map((k) => k.value), kinds)
  assert.deepEqual(REPORT_REASONS.map((r) => r.value), reasons)
})

test('發帖校驗', () => {
  const base = { skill_code: 'A1-3', kind: 'qa', title: '怎么找手指错误', body: '生成的人像手指总是多一根怎么办' }
  assert.equal(validatePost(base).ok, true)
  assert.deepEqual(validatePost({ ...base, title: '  标题四字 ' }).body.title, '标题四字')
  assert.match(validatePost({ ...base, skill_code: '' }).error, /技能/)
  assert.match(validatePost({ ...base, kind: 'x' }).error, /类型/)
  assert.match(validatePost({ ...base, title: '短' }).error, /标题/)
  assert.match(validatePost({ ...base, body: '太短' }).error, /正文/)
  assert.match(validatePost({ ...base, body: '字'.repeat(2001) }).error, /正文/)
})

test('回覆校驗', () => {
  assert.equal(validateReply(' 好 ').ok, false)
  assert.deepEqual(validateReply(' 谢谢 ').body, { body: '谢谢' })
})

test('列表項與摘要', () => {
  assert.equal(excerpt('a\n\n b', 80), 'a b')
  assert.equal(excerpt('字'.repeat(81)).length, 81)
  const it = postItem({ id: 3, title: 't', body: 'b', skill_code: 'A1-3', skill_name: '找错', kind_name: '技能问答',
    created_at: '2026-12-02T00:30:00Z', replies: 2, is_faq: true, mine: true, status: 'pending' })
  assert.equal(it.meta, '找错 · 技能问答 · 12月2日 08:30')
  assert.equal(it.isFaq, true); assert.equal(it.note, '审核中，通过后公开'); assert.equal(statusNote('active'), '')
})

test('詳情', () => {
  assert.equal(detailView(null), null)
  const v = detailView({ post: { id: 1, created_at: '2026-12-02T00:00:00Z', status: 'active' },
    replies: [{ id: 2, created_at: '2026-12-02T01:00:00Z', status: 'hidden' }], can_reply: true })
  assert.equal(v.post.when, '12月2日 08:00'); assert.equal(v.replies[0].note, '未公开，等待人工处理'); assert.equal(v.canReply, true)
})

test('查詢串、分頁、地址', () => {
  assert.equal(listQuery(), 'script=hans&page=1')
  assert.equal(listQuery({ skill: 'A1-3', kind: 'qa', mine: true, page: 2 }), 'script=hans&page=2&skill=A1-3&kind=qa&mine=true')
  assert.equal(hasMore({ page: 1, page_size: 20, total: 21 }), true)
  assert.equal(hasMore({ page: 2, page_size: 20, total: 40 }), false)
  assert.equal(detailUrl(5), '/pages/community/detail?id=5')
  assert.equal(postUrl(), '/pages/community/post')
  assert.equal(postUrl('A1-3', 'qa'), '/pages/community/post?skill=A1-3&kind=qa')
})

test('技能選項與常見問題', () => {
  const trees = [{ tiers: [{ coming_soon: false, skills: [{ code: 'A0-1', name: '抠图' }] },
    { coming_soon: true, skills: [{ code: 'A2-1', name: 'x' }] }] }, { tiers: [{ skills: [{ code: 'A0-1', name: '抠图' }, { code: 'B1-4', name: '视频找错' }] }] }]
  assert.deepEqual(skillOptions(trees).map((o) => o.value), ['', 'A0-1', 'B1-4'])
  assert.equal(skillOptions(trees, false)[0].name, 'A0-1 抠图')
  assert.deepEqual(faqView({ items: [{ id: 1, title: 't', body: 'b' }] }), [{ id: 1, title: 't', body: 'b' }])
  assert.deepEqual(faqView(null), [])
})

test('M21 作品帖：只在篩選出現，不能直接發；鏈接只認 http(s)', async () => {
  const { FEED_KINDS, hostOf } = await import('../src/utils/community.js')
  assert.equal(FEED_KINDS[0].value, 'work')
  assert.equal(validatePost({ skill_code: 'A1-3', kind: 'work', title: '直接发作品', body: '不经过我的作品发布' }).ok, false)
  const it = postItem({ id: 1, title: 'x', body: 'y', kind: 'work', kind_name: '作品', skill_name: 'S', author: '小林', created_at: '2026-12-28T00:00:00Z' })
  assert.ok(it.meta.startsWith('小林 · S · 作品') && it.unit === '点评')
  assert.deepEqual([hostOf('https://a.example.com/x'), hostOf('javascript:alert(1)'), hostOf('')], ['a.example.com', '', ''])
})
