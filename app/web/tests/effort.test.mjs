// M12-5（b）努力線前端測試（2026-12-07）：百分比、等級條、目標環、連勝火焰、近 7 天、成就排序、整頁視圖、頁面接線。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { pct, levelView, goalView, streakView, weekView, achievementView, meSummary, effortView, goalToast } from '../src/utils/effort.js'

test('pct 與 levelView', () => {
  assert.equal(pct(5, 0), 0)
  assert.equal(pct(30, 20), 100)
  assert.equal(pct(1, 3), 33)
  const l = levelView({ level: 3, into: 40, need: 100, to_next: 60, max: false })
  assert.equal(l.title, 'Lv 3')
  assert.equal(l.bar, 40)
  assert.match(l.text, /再得 60 XP 升级/)
  assert.equal(levelView({ level: 99, into: 0, need: 0, to_next: 0, max: true }).text, '已满级')
  assert.equal(levelView(null).title, 'Lv 1')
})

test('goalView 與 streakView', () => {
  const g = goalView({ xp: 5, goal: 20, met: false })
  assert.equal(g.ring, 25)
  assert.equal(g.tip, '今天还差 15 XP')
  assert.equal(goalView({ xp: 30, goal: 20, met: true }).tip, '今日目标已达成')
  assert.equal(streakView({ current: 0, best: 4, today_done: false }).lit, false)
  const s = streakView({ current: 3, best: 5, today_done: false })
  assert.equal(s.lit, false)
  assert.match(s.tip, /今天做一点就能接上/)
  assert.equal(streakView({ current: 3, best: 5, today_done: true }).lit, true)
})

test('weekView 與 achievementView', () => {
  const w = weekView([{ day: '2026-12-01', xp: 0 }, { day: '2026-12-06', xp: 40 }, { day: '2026-12-07', xp: 10 }], 20)
  assert.equal(w[0].label, '二')
  assert.equal(w[2].label, '今天')
  assert.equal(w[1].h, 100)
  assert.equal(w[2].h, 25)
  assert.equal(w[0].met, false)
  assert.equal(w[1].met, true)
  const a = achievementView([
    { code: 'a', name: 'A', desc: '', need: 10, have: 3, done: false },
    { code: 'b', name: 'B', desc: '', need: 1, have: 1, done: true },
  ])
  assert.equal(a.done, 1)
  assert.equal(a.items[0].code, 'b')
  assert.equal(a.items[1].prog, '3 / 10')
  assert.equal(a.items[1].bar, 30)
})

test('meSummary、effortView 與 goalToast', () => {
  assert.equal(meSummary(null), null)
  assert.equal(effortView(null), null)
  const d = {
    xp_total: 75, level: { level: 2, into: 25, need: 75, to_next: 50, max: false },
    today: { day: '2026-12-07', xp: 10, goal: 10, met: true }, goal_options: [10, 20, 30, 50],
    streak: { current: 2, best: 2, today_done: true }, goal_days: 2,
    week: [{ day: '2026-12-07', xp: 10 }], achievements: [], community_day_cap: 15,
    recent: [{ kind: 'test_micro', label: '完成一次微验证', xp: 10, at: '2026-12-07T01:00:00+00:00' }],
    rules: [{ kind: 'review', xp: 15, label: '完成一份同行评审' }],
  }
  const m = meSummary(d)
  assert.equal(m.xp, 75)
  assert.equal(m.goal.met, true)
  const v = effortView(d)
  assert.equal(v.goalNow, 10)
  assert.equal(v.recent[0].xp, '+10 XP')
  assert.equal(v.rules[0].xp, '+15 XP')
  assert.equal(goalToast(30), '每日目标已设为 30 XP')
})

test('頁面接線', () => {
  const pages = readFileSync(new URL('../src/pages.json', import.meta.url), 'utf8')
  assert.match(pages, /"pages\/me\/effort"/)
  const page = readFileSync(new URL('../src/pages/me/effort.vue', import.meta.url), 'utf8')
  assert.match(page, /me\/effort\?/)
  assert.match(page, /me\/daily-goal/)
  assert.doesNotMatch(page.slice(page.indexOf('<template>')), /★/)
  const me = readFileSync(new URL('../src/pages/me/index.vue', import.meta.url), 'utf8')
  assert.match(me, /pages\/me\/effort/)
  assert.match(me, /heroView/)
})
