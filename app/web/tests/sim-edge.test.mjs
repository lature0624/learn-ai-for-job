// 用途：M17-12b 端側 AI 部署前端純函數測試（2026-12-14）：占用、分數表編號、報警統計和後端一致；提醒；縮圖；講評字段放行。
import test from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { alarmsOf, bootError, cost, edgeMissing, keyOf, lagOf, levelOf, photo, respond, seen, tally } from '../src/utils/simEdge.js'
import { resultView } from '../src/utils/test.js'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'

const py = (code) => JSON.parse(execFileSync('.venv/bin/python', ['-c', code], { cwd: new URL('../../server', import.meta.url), encoding: 'utf8', maxBuffer: 1 << 28 }))

test('占用、編號、報警和後端一致', () => {
  const cases = py(`
import json,random
from pathpilot import sim_edge as s, sim_tasks as st
out=[]
for n in range(45):
    lv=n%3+1
    p,t=st.build('edge',f'j{n}',True,lv);r=random.Random(n);good=s.ref(p,t);rows=[]
    for j in range(8):
        a=dict(good)
        if j:
            a.update(flip=r.randrange(2),swap=r.randrange(2),norm=r.choice(['255','01','11']),thr=r.randrange(5,96,5))
            if lv>1: a.update(model=r.choice('sml'),prec=r.choice(['f32','i8','i8']),calib=r.choice(p['calib'])['id'],hold=r.randrange(1,6))
        c=s.clean(a,p);k=s.cost(p,c['model'],c['prec']);al=s.alarms(p,c);key=s.key_of(p,c)
        rows.append({'a':a,'key':key,'k':k,'resp':s.respond(k,c['hold']),'al':al,'cnt':al and [s.count(p,al),s.count(p,al,0),s.count(p,al,1)],'sc':s.scores(p['dev'],key),'hold':c['hold']})
    out.append({'p':p,'good':good,'rows':rows})
print(json.dumps(out))`)
  let ran = 0
  for (const { p, good, rows } of cases) {
    assert.equal(edgeMissing(good, p), '')
    for (const { a, key, k, resp, al, cnt, sc, hold } of rows) {
      assert.equal(keyOf(p, a), key)
      const m = cost(p, { ...a, ...p.fixed }.model, { ...a, ...p.fixed }.prec)
      for (const x of ['flash', 'ram', 'ms', 'step']) assert.ok(Math.abs(m[x] - k[x]) < 1e-9, x)
      assert.ok(Math.abs(respond(m, hold) - resp) < 1e-9)
      assert.equal(bootError(p, a) === '', al !== null)
      if (!al) continue
      ran++
      const l = alarmsOf(p, a, sc), t = tally(l)
      assert.deepEqual(l.map((x) => x.hit), al)
      assert.deepEqual([[t.miss, t.fa], t.day, t.night], cnt)
    }
  }
  assert.ok(ran > 150)
})

test('提醒、錯誤、縮圖、講評字段', () => {
  const [d, one] = py(`
import json
from pathpilot import sim_tasks as st
print(json.dumps([st.build('edge','w1',True,2)[0],st.build('edge','w1',True,1)[0]]))`)
  const e = emptyAnswer('edge', d)
  assert.deepEqual(e, d.init)
  assert.equal(missing('edge', e, d), '画面裁切、模型、来不及的帧还没有选。')
  assert.equal(edgeMissing({ ...e, fit: 'pad', model: 'm', prec: 'i8', queue: 'latest' }, d), '校准照片还没有选。')
  assert.equal(edgeMissing(one.init, one), '画面裁切还没有选。')
  assert.equal(keyOf(d, e), '')
  assert.equal(bootError(d, e), '先选画面怎么裁切')
  assert.equal(bootError(d, { ...e, fit: 'pad' }), '先选模型')
  assert.match(bootError(d, { ...e, fit: 'pad', model: 's' }), /内存不足/)
  assert.match(bootError({ ...d, chip: { ...d.chip, flash: 12 } }, { ...e, fit: 'pad', model: 'l' }), /烧录失败/)
  assert.equal(bootError(d, { ...e, fit: 'pad', model: 'm', prec: 'i8' }), '先选校准用的照片')
  assert.equal(levelOf([10, 80, 90, 20, 99, 99], 2), 99)
  assert.equal(levelOf([10, 80, 90, 20, 99, 5], 2), 80)
  assert.equal(lagOf({ chip: { gap: 50 } }, { ms: 100 }), 30)
  assert.equal(lagOf({ chip: { gap: 50 } }, { ms: 20 }), 0)
  assert.equal(photo('door', 9).backgroundPosition, `${(1 / 7) * 100}% 20%`)
  assert.match(seen({ dev: 'door', fits: d.fits }, 0, { rot: 1, order: 1 }, 'pad').backgroundImage, /door_12\.png/)
  assert.equal(ARENA_OF['C1-2'], 'edge')
  assert.deepEqual(resultView({ sim: 'edge', passed: true, score: 100, checks: [], edge: { rows: [] } }).edge, { rows: [] })
})
