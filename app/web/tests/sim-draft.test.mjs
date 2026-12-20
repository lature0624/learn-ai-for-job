// 用途：M17-12b AI 腳本把關模擬器前端純函數測試（2026-12-14）：初稿與後端一致、成稿和口播秒數、提醒、講評字段放行。
import test from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { asked, changed, draftMissing, draftOf, itemOf, needSec, nowOf, stepSec, sumSec } from '../src/utils/simDraft.js'
import { resultView } from '../src/utils/test.js'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'

test('初稿和後端一致；按頁面算出的秒數能達標', () => {
  const code = `
import json,random
from pathpilot import sim_draft as s
out=[]
for lv in (1,2,3):
    for i in range(8):
        r=random.Random(i);p,t=s.build(r,lv);a=s.ref(p,t)
        ask={q['id']:r.choice(q['opts'])['id'] for q in p['slots']}
        out.append({'p':p,'a':a,'ask':ask,'d':s.draft(p,ask)})
print(json.dumps(out))`
  const rows = JSON.parse(execFileSync('.venv/bin/python', ['-c', code], { cwd: new URL('../../server', import.meta.url), encoding: 'utf8' }))
  for (const { p, a, ask, d } of rows) {
    const x = draftOf(p, ask)
    assert.deepEqual([x.parts, x.sec], d)
    const e = emptyAnswer('draft', p)
    assert.equal(asked(p, e.ask), p.level === 1)
    assert.notEqual(missing('draft', e, p), '')
    assert.equal(missing('draft', a, p), '')
    if (p.level === 1) continue
    const { parts } = draftOf(p, a.ask)
    for (let i = 0; i < 6; i++) assert.ok(needSec(itemOf(p, `l${i}`, nowOf(a, parts, `l${i}`)).text, p.rate) <= a.sec[i])
    assert.ok(sumSec(a.sec) <= p.cap && sumSec(a.sec) >= p.low)
  }
})

test('換回原稿同一句不算改過；秒數夾在範圍內', () => {
  const ans = { edits: { l0: { to: 'x', why: '' } } }
  assert.equal(changed(ans, { l0: 'x' }, 'l0'), false)
  assert.equal(nowOf(ans, { l0: 'y' }, 'l0'), 'x')
  assert.equal(nowOf({ edits: {} }, { l0: 'y' }, 'l0'), 'y')
  assert.equal(stepSec(1, -0.5, [1, 12]), 1)
  assert.equal(stepSec(2, 0.5, [1, 12]), 2.5)
  assert.equal(needSec('重 280 克，真轻', 2), 2)
})

test('提醒只列沒做的；講評字段放行；技能對應訓練', () => {
  const d = { slots: [], fx: {}, base: { l0: 'a' }, sec: [2] }
  assert.equal(draftMissing({ ask: {}, edits: {} }, d), '初稿还没有改过。')
  assert.equal(draftMissing({ ask: {}, edits: { l0: { to: 'b', why: '' } } }, d), '有的修改还没有选理由。')
  assert.equal(draftMissing({ ask: {}, edits: { l0: { to: 'b', why: 'fact' } } }, d), '')
  assert.equal(ARENA_OF['B1-1'], 'draft')
  assert.deepEqual(resultView({ sim: 'draft', passed: true, score: 100, checks: [], draft: { rows: [] } }).draft, { rows: [] })
})
