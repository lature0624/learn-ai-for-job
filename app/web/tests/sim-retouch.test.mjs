// 用途：M17-12b AI 初稿修圖模擬器前端純函數測試（2026-12-14）：圖片地址和面積與後端一致、框選、標誌移動、重打文字、提醒、講評放行。
import test from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { boxState, copyStyle, elSize, moveTo, query, rectStyle, retouchMissing, spent, toBox } from '../src/utils/simRetouch.js'
import { resultView } from '../src/utils/test.js'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'

test('圖片地址、已改面積和外框與後端一致', () => {
  const code = `
import json,random
from pathpilot import sim_retouch as s
out=[]
for lv in (1,2,3):
    for i in range(6):
        p,t=s.build(random.Random(i),lv); a=s.ref(p,t); a['ops'].append({'tool':'redraw','box':[100,100,400,500],'copy':None}); a['ops'].append({'tool':'photo','box':[300,300,600,700],'copy':None})
        out.append({'p':p,'a':a,'q':s.query(a),'n':100*s.spent([{'box':[v/1000 for v in o['box']]} for o in a['ops']])})
print(json.dumps(out))`
  for (const { p, a, q, n } of JSON.parse(execFileSync('.venv/bin/python', ['-c', code], { cwd: new URL('../../server', import.meta.url), encoding: 'utf8' }))) {
    assert.equal(query(a), q)
    assert.ok(Math.abs(spent(a.ops) - n) < 0.6, `${spent(a.ops)} ${n}`)
    assert.match(missing('retouch', emptyAnswer('retouch', p), p), /还没有修/)
    assert.equal(missing('retouch', a, p), '')
    if (p.el) assert.deepEqual(elSize(p.el, 'logo', 5), [16.5, 6])
  }
})

test('框選：方向不限、夾在圖內、太小算點一下、太大不收', () => {
  assert.deepEqual(toBox({ x: 0.5, y: 0.6 }, { x: 0.2, y: -1 }), [200, 0, 500, 600])
  assert.deepEqual([[0, 0, 10, 90], [0, 0, 600, 600], [0, 0, 500, 500]].map((b) => boxState(b, 0.25)), ['small', 'big', ''])
  assert.equal(rectStyle([100, 200, 300, 500]).height, '30%')
  assert.equal(spent([]), 0)
})

test('標誌不會拖出畫面；文字按框縮放並在空格換行', () => {
  const el = { logo: [3.3, 1.2] }, e = { x: 0, y: 0, s: 5 }
  moveTo(el, 'logo', e, 200, 200)
  assert.deepEqual([e.x, e.y], [83.5, 127.3])
  moveTo(el, 'logo', e, -9, -9)
  assert.deepEqual([e.x, e.y], [0, 0])
  const c = copyStyle('清露 保湿精华液', 100, 100)
  assert.deepEqual(c.rows, ['清露', '保湿精华液'])
  assert.equal(c.size, 18)
})

test('提醒只列沒做的；講評字段放行；技能對應訓練', () => {
  const init = { logo: { x: 1, y: 1 }, tag: { x: 2, y: 2 } }
  assert.equal(retouchMissing({ ops: [1], temp: 1, expo: 0, logo: { x: 5, y: 1 }, tag: { x: 2, y: 2 } }, { level: 2, init }), '“AI 生成”标识还没放好。')
  assert.equal(retouchMissing({ ops: [1] }, { level: 1 }), '')
  assert.equal(ARENA_OF['A1-2'], 'retouch')
  assert.deepEqual(resultView({ sim: 'retouch', passed: true, score: 100, checks: [], retouch: { a: 1 } }).retouch, { a: 1 })
})
