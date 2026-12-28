// M19 協作題純函數（2026-12-20）
import test from 'node:test'
import assert from 'node:assert/strict'
import { chartOf, config, coopUrl, done, drawing, fullPrompt, lastFiles, pairResult, parseResult, pickField, protoPage, resultLines, sizeText, stepOf } from '../src/utils/mcp.js'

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
test('交查詢的題：先列運行結果，再列查詢', () => {
  const m = { ...M, fields: [{ id: 'sql', name: '长说明' }], last: { result: { sql: 'SELECT 1' }, run: { cols: ['城市', '订单数', '件数'], rows: [['北京', 3, 5], [null, 0, 0]] } } }
  assert.deepEqual(resultLines(m), [{ k: '北京', v: '订单数 3 · 件数 5' }, { k: '（空）', v: '订单数 0 · 件数 0' }, { k: 'AI 写的查询', v: 'SELECT 1' }])
  assert.equal(resultLines({ ...m, last: { ...m.last, run: { cols: [], rows: [] } } })[0].v, '没有数据')
})
test('交查詢的題：只給 SQL 代碼框也能收；其他題不收', () => {
  const m = { fields: [{ id: 'sql' }] }
  const t = '先试：\n```sql\nSELECT 1\n```\n改成：\n```sql\nSELECT 2;\n```\n完成'
  assert.deepEqual(parseResult(t, m), { sql: 'SELECT 2;' })
  assert.deepEqual(parseResult('```json\n{"sql": "SELECT 3"}\n```', m), { sql: 'SELECT 3' })
  assert.equal(parseResult(t, M), null); assert.equal(parseResult(t), null); assert.equal(parseResult('没有', m), null)
})
test('練習頁地址', () => { assert.equal(coopUrl('F1-1'), '/pages/mcp/practice?skill=F1-1') })
test('成果有圖：轉成圖表參數，點按名字排；沒有圖返回 null', () => {
  const m = (result) => ({ ...M, last: { result } })
  assert.deepEqual(chartOf(m({ chart: '折线图', points: { 第2周: 5, 第1周: 3 } })), { card: { labels: ['第1周', '第2周'], part: '' }, a: { type: 'line', vals: [3, 5], unit: '元', zero: true, tail: 'same' } })
  assert.equal(chartOf(m({ chart: '柱状图', points: { 甲: 1 } })).a.type, 'bar')
  assert.equal(chartOf(M), null); assert.equal(chartOf(m({ sales: {} })), null)
})
test('交一串步驟的題：先列試跑結果，再逐步列出', () => {
  const m = { ...M, fields: [{ id: 'steps', name: '动作' }], last: { result: { steps: ['检查日期', '发报表'] }, run: { cols: ['第几次', '结果', '总表行数'], rows: [['第 1 次', '发了报表', 6]] } } }
  assert.deepEqual(resultLines(m), [{ k: '第 1 次', v: '结果 发了报表 · 总表行数 6' }, { k: '第 1 步', v: '检查日期' }, { k: '第 2 步', v: '发报表' }])
})
test('交代碼的題：代碼框和 JSON 都能收，代碼裡的花括號不會被當成成果', () => {
  const m = { ...M, fields: [{ id: 'code', name: '长说明' }], last: { result: { code: 'x = 1' }, run: { cols: ['单子', '算出来'], rows: [['第 1 张', '55 元']] } } }
  const py = 'PRICE = {"衬衫": 9}\ndef bill(items, vip):\n    return {}'
  assert.deepEqual(parseResult('改好了：\n```python\n' + py + '\n```\n完成', m), { code: py })
  assert.deepEqual(parseResult('```json\n' + JSON.stringify({ code: py }) + '\n```', m), { code: py })
  assert.equal(parseResult('PRICE = {"衬衫": 9}', m), null)
  assert.deepEqual(resultLines(m), [{ k: '第 1 张', v: '55 元' }, { k: 'AI 写的代码', v: 'x = 1' }])
})
test('逐條處理和問答的題：每條列出寫法、文字、答案和出處', () => {
  const m = (rows) => ({ ...M, fields: [{ id: 'rows', name: '长说明' }], last: { result: { rows } } })
  assert.deepEqual(resultLines(m([{ id: 'K01', who: '客人1', area: '东城区', text: '【客人】说灯没擦。' }])), [{ k: 'K01', v: '客人1 · 东城区 · 【客人】说灯没擦。' }])
  const q = m([{ id: 'Q01', answer: '12', src: 'N1' }])
  q.last.run = { cols: ['问题', '回答'], only: true, rows: [['Q01 卡丢了？', '12 · N1']] }
  assert.deepEqual(resultLines(q), [{ k: 'Q01 卡丢了？', v: '12 · N1' }])
})

