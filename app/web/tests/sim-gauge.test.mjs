// 用途：M17-12b 零件檢測台前端純函數測試（2026-12-14）：照片測量、濾波、判定和後端一致；提醒；講評字段放行。
import test from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { compare, filterAt, gaugeMissing, histOf, judge, measureOf, pathOf, photoOf, rangeOf, scaleOf, weightOf } from '../src/utils/simGauge.js'
import { resultView } from '../src/utils/test.js'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'

const py = (code) => JSON.parse(execFileSync('.venv/bin/python', ['-c', code], { cwd: new URL('../../server', import.meta.url), encoding: 'utf8', maxBuffer: 1 << 28 }))
const SIZE = [96, 80]

test('照片上量到的直徑和缺口，和後端的表一致', () => {
  const { px, rows } = py(`
import json,random
from pathpilot import sim_gauge as s
r=random.Random(5);px={};rows=[]
for dev in s.DEVICES:
    for li in s.KEYS:
        px[dev+li]=s.photos(dev,li)
        for _ in range(60):
            i,dk,t=r.randrange(48),r.randrange(2),r.randrange(4,249,4);rows.append([dev+li,i,dk,t,s.measure(dev,i,li,dk,t)])
print(json.dumps({'px':px,'rows':rows}))`)
  let found = 0
  for (const [k, i, dk, t, want] of rows) {
    const m = measureOf(photoOf(px[k], i, SIZE), dk, t, SIZE)
    if (!want) { assert.equal(m.d, 0); continue }
    found++
    assert.ok(Math.abs(m.d - want[0]) < 1e-9, `${k} ${i} ${dk} ${t}`)
    assert.equal(m.notch, want[1])
  }
  assert.ok(found > 150 && found < rows.length)
})

test('濾波、重量、判定和後端一致', () => {
  const cases = py(`
import json,random
from pathpilot import sim_gauge as s, sim_tasks as st
out=[]
for n in range(24):
    p,t=st.build('gauge',f'j{n}',True,n%3+1);r=random.Random(n);good=s.ref(p,t);rows=[]
    for j in range(4):
        a=dict(good)
        if j:
            a['thr']=s.clean(good,p)['thr']+r.choice([-8,-4,0,4,8]);a['notch']=r.choice([10,15,20])
            if p['level']>1: a.update(med=r.choice(s.MEDS),avg=r.randrange(1,51),win=[5*r.randrange(40),5*r.randrange(40,72)],ln=[10.5,10.5+r.randrange(100,160)/2])
        c=s.clean(a,p);ps=p.get('batch') or p['samples']
        rows.append({'a':a,'m':[s.measure(p['dev'],x['i'],c['light'],c['dark'],c['thr']) for x in ps],'j':[s.judge(p,c,x['i'],x.get('sig')) for x in ps],'f':[s.filter_at(x['sig'],c['med'],c['avg'],40) for x in p.get('tests',[])],'w':[s.weight_of(p,c,x['sig']) for x in p.get('tests',[])]})
    out.append({'p':p,'rows':rows})
print(json.dumps(out))`)
  const near = (x, y) => assert.ok(x === y || Math.abs(x - y) < 1e-6, `${x} ${y}`)
  for (const { p, rows } of cases) {
    const ps = p.batch || p.samples
    for (const { a, m, j, f, w } of rows) {
      ps.forEach((x, i) => {
        const r = judge(p, a, m[i] && { d: m[i][0], notch: m[i][1] }, x.sig)
        near(r.dia, j[i].dia)
        near(r.w, j[i].w)
        assert.equal(r.notch, j[i].notch)
        assert.deepEqual(r.why, j[i].why)
      })
      f.forEach((v, i) => near(filterAt(p.tests[i].sig, a.med, a.avg, 40), v))
      w.forEach((v, i) => near(weightOf(p, a, p.tests[i].sig), v))
    }
    if (p.level === 1) ps.forEach((x, i) => assert.ok(compare(p, rows[0].a, x, rows[0].j[i]).ok))
  }
})

test('提醒、圖表、講評字段', () => {
  const [d, one] = py(`
import json
from pathpilot import sim_tasks as st
print(json.dumps([st.build('gauge','w1',True,2)[0],st.build('gauge','w1',True,1)[0]]))`)
  const e = emptyAnswer('gauge', d)
  assert.deepEqual(e, d.init)
  assert.equal(missing('gauge', e, d), '标准条照片、光线、开工点检还没有选。还没有人工复核。')
  assert.equal(gaugeMissing({ ...e, plate: 'p0', light: 'top', keep: 'k0', hand: { 1: 'ok' } }, d), '')
  assert.equal(gaugeMissing(one.init, one), '光线还没有选。')
  assert.equal(scaleOf(d, e), 0)
  assert.equal(scaleOf(d, { ...e, plate: 'p0', ln: [0, d.bar] }), 1)
  assert.deepEqual(judge(d, e, null).why, ['没找到零件'])
  assert.equal(pathOf([0, 10], 0, 10, 100, 50), 'M0.0 50.0L100.0 0.0')
  assert.deepEqual(rangeOf([5, 5]), [4, 6])
  assert.equal(Math.max(...histOf(new Uint8Array([0, 1, 60, 63]))), 1)
  assert.equal(ARENA_OF['C1-3'], 'gauge')
  assert.deepEqual(resultView({ sim: 'gauge', passed: true, score: 100, checks: [], gauge: { rows: [] } }).gauge, { rows: [] })
})
