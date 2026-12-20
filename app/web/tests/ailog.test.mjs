// 用途：M11-3 AI 協作記錄前端純函數測試（2026-12-06）。
import test from 'node:test'
import assert from 'node:assert/strict'
import { parseTools, validateAiLog, formFromLog, precheckAiShot, collabRow, collabRows, AL_LIMITS } from '../src/utils/ailog.js'

test('parseTools 分隔、去重、截長', () => {
  assert.deepEqual(parseTools('DeepSeek, 豆包、deepseek；ChatGPT\n'), ['DeepSeek', '豆包', 'ChatGPT'])
  assert.deepEqual(parseTools(''), [])
  assert.equal(parseTools('x'.repeat(30))[0].length, AL_LIMITS.toolLen)
})

test('validateAiLog 校驗與請求體', () => {
  assert.equal(validateAiLog({}).ok, false)
  assert.match(validateAiLog({ tools: 'a,b,c,d,e,f' }).error, /最多填 5/)
  assert.match(validateAiLog({ tools: 'a', rounds: '-1' }).error, /轮数/)
  assert.match(validateAiLog({ tools: 'a', rounds: '1.5' }).error, /轮数/)
  assert.match(validateAiLog({ humanFix: '字'.repeat(301) }).error, /300/)
  const v = validateAiLog({ tools: 'DeepSeek、豆包', rounds: '6', humanFix: ' 改了配色 ', logText: '' })
  assert.equal(v.ok, true)
  assert.deepEqual(v.body, { tools: ['DeepSeek', '豆包'], rounds: 6, human_fix: '改了配色', log_text: '' })
  assert.equal(validateAiLog({ logText: '我：……', rounds: '' }).body.rounds, null)
})

test('formFromLog 回填', () => {
  assert.deepEqual(formFromLog({ tools: ['A', 'B'], rounds: 0, human_fix: 'x', log_text: 'y' }),
    { tools: 'A、B', rounds: '0', humanFix: 'x', logText: 'y' })
  assert.deepEqual(formFromLog(null), { tools: '', rounds: '', humanFix: '', logText: '' })
})

test('precheckAiShot 類型、大小、張數', () => {
  assert.equal(precheckAiShot({ name: 'a.png', size: 100 }, 0).ok, true)
  assert.equal(precheckAiShot({ name: 'a.gif', size: 100 }, 0).ok, false)
  assert.equal(precheckAiShot({ name: 'a.jpg', size: 6e6 }, 0).ok, false)
  assert.match(precheckAiShot({ name: 'a.jpg', size: 1 }, 3).msg, /最多/)
})

test('collabRow 展示', () => {
  const r = collabRow({ finished_at: '2026-12-06T02:00:00Z', tools: ['DeepSeek'], rounds: 6, human_fix: '补了漏标' })
  assert.equal(r.when, '12月6日 10:00')
  assert.equal(r.tools, 'DeepSeek')
  assert.equal(r.rounds, '6 轮对话')
  assert.equal(collabRow({ tools: [], rounds: null }).tools, '未填写工具')
  assert.equal(collabRow({ rounds: null }).rounds, '')
  assert.equal(collabRows(null).length, 0)
})

test('技能卡行帶 AI 協作方式', async () => {
  const { skillRow, employerRow } = await import('../src/utils/card.js')
  const s = skillRow({ code: 'A1-1', stage: 'passed_1', ai_collab: [{ tools: ['Kimi'], rounds: 2, human_fix: 'x' }] })
  assert.equal(s.collab[0].tools, 'Kimi')
  assert.deepEqual(skillRow({ code: 'A1-2', stage: 'not_started' }).collab, [])
  assert.equal(employerRow({ code: 'A1-1', ai_collab: [{ tools: [], rounds: null, human_fix: '改图' }] }).collab[0].fix, '改图')
})

test('頁面接入：作答頁八種題型（含 M16 操作模擬題、 M15-4 選擇題、M11-5 固件題、M11-6 規格題、M11-7 現場題）都顯示 AI 說明、結果頁有 AI 協作記錄、技能卡和分享頁顯示 AI 協作方式', async () => {
  const { readFileSync } = await import('node:fs')
  const rd = (p) => readFileSync(new URL(p, import.meta.url), 'utf8')
  const t = rd('../src/pages/test/index.vue')
  assert.equal((t.match(/\{\{ aiPolicy \}\}/g) || []).length, 8)
  assert.match(t, /<AiLogCard v-if="a.status === 'submitted' && needsAiLog\(a.qtype\)"/)
  const dt = rd('../src/pages/skills/detail.vue') // 考試規則必須在開考前看得到
  assert.match(dt, /d\.test\.notice/)
  assert.match(dt, /d\.value\.test\.note, d\.value\.test\.ai_policy/)
  assert.match(rd('../src/pages/card/index.vue'), /AI 协作方式/)
  assert.match(rd('../src/pages/card/share.vue'), /AI 协作方式/)
  const c = rd('../src/components/AiLogCard.vue')
  assert.match(c, /\/shots\?script=hans/)
  assert.doesNotMatch(rd('../src/pages/card/share.vue'), /log_text/)
})
