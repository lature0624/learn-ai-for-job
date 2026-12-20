// M4-4b AI 評分結果頁純函數測試（2026-12-01）：待評分／人工復核中／通過／未通過標題、每項級別與達標、
// 成品逐項判斷、總評與建議、輪詢判斷（待評分才輪詢，轉人工和已出結果不輪詢）。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { resultView, aiView, needGradePoll } from '../src/utils/test.js'

const mc = [{ name: '有成品', ok: true }]
const ai = {
  pass_level: 3,
  criteria: [{ no: 1, name: '主体明确', level: 4, level_name: '优秀', reason: '茶杯居中' },
    { no: 2, name: '不出现人物', level: 2, level_name: '勉强', reason: '角落有手' }],
  deliverables: [{ no: 1, name: '封面', ok: true, reason: '3:4' }, { no: 2, name: '镜头', ok: false, reason: '只有 2 秒' }],
  summary: '整体清新', suggestions: ['去掉手部', ' '],
}

test('待評分與人工復核中', () => {
  const p = resultView({ passed: null, pending_ai: true, machine_check: mc })
  assert.equal(p.title, '已交卷，待评分')
  assert.equal(p.review, false)
  assert.match(p.waitNote, /几分钟内出结果/)
  assert.equal(p.ai, null)
  const s = resultView({ passed: null, pending_ai: true, ai_stuck: true, machine_check: mc })
  assert.equal(s.title, '已交卷，人工复核中')
  assert.match(s.waitNote, /人工复核/)
})

test('評分後：未通過顯示每項級別、成品判斷、總評、建議', () => {
  const v = resultView({ passed: false, pending_ai: false, machine_check: mc, reason: 'AI 评分未通过', ai })
  assert.equal(v.title, '未通过')
  assert.equal(v.waitNote, '')
  assert.deepEqual(v.ai.criteria.map((c) => [c.level, c.ok]), [['4/4 优秀', true], ['2/4 勉强', false]])
  assert.equal(v.ai.criteria[1].reason, '角落有手')
  assert.deepEqual(v.ai.deliverables.map((d) => d.text), ['符合要求', '不符合要求'])
  assert.equal(v.ai.summary, '整体清新')
  assert.deepEqual(v.ai.suggestions, ['去掉手部'])
  assert.match(v.ai.need, /合格.*3\/4/)
  const ok = resultView({ passed: true, pending_ai: false, machine_check: mc, ai: { ...ai, deliverables: [] } })
  assert.equal(ok.title, '通过')
  assert.deepEqual(ok.ai.deliverables, [])
})

test('aiView 容錯：缺字段、無評分', () => {
  assert.equal(aiView(null), null)
  assert.equal(aiView({}), null)
  const v = aiView({ criteria: [{ no: 1, name: 'x', level: 3 }] })
  assert.equal(v.criteria[0].level, '3/4 合格')
  assert.equal(v.criteria[0].ok, true)
})

test('輪詢判斷', () => {
  assert.equal(needGradePoll({ status: 'submitted', result: { pending_ai: true } }), true)
  assert.equal(needGradePoll({ status: 'submitted', result: { pending_ai: true, ai_stuck: true } }), false)
  assert.equal(needGradePoll({ status: 'submitted', result: { pending_ai: false, passed: true } }), false)
  assert.equal(needGradePoll({ status: 'active', result: null }), false)
  assert.equal(needGradePoll(null), false)
})

// M4-5（2026-12-01）：寫提示詞題按提示詞文字評分；圖片檢查只作參考
test('寫提示詞題：提示詞評分標題、檢查點口徑、圖片參考檢查', () => {
  const v = aiView({
    basis: 'prompt', pass_level: 3,
    criteria: [{ no: 1, name: '写到「必须有」：茶杯', level: 3, reason: '写了茶杯' }],
    image_check: { available: true, note: '按提示词评分，图片检查仅供参考，不单独决定是否通过。',
      items: [{ name: '图片比例为 1:1', ok: true, note: '实际 800×800' }, { name: '画面中没有文字', ok: false, note: '有字' },
        { name: '与简报不符', ok: null }] },
  })
  assert.equal(v.heading, '提示词评分')
  assert.match(v.need, /每个检查点/)
  assert.deepEqual(v.imageCheck.items.map((x) => [x.text, x.cls]),
    [['符合', 'ok-t'], ['可能不符', 'warn-t'], ['未能判断', 'small']])
  const w = aiView({ criteria: [{ no: 1, name: 'x', level: 3 }] })
  assert.equal(w.heading, 'AI 评分')
  assert.equal(w.imageCheck, null)
  assert.equal(aiView({ basis: 'prompt', criteria: [] }).imageCheck, null)
})

test('M4-6 作品題：等待评审、評審結果（不輪詢）', () => {
  const w = resultView({ passed: null, pending_ai: false, pending_review: true, review_due_at: '2026-12-04T02:00:00+00:00', machine_check: mc })
  assert.equal(w.title, '已交卷，等待评审')
  assert.equal(w.pending, true)
  assert.equal(w.review, false)
  assert.match(w.waitNote, /最晚 12月4日 10:00 出结果/)
  assert.equal(w.ai, null)
  assert.equal(needGradePoll({ status: 'submitted', result: { passed: null, pending_ai: false, pending_review: true } }), false)
  const done = resultView({ passed: false, pending_ai: false, pending_review: false, machine_check: mc, reason: '评审未通过', review: ai })
  assert.equal(done.title, '未通过')
  assert.equal(done.waitNote, '')
  assert.equal(done.ai.heading, '评审结果')
  assert.deepEqual(done.ai.deliverables.map((d) => d.ok), [true, false])
})