test('M19-8 交文件：成果裡的文件編號不當文字列，另外配上鏈接；複製任務時說明文件由用戶上傳', () => {
  const up = { field: 'files', items: [{ id: 7, url: '/api/mcp/file/7?x' }] }
  const m = { ...M, asked: [{}], n_subs: 1, uploads: up, fields: [{ id: 'sales', name: '销售额' }, { id: 'files', name: '图片' }], last: { result: { sales: 3, files: [7, 8] }, files: [{ id: 7, name: 'a.png' }, { id: 8, name: 'b.png' }] } }
  assert.deepEqual(resultLines(m), [{ k: '销售额', v: '3' }])
  assert.deepEqual(lastFiles(m), [{ id: 7, name: 'a.png', url: '/api/mcp/file/7?x' }, { id: 8, name: 'b.png', url: null }])
  assert.deepEqual(lastFiles({ ...m, uploads: null }), [])
  assert.match(fullPrompt({ ...m, asked: [] }), /files 先照例子写/)
  assert.doesNotMatch(fullPrompt(M), /上传/)
  assert.equal(sizeText(208), '1KB'); assert.equal(sizeText(2_500_000), '2.5MB')
})

test('M19-9 交圖的題：網頁給每張圖選飲品，全部選好才能交；複製給 AI 的話不要 JSON', () => {
  const m = { ...M, asked: [{ q: '用在哪？', a: '灯箱' }], fields: [{ id: 'files', name: '编号' }, { id: 'items', name: '配对', pickfile: 'drink', opts: ['甲', '乙'] }],
    uploads: { field: 'files', items: [{ id: 7 }, { id: 9 }] } }
  assert.equal(pickField(m).id, 'items'); assert.equal(pickField(M), null); assert.equal(pickField({ ...M, uploads: { items: [] } }), null)
  assert.equal(pairResult(m, { 7: '甲' }), null)
  assert.deepEqual(pairResult(m, { 7: '甲', 9: '乙' }), { files: [7, 9], items: [{ drink: '甲', file: 7 }, { drink: '乙', file: 9 }] })
  assert.equal(pairResult({ ...m, uploads: { field: 'files', items: [] } }, {}), null)
  const p = fullPrompt(m)
  assert.ok(p.includes('灯箱') && p.includes('a.csv') && !p.includes('输出一个 JSON'))
})

test('M19-9 平台畫的示意圖當圖片顯示；可點原型從起始頁走，頁面不在了回到起始頁', () => {
  const run = (r) => ({ ...M, last: { run: r } })
  assert.equal(drawing(M), ''); assert.equal(drawing(run({ rows: [] })), ''); assert.equal(protoPage(M, ''), null); assert.equal(protoPage(run({}), ''), null)
  assert.equal(drawing(run({ svg: '<svg fill="#fff"/>' })), 'data:image/svg+xml;charset=utf-8,%3Csvg%20fill%3D%22%23fff%22%2F%3E')
  const m = run({ proto: { start: '首页', pages: { 首页: { 开始: '付款' }, 付款: {} } } })
  assert.deepEqual(protoPage(m, ''), { name: '首页', btns: [{ text: '开始', to: '付款' }] })
  assert.deepEqual(protoPage(m, '付款'), { name: '付款', btns: [] })
  assert.equal(protoPage(m, '旧页面').name, '首页'); assert.equal(protoPage(m, 'toString').name, '首页')
})
