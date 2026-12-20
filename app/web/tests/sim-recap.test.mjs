// 用途：M17-12b 數據復盤模擬器前端純函數測試（2026-12-14）：比率和平時水平與後端一致、時間線定位、留存讀數、提醒、講評字段放行。
import test from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { baseOf, big, clampT, keepAt, pathOf, pct, rateOf, recapMissing, segAt, segStart } from '../src/utils/simRecap.js'
import { resultView } from '../src/utils/test.js'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'

test('用頁面上的工具能算出後端認可的答案', () => {
  const code = `
import json,random
from pathpilot import sim_recap as s
out=[]
for lv in (1,2,3):
    for i in range(5):
        p,t=s.build(random.Random(i),lv); out.append({'p':p,'a':s.ref(p,t),'med':t.get('med'),'leak':t['leak']})
print(json.dumps(out))`
  const rows = JSON.parse(execFileSync('.venv/bin/python', ['-c', code], { cwd: new URL('../../server', import.meta.url), encoding: 'utf8' }))
  const def = { open: ['play', 'see'], click: ['click', 'play'], order: ['order', 'click'] }
  for (const { p, a, med, leak } of rows) {
    assert.equal(p.segs.reduce((n, s) => n + s.sec, 0), p.total)
    const e = emptyAnswer('recap', p)
    assert.match(missing('recap', e, p), /掉点/)
    assert.equal(missing('recap', a, p), '')
    if (p.level === 1) continue
    const use = p.rows.filter((r) => !a.skip.includes(r.id))
    for (const [k, [n, d]] of Object.entries(def)) {
      const usual = baseOf('median', use.map((r) => rateOf(r, n, d)))
      assert.ok(Math.abs(usual - med[k]) < 1e-9)
      assert.equal(rateOf(p.me, n, d) < p.low * usual, k === leak)
      if (k === leak) assert.ok(Math.abs(p.me.order * (usual / rateOf(p.me, n, d) - 1) - a.gain) <= 0.5 + 1e-9)
    }
  }
})

test('時間線定位、留存讀數和曲線路徑', () => {
  const segs = [{ sec: 2 }, { sec: 3 }]
  assert.deepEqual([0, 1.5, 2, 4.9, 5].map((t) => segAt(segs, t)), [0, 0, 1, 1, 1])
  assert.equal(segStart(segs, 1), 2)
  assert.equal(keepAt([100, 80, 40], 1.5), 60)
  assert.equal(keepAt([100, 80, 40], 2), 40)
  assert.equal(pathOf([100, 0], 300, 150), 'M0.00 0.00L300.00 150.00')
  assert.deepEqual([-1, 3.3, 99].map((t) => clampT(t, 20)), [0, 3.5, 20])
})

test('四種平時水平、數字寫法、空數據不出錯', () => {
  const r = [0.2, 0.1, 0.9, 0.3]
  assert.equal(baseOf('last', r), 0.2)
  assert.equal(baseOf('max', r), 0.9)
  assert.equal(baseOf('median', r), 0.25)
  assert.ok(Math.abs(baseOf('mean', r) - 0.375) < 1e-9)
  assert.equal(baseOf('median', []), 0)
  assert.equal(rateOf({ a: 1, b: 0 }, 'a', 'b'), 0)
  assert.equal(pct(0.0456), '4.6%')
  assert.deepEqual([big(99999), big(246300)], ['99999', '24.6万'])
})

test('提醒只列沒做的；講評字段放行；技能對應訓練', () => {
  assert.equal(recapMissing({ drops: [{ t: 3, cause: 'a', fix: '' }] }, { level: 1 }), '还没有完成：掉点的原因和改法。')
  assert.equal(ARENA_OF['B0-5'], 'recap')
  assert.deepEqual(resultView({ sim: 'recap', passed: true, score: 100, checks: [], recap: { curve: [1] } }).recap, { curve: [1] })
})
