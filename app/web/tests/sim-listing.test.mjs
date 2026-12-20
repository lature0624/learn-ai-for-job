// 用途：M17-12b 電商主圖模擬器純函數測試（2026-12-14）：外框與後端同公式、命中、拖動邊界、縮放以中心為準、選屏、提醒。
import test from 'node:test'
import assert from 'node:assert/strict'
import { boxesOf, hitAt, keepIn, lineText, moveTo, prodBox, scaleProd, textBox, textLines, togglePage, zonesOf } from '../src/utils/simListing.js'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'
import { resultView } from '../src/utils/test.js'

const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-6, `${a} ≠ ${b}`)

test('文字外框與後端 sim_listing.text_box 一致', () => {
  const a = textBox('380毫升|大容量', { x: 4, y: 5, size: 10, rows: 2 }), b = textBox('380毫升|大容量', { x: 4, y: 5, size: 10, rows: 1 })
  near(a.w, 38); near(a.h, 25); near(b.w, 68); near(b.h, 12.5)
  assert.deepEqual(textLines('甲|乙', 1), ['甲乙'])
})

test('產品外框、遮擋區、命中', () => {
  assert.deepEqual(prodBox(2, { x: 1, y: 2, s: 60 }), { x: 1, y: 2, w: 60, h: 30 })
  assert.deepEqual(prodBox(0.5, { x: 1, y: 2, s: 60 }), { x: 1, y: 2, w: 30, h: 60 })
  assert.deepEqual(zonesOf({ badge: 'r', bar: 14 }), { badge: { x: 74, y: 0, w: 26, h: 12 }, bar: { x: 0, y: 86, w: 100, h: 14 } })
  const d = { ar: 1, lines: [{ id: 'c1', text: '省心|好用' }] }, a = { line: 'c1', sub: '', prod: { x: 20, y: 20, s: 60 }, t1: { x: 30, y: 30, size: 8, rows: 1 }, t2: { x: 0, y: 0, size: 5, rows: 1 } }
  const b = boxesOf(d, a)
  assert.deepEqual(Object.keys(b), ['t1', 'prod'])
  assert.equal(hitAt(b, 32, 32), 't1'); assert.equal(hitAt(b, 70, 70), 'prod'); assert.equal(hitAt(b, 5, 5), '')
  assert.equal(lineText(d.lines, ''), '')
})

test('拖動留邊、縮放以中心為準', () => {
  const e = { x: 0, y: 0 }
  moveTo(e, { w: 40, h: 10 }, 200, -200)
  assert.deepEqual(e, { x: 94, y: -4 })
  const k = { x: 60, y: 95 }
  keepIn(k, { w: 88, h: 14 }); assert.deepEqual(k, { x: 12, y: 86 })
  keepIn(k, { w: 120, h: 14 }); assert.equal(k.x, 0)
  const p = { x: 30, y: 30, s: 40 }
  scaleProd(2, p, 50, [20, 120])
  assert.deepEqual(p, { x: 25, y: 27.5, s: 50 })
  scaleProd(2, p, 999, [20, 120]); assert.equal(p.s, 120)
})

test('選屏、空作答、提醒、結果頁放行講評', () => {
  const page = []
  for (const x of 'abc') assert.ok(togglePage(page, x))
  assert.equal(togglePage(page, 'd'), false)
  togglePage(page, 'b'); assert.deepEqual(page, ['a', 'c'])
  const init = { line: '', sub: '', page: [], out: -1 }, a = emptyAnswer('listing', { init })
  assert.notEqual(a, init)
  assert.match(missing('listing', a), /主卖点、副卖点、详情页前三屏、导出格式/)
  assert.equal(missing('listing', { line: 'a', sub: 'b', page: [1, 2, 3], out: 0 }), '')
  assert.equal(ARENA_OF['A0-3'], 'listing')
  assert.deepEqual(resultView({ sim: 'listing', checks: [], passed: true, score: 100, listing: { x: 1 } }).listing, { x: 1 })
})
