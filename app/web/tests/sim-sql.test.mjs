// 用途：M17-9③ SQL 取數前端純函數測試（2026-12-19）：題目由後端真實生成，核對插入、空作答、提醒和接線。
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import test from 'node:test'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'
import { cellText, insertAt } from '../src/utils/simSql.js'
import { resultView } from '../src/utils/test.js'

const all = JSON.parse(execFileSync('.venv/bin/python', ['-c', `
import json
from pathpilot import sim_tasks as st, sim_sql as s
out=[]
for i in range(3):
  for lv in (1,2,3):
    p,t=st.build('sql',f'w{i}',True,lv); g=s.ref(p,t); out.append([p,g,st.grade('sql',p,t,g,[])])
print(json.dumps(out))`], { cwd: new URL('../../server/', import.meta.url), encoding: 'utf8' }))

test('點按鈕插入詞語', () => {
  const type = (...ks) => ks.reduce((s, k) => insertAt(s.text, s.pos, k), { text: '', pos: 0 }).text
  assert.equal(type('SELECT', 'COUNT(', '*', ')', 'FROM', 'orders', 'WHERE', 'status', '<>', "'"), "SELECT COUNT(*) FROM orders WHERE status <>'")
  assert.equal(type('SELECT', 'channel', ',', 'SUM(', 'amount', ')'), 'SELECT channel, SUM(amount)')
  assert.equal(type('orders', '.', 'id'), 'orders.id')
  assert.deepEqual(insertAt('SELECT FROM orders', 7, 'id'), { text: 'SELECT id FROM orders', pos: 10 })
  assert.equal(insertAt('abc', undefined, ',').text, 'abc,')
  assert.equal(insertAt('abc', 99, '\n').text, 'abc\n')
  assert.deepEqual([null, '', 0, 'x'].map(cellText), ['NULL', '（空字符串）', '0', 'x'])
})

test('空作答、交卷提醒和接線', () => {
  for (const [d, good, res] of all) {
    const e = emptyAnswer('sql', d)
    assert.deepEqual(e, d.init)
    assert.match(missing('sql', e, d), /还没有写查询/)
    assert.match(missing('sql', { sql: good.sql.map((s, i) => d.init.sql[i] || s) }, d), /初稿还没有改/)
    assert.equal(missing('sql', good, d), '')
    assert.equal(resultView({ sim: 'sql', ...res }).sql.rows.length, d.tasks.length)
  }
  assert.equal(ARENA_OF['F0-2'], 'sql')
})
