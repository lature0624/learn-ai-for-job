// 用途：M17-12b 電機調參模擬器前端純函數測試（2026-12-14）：關節運行和讀數與後端一致、點動能看出方向、急停演示、提醒、講評字段放行。
import test from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { cfgOf, estop, jog, measure, motorMissing, pathOf, ready, run, show, stepVal, totalSec } from '../src/utils/simMotor.js'
import { resultView } from '../src/utils/test.js'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'

test('運行結果和後端逐點一致（參考解、沒調過、方向填反、軟限位太窄）', () => {
  const code = `
import json,random
from pathpilot import sim_motor as s
out=[]
for lv in (1,2,3):
    for i in range(6):
        p,t=s.build(random.Random(i),lv);a=s.ref(p,t);rows=[]
        alts=[{},{'kp':1,'ki':0,'kd':0},{'kp':30,'ki':100,'kd':.1}]+([{'dir':-t['dir']},{'count':t['count']//2}]+[{'soft':x['id']} for x in p['soft']] if lv>1 else [])
        for b in alts:
            c=s.clean({**a,**b},p)
            for l in range(p['loads']):
                r=s.run(p,c,l);rows.append({'c':c,'l':l,'th':r['th'][::40],'u':r['u'][::40],'hit':r['hit'],'m':s.measure(p,r)})
        out.append({'p':p,'a':a,'rows':rows})
print(json.dumps(out))`
  const cases = JSON.parse(execFileSync('.venv/bin/python', ['-c', code], { cwd: new URL('../../server', import.meta.url), encoding: 'utf8', maxBuffer: 1 << 28 }))
  for (const { p, a, rows } of cases) {
    for (const { c, l, th, u, hit, m } of rows) {
      const r = run(p, c, l)
      assert.equal(r.hit, hit)
      assert.equal(r.th.length, totalSec(p) * 400)
      th.forEach((v, i) => assert.ok(Math.abs(v - r.th[i * 40]) < 0.01, `${i} ${v} ${r.th[i * 40]}`))
      u.forEach((v, i) => assert.ok(Math.abs(v - r.u[i * 40]) < 0.1))
      const q = measure(p, r)
      for (const k of Object.keys(m)) assert.ok(m[k] === null ? q[k] === null : Math.abs(q[k] - m[k]) < 0.05, k)
    }
    const e = emptyAnswer('motor', p)
    assert.notEqual(missing('motor', e, p), '')
    assert.equal(missing('motor', a, p), '')
    assert.equal(ready(cfgOf(p, e)), p.level === 1)
    const j = jog(p)                       // 點動：手臂一定往上，計數的正負就是方向
    assert.ok(j.deg > 5 && j.deg < 40)
    assert.equal(Math.sign(j.count), p.phys.wire)
  }
})

test('急停演示：只有切斷電源會掉下來；抱閘和切斷都沒有電', () => {
  const d = { phys: { g: [400, 700], D: 7, fc: 70 }, stops: [-25, 125] }
  const end = (a) => estop(d, a).th.at(-1)
  assert.deepEqual([end('brake'), end('hold'), end('cut')], [60, 60, -25])
  assert.ok(end('reverse') < 40)
  assert.deepEqual(['brake', 'cut', 'hold', 'reverse'].map((a) => estop(d, a).live), [false, false, true, true])
})

test('加減不越界、不留小數誤差；提醒只列沒做的；講評字段放行', () => {
  assert.equal(stepVal(0.28, 0.02, [0, 2]), 0.3)
  assert.equal(stepVal(39.5, 5, [0, 40]), 40)
  assert.equal(stepVal(1, -5, [0, 40]), 0)
  assert.equal(show(null, '°'), '没稳住')
  assert.equal(pathOf([0, 100], 0, 100, 2, 10, 10), 'M0.0 10.0L10.0 0.0')
  const d = { edit: ['enc', 'pid', 'safe'], init: { kp: 1, ki: 0, kd: 0 } }
  const a = { count: 0, dir: 0, kp: 1, ki: 0, kd: 0, soft: '', wd: -1, stop: '' }
  assert.equal(motorMissing(a, d), '编码器的每圈计数还没填。')
  assert.equal(motorMissing({ ...a, count: 5 }, d), '编码器方向还没选。')
  assert.equal(motorMissing({ ...a, count: 5, dir: 1 }, d), 'P、I、D 还没有调过。')
  assert.equal(motorMissing({ ...a, count: 5, dir: 1, kp: 4 }, d), '安全设置还没选完。')
  assert.equal(motorMissing({ ...a, count: 5, dir: 1, kp: 4, soft: 's0', wd: 0, stop: 'e1' }, d), '')
  assert.equal(ARENA_OF['C1-4'], 'motor')
  assert.deepEqual(resultView({ sim: 'motor', passed: true, score: 100, checks: [], motor: { runs: [] } }).motor, { runs: [] })
})
