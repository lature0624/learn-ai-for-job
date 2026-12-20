// 用途：M16-4 布光模擬器前端純函數測試（2026-12-13）。
import test from 'node:test'
import assert from 'node:assert/strict'
import { PLAN, TILE, compose, faceE, E0, fromXY, gainOf, lampXY, meter, seenAt, tileOf, turn } from '../src/utils/simLight.js'
import { ARENA_OF, emptyAnswer } from '../src/utils/sim.js'

const DS = [1, 1.5, 2, 2.5, 3]
const lamp = (o) => ({ on: true, az: 45, el: 0, d: 2, p: 25, soft: true, ...o })

test('測光與後端同公式', () => {
  assert.ok(Math.abs(faceE({ k: lamp() }, 1) / E0 - 1) < 1e-9)
  assert.deepEqual(meter({ k: lamp() }), { left: '无光', right: 'F5.7', gap: '' })
  assert.equal(meter({ k: lamp({ az: 0 }) }).gap, '0.0')
  assert.equal(faceE({ k: lamp({ on: false }) }, 1), 0)
})

test('俯視圖拖動換算往返一致、方位循環', () => {
  for (let az = -165; az <= 180; az += 15) for (const d of DS) {
    const p = lampXY({ az, d })
    assert.deepEqual(fromXY(p.x, p.y, DS), { az, d })
    assert.ok(p.x > 0 && p.x < PLAN.w && p.y > 0 && p.y < PLAN.h)
  }
  assert.equal(turn(180, 15), -165); assert.equal(turn(-165, -15), 180); assert.equal(turn(0, -15), -15)
})

test('取格、入鏡、成像', () => {
  assert.deepEqual(tileOf(lamp({ az: -30, el: 40, soft: false })), { file: 'hard', col: 2, row: 1, flip: true })
  assert.deepEqual([seenAt(lamp({ az: 165 })), seenAt(lamp({ az: 0 })), seenAt(lamp({ az: 180, el: 40 })), seenAt(lamp())], ['back', 'front', '', ''])
  const n = TILE.w * TILE.h
  const px = new Float32Array(n)
  px[10 * TILE.w + 5] = 0.8
  const base = new Float32Array(n).fill(0.6)
  const a = compose(new Uint8ClampedArray(n * 4), base, [{ px, gain: 1, flip: true }])
  const at = (x) => a[(10 * TILE.w + x) * 4]
  assert.ok(at(TILE.w - 6) > 200 && at(5) < 40) // 鏡像後亮點換邊
  assert.ok(gainOf(lamp(), '4') > gainOf(lamp(), '8') * 3.9)
})

test('布光作答初始值不與題目共用對象', () => {
  const init = { key: lamp() }
  const a = emptyAnswer('light', { init })
  a.lights.key.p = 50
  assert.equal(init.key.p, 25); assert.equal(ARENA_OF['B0-4'], 'light')
})
