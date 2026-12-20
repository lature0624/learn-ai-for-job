// 用途：M17-9③ 看板把關前端純函數測試（2026-12-19）：題目由後端真實生成，核對圖形、數字輸入、提醒和接線。
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import test from 'node:test'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'
import { chart, numText, readNum } from '../src/utils/simDash.js'
import { resultView } from '../src/utils/test.js'

const all = JSON.parse(execFileSync('.venv/bin/python', ['-c', `
import json
from pathpilot import sim_tasks as st, sim_dash as s
out=[]
for i in range(12):
  for lv in (1,2,3):
    p,t=st.build('dash',f'w{i}',True,lv); g=s.ref(p,t); out.append([p,g,st.grade('dash',p,t,g,[])])
print(json.dumps(out))`], { cwd: new URL('../../server/', import.meta.url), encoding: 'utf8' }))

test('圖形：從 0 開始時柱高和數字成正比，截斷時差距變大', () => {
  for (const [d, good] of all) d.cards.forEach((c, i) => {
    if (c.kpi) return
    const a = { ...good.cards[i], type: 'bar', tail: 'same' }
    const g = chart(c, { ...a, zero: true })
    assert.equal(g.lo, 0)
    for (const p of g.marks) assert.ok(Math.abs(p.h - (p.v / g.hi) * 100) < 1e-9 && p.h <= 100)
    const cut = chart(c, { ...a, zero: false })
    const ratio = (x) => Math.max(...x.marks.map((p) => p.h)) / Math.min(...x.marks.map((p) => p.h))
    assert.ok(cut.lo > 0 && ratio(cut) > ratio(g) && cut.marks.every((p) => p.h > 0 && p.h <= 100))
    for (const type of ['line', 'bar', 'pie']) for (const vals of [a.vals, a.vals.map(() => null), a.vals.map(() => 0), a.vals.map((_, k) => (k ? 0 : 5)), a.vals.map(() => -3)])
      for (const zero of [true, false]) assert.doesNotMatch(JSON.stringify(chart(c, { ...a, type, vals, zero })), /NaN|Infinity/)
  })
})

test('沒過完的月份：標明、不畫、照常', () => {
  const [d, good] = all.find(([p]) => p.level === 2)
  const i = d.cards.findIndex((c) => c.kind === 'trend')
  const f = (tail, type = 'line') => chart(d.cards[i], { ...good.cards[i], type, tail })
  assert.deepEqual(['same', 'mark', 'drop'].map((t) => f(t).marks.length), [6, 6, 5])
  assert.ok(f('mark').dash && f('mark').marks[5].part && !f('same').dash && !f('drop').dash)
  assert.equal(f('drop', 'pie').slices.length, 5)
  const v = chart(d.cards[i], { ...good.cards[i], type: 'line', tail: 'mark', vals: [50, 30, 60, 55, 58, 20] })
  assert.deepEqual(v.marks.map((p) => p.below), [false, true, false, true, false, true])
})

test('數字輸入', () => {
  assert.deepEqual(['12.5', '12.', '.5', ' 3，000 ', '-2', '', '-', 'x', '1.2.3', '1e5', '9999999999'].map(readNum), [12.5, 12, 0.5, 3000, -2, null, null, null, null, null, null])
  assert.deepEqual([null, 0, 12, 12.34].map(numText), ['？', '0', '12', '12.3'])
})

test('空作答、交卷提醒和接線', () => {
  for (const [d, good, res] of all) {
    const e = emptyAnswer('dash', d)
    assert.deepEqual(e, d.init)
    assert.match(missing('dash', e, d), /还没有改/)
    assert.equal(missing('dash', good, d), '')
    const k = e.cards.findIndex((c) => c.vals)
    e.cards[k].vals[0] = null
    assert.match(missing('dash', e, d), /没有填好/)
    assert.ok(res.passed && resultView({ sim: 'dash', ...res }).dash.rows.length === d.cards.length)
  }
  assert.equal(ARENA_OF['F0-4'], 'dash')
})
