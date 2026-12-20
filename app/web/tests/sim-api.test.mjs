// 用途：M17-3b 接口排障模擬器前端純函數測試（2026-12-14）：題目由後端真實生成，核對請求預覽、試跑文字、交卷提醒和接線。
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import test from 'node:test'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'
import { END, nightSum, outText, requestLines, trail } from '../src/utils/simApi.js'
import { resultView } from '../src/utils/test.js'

const py = (code) => JSON.parse(execFileSync('.venv/bin/python', ['-c', code], { cwd: new URL('../../server/', import.meta.url), encoding: 'utf8' }))
const [[d, good, res, night], [one]] = py(`
import json
from pathpilot import sim_tasks as st, sim_api as s
p,t=st.build('api','w1',True,2); g=s.ref(p,t)
print(json.dumps([[p,g,st.grade('api',p,t,g,[]),s.night(t['nights'][0],g['pol'])],[st.build('api','w1',True,1)[0]]]))`)

test('請求預覽：每個部位一行，字段帶引號和逗號', () => {
  const ls = requestLines(d, good.req)
  assert.deepEqual(ls.filter((x) => x.k).map((x) => x.k), d.parts.map((p) => p.k))
  assert.equal(ls[0].text, 'POST')
  assert.match(ls[1].text, /^https:\/\/api\..*\.example\/v2\//)
  const body = JSON.parse(ls.slice(4).map((x) => x.text).join('\n'))   // 參考寫法拼出來是合法 JSON
  assert.equal(Object.keys(body).length, 4)
})

test('試跑文字、交卷提醒和接線', () => {
  assert.equal(trail(['503', '503', 'timeout', '201']), '503 ×2 → 超时 → 201')
  assert.equal(trail([]), '没有请求')
  assert.ok(night.rows.every((x) => END[x[2]]))
  assert.match(nightSum(night).join(), /办好了 10 单,转人工 1 单,停下等人处理 5 单,用时 \d+ 秒$/)
  assert.deepEqual(nightSum({ rows: [[1, ['401'], 'fake', 0]], sec: 3, ban: true, lock: true }), ['没确认就当作成功 1 单', '用时 3 秒', '被封停 30 分钟', '账号被锁定'])
  assert.equal(outText({ order_no: 'A-1', qty: 2 }), '{"order_no": "A-1", "qty": 2}')
  const e = emptyAnswer('api', d)
  assert.deepEqual(e, d.init)
  assert.equal(missing('api', e, d), '请求、出错处理、工具权限、校验规则还没有改过。')
  assert.equal(missing('api', good, d), '')
  assert.equal(missing('api', emptyAnswer('api', one), one), '请求还没有改过。')
  assert.equal(ARENA_OF['D0-3'], 'api')
  assert.equal(resultView({ sim: 'api', ...res }).api.night.rows.length, 16)
})
