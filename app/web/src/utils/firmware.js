// M11-5（c）固件題作答頁純函數（2026-12-06）：代碼字節數檢查、試運行結果顯示、交卷前檢查、結果頁逐組結果。
// 不依賴 uni／Vue，便於 node:test 單測。後端對應 pathpilot/fw_attempts.py、pathpilot/fwsim/tasks.py。

/** 代碼上限默認值（字節，以接口返回的 firmware.code_max 為準）。 */
export const DEFAULT_CODE_MAX = 20000

/** 自動保存草稿的防抖毫秒數。 */
export const DRAFT_SAVE_MS = 3000

/** 字符串 UTF-8 字節數（後端按字節限長）。 */
export function utf8Bytes(s) {
  let n = 0
  for (const ch of String(s || '')) {
    const c = ch.codePointAt(0)
    n += c < 0x80 ? 1 : c < 0x800 ? 2 : c < 0x10000 ? 3 : 4
  }
  return n
}

/** 代碼檢查：非空、不超上限。返回 { ok, msg }。 */
export function checkCode(code, max = DEFAULT_CODE_MAX) {
  if (!String(code || '').trim()) return { ok: false, msg: '请先写代码' }
  const n = utf8Bytes(code)
  if (n > max) return { ok: false, msg: `代码过长（${Math.ceil(n / 1024)}KB，上限 ${Math.round(max / 1000)}KB）` }
  return { ok: true, msg: '' }
}

/** 編輯器初始代碼：已有草稿用草稿，否則用起始代碼。 */
export function initialCode(fw) {
  if (!fw) return ''
  return fw.code || fw.starter || ''
}

/** 毫秒 → 「1.25 s」形式的虛擬時間（串口輸出每行前綴）。 */
export function fmtMs(ms) {
  const v = Math.max(0, Number(ms) || 0)
  return `${(v / 1000).toFixed(2)} s`
}

/**
 * 試運行結果顯示：sample 為接口 fw-run 返回的 sample。
 * 返回 { state: 'compile_error'|'ok'|'wrong', title, detail, lines:[{t,text}] }；無結果返回 null。
 */
export function sampleView(sample) {
  if (!sample) return null
  if (!sample.compiled) {
    return { state: 'compile_error', title: '编译未通过', detail: String(sample.error || '').slice(0, 1500), lines: [] }
  }
  const lines = (sample.lines || []).map(([t, s]) => ({ t: fmtMs(t), text: String(s) }))
  return sample.ok
    ? { state: 'ok', title: '公开样例通过', detail: '隐藏测试组的输入不同，交卷前请再检查边界情况。', lines }
    : { state: 'wrong', title: '公开样例未通过', detail: sample.msg || '', lines }
}

/** 試運行按鈕狀態：剩餘次數用完、忙碌或已超時時不可點。返回 { ok, label }。 */
export function runButton(samplesLeft, busy, left) {
  if (left <= 0) return { ok: false, label: '已到时间' }
  if (!(samplesLeft > 0)) return { ok: false, label: '试运行次数已用完' }
  if (busy) return { ok: false, label: '运行中…' }
  return { ok: true, label: `试运行（剩 ${samplesLeft} 次）` }
}

/** 草稿保存狀態文案。state：saved／dirty／saving／error。 */
export function draftText(state) {
  return { saved: '已自动保存', dirty: '有改动，稍后自动保存', saving: '正在保存…', error: '保存失败，交卷时以页面上的代码为准' }[state] || ''
}

/** 是否固件題結果（含逐組結果 cases）。 */
export function isFirmwareResult(result) {
  return !!result && Array.isArray(result.cases) && 'n_cases' in result
}

/**
 * 固件題結果頁：{ firmware, expired, passed, title, compiled, compileError, summary, need, reason, cases:[{no, ok, text, msg}] }。
 * 逐組只給對錯和提示（後端不下發隱藏輸入本身）。
 */
export function firmwareResultView(result) {
  if (!result) return null
  const n = result.n_cases || (result.cases || []).length
  return {
    firmware: true,
    expired: false,
    passed: !!result.passed,
    title: result.passed ? '通过' : '未通过',
    compiled: !!result.compiled,
    compileError: result.compiled ? '' : String(result.compile_error || ''),
    summary: result.compiled ? `隐藏测试组通过 ${result.passed_cases ?? 0} / ${n}` : '编译未通过，没有运行测试',
    need: `需要全部 ${n} 组隐藏测试都通过`,
    reason: result.reason || '',
    cases: (result.cases || []).map((c) => ({ no: c.no, ok: !!c.ok, text: c.ok ? '通过' : '未通过', msg: c.ok ? '' : (c.msg || '') })),
  }
}
