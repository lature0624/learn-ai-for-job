// M19 協作題純函數（2026-12-20）
import test from 'node:test'
import assert from 'node:assert/strict'
import { config, coopUrl, done, fullPrompt, parseResult, resultLines, stepOf } from '../src/utils/mcp.js'

const M = { asked: [], n_subs: 0, brief: 'b', files: { 'a.csv': 'x,y' }, fields: [{ id: 'sales', name: '销售额' }, { id: 'rows', name: '分类' }], example: {}, last: null }
test('步驟：問需求 → AI 做 → 驗收', () => {
  assert.equal(stepOf(M), 1)
  assert.equal(stepOf({ ...M, asked: [{}] }), 2)
  assert.equal(stepOf({ ...M, asked: [{}], n_subs: 1 }), 3)
})
test('從 AI 回覆取 JSON：帶說明、帶代碼框都行；數組和壞的不收', () => {
  assert.deepEqual(parseResult('好的：\n```json\n{"a": 1}\n```\n完成'), { a: 1 })
  assert.equal(parseResult('没有'), null); assert.equal(parseResult('{坏}'), null); assert.equal(parseResult('[1]'), null)
  assert.deepEqual(parseResult('先算 {抖音}：1+2\n{"a": {"b": 3}}'), { a: { b: 3 } })
})
test('成果顯示、驗收齊全、整段任務和配置', () => {
  const m = { ...M, last: { result: { sales: { 抖音: 3 }, rows: [{ id: 'L01', type: '物流', order_no: '', human: true }] } }, review: [{ id: 'r1' }] }
  assert.deepEqual(resultLines(m), [{ k: '销售额', v: '抖音 3' }, { k: 'L01', v: '物流 · 没有单号 · 转人工' }])
  assert.equal(done(m, {}, 'x'), false); assert.equal(done(m, { r1: false }, 'x'), true); assert.equal(done(m, { r1: true }, ''), false)
  assert.match(fullPrompt({ ...M, asked: [{ q: 'q?', a: 'a.' }] }), /q\? a\.[\s\S]*a\.csv[\s\S]*x,y/)
  assert.match(fullPrompt({ ...M, fields: [{ id: 'rows', name: '分类', item: { id: '编号', type: '类别' } }, { id: 'best', name: '最高', enum: ['甲', '乙'] }] }), /- rows：分类；id 编号，type 类别\n- best：最高，只能是 甲、乙$/)
  assert.equal(JSON.parse(config('u', 't')).mcpServers.transkill.headers.Authorization, 'Bearer t')
})
test('練習頁地址', () => { assert.equal(coopUrl('F1-1'), '/pages/mcp/practice?skill=F1-1') })
