// 用途：M11-3 作答允許 AI 與「AI 協作記錄」前端純函數（2026-12-06）：限制（與後端 pathpilot/ai_logs.py 一致）、
//       工具輸入解析、表單校驗、截圖預檢、技能卡「AI 協作方式」展示行。記錄是過程證據，不影響分數。
import { fmtBeijing } from './test.js'

export const AL_LIMITS = { tools: 5, toolLen: 20, rounds: 500, fix: 300, text: 20000, shots: 3, shotMb: 5, hours: 24 }
export const AL_SHOT_EXT = ['.jpg', '.jpeg', '.png', '.webp']
export const AL_POLICY_FALLBACK = '本题可以使用 AI 工具。我们考的是你和 AI 一起做出的结果和判断。'

/** 只有「AI 參與產出成品」的題型才需要協作記錄（2026-12-13，與後端 LOG_QTYPES 一致）。 */
export const AL_QTYPES = ['work_brief', 'firmware', 'hwfile']
export const needsAiLog = (qtype) => AL_QTYPES.includes(qtype)

const len = (s) => Array.from(String(s || '')).length

/** 工具輸入（逗號、頓號、空格分隔）→ 去重列表（不分大小寫，每個截到 20 字）。 */
export function parseTools(s) {
  const out = []
  const seen = new Set()
  for (const raw of String(s || '').split(/[,，、;；\n]+/)) {
    const t = Array.from(raw.trim()).slice(0, AL_LIMITS.toolLen).join('')
    if (t && !seen.has(t.toLowerCase())) { seen.add(t.toLowerCase()); out.push(t) }
  }
  return out
}

/** 表單校驗：f = { tools: 字符串, rounds: 字符串或數字, humanFix, logText }；返回 { ok, error, body }。 */
export function validateAiLog(f) {
  const x = f || {}
  const tools = parseTools(x.tools)
  const humanFix = String(x.humanFix || '').trim()
  const logText = String(x.logText || '').trim()
  if (tools.length > AL_LIMITS.tools) return { ok: false, error: `最多填 ${AL_LIMITS.tools} 个工具` }
  let rounds = null
  if (x.rounds !== '' && x.rounds !== null && x.rounds !== undefined) {
    rounds = Number(x.rounds)
    if (!Number.isInteger(rounds) || rounds < 0 || rounds > AL_LIMITS.rounds) return { ok: false, error: `轮数请填 0–${AL_LIMITS.rounds} 的整数，或留空` }
  }
  if (len(humanFix) > AL_LIMITS.fix) return { ok: false, error: `人工修正说明最多 ${AL_LIMITS.fix} 字` }
  if (len(logText) > AL_LIMITS.text) return { ok: false, error: `对话记录最多 ${AL_LIMITS.text} 字，可只贴关键几轮或改传截图` }
  if (!tools.length && !humanFix && !logText) return { ok: false, error: '请至少填写用了哪些工具、人工修正说明或对话记录中的一项' }
  return { ok: true, error: '', body: { tools, rounds, human_fix: humanFix, log_text: logText } }
}

/** 已保存記錄 → 表單初值。 */
export function formFromLog(log) {
  const l = log || {}
  return { tools: (l.tools || []).join('、'), rounds: l.rounds === null || l.rounds === undefined ? '' : String(l.rounds),
    humanFix: l.human_fix || '', logText: l.log_text || '' }
}

/** 截圖預檢：類型、大小、張數；返回 { ok, msg }。 */
export function precheckAiShot(file, have) {
  if ((have || 0) >= AL_LIMITS.shots) return { ok: false, msg: `最多上传 ${AL_LIMITS.shots} 张截图` }
  const name = String((file && file.name) || '').toLowerCase()
  if (name && !AL_SHOT_EXT.some((e) => name.endsWith(e))) return { ok: false, msg: '截图只支持 JPG、PNG、WEBP 图片' }
  if (file && file.size > AL_LIMITS.shotMb * 1e6) return { ok: false, msg: `截图不能超过 ${AL_LIMITS.shotMb}MB` }
  return { ok: true, msg: '' }
}

/** 技能卡「AI 協作方式」一行：{ when, tools, rounds, fix }。 */
export function collabRow(c) {
  const x = c || {}
  return {
    when: x.finished_at ? fmtBeijing(x.finished_at) : '',
    tools: (x.tools || []).length ? (x.tools || []).join('、') : '未填写工具',
    rounds: x.rounds === null || x.rounds === undefined ? '' : `${x.rounds} 轮对话`,
    fix: x.human_fix || '',
  }
}

/** 技能卡一項的 AI 協作方式列表。 */
export function collabRows(list) {
  return (list || []).map(collabRow)
}
