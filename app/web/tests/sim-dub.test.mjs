// 用途：M17-12b 一鍵成片把關模擬器前端純函數測試（2026-12-14）：秒數與後端一致、試播定位、提醒、講評字段放行。
import test from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { cellSecs, dubMissing, dubOf, frameAt, itemOf, ready, sum, voiceOf } from '../src/utils/simDub.js'
import { resultView } from '../src/utils/test.js'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'

test('每句秒數和後端一致；參考做法落在客戶要的時長內', () => {
  const code = `
import json,random
from pathpilot import sim_dub as s
out=[]
for lv in (1,2,3):
    for i in range(8):
        r=random.Random(i);p,t=s.build(r,lv);a=s.ref(p,t)
        b={**a,'speed':r.choice(s.SPEEDS),'dub':[r.choice(['',*[o['id'] for o in x['dub']]]) for x in p['rows']]}
        out.append({'p':p,'a':a,'b':b,'sa':s.cell_secs(p,a),'sb':s.cell_secs(p,b)})
print(json.dumps(out))`
  const rows = JSON.parse(execFileSync('.venv/bin/python', ['-c', code], { cwd: new URL('../../server', import.meta.url), encoding: 'utf8' }))
  const near = (x, y) => x.forEach((v, i) => assert.ok(Math.abs(v - y[i]) < 1e-9))
  for (const { p, a, b, sa, sb } of rows) {
    near(cellSecs(p, a), sa)
    near(cellSecs(p, b), sb)
    assert.ok(sum(sa) >= p.low && sum(sa) <= p.cap)
    const e = emptyAnswer('dub', p)
    assert.equal(ready(p, e), p.level === 1)
    assert.notEqual(missing('dub', e, p), '')
    assert.equal(missing('dub', a, p), '')
    for (let i = 0; i < 6; i++) {
      assert.ok(itemOf(p, a, 'pic', i).sec + 0.01 >= sa[i])
      assert.equal(dubOf(p, e, i), p.rows[i].ai)
    }
    assert.ok([0, 1].includes(voiceOf(p, a)))
  }
})

test('畫面慢慢推近，素材放完就黑屏', () => {
  const pic = { sec: 2, cell: { x: 10, y: 20, h: 100 } }
  assert.deepEqual(frameAt(pic, 0), { h: 100, x: 10, y: 20 })
  const c = frameAt(pic, 2)
  assert.ok(Math.abs(c.h - 90) < 1e-9 && Math.abs(c.y - 25) < 1e-9 && c.x > 10)
  assert.equal(frameAt(pic, 2.1), null)
})

test('提醒只列沒做的；講評字段放行；技能對應訓練', () => {
  const d = { sets: [{ id: 'voice', opts: [] }], init: { sub: ['a'], pic: ['b'] } }
  const a = { set: { voice: '' }, dub: [''], sub: ['a'], pic: ['b'] }
  assert.equal(dubMissing(a, d), '设定还没有选完。')
  assert.equal(dubMissing({ ...a, set: { voice: 'v' } }, d), '片子还没有改过。')
  assert.equal(dubMissing({ ...a, set: { voice: 'v' }, sub: ['c'] }, d), '')
  assert.equal(ARENA_OF['B1-2'], 'dub')
  assert.deepEqual(resultView({ sim: 'dub', passed: true, score: 100, checks: [], dub: { rows: [] } }).dub, { rows: [] })
})
