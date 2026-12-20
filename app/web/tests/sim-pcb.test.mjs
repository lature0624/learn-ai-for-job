// 用途：M17-12b PCB 佈線模擬器前端純函數測試（2026-12-13）。
import test from 'node:test'
import assert from 'node:assert/strict'
import { addPath, airwires, eraseAt, padsOf, steps } from '../src/utils/simPcb.js'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'

const P = (x, y, net, th = false) => ({ x, y, net, part: 'U1', th })
const data = { nets: ['VCC', 'GND'], cap: null, pads: [P(0, 0, 'VCC'), P(3, 0, 'VCC'), P(0, 2, 'GND', true), P(3, 2, 'GND')], caps: [[P(5, 0, 'VCC'), P(5, 2, 'GND')]] }

test('走線：折線、鋪線、改線寬、擦除', () => {
  assert.deepEqual(steps([0, 0], [2, 1]), [[0, 0], [1, 0], [2, 0], [2, 1]])
  assert.deepEqual(steps([2, 3], [2, 1]), [[2, 3], [2, 2], [2, 1]])
  let e = addPath([], [[2, 0], [1, 0], [1, 1]], 0, 1)
  assert.deepEqual(e, [[1, 0, 0, 0, 1], [1, 0, 1, 0, 1]])
  e = addPath(e, [[1, 0], [2, 0]], 0, 3)
  assert.equal(e.length, 2); assert.ok(e.some((x) => x.join() === '1,0,0,0,3'))
  assert.equal(addPath(e, [[1, 0], [2, 0]], 1, 3).length, 3)
  assert.deepEqual(eraseAt({ edges: e, vias: [[2, 0], [5, 5]] }, [2, 0], 0), { edges: [[1, 0, 1, 0, 1]], vias: [[5, 5]] })
  assert.equal(eraseAt({ edges: e, vias: [] }, [2, 0], 1).edges.length, 2)
})

test('飛線：連通後消失，換層要過孔或帶孔焊盤', () => {
  const a = emptyAnswer('pcb', data)
  assert.deepEqual(airwires(data, a).map((x) => x.net), ['VCC', 'GND'])
  a.edges = addPath([], steps([0, 0], [3, 0]), 0, 0)
  assert.deepEqual(airwires(data, a).map((x) => x.net), ['GND'])
  a.edges = addPath(a.edges, steps([0, 2], [3, 2]), 1, 0) // 底層：左邊焊盤帶孔，右邊貼片要過孔
  assert.equal(airwires(data, a).length, 1)
  a.vias = [[3, 2]]
  assert.equal(airwires(data, a).length, 0)
  a.cap = 0
  assert.equal(padsOf(data, 0).length, 6); assert.equal(airwires(data, a).length, 2)
})

test('接入：訓練場入口和交卷提醒', () => {
  assert.equal(ARENA_OF['C0-2'], 'pcb')
  const a = emptyAnswer('pcb', data)
  assert.match(missing('pcb', a), /还没有走线/)
  a.edges = [[0, 0, 0, 0, 0]]
  assert.match(missing('pcb', a), /C1 还没放/)
  a.cap = 0
  assert.equal(missing('pcb', a), '')
})
