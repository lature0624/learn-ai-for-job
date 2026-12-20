// M12-5（c）每週挑戰測試（2026-12-07）：週區間文案、挑戰進度行、努力線頁卡片、週榜行與整頁視圖、頁面接線。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { weekText, challengeLine, weeklyCard, weekRowView, weeklyBoardView } from '../src/utils/weekly.js'

test('weekText 與 challengeLine', () => {
  assert.equal(weekText(null), '')
  assert.equal(weekText({ start: '2026-12-07', end: '2026-12-13', days_left: 7 }), '12/07–12/13 · 还剩 7 天')
  assert.deepEqual(challengeLine({ xp: 10, target: 40, pct: 25, to_go: 30, done: false }),
    { bar: 25, text: '10 / 40 XP · 还差 30', done: false })
  assert.equal(challengeLine({ xp: 55, target: 40, pct: 100, to_go: 0, done: true }).text, '本周挑战完成 · 55 XP')
  assert.equal(challengeLine(null).bar, 0)
})

test('weeklyCard 已參與路線在前', () => {
  const c = weeklyCard({ week: { start: '2026-12-07', end: '2026-12-13', days_left: 3 }, target: 40, routes: [
    { route: 'A', route_name: 'AI 视觉设计', xp: 0, target: 40, pct: 0, to_go: 40, done: false },
    { route: 'B', route_name: 'AI 视频', xp: 45, target: 40, pct: 100, to_go: 0, done: true },
  ] })
  assert.deepEqual(c.routes.map((r) => r.route), ['B', 'A'])
  assert.equal(c.done, 1)
  assert.equal(c.target, 40)
  assert.deepEqual(weeklyCard(null).routes, [])
})

test('weekRowView 與 weeklyBoardView', () => {
  assert.equal(weekRowView({ rank: 1, hidden: true }).cls, 'hidden')
  const m = weekRowView({ rank: 2, me: true, name: 'Transkill 用户 ab12cd', xp: 30 })
  assert.equal(m.name, 'Transkill 用户 ab12cd（我）')
  assert.equal(m.xp, '30 XP')
  assert.equal(m.medal, 'silver')
  const v = weeklyBoardView({ route_name: 'AI 视觉设计', total: 3, week: { start: '2026-12-07', end: '2026-12-13', days_left: 7 },
    me: { text: '前 50%（…）', xp: 10, hidden: true }, challenge: { xp: 10, target: 40, pct: 25, to_go: 30, done: false },
    rows: [], note: '本周参与人数不足 20 人', rule: 'r', last_week: { xp: 0, text: '上周未参与' } })
  assert.equal(v.totalText, '本周 3 人参与')
  assert.equal(v.last, '')
  assert.ok(v.hiddenNote); assert.equal(v.note, '人数还不够，暂未开榜')
  assert.equal(weeklyBoardView({ last_week: { xp: 50, text: '第 1 名', done: true } }).last, '上周 50 XP · 第 1 名 · 挑战完成')
  assert.deepEqual(weeklyBoardView(null).rows, [])
})

test('頁面接線', () => {
  const pages = readFileSync(new URL('../src/pages.json', import.meta.url), 'utf8')
  assert.ok(pages.includes('pages/me/weekly'))
  const eff = readFileSync(new URL('../src/pages/me/effort.vue', import.meta.url), 'utf8')
  assert.ok(eff.includes("'me/weekly?script=hans'") && eff.includes('/pages/me/weekly?route='))
  const pg = readFileSync(new URL('../src/pages/me/weekly.vue', import.meta.url), 'utf8')
  assert.ok(pg.includes('weekly/${encodeURIComponent(route.value)}') && !pg.includes('★'))
})
