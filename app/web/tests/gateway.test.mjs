// 用途：M11-4 考試 AI 通道前端純函數測試（2026-12-06）。
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { usageView, fmtTokens, maskToken, logRow, codeText, curlSample, gwVisible } from '../src/utils/gateway.js'

test('usageView 用量與進度', () => {
  const v = usageView({ limits: { requests: 40, tokens: 60000 }, used: { requests: 4, tokens: 57000 } })
  assert.equal(v.reqText, '4 / 40 次')
  assert.equal(v.tokText, '5.7 万 / 6 万 tokens')
  assert.equal(v.pct, 95)
  assert.equal(v.low, true)
  assert.deepEqual(usageView(null), { reqText: '0 / 0 次', tokText: '0 / 0 tokens', pct: 0, low: false })
  assert.equal(usageView({ limits: { requests: 2, tokens: 10 }, used: { requests: 5, tokens: 0 } }).pct, 100)
})

test('fmtTokens／maskToken', () => {
  assert.equal(fmtTokens(999), '999')
  assert.equal(fmtTokens(300000), '30 万')
  assert.equal(maskToken('ppgw_abcdefghijklmnopqrstuvwxyz'), 'ppgw_ab…wxyz')
  assert.equal(maskToken(''), '')
  assert.equal(maskToken('short'), '•••••')
})

test('logRow 狀態、錯誤碼、截斷', () => {
  const r = logRow({ at: '2026-12-06T02:00:00Z', model: 'qwen', status: 'rejected', code: 'quota_tokens', tokens: 0,
    latency_ms: 0, req_text: '字'.repeat(130), resp_text: '' })
  assert.equal(r.when, '12月6日 10:00')
  assert.equal(r.ok, false)
  assert.equal(r.status, '被拒（额度用完）')
  assert.equal(Array.from(r.q).length, 121)
  assert.equal(logRow({ status: 'ok' }).status, '成功')
  assert.equal(codeText('unknown_x'), 'unknown_x')
})

test('curlSample 缺省用佔位符', () => {
  const s = curlSample('https://x/api/gw/v1', '', '')
  assert.match(s, /https:\/\/x\/api\/gw\/v1\/chat\/completions/)
  assert.match(s, /<你的令牌>/)
  assert.match(s, /deepseek-chat/)
})

test('gwVisible：開關關或非作答中不顯示', () => {
  assert.equal(gwVisible({ open: true }, 'active'), true)
  assert.equal(gwVisible({ open: false }, 'active'), false)
  assert.equal(gwVisible({ open: true }, 'submitted'), false)
  assert.equal(gwVisible(null, 'active'), false)
})

test('作答頁六種題型（含 M11-5 固件題、M11-6 規格題、M11-7 現場題）都掛了卡片；卡片不把令牌寫入存儲', () => {
  const page = readFileSync(new URL('../src/pages/test/index.vue', import.meta.url), 'utf8')
  assert.equal(page.match(/<GatewayCard /g).length, 6)
  const card = readFileSync(new URL('../src/components/GatewayCard.vue', import.meta.url), 'utf8')
  assert.doesNotMatch(card, /setStorage|localStorage/)
})
