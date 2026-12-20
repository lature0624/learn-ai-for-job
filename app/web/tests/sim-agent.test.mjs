// 用途：M17-3b 智能體把關前端純函數測試（2026-12-14）：題目和試跑由後端真實生成，核對小結文字、進度、交卷提醒和接線。
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import test from 'node:test'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'
import { END, recDone, runSum, span, yuan } from '../src/utils/simAgent.js'
import { resultView } from '../src/utils/test.js'

const py = (code) => JSON.parse(execFileSync('.venv/bin/python', ['-c', code], { cwd: new URL('../../server/', import.meta.url), encoding: 'utf8' }))
const [d, good, res, raw, one] = py(`
import json
from pathpilot import sim_tasks as st, sim_agent as s
p,t=st.build('agent','w1',True,2); g=s.ref(p,t)
print(json.dumps([p,g,st.grade('agent',p,t,g,[]),s.act(p,t,{'op':'run','ans':p['init']}),st.build('agent','w1',True,1)[0]]))`)

test('費用、時間和小結文字', () => {
  assert.equal(yuan(325), '¥3.25')
  assert.deepEqual([span(40), span(300), span(260)], ['40 秒', '5 分钟', '4 分 20 秒'])
  assert.ok(res.agent.run.rows.every((x) => END[x.end]))
  assert.match(runSum(res.agent.run).join(), /^办好了 8 件,停下，转给人 5 件,请人确认 3 次,共花 ¥\d+\.\d\d$/)
  assert.match(runSum(raw).join(), /重来 3 次，没办成，没人知道 \d 件/)
})

test('進度、交卷提醒和接線', () => {
  assert.deepEqual([null, { ok: true }, { ok: false, step: null, why: 'o1' }, { ok: false, step: 0, why: null }, { ok: false, step: 0, why: 'o1' }].map(recDone), [false, true, false, false, true])
  const e = emptyAnswer('agent', d)
  assert.deepEqual(e, d.init)
  assert.equal(missing('agent', e, d), '还有 4 份记录没判断完。上限和权限还没有改过。')
  assert.equal(missing('agent', good, d), '')
  assert.equal(missing('agent', emptyAnswer('agent', one), one), '还有 3 份记录没判断完。')
  assert.equal(ARENA_OF['D1-2'], 'agent')
  assert.equal(resultView({ sim: 'agent', ...res }).agent.run.rows.length, 13)
})
