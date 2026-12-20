// 用途：M17-12b AI 固件把關前端純函數測試（2026-12-14）：解釋器和後端逐刻一致、代碼顯示、波形區間、串口記錄、提醒、講評字段放行。
import test from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { run } from '../src/utils/miniC.js'
import { aifwMissing, changedN, chanText, codeView, curve, draftOf, highs, logOf, program, spans, stateAt, trial, uptime } from '../src/utils/simAifw.js'
import { resultView } from '../src/utils/test.js'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'

const py = (code) => JSON.parse(execFileSync('.venv/bin/python', ['-c', code], { cwd: new URL('../../server', import.meta.url), encoding: 'utf8', maxBuffer: 1 << 28 }))

test('每台設備、每種寫法、每個用例的輸出都和後端逐刻一致', () => {
  const cases = py(`
import json,random
from pathpilot import mini_c, sim_aifw as s
out=[]
for f in s.DEVICES.values():
    for seed in range(3):
        d=f(random.Random(seed));pins=[o['pin'] for o in d['outs']];ts=d['tests'](random.Random(seed))
        base=[x if isinstance(x,str) else x[0]['code'] for x in d['code']]
        progs=[base]+[[*base[:i],o['code'],*base[i+1:]] for i,x in enumerate(d['code']) if not isinstance(x,str) for o in x[1:]]
        out.append({'chans':d['chans'],'pins':pins,'ts':ts,'progs':[{'src':p,'out':[mini_c.run(p,c,d['chans'],pins) for c in ts]} for p in progs]})
print(json.dumps(out))`)
  let n = 0
  for (const { chans, pins, ts, progs } of cases) for (const p of progs) ts.forEach((c, i) => { assert.deepEqual(run(p.src, c, chans, pins), p.out[i], `${c.id}\n${p.src.join('\n')}`); n++ })
  assert.ok(n > 1500)
})

test('32 位規則：整數相除、溢出、截斷和後端相同', () => {
  const go = (e, decl = []) => run([...decl, 'void loop() {', `digitalWrite(OUT, ${e});`, '}'], { sec: 0.1, t0: 0, in: { A: [[0, 100]] } }, [{ pin: 'A' }], ['OUT']).OUT[0]
  for (const e of ['3 / 4 == 0', '3 / 4.0 == 0.75', '-7 / 2 == -3', '10 - 4 - 3 == 3', '2147483647 + 1 < 0', 'analogRead(A) * 3 == 300', 'millis() - 200 > 4000000000', '0 || 1 && 0 || 1']) assert.equal(go(e), 1, e)
  assert.equal(go('x == 4464', ['uint16_t x = 70000;']), 1)
  assert.equal(go('x == -536', ['int16_t x = 65000;']), 1)
  assert.throws(() => go('1 $ 2'))
  assert.throws(() => go('alert(A)'))
})

test('代碼顯示、試運行、串口記錄、提醒', () => {
  const [d, good] = py(`
import json
from pathpilot import sim_aifw as s, sim_tasks as st
p,t=st.build('aifw','w1',True,2)
print(json.dumps([p,s.ref(p,t)]))`)
  const e = emptyAnswer('aifw', d)
  assert.deepEqual(e, { sel: draftOf(d), tests: [] })
  assert.equal(missing('aifw', e, d), '代码一行都没有改过。')
  assert.equal(aifwMissing({ ...good, tests: [] }, d), '上板用例还没有选。')
  assert.equal(aifwMissing(good, d), '')
  assert.equal(changedN(d, good.sel), 3)
  const v = codeView(d, good.sel)
  assert.equal(v.filter((x) => x.slot >= 0).length, d.slots.length)
  assert.equal(v.filter((x) => x.changed).length, 3)
  assert.equal(v[0].n, 1)
  assert.ok(program(d, good.sel).every((x) => typeof x === 'string'))
  assert.equal(trial(d, e.sel, d.tests[0]).old, null)
  for (const c of d.tests) {
    const r = trial(d, good.sel, c)
    assert.ok(r.old && r.n === Math.round(c.sec * 10))
    const st = stateAt(d, r, 1e9)
    assert.equal(st.length, d.chans.length + d.outs.length)
    const l = logOf(d, r)
    assert.ok(l.rows.length && l.rows[0].t === '0.0' && l.rows.length <= 12)
  }
})

test('波形區間和單位', () => {
  assert.deepEqual(spans([0, 1, 1, 0, 1], 1), [[0.1, 0.3], [0.4, 0.5]])
  assert.deepEqual(spans([0, 1], 0), [[0, 0.1]])
  assert.deepEqual(highs([[0, 0], [5, 1], [7, 0], [9, 1]], 12), [[5, 7], [9, 12]])
  const lv = { pin: 'LEVEL', unit: '%', k: 1 / 32, b: -25, lo: 0, hi: 100 }
  assert.equal(chanText(lv, 2400), '50%')
  assert.equal(chanText(lv, 90), '读数 90')
  assert.equal(chanText({ pin: 'TEMP', unit: '°', k: 1 / 16, b: 0, lo: -26, hi: -8 }, -2032), '读数 -127°')
  assert.equal(chanText({ sw: ['关着', '开着'] }, 1), '开着')
  assert.equal(curve(lv, [[0, 800], [5, 4000]], 10, 50), 'M0.0 50.0L160.0 0.0L320.0 0.0')
  assert.deepEqual([0, 180000, 4294955296].map(uptime), ['刚开机', '已运行 3 分钟', '已运行 49 天'])
  assert.equal(ARENA_OF['C1-1'], 'aifw')
  assert.deepEqual(resultView({ sim: 'aifw', passed: true, score: 100, checks: [], aifw: { bugs: [] } }).aifw, { bugs: [] })
})
