// 用途：M17-12b 摳圖合成模擬器前端純函數測試（2026-12-14）。
import test from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { blurAlpha, curve, gains, insertAt, loupe, movePoint, nearPoint, pathD, shadowAxes, tipAt, tipFrom, toPhoto } from '../src/utils/simMatte.js'
import { resultView } from '../src/utils/test.js'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'

const close = (a, b, e = 1e-9) => a.forEach((v, i) => assert.ok(Math.abs(v - b[i]) < e, `${a} ≠ ${b}`))

test('鋼筆曲線和色調：與後端逐點一致', () => {
  const pts = [[0.1, 0.1, 1], [0.6, 0.2, 0], [0.5, 0.7, 1], [0.2, 0.6, 1], [0.15, 0.3, 0], [0.12, 0.2, 0]]
  const code = `import json;from pathpilot import sim_matte as s;print(json.dumps([s.curve(${JSON.stringify(pts)}), [s.gains(t, b) for t in (-4, 0, 3) for b in (-3, 2)]]))`
  const [c, g] = JSON.parse(execFileSync('.venv/bin/python', ['-c', code], { cwd: new URL('../../server', import.meta.url), encoding: 'utf8' }))
  const mine = curve(pts)
  assert.equal(mine.length, c.length); mine.forEach((p, i) => close(p, c[i]))
  ;[-4, 0, 3].flatMap((t) => [-3, 2].map((b) => gains(t, b))).forEach((v, i) => close(v, g[i]))
})

test('點的增改：選中附近的點、在線上插入、離線遠就接在最後', () => {
  const sq = [[0.2, 0.2, 0], [0.8, 0.2, 0], [0.8, 0.8, 0], [0.2, 0.8, 0]]
  assert.equal(nearPoint(sq, [0.79, 0.21], 0.04), 1); assert.equal(nearPoint(sq, [0.5, 0.5], 0.04), -1)
  assert.equal(insertAt(sq, [0.5, 0.21], 0.03), 1); assert.equal(insertAt(sq, [0.21, 0.5], 0.03), 4); assert.equal(insertAt(sq, [0.5, 0.5], 0.03), 4)
  assert.equal(insertAt(sq.map((p) => [p[0], p[1], 1]), [0.5, 0.86], 0.09), 3)
  assert.equal(insertAt(sq.slice(0, 2), [0.5, 0.2], 0.03), 2)
  const p = [0.99, 0.01, 0]; movePoint(p, 0.1, -0.1); assert.deepEqual(p, [1, 0, 0])
  assert.deepEqual(toPhoto(60, 500, { left: 10, top: 0, width: 100, height: 100 }), [0.5, 1])
  assert.equal(pathD([[0, 0], [1, 0.5]], 10), 'M0.0 0.0L10.0 5.0Z'); assert.equal(pathD([]), '')
})

test('放大鏡：放在對角，中心對準該點', () => {
  const s = loupe([0.25, 0.75], 4, 0.4)
  assert.equal(s.right, '2%'); assert.equal(s.top, '2%')
  // 背景圖放大 4 倍後，(0.25, 0.75) 應在鏡心：偏移＝(鏡寬−圖寬)×百分比
  const off = (0.4 - 4) * parseFloat(s.backgroundPosition) / 100
  assert.ok(Math.abs(off + 0.25 * 4 - 0.2) < 1e-3)
})

test('影子：控制點換算互逆；寬度方向在桌面上與影子垂直', () => {
  const d = { w: 960, h: 720 }, row = { x: 0.4, y: 0.7, size: 0.5, tip: [0.4, 0.12] }
  const t = tipAt(d, row); close(tipFrom(d, row, t.x, t.y), row.tip, 1e-3)
  const k = 0.47, { side } = shadowAxes([0.4, 0.12], k)
  assert.ok(Math.abs(0.4 * side[0] + (0.12 / k) * (side[1] / k)) < 1e-9); assert.ok(side[0] >= 0)
  assert.ok(Math.abs(shadowAxes([0.4, 0], k).side[1]) > 0.4) // 影子橫著時仍有厚度
})

test('模糊：總量不變、向四周擴散', () => {
  const w = 40, h = 30, px = new Uint8ClampedArray(w * h * 4)
  for (let y = 12; y < 18; y++) for (let x = 16; x < 24; x++) px[(y * w + x) * 4 + 3] = 200
  blurAlpha(px, w, h, 2)
  let sum = 0; for (let i = 3; i < px.length; i += 4) sum += px[i]
  assert.ok(Math.abs(sum - 9600) < 400, sum); assert.ok(px[(15 * w + 14) * 4 + 3] > 10); assert.ok(px[(15 * w + 20) * 4 + 3] > 110)
})

test('接入：空作答、提醒、訓練場入口、結果頁', () => {
  assert.equal(ARENA_OF['A0-1'], 'matte')
  const init = { photo: 1, cuts: [0, 1, 2].map(() => ({ outer: [], hole: [] })) }, a = emptyAnswer('matte', { init })
  assert.deepEqual(a, init); assert.notEqual(a.cuts, init.cuts)
  assert.match(missing('matte', a), /还没有描出轮廓/)
  a.cuts[1].outer = [1, 2, 3]; assert.match(missing('matte', a), /把手/); a.cuts[1].hole = [1, 2, 3]; assert.equal(missing('matte', a), '')
  assert.equal(missing('matte', { photo: 0, cuts: [{ outer: [1, 2, 3], hole: [] }] }), '')
  assert.deepEqual(resultView({ sim: 'matte', passed: true, score: 90, checks: [], matte: { w: 1 } }).matte, { w: 1 })
})
