// 用途：M17-11③ 界面把關前端純函數測試（2026-12-20）：題目由後端真實生成，逐項比對前後端對比度，核對選項文字、提醒和接線。
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import test from 'node:test'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'
import { CTL, changed, optText, readings } from '../src/utils/simUi.js'
import { resultView } from '../src/utils/test.js'

const all = JSON.parse(execFileSync('.venv/bin/python', ['-c', `
import json
from pathpilot import sim_tasks as st, sim_ui as s
out=[]
for i in range(20):
  for lv in (1,2,3):
    p,t=st.build('ui',f'w{i}',True,lv); g=s.ref(p,t)
    rs=[[k,j,[[r,s.show(r)] for r,_ in s.ratios(q,{**a,k:v},p['page'])]] for j,(q,a) in enumerate(zip(p['parts'],p['init']['parts'])) for k,vs in q['opts'].items() for v in vs]
    out.append([p,g,st.grade('ui',p,t,g,[]),rs])
print(json.dumps(out))`], { cwd: new URL('../../server/', import.meta.url), encoding: 'utf8', maxBuffer: 1 << 26 }))

test('對比度和後端逐項一致', () => {
  let n = 0
  for (const [d, , , rs] of all) {
    const at = {}
    for (const [k, j, want] of rs) {
      const i = (at[`${j}-${k}`] = (at[`${j}-${k}`] ?? -1) + 1)
      const p = d.parts[j]
      const got = readings(p, { ...d.init.parts[j], [k]: p.opts[k][i] }, d.page)
      assert.equal(got.length, want.length)
      got.forEach((x, m) => { assert.ok(Math.abs(x.r - want[m][0]) < 1e-9); assert.equal(x.text, want[m][1]); n++ })
    }
  }
  assert.ok(n > 500)
})

test('每個設定和選項都有文字，且互不相同', () => {
  for (const [d] of all) for (const p of d.parts) for (const [k, vs] of Object.entries(p.opts)) {
    assert.ok(CTL[k], k)
    const t = vs.map((v) => optText(k, v))
    assert.ok(t.every((x) => x && x !== 'undefined') && new Set(t).size === t.length, `${k} ${t}`)
  }
})

test('空作答、交卷提醒和接線', () => {
  for (const [d, good, res] of all) {
    const e = emptyAnswer('ui', d)
    assert.deepEqual(e, d.init)
    assert.match(missing('ui', e, d), /还没有改/)
    assert.equal(missing('ui', good, d), '')
    assert.equal(good.parts.filter((a, i) => !changed(a, d.init.parts[i])).length, d.level === 1 ? 1 : 2)
    assert.ok(res.passed && resultView({ sim: 'ui', ...res }).ui.rows.length === d.parts.length)
  }
  assert.equal(ARENA_OF['G0-4'], 'ui')
})
