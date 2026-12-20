// 用途：M17-8 機房換件前端純函數測試（2026-12-14）：題目和現場由後端真實生成，核對摘要、可用部件、提醒和接線。
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import test from 'node:test'
import { ARENA_OF, emptyAnswer, missing, sceneOf } from '../src/utils/sim.js'
import { handy, issues, kindOf, leftover, orderNote, slotName, specs } from '../src/utils/simSwap.js'
import { resultView } from '../src/utils/test.js'

const py = (code) => JSON.parse(execFileSync('.venv/bin/python', ['-c', code], { cwd: new URL('../../server/', import.meta.url), encoding: 'utf8' }))
const [d, good, res, o, opened, done] = py(`
import json
from pathpilot import sim_tasks as st, sim_swap as s
p,t=st.build('swap','w1',True,2); g=s.ref(p,t)
o=next(x for x in t['orders'] if x['kind']=='dimm'); n=next(i for i,x in enumerate(g['steps']) if x['op']=='pull' and x['a']==o['m'])
do=lambda k: s.act(p,t,{'op':'do','ans':{'steps':g['steps'][:k]}})
print(json.dumps([p,g,st.grade('swap',p,t,g,[]),{'m':o['m'],'slot':o['slot'],'id':o['id'],'sn':o['sn']},do(n+1),do(len(g['steps']))]))`)

test('遠程管理頁摘要和槽位說法', () => {
  assert.deepEqual(['d3', 'p1', 'B2'].map(kindOf), ['disk', 'psu', 'dimm'])
  assert.deepEqual(['d3', 'p1', 'B2'].map(slotName), ['硬盘 3', '电源 1', '内存 B2'])
  assert.deepEqual(issues(d.now.pages[o.id]).map((r) => r.slot), [o.slot])
  assert.equal(specs(d.now.pages[o.id]).length, 3)
  assert.ok(Object.values(done.pages).every((p) => issues(p).every((r) => r.st === 'build')))
})

test('拔出後的可用部件、工單進度和提醒', () => {
  const list = handy(d, opened, o.slot)
  assert.ok(list.some((x) => x.id === `${o.m}:${o.slot}`) && list.filter((x) => x.id.startsWith('s')).length === 4)
  assert.equal(handy(d, done, o.slot).filter((x) => x.id.startsWith('s')).length, 3)
  const od = d.orders.find((x) => x.id === o.id)
  assert.equal(orderNote(od, d.now), '还没核对机器')
  assert.match(orderNote(od, opened), /^已找到，在 \d+U$/)
  assert.equal(orderNote(od, { ...opened, stops: { [o.id]: 'busy' } }), '已停下上报')
  assert.match(leftover(opened), /^\d+U 还没恢复原样。还有 \d 个旧件没登记去处。$/)
  assert.equal(leftover(done), '')
})

test('空作答、交卷提醒和接線', () => {
  assert.deepEqual(emptyAnswer('swap', d), { steps: [] })
  assert.equal(missing('swap', { steps: [] }, d), '还没有动手处理工单。')
  assert.equal(missing('swap', good, d), '')
  assert.equal(ARENA_OF['E0-1'], 'swap')
  assert.equal(sceneOf('E0-1'), 'bench')
  assert.equal(resultView({ sim: 'swap', ...res }).swap.orders.length, 2)
})
