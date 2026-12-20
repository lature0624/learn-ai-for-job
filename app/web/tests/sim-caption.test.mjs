// 用途：M17-12b 字幕對時與混音模擬器前端純函數測試（2026-12-14）。
import test from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { captionMissing, dragCue, integrated, meter, mix, phrases, prepare, readWav, shiftAll, showing, ticks, wave, windowOf } from '../src/utils/simCaption.js'
import { resultView } from '../src/utils/test.js'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'

test('讀數和後端一致：切句、每句響度、音樂、整體響度、峰值', () => {
  const dir = mkdtempSync(`${tmpdir()}/cap-`)
  const code = `
import json,random
from pathpilot import sim_caption as s
out=[]
for i in range(6):
    p,t=s.build(random.Random(i),2+i%2)
    open(f'${dir}/{i}.wav','wb').write(s.audio(p['src'].split('/')[-1][:-4]))
    out.append({'at':t['at'],'script':t['script'],'n':t['total'],'ans':[{'a':a,'m':s.levels(t,a)} for a in (p['init'],s.ref(p,t))]})
print(json.dumps(out))`
  const rows = JSON.parse(execFileSync('.venv/bin/python', ['-c', code], { cwd: new URL('../../server', import.meta.url), encoding: 'utf8' }))
  const wav = (f) => { const b = readFileSync(f); return readWav(b.buffer.slice(b.byteOffset, b.byteOffset + b.length)) }
  rows.forEach((r, i) => {
    const src = prepare(wav(`${dir}/${i}.wav`), wav(new URL(`../src/static/sim/caption/${r.script}.wav`, import.meta.url)))
    assert.equal(src.v.e.length, r.n)
    assert.deepEqual(src.at, r.at)
    for (const { a, m } of r.ans) {
      const got = meter(src, a)
      for (const k of ['voice', 'speech', 'gap', 'total', 'peak']) assert.ok(Math.abs(got[k] - m[k]) < 0.1, `${k} ${got[k]} ≠ ${m[k]}`)
      got.rows.forEach((v, j) => assert.ok(Math.abs(v - m.rows[j]) < 0.1))
      if (m.peak > 0) continue // 超過滿刻度會削波，量出來自然不同
      // 混出來的聲音重新量一次，響度和讀數相符；真實峰值不高於估算值
      const t = ticks(mix(src, a))
      assert.ok(Math.abs(integrated(t.e) - m.total) < 0.5, `混音 ${integrated(t.e)} ≠ ${m.total}`)
      assert.ok(20 * Math.log10(Math.max(...t.p)) <= m.peak + 0.1)
    }
    assert.ok(Math.abs(meter(src, r.ans[1].a, 'voice').total - r.ans[1].m.voice) < 1.2)
    assert.equal(meter(src, r.ans[1].a, 'music').voice < -60, true)
  })
})

test('切句、波形、拖動和整體平移', () => {
  assert.deepEqual(phrases([0, 1, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1]), [[1, 6], [13, 14]])
  const x = new Float32Array(1600); x[100] = 0.5; x[1200] = -0.8
  assert.deepEqual(wave(x, 0, 2, 2).map((v) => +v.toFixed(2)), [0.5, 0.8])
  assert.deepEqual(windowOf({ s: 10, e: 40 }, 300), [0, 90]); assert.deepEqual(windowOf({ s: 150, e: 190 }, 300), [125, 215]); assert.deepEqual(windowOf({ s: 270, e: 300 }, 300), [210, 300])
  const c = { s: 20, e: 60, pick: 0 }
  dragCue(c, { ...c }, 's', 50, 300); assert.equal(c.s, 56)
  dragCue(c, { s: 20, e: 60 }, 'm', -30, 300); assert.deepEqual([c.s, c.e], [0, 40])
  dragCue(c, { s: 20, e: 60 }, 'e', 500, 300); assert.equal(c.e, 300)
  const cs = [{ s: 5, e: 30 }, { s: 40, e: 60 }]
  shiftAll(cs, -10, 300); assert.deepEqual(cs, [{ s: 0, e: 25 }, { s: 30, e: 50 }])
  assert.deepEqual(showing(cs, 24.9), [0]); assert.deepEqual(showing(cs, 25), []); assert.deepEqual(showing([{ s: 0, e: 9 }, { s: 5, e: 9 }], 6), [0, 1])
})

test('空作答、未完成提醒、結果字段', () => {
  const data = { edit: ['time', 'text', 'place', 'mix'], init: { cues: [{ s: 1, e: 9, pick: 0 }], y: 92, size: 3.5, clip: [0], music: 0, duck: 0, master: 0 } }
  const a = emptyAnswer('caption', data)
  a.cues[0].s = 2; assert.equal(data.init.cues[0].s, 1); a.cues[0].s = 1
  assert.equal(captionMissing(a, data), '字幕时间还没有调，声音还没有混。')
  assert.equal(missing('caption', a, data), captionMissing(a, data)); assert.equal(missing('caption', a), '')
  a.cues[0].s = 3; a.duck = 10; assert.equal(missing('caption', a, data), '')
  assert.equal(ARENA_OF['B0-2'], 'caption')
  assert.deepEqual(resultView({ sim: 'caption', passed: true, score: 100, checks: [], caption: { level: 2 } }).caption, { level: 2 })
})
