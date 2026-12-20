// 用途：M17-12b 固件調試模擬器前端純函數測試（2026-12-13）。
import test from 'node:test'
import assert from 'node:assert/strict'
import { adcOf, boot, bounceOf, brightness, codeOf, holdLack, pinLevel, scopePath, tick } from '../src/utils/simFw.js'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'

const B = 16
const data = { wire: 'gnd', cap: [[0, 12], [1, 3], [0, 2], [1, B], [0, B], [1, 28], [0, B], [1, B], [0, 14]], longs: [300, 800], states: ['关灯', '弱光', '强光'],
  events: ['short', 'long', 'idle'], idle: 5, led: { top: 1000, low: true }, bat: { bits: 12, max: 4095, r1: 100, r2: 100, vref: 3.3 } }
const good = { pull: 'up', act: 0, deb: 20, long: 800, table: [[1, 2, 0], [2, 0, 0], [0, 0, 1]], cmp: [800, 100], adc: 1986 }
function run(ans, segs, volt = 4, c = boot()) {
  const ev = []
  for (const [on, ms] of segs) for (let i = 0; i < ms; i++) { const e = tick(c, data, ans, on, volt); if (e) ev.push(e) }
  return { ev, c }
}
const press = (hold) => [[0, 300], ...bounceOf(data, true), [1, hold], ...bounceOf(data, false), [0, 300]]

test('消抖：合適只認一次，太短重複，太長漏掉', () => {
  assert.deepEqual(run(good, [...press(28), ...press(150)]).ev, ['short', 'short'])
  assert.ok(run({ ...good, deb: 10 }, press(150)).ev.length > 1)
  assert.deepEqual(run({ ...good, deb: 50 }, press(28)).ev, [])
})

test('快速輕點：補足到最短按壓後一定認得出', () => {
  assert.deepEqual([holdLack(data, 0), holdLack(data, 10), holdLack(data, 90)], [28, 18, 0])
  for (const solid of [0, 5, 27]) assert.deepEqual(run(good, [[0, 300], ...bounceOf(data, true), [1, solid], [1, holdLack(data, solid)], ...bounceOf(data, false), [0, 300]]).ev, ['short'])
})

test('引腳：懸空和電平反了會誤觸發', () => {
  assert.deepEqual(run(good, [[0, 3000]]).ev, [])
  assert.ok(run({ ...good, pull: 'none' }, [[0, 3000]]).ev.length > 0)
  assert.deepEqual(run({ ...good, act: 1 }, [[0, 3000]]).ev, ['long'])
  assert.equal(pinLevel('vcc', 'down', 1, 0), 1); assert.equal(pinLevel('vcc', 'down', 0, 0), 0)
})

test('長按、狀態表、無人操作、低電量', () => {
  const a = run(good, press(900))
  assert.deepEqual(a.ev, ['long']); assert.equal(a.c.state, 2)
  assert.deepEqual(run(good, [[0, 10200]], 4, a.c).ev, ['idle', 'idle']); assert.equal(a.c.state, 0)
  assert.equal(run(good, [[0, 2]], 3.1, { ...boot(), state: 2 }).ev[0], 'low')
  assert.equal(run(good, press(100), 3.1).c.state, 0)
  assert.equal(adcOf(data.bat, 3.3), 2048)
})

test('亮度、代碼、波形', () => {
  assert.equal(brightness(data, good, 0), 0); assert.ok(Math.abs(brightness(data, good, 1) - 0.2) < 1e-9)
  assert.equal(brightness({ led: null }, good, 1), 1)
  assert.match(codeOf(data, good), /INPUT_PULLUP[\s\S]*DEBOUNCE_MS {2}20[\s\S]*BAT_CUT/)
  assert.match(scopePath([[0, 10], [1, 10]], 'gnd', 100, 70), /^M0\.0 4L50\.0 4L50\.0 66L100\.0 66$/)
})

test('接入：空作答、提醒、訓練場入口', () => {
  assert.equal(ARENA_OF['C0-3'], 'fw')
  const a = emptyAnswer('fw', data)
  assert.deepEqual(a.table, [[0, 0, 0], [1, 1, 1], [2, 2, 2]])
  assert.match(missing('fw', a), /状态转移表/)
  a.table[0][0] = 1
  assert.equal(missing('fw', a), '')
})
