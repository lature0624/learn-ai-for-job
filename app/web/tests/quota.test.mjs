// M3-3 測試入口次數顯示純函數測試（2026-12-01）：未開放、未登錄、可測、續做、被限（含解除時間）、免費用完。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { quotaView, fmtBeijing } from '../src/utils/test.js'

const q = (o) => ({ allowed: true, resume: false, reason: null, next_at: null, week_used: 1, week_limit: 2,
  day_used: 1, day_limit: 3, free_used: 1, free_limit: 6, ...o })

test('北京時間格式', () => {
  assert.equal(fmtBeijing('2026-12-06T16:00:00+00:00'), '12月7日 00:00')
  assert.equal(fmtBeijing('bad'), '')
})

test('未開放與未登錄', () => {
  assert.deepEqual(quotaView({ available: false, note: '准备中' }), { canStart: false, label: '测试即将开放', note: '准备中', usage: '' })
  assert.equal(quotaView(null).canStart, false)
  const v = quotaView({ available: true, note: '限时小测', quota: null })
  assert.equal(v.canStart, true); assert.equal(v.label, '开始测试'); assert.equal(v.usage, '')
})

test('可測、續做', () => {
  const v = quotaView({ available: true, note: 'n', quota: q() })
  assert.equal(v.canStart, true)
  assert.equal(v.usage, '本周 1/2 · 今天 1/3 · 免费 1/6')
  const r = quotaView({ available: true, quota: q({ resume: true, allowed: true }) })
  assert.equal(r.label, '继续作答'); assert.equal(r.canStart, true)
})

test('被限：顯示原因與解除時間；免費用完無時間', () => {
  const v = quotaView({ available: true, quota: q({ allowed: false, reason: '本周已测 2 次', next_at: '2026-12-06T16:00:00Z' }) })
  assert.equal(v.canStart, false)
  assert.equal(v.label, '暂时不能测试')
  assert.equal(v.note, '本周已测 2 次（12月7日 00:00 后可测）')
  const f = quotaView({ available: true, quota: q({ allowed: false, reason: '免费次数已用完', next_at: null }) })
  assert.equal(f.note, '免费次数已用完')
})

test('M8-1：次數用完可兌換；已兌換時顯示免费+兑换', () => {
  const v = quotaView({ available: true, quota: q({ allowed: false, reason_code: 'free_used_up', reason: '已用完', free_used: 6, exchange_cost: 20 }) })
  assert.deepEqual(v.exchange, { cost: 20 })
  const w = quotaView({ available: true, quota: q({ allowed: false, reason_code: 'weekly', reason: '本周', exchange_cost: 20 }) })
  assert.equal(w.exchange, undefined)
  const b = quotaView({ available: true, quota: q({ bought: 2, free_used: 7, free_limit: 8 }) })
  assert.equal(b.usage, '本周 1/2 · 今天 1/3 · 免费+兑换 7/8')
})
