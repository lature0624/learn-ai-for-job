// 用途：M17-12b AI 鏡頭驗收模擬器前端純函數測試（2026-12-13）。
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { SHEET, cutLen, frameAt, frameStyle, putMark, setEdge, shotState, span, undecided } from '../src/utils/simShot.js'
import { resultView } from '../src/utils/test.js'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'

test('大圖取幀：首幀、換行、末幀的背景位置；規格與後端一致', () => {
  const at = (t) => frameStyle('/a.jpg', SHEET, t).backgroundPosition
  assert.equal(at(0), '0% 0%'); assert.equal(at(5), '100% 0%'); assert.equal(at(6), '0% 14.286%'); assert.equal(at(47), '100% 100%')
  assert.equal(frameStyle('/a.jpg', SHEET, 0).backgroundSize, '600% 800%')
  const py = readFileSync(new URL('../../server/pathpilot/sim_shot.py', import.meta.url), 'utf8')
  assert.match(py, new RegExp(`N, COLS = 56, ${SHEET.frames}, ${SHEET.cols} `)); assert.match(py, new RegExp(`FPS = 480, 270, ${SHEET.fps}\n`))
})

test('時間軸：坐標換幀、出界收邊、區間位置', () => {
  const r = { left: 10, width: 480 }
  assert.deepEqual([0, 10, 19.9, 20, 489, 900].map((x) => frameAt(x, r, 48)), [0, 0, 0, 1, 47, 47])
  assert.deepEqual(span(12, 24, 48), { left: '25%', width: '25%' })
})

test('標記：新增按時間排序，同一幀改類型，滿了不加', () => {
  const ms = []
  putMark(ms, 20, 'text', 3); putMark(ms, 5, 'clip', 3); putMark(ms, 20, 'phys', 3)
  assert.deepEqual(ms, [{ t: 5, cat: 'clip' }, { t: 20, cat: 'phys' }])
  assert.ok(putMark(ms, 30, 'text', 3)); assert.equal(putMark(ms, 40, 'text', 3), false); assert.ok(putMark(ms, 30, 'clip', 3)); assert.equal(ms.length, 3)
})

test('截取：起點晚於終點時推開另一端', () => {
  const r = { marks: [], use: '', in: 0, out: 47 }
  setEdge(r, 'out', 20); assert.deepEqual([r.use, r.in, r.out, cutLen(r)], ['cut', 0, 20, 21])
  setEdge(r, 'in', 30); assert.deepEqual([r.in, r.out], [30, 30])
  setEdge(r, 'out', 10); assert.deepEqual([r.in, r.out], [10, 10])
})

test('接入：空作答、狀態、提醒、訓練場入口、結果頁', () => {
  assert.equal(ARENA_OF['B1-4'], 'shot')
  const a = emptyAnswer('shot', { frames: 48, shots: [{}, {}] })
  assert.deepEqual(a.shots[1], { marks: [], use: '', in: 0, out: 47 })
  assert.deepEqual(undecided(a), [1, 2]); assert.match(missing('shot', a), /镜头 1、2/)
  a.shots[0].use = 'redo'; a.shots[1].marks.push({ t: 1, cat: 'text' })
  assert.deepEqual(a.shots.map(shotState), ['重做', '1 处']); a.shots[1].use = 'cut'
  assert.equal(missing('shot', a), '')
  assert.match(missing('shot', emptyAnswer('shot', { frames: 48, shots: [{}] })), /还没决定/)
  assert.deepEqual(resultView({ sim: 'shot', passed: true, score: 100, checks: [], shots: [1] }).shots, [1])
})
