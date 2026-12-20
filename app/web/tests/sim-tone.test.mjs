// 用途：M17-12b 調色與裁切模擬器前端純函數測試（2026-12-14）。
import test from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { frameIn, pan, tone, zoomBy } from '../src/utils/simTone.js'
import { resultView } from '../src/utils/test.js'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'

test('調色公式：與後端逐色一致（誤差 1 以內）', () => {
  const cs = [[30, 60, 90], [200, 180, 150], [128, 128, 128], [250, 20, 40], [0, 0, 0], [255, 255, 255]]
  const as = [{ temp: 0, expo: 0, con: 0, sat: 0 }, { temp: 4, expo: 3, con: 4, sat: 3 }, { temp: -5, expo: -3, con: 5, sat: -3 }]
  const code = `import json;from pathpilot import sim_tone as s;print(json.dumps([[[round(v*255,3) for v in s.adjust([x/255 for x in c],a)] for c in ${JSON.stringify(cs)}] for a in ${JSON.stringify(as)}]))`
  const want = JSON.parse(execFileSync('.venv/bin/python', ['-c', code], { cwd: new URL('../../server', import.meta.url), encoding: 'utf8' }))
  as.forEach((a, i) => {
    const px = tone(Uint8ClampedArray.from(cs.flatMap((c) => [...c, 255])), a)
    cs.forEach((c, j) => want[i][j].forEach((v, k) => assert.ok(Math.abs(px[j * 4 + k] - v) <= 1, `${JSON.stringify(a)} ${c}: ${px.slice(j * 4, j * 4 + 3)} ≠ ${want[i][j]}`)))
    assert.equal(px[3], 255)
  })
})

test('裁切框：放進容器、拖動、縮放', () => {
  const f = frameIn(400, 400, [3, 4], 0.05)
  assert.ok(Math.abs(f.h - 360) < 1e-9 && Math.abs(f.w - 270) < 1e-9 && Math.abs(f.x - 65) < 1e-9)
  assert.ok(Math.abs(frameIn(400, 300, [2, 1], 0.05).w - 360) < 1e-9)
  const c = { x: 0.1, y: 0, w: 0.5 }
  pan(c, { ...c }, 27, -27, 270)          // 照片往右拖，框相對往左
  assert.deepEqual(c, { x: 0.05, y: 0.05, w: 0.5 })
  pan(c, { ...c }, -9999, 9999, 270); assert.deepEqual([c.x, c.y], [0.7, -0.5])
  zoomBy(c, 1, [0.15, 1.3]); assert.equal(c.w, 0.4854); zoomBy(c, -1, [0.15, 1.3]); assert.equal(c.w, 0.5)
  for (let i = 0; i < 80; i++) zoomBy(c, 1, [0.15, 1.3])
  assert.equal(c.w, 0.15)
})

test('空作答、未完成提醒、結果字段', () => {
  const data = { init: { rot: 0, temp: 0, expo: 0, con: 0, sat: 0, ink: -1, cover: { x: 0, y: 0, w: 0.5 }, banner: { x: 0, y: 0, w: 1 } } }
  const a = emptyAnswer('tone', data)
  a.cover.x = 1; assert.equal(data.init.cover.x, 0)
  assert.equal(missing('tone', a), '颜色还没有调，横幅标题还没有选颜色。')
  assert.equal(missing('tone', { ...a, temp: 2, ink: 0 }), '')
  assert.equal(ARENA_OF['A0-4'], 'tone')
  assert.deepEqual(resultView({ sim: 'tone', passed: true, score: 100, checks: [], tone: { level: 2 } }).tone, { level: 2 })
})
