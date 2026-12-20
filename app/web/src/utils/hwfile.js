// M11-6（d）H3 規格題（qtype=hwfile：3D 建模 STEP、PCB .kicad_pcb）作答頁純函數（2026-12-06）：
// 上傳前預檢、已上傳文件說明、交卷確認文案、判分中文案、結果頁逐項檢查（中文名）。
// 不依賴 uni／Vue，便於 node:test 單測。後端對應 pathpilot/hw_attempts.py、pathpilot/hwcheck/cad.py、pcb.py。

/** 上傳上限默認值（字節，以接口返回的 hwfile.max_bytes 為準）。 */
export const DEFAULT_MAX_BYTES = 5 << 20

/** 檢查項 key → 中文名（後端 checks[].key）。未知 key 原樣顯示。 */
export const CHECK_NAMES = {
  parse: '文件读取',
  solids: '实体数量',
  size: '外形尺寸',
  volume: '体积',
  hole_count: '孔数量',
  hole_pos: '孔位',
  hole_dia: '孔径',
  hole_thru: '通孔',
  outline: '板框',
  rect: '板框为直角矩形',
  parts: '封装与网络',
  inside: '焊盘在板框内',
  power_width: '电源线宽',
  drc: 'DRC 设计规则检查',
  routed: '全部连通',
}

/** 檢查項中文名。 */
export function checkName(key) {
  return CHECK_NAMES[key] || String(key || '')
}

/** 字節數 → 「1.2 MB」「35 KB」。 */
export function fmtBytes(n) {
  const v = Math.max(0, Number(n) || 0)
  if (v >= 1 << 20) return `${(v / (1 << 20)).toFixed(1)} MB`
  return `${Math.max(1, Math.round(v / 1024))} KB`
}

/** 可接受擴展名列表：'.step,.stp' → ['.step', '.stp']。 */
export function acceptList(hw) {
  return String((hw && hw.accept) || '').split(',').map((s) => s.trim().toLowerCase()).filter(Boolean)
}

/**
 * 上傳前預檢：file 為 uni.chooseFile 的 tempFile（name、size）。返回 { ok, msg }。
 * 只做擴展名和大小檢查；文件頭由後端校驗。
 */
export function precheckFile(file, hw) {
  if (!file) return { ok: false, msg: '没有选中文件' }
  const name = String(file.name || file.path || '').toLowerCase()
  const exts = acceptList(hw)
  if (exts.length && !exts.some((e) => name.endsWith(e))) {
    return { ok: false, msg: `请上传 ${exts.join(' 或 ')} 文件` }
  }
  const max = (hw && hw.max_bytes) || DEFAULT_MAX_BYTES
  if (!(file.size > 0)) return { ok: false, msg: '文件为空' }
  if (file.size > max) return { ok: false, msg: `文件太大（${fmtBytes(file.size)}，上限 ${fmtBytes(max)}）` }
  return { ok: true, msg: '' }
}

/** 已上傳文件說明；沒有返回空串。 */
export function fileLine(hw) {
  const f = hw && hw.file
  if (!f) return ''
  return `已上传：${f.name} · ${fmtBytes(f.size)}（可重新上传覆盖）`
}

/** 交卷確認文案：沒上傳文件時提醒會直接記未通過。 */
export function submitConfirm(hw) {
  if (!hw || !hw.file) return '还没有上传文件，交卷将直接记为未通过。确定交卷？'
  return `按已上传的「${hw.file.name}」判分，交卷后不能修改。确定交卷？`
}

/** 判分中提示文案（按題族）。 */
export function gradingText(qtype) {
  if (qtype === 'hwfile') return '正在检查你上传的文件（排队＋判分通常 1 分钟内），本页会自动刷新。'
  return '正在编译并运行隐藏测试，通常几秒内出结果，本页会自动刷新。'
}

/** 是否規格題結果（含逐項 checks 與 n_checks）。 */
export function isHwResult(result) {
  return !!result && Array.isArray(result.checks) && 'n_checks' in result
}

/**
 * 規格題結果頁：{ hwfile, expired, passed, title, summary, need, reason, error, checks:[{key, name, ok, text, msg}] }。
 */
export function hwResultView(result) {
  if (!result) return null
  const n = result.n_checks || (result.checks || []).length
  const checks = (result.checks || []).map((c) => ({
    key: c.key, name: checkName(c.key), ok: !!c.ok, text: c.ok ? '通过' : '未通过', msg: c.ok ? '' : (c.msg || ''),
  }))
  return {
    hwfile: true,
    expired: false,
    passed: !!result.passed,
    title: result.passed ? '通过' : '未通过',
    summary: n ? `检查项通过 ${result.passed_checks ?? 0} / ${n}` : '没有可检查的内容',
    need: n ? `需要全部 ${n} 项检查都通过` : '',
    reason: result.reason || '',
    error: checks.length ? '' : String(result.error || ''),
    checks,
  }
}
