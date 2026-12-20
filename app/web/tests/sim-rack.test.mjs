// 用途：M17-8 機櫃布線前端純函數測試（2026-12-14）：題目由後端真實生成，核對空位、端口、線長、標籤、畫線、提醒和接線。
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import test from 'node:test'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'
import { devsFor, gaps, labelText, lack, needLen, portsOf, roomy, uTop, wires } from '../src/utils/simRack.js'
import { resultView } from '../src/utils/test.js'

const py = (code) => JSON.parse(execFileSync('.venv/bin/python', ['-c', code], { cwd: new URL('../../server/', import.meta.url), encoding: 'utf8' }))
const all = py(`
import json
from pathpilot import sim_tasks as st, sim_rack as s
out=[]
for i in range(12):
  for lv in (1,2,3):
    p,t=st.build('rack',f'w{i}',True,lv); g=s.ref(p,t)
    fit={r['id']:[u for u in range(1,20) if s._fits(r,u,p['new']['h'])] for r in p['racks']}
    out.append([p,g,st.grade('rack',p,t,g,[]),fit,{x:s.need(g['u'],v[:2]) for x,v in t['want'].items() if x in g['links']}])
print(json.dumps(out))`)

test('空位、線長和後端一致', () => {
  for (const [d, good, , fit, need] of all) {
    for (const r of d.racks) {
      const us = Array.from({ length: 19 }, (_, i) => i + 1).filter((u) => roomy(d, { rack: r.id, u }))
      assert.deepEqual(us, fit[r.id])
      assert.ok(gaps(r).length)
    }
    for (const [x, n] of Object.entries(need)) assert.ok(Math.abs(needLen(d, good, x) - n) < 1e-9)
  }
  assert.deepEqual(gaps({ blocks: [{ u: 1, h: 2 }, { u: 4, h: 12 }] }), ['U3（1U）', 'U16–U19（4U）'])
})

test('端口、標籤、畫線和進度', () => {
  const [d, good] = all.find((x) => x[0].level === 2)
  assert.deepEqual(devsFor(d, 'p1').map((k) => k[0]), ['A', 'B'])
  const sw = d.devs.find((k) => k[0] === 'sw')
  assert.equal(portsOf(d, good, 'mg', sw).length, 8)
  assert.ok(portsOf(d, good, 'mg', sw).some((p) => p.busy) && portsOf(d, good, 'mg', sw).some((p) => p.taken))
  const [a, b] = labelText(d, good, 'mg', 'ok')
  assert.deepEqual(a.split(' → ').reverse().join(' → '), b)
  assert.match(a, new RegExp(`^${good.rack}-U${good.u}-管理口 → ${good.rack}-U22-`))
  assert.equal(labelText(d, good, 'mg', 'one')[1], '没有标签')
  assert.match(labelText(d, good, 'mg', 'top')[0], new RegExp(`-U${good.u + d.new.h - 1}-管理口`))
  assert.equal(wires(d, good).length, 5)
  assert.ok(wires(d, good).every((w) => !/NaN|undefined/.test(w.d) && w.color))
  assert.equal(wires(d, { ...good, u: 20 }).length, 0)
  assert.equal(uTop(24), 0)
  assert.ok(Object.entries(good.links).every(([x, y]) => lack(x, y) === ''))
  assert.equal(lack('n1', { ...good.links.n1, mod: '' }), '未装模块')
})

test('空作答、交卷提醒和接線', () => {
  for (const [d, good, res] of all) {
    const e = emptyAnswer('rack', d)
    assert.deepEqual(e, d.init)
    assert.ok(missing('rack', e, d))
    assert.equal(missing('rack', good, d), '')
    assert.ok(resultView({ sim: 'rack', ...res }).rack.rows.length >= 2)
  }
  assert.equal(ARENA_OF['E0-2'], 'rack')
})
