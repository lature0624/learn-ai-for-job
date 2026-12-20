// M12-4 全站總榜測試（2026-12-07）：名次文案、勳章頁摘要、榜單行（隱藏／本人／前三獎牌）、整頁視圖、頁面接線。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { myRankLine, rankSummary, rowView, boardView, hiddenToast } from '../src/utils/rank.js'

test('myRankLine 與 rankSummary', () => {
  assert.equal(myRankLine(null), '')
  assert.equal(myRankLine({ text: '第 3 名 / 40 人 · 前 8%' }), '第 3 名 / 40 人 · 前 8%')
  assert.deepEqual(rankSummary({ routes: [{ route: 'A', text: '前 25%（…）' }, { route: 'B', text: '验证第一项技能后即可上榜' }] }),
    { A: '前 25%（…）', B: '验证第一项技能后即可上榜' })
  assert.deepEqual(rankSummary(null), {})
})

test('rowView 隱藏／本人／獎牌', () => {
  const h = rowView({ rank: 2, hidden: true, name: '已隐藏名次的用户', score: null })
  assert.equal(h.cls, 'hidden')
  assert.equal(h.score, '')
  assert.equal(h.medal, 'silver')
  const m = rowView({ rank: 1, hidden: false, me: true, name: 'Transkill 用户 ab12cd', score: 5, label: 'AI 视觉设计 · 一星' })
  assert.equal(m.name, 'Transkill 用户 ab12cd（我）')
  assert.equal(m.cls, 'me')
  assert.equal(m.medal, 'gold')
  assert.equal(m.score, '实力 5')
  assert.equal(m.sub, 'AI 视觉设计 · 一星')
  assert.equal(rowView({ rank: 9, name: 'x', score: 1 }).medal, '')
})

test('boardView 與 hiddenToast', () => {
  assert.deepEqual(boardView(null).rows, [])
  const v = boardView({ route_name: 'AI 视觉设计', total: 12430, me: { text: '第 128 名 / 12,430 人 · 前 2%', score: 7, hidden: true },
    rows: [{ rank: 1, name: 'n', score: 9 }], note: '', rule: 'r' })
  assert.equal(v.totalText, '全站 12,430 人参与')
  assert.equal(v.me, '第 128 名 / 12,430 人 · 前 2%')
  assert.equal(v.hidden, true)
  assert.match(v.hiddenNote, /已隐藏/)
  assert.equal(v.rows.length, 1)
  assert.match(hiddenToast(true), /隐藏/)
  assert.equal(hiddenToast(false), '已公开名次')
})

test('頁面接線', () => {
  const pages = readFileSync(new URL('../src/pages.json', import.meta.url), 'utf8')
  assert.match(pages, /"pages\/me\/rank"/)
  const page = readFileSync(new URL('../src/pages/me/rank.vue', import.meta.url), 'utf8')
  assert.match(page, /leaderboard\//)
  assert.match(page, /me\/rank-hidden/)
  const honors = readFileSync(new URL('../src/pages/me/honors.vue', import.meta.url), 'utf8')
  assert.match(honors, /me\/ranks/)
  assert.match(honors, /pages\/me\/rank\?route=/)
})
