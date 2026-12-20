// 用途：M17-11③ AI 頁面驗收前端純函數測試（2026-12-20）：題目由後端真實生成，核對選項文字、每處都有狀態看得到、提醒和接線。
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import test from 'node:test'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'
import { VIEWS, ctlName, optText, shown, viewsOf } from '../src/utils/simAiui.js'
import { changed } from '../src/utils/simUi.js'
import { resultView } from '../src/utils/test.js'

const all = JSON.parse(execFileSync('.venv/bin/python', ['-c', `
import json
from pathpilot import sim_tasks as st, sim_aiui as s
out=[]
for i in range(20):
  for lv in (1,2,3):
    p,t=st.build('aiui',f'w{i}',True,lv); g=s.ref(p,t)
    out.append([p,g,st.grade('aiui',p,t,g,[])])
print(json.dumps(out))`], { cwd: new URL('../../server/', import.meta.url), encoding: 'utf8', maxBuffer: 1 << 26 }))

test('每個設定和選項都有文字，且互不相同', () => {
  for (const [d] of all) for (const p of d.parts) for (const [k, vs] of Object.entries(p.opts)) {
    assert.ok(ctlName(p, k), k)
    const t = vs.map((v) => optText(k, v))
    assert.ok(t.every((x) => x && x !== 'undefined') && new Set(t).size === t.length, `${k} ${t}`)
    assert.ok(!['wrap', 'comp', 'second', 'act'].includes(k) || t.every((x) => /[一-龥]/.test(x)), `${k} ${t}`)
  }
})

test('每一處都能在某個狀態裡點到，每個狀態都有內容', () => {
  for (const [d] of all) {
    const vs = viewsOf(d.parts)
    assert.equal(vs[0], 'normal')
    assert.ok(vs.every((v) => VIEWS[v] && shown(d.parts, v).length))
    assert.equal(new Set(vs.flatMap((v) => shown(d.parts, v))).size, d.parts.length)
  }
})

test('空作答、交卷提醒和接線', () => {
  for (const [d, good, res] of all) {
    const e = emptyAnswer('aiui', d)
    assert.deepEqual(e, d.init)
    assert.match(missing('aiui', e, d), /还没有改/)
    assert.equal(missing('aiui', good, d), '')
    assert.equal(good.parts.filter((a, i) => !changed(a, d.init.parts[i])).length, d.level === 1 ? 1 : 2)
    assert.ok(res.passed && resultView({ sim: 'aiui', ...res }).aiui.rows.length === d.parts.length)
  }
  assert.equal(ARENA_OF['G1-3'], 'aiui')
})
