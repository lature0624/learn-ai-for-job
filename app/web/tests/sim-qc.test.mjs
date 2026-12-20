// 用途：M17-12b AI 圖質檢模擬器前端純函數測試（2026-12-13）。
import test from 'node:test'
import assert from 'node:assert/strict'
import { boxStyle, imgState, lens, nearMark, toPoint, undone, ZOOM } from '../src/utils/simQc.js'
import { resultView } from '../src/utils/test.js'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'

test('點擊換算：比例坐標，出界時收在邊上', () => {
  const r = { left: 20, top: 100, width: 300, height: 400 }
  assert.deepEqual(toPoint(170, 300, r), { x: 0.5, y: 0.5 })
  assert.deepEqual(toPoint(0, 900, r), { x: 0, y: 1 })
})

test('點到已有標記附近＝選中它，取最近的一個', () => {
  const ms = [{ x: 0.5, y: 0.5 }, { x: 0.56, y: 0.5 }]
  assert.equal(nearMark(ms, { x: 0.52, y: 0.5 }), 0); assert.equal(nearMark(ms, { x: 0.55, y: 0.51 }), 1)
  assert.equal(nearMark(ms, { x: 0.7, y: 0.5 }), -1); assert.equal(nearMark([], { x: 0.5, y: 0.5 }), -1)
})

test('放大鏡：中心對準點擊處，放在對角不擋住', () => {
  for (const p of [{ x: 0.2, y: 0.3 }, { x: 0.8, y: 0.9 }, { x: 0.5, y: 0.5 }]) {
    const s = lens(p), W = 300, H = 400
    const w = parseFloat(s.width) / 100 * W, h = parseFloat(s.height) / 100 * H
    assert.ok(Math.abs(w - h) < 1e-6)
    const [bw, bh] = s.backgroundSize.split(' ').map((v, i) => parseFloat(v) / 100 * (i ? h : w))
    assert.ok(Math.abs(bw - W * ZOOM) < 1e-6 && Math.abs(bh - H * ZOOM) < 1e-6)
    const [px, py] = s.backgroundPosition.split(' ').map((v) => parseFloat(v) / 100)
    // CSS：圖左緣偏移 =（容器−圖）×百分比；點擊處應落在放大鏡正中
    assert.ok(Math.abs((w - bw) * px + p.x * bw - w / 2) < 0.2 && Math.abs((h - bh) * py + p.y * bh - h / 2) < 0.2)
    assert.equal('left' in s, p.x >= 0.5); assert.equal('top' in s, p.y >= 0.5)
  }
  assert.deepEqual(boxStyle([0.1, 0.2, 0.3, 0.6]).height, '40%')
})

test('接入：空作答、狀態、提醒、訓練場入口', () => {
  assert.equal(ARENA_OF['A1-3'], 'qc')
  const a = emptyAnswer('qc', { images: [{}, {}, {}] })
  assert.deepEqual(undone(a), [1, 2, 3]); assert.match(missing('qc', a), /图 1、2、3/)
  a.images[0].ok = true; a.images[1].marks.push({ x: 0.1, y: 0.1, cat: 'text' })
  assert.deepEqual(a.images.map(imgState), ['可交付', '1 处', '']); assert.match(missing('qc', a), /图 3 /)
  a.images[2].ok = true; assert.equal(missing('qc', a), '')
  assert.match(missing('qc', emptyAnswer('qc', { images: [{}] })), /失真/)
})

test('正式題結果頁帶講評圖；其他模擬題和放棄作答沒有', () => {
  const rv = [{ src: '/a.jpg', marks: [], faults: [] }]
  assert.deepEqual(resultView({ sim: 'qc', passed: false, score: 40, checks: [], reveal: rv }).reveal, rv)
  assert.equal(resultView({ sim: 'bench', passed: true, score: 95, checks: [] }).reveal, null)
})
