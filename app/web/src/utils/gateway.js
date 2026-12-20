// 用途：M11-4 考試 AI 通道（考試網關）前端純函數（2026-12-06）：用量展示、剩餘時間、日誌行、令牌遮擋、
//       OpenAI 兼容接入示例。令牌明文只在領取時返回一次，前端不落盤。
import { fmtBeijing } from './test.js'

export const GW_NOTE = '考试期间可把下面的 Base URL 和令牌填进任何支持 OpenAI 接口的工具（如 Cherry Studio、Chatbox、自己写的脚本）。' +
  '只在本次作答内有效，交卷或超时自动失效；请求记录只有你自己能看到，不影响分数。'

const n = (x) => Number(x) || 0

/** 用量一行：{ reqText, tokText, pct（0–100，取兩者較高）, low（剩餘 ≤10%） }。 */
export function usageView(st) {
  const lim = (st && st.limits) || {}
  const used = (st && st.used) || {}
  const lr = n(lim.requests)
  const lt = n(lim.tokens)
  const pr = lr ? n(used.requests) / lr : 0
  const pt = lt ? n(used.tokens) / lt : 0
  const pct = Math.min(100, Math.round(Math.max(pr, pt) * 100))
  return {
    reqText: `${n(used.requests)} / ${lr} 次`,
    tokText: `${fmtTokens(n(used.tokens))} / ${fmtTokens(lt)} tokens`,
    pct,
    low: pct >= 90,
  }
}

/** tokens 數簡寫：12345 → 1.2 万；999 → 999。 */
export function fmtTokens(x) {
  const v = n(x)
  if (v >= 10000) return `${(Math.round(v / 1000) / 10).toString()} 万`
  return String(v)
}

/** 令牌遮擋顯示：前 7 位＋…＋後 4 位。 */
export function maskToken(tok) {
  const t = String(tok || '')
  if (t.length <= 14) return t ? '•'.repeat(t.length) : ''
  return `${t.slice(0, 7)}…${t.slice(-4)}`
}

/** 日誌一行：{ when, model, ok, status, tokens, ms, q, a }；q／a 截到 120 字。 */
export function logRow(r) {
  const x = r || {}
  const cut = (s) => {
    const arr = Array.from(String(s || ''))
    return arr.length > 120 ? arr.slice(0, 120).join('') + '…' : arr.join('')
  }
  const label = { ok: '成功', error: '出错', rejected: '被拒' }[x.status] || x.status || ''
  return {
    when: x.at ? fmtBeijing(x.at) : '',
    model: x.model || '—',
    ok: x.status === 'ok',
    status: x.code ? `${label}（${codeText(x.code)}）` : label,
    tokens: n(x.tokens),
    ms: n(x.latency_ms),
    q: cut(x.req_text),
    a: cut(x.resp_text),
  }
}

/** 常見錯誤碼 → 中文。 */
export function codeText(code) {
  return {
    quota_requests: '次数用完', quota_tokens: '额度用完', concurrent: '上一条还没结束', server_busy: '通道繁忙',
    session_ended: '作答已结束', token_revoked: '令牌已撤销', model_not_found: '没有这个模型', too_large: '请求太大',
    too_long: '内容太长', too_many_messages: '消息条数太多', unsupported_content: '只支持文字', invalid_json: '格式不对',
    invalid_request: '请求格式不对',
    budget: '平台额度暂停', upstream_unreachable: '模型连不上', stream_broken: '中途断开',
  }[code] || code
}

/** 接入示例（curl）；token 缺省用佔位符，避免把明文帶進日誌。 */
export function curlSample(baseUrl, model, token) {
  const m = model || 'deepseek-chat'
  const t = token || '<你的令牌>'
  return `curl ${baseUrl}/chat/completions \\\n  -H "Authorization: Bearer ${t}" \\\n  -H "Content-Type: application/json" \\\n` +
    `  -d '{"model":"${m}","messages":[{"role":"user","content":"你好"}]}'`
}

/** 卡片是否顯示：後端開關打開且處於作答中。 */
export function gwVisible(st, attemptStatus) {
  return !!(st && st.open) && attemptStatus === 'active'
}
