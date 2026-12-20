// 同行評審前端純函數（2026-12-02 M6-6，PRD F-REV-1～7）：評審資格列表、校準考核、評審任務、評審表單、圈點、申訴、「待同行」。
// 不依賴 uni，供頁面和 node:test 共用；表單校驗與後端 review._validate／peer_review.clean_marks 一致。
import { fmtBeijing } from './test.js'

export const LEVELS = [
  { v: 1, name: '不合格' }, { v: 2, name: '勉强' }, { v: 3, name: '合格' }, { v: 4, name: '优秀' },
]
export const MARKS_MAX = 20
export const APPEAL_MIN = 10
export const APPEAL_MAX = 1000

/** 評審資格一項 → 列表行：狀態文案、可做的操作（apply／calib／tasks／none）、提示。 */
export function grantRow(it) {
  const g = it.grant
  let status = '未申请'
  let action = 'none'
  let hint = it.reason || ''
  if (g) {
    status = g.status_name + (g.senior ? ' · 资深' : '')
    if (g.status === 'calibrating') { action = 'calib'; hint = '通过校准考核（评 5 份已知答案的作品）后即可接单' }
    else if (g.status === 'active') {
      action = it.can_review ? 'tasks' : 'none'
      hint = it.can_review ? '可接单，系统会按技能派评审任务' : '当前阶段不满足接单要求（技能已开启正式同行评审，需达到平台验证）'
    } else hint = g.status === 'suspended' ? '评审资格已暂停，如有疑问请联系平台' : '评审资格已撤销'
  } else if (it.eligible) { action = 'apply'; hint = '可申请成为该技能的评审员' }
  return { code: it.skill_code, name: it.skill_name, stage: it.stage_name, status, action, hint }
}

/** 剩餘小時 → 文案。 */
export function hoursText(h) {
  if (h == null) return ''
  if (h <= 0) return '已超时'
  if (h < 1) return `剩 ${Math.max(1, Math.round(h * 60))} 分钟`
  return `剩 ${Math.floor(h)} 小时`
}

/** 評審任務一行。 */
export function taskRow(t) {
  const open = t.status === 'assigned'
  return {
    id: t.id, skill: t.skill_name || t.skill_code, open, code: t.status, status: t.status_name,
    when: open ? `${hoursText(t.hours_left)}（${fmtBeijing(t.due_at)} 前）` : t.closed_at ? fmtBeijing(t.closed_at) : '',
    urgent: open && t.hours_left != null && t.hours_left < 6,
  }
}

/** 校準狀態 → 頁面視圖：按鈕文案、進度、上次結果、規則。 */
export function calibView(s) {
  if (!s) return null
  const r = s.rule || {}
  const ex = s.exam
  const last = s.last
  return {
    status: s.grant ? s.grant.status_name : '未申请',
    canStart: !!s.can_start,
    btn: ex ? `继续考核（已评 ${ex.answered.length}/${ex.n}）` : '开始校准考核',
    reason: s.reason || '',
    exam: ex,
    rule: `随机抽 ${r.n || 5} 份已知答案的作品逐份评审；评分表每条与标准答案的平均偏差 ≤ ${r.mad_max ?? 0.75} 级，且通过／不通过结论一致 ≥ ${r.agree_min || 4} 份即通过；未通过 ${r.retry_days || 7} 天后可重考。`,
    last: last ? `上次结果：${last.status === 'passed' ? '通过' : '未通过'}（平均偏差 ${fmtNum(last.mad)} 级，结论一致 ${last.agree} 份${last.finished_at ? `，${fmtBeijing(last.finished_at)}` : ''}）` : '',
  }
}

function fmtNum(v) {
  return typeof v === 'number' ? (Math.round(v * 100) / 100).toString() : '-'
}

/** 校準交卷結果文案。 */
export function calibResultText(r) {
  if (!r) return ''
  const head = r.passed ? '校准通过，已可接单' : '校准未通过'
  const detail = `平均偏差 ${fmtNum(r.mad)} 级（要求 ≤ ${r.rule ? r.rule.mad_max : 0.75}），结论一致 ${r.agree}/${r.n} 份（要求 ≥ ${r.rule ? r.rule.agree_min : 4}）`
  return `${head}：${detail}${!r.passed && r.retry_at ? `；${fmtBeijing(r.retry_at)} 后可重考` : ''}`
}

/** 空白評審表單（評分表 n 條、成品 m 項）；已有答卷則回填。 */
export function emptyForm(rubric, deliverables, answer) {
  const a = answer || {}
  const crit = (rubric || []).map((name, i) => {
    const c = (a.criteria || [])[i] || {}
    return { no: i + 1, name, level: c.level || 0, reason: c.reason || '' }
  })
  const dv = (deliverables || []).map((d, i) => {
    const x = (a.deliverables || [])[i] || {}
    return { no: d.no || i + 1, name: d.name || '', ok: typeof x.ok === 'boolean' ? x.ok : null, reason: x.reason || '' }
  })
  return {
    criteria: crit, deliverables: dv, summary: a.summary || '',
    severe: !!a.severe, severeReason: a.severe_reason || '', marks: (a.marks || []).map((m) => ({ ...m })),
  }
}

/** 表單本地校驗（與後端一致）；返回錯誤列表，空＝可提交。peer＝同行評審（含嚴重不合格／圈點）。 */
export function formErrors(f, peer = true) {
  const errs = []
  f.criteria.forEach((c) => {
    if (!(c.level >= 1 && c.level <= 4)) errs.push(`第 ${c.no} 条需选择级别`)
    else if (!String(c.reason || '').trim()) errs.push(`第 ${c.no} 条需写理由`)
  })
  f.deliverables.forEach((d) => {
    if (typeof d.ok !== 'boolean') errs.push(`成品 ${d.no} 需判断是否符合要求`)
    else if (!d.ok && !String(d.reason || '').trim()) errs.push(`成品 ${d.no} 不符合要求时需写原因`)
  })
  if (!String(f.summary || '').trim()) errs.push('需写总评')
  if (peer && f.severe && !String(f.severeReason || '').trim()) errs.push('判定「严重不合格」需写原因')
  if (peer && f.marks.length > MARKS_MAX) errs.push(`圈点最多 ${MARKS_MAX} 处`)
  return errs
}

/** 表單 → 接口內容。peer＝同行評審（附 severe／marks）；校準考核只交評分表、成品、總評。 */
export function formBody(f, peer = true) {
  const body = {
    criteria: f.criteria.map((c) => ({ level: c.level, reason: String(c.reason || '').trim() })),
    deliverables: f.deliverables.map((d) => ({ ok: d.ok, reason: String(d.reason || '').trim() })),
    summary: String(f.summary || '').trim(),
  }
  if (peer) {
    body.severe = !!f.severe
    body.severe_reason = f.severe ? String(f.severeReason || '').trim() : ''
    body.marks = f.marks.map((m) => ({ file_id: m.file_id, box: m.box, t: m.t ?? null, criterion: m.criterion || null, note: m.note || '' }))
  }
  return body
}

/** 按本地評分推算本人結論（只作提示，最終以後端為準）：嚴重不合格＝不通過；每條 ≥3 且成品都符合＝通過。 */
export function localVerdict(f, passLevel = 3) {
  if (f.severe) return '不通过（严重不合格）'
  if (f.criteria.some((c) => !c.level) || f.deliverables.some((d) => typeof d.ok !== 'boolean')) return ''
  const ok = f.criteria.every((c) => c.level >= passLevel) && f.deliverables.every((d) => d.ok)
  return ok ? '通过' : '不通过'
}

/** 點擊位置 → 圈點框（以點為中心、寬高 size，夾在 0–1 內）。rel 為 {x,y} 相對坐標。 */
export function boxAt(rel, size = 0.16) {
  const half = size / 2
  const clamp = (v) => Math.min(Math.max(v - half, 0), 1 - size)
  return [round4(clamp(rel.x)), round4(clamp(rel.y)), size, size]
}

function round4(v) {
  return Math.round(v * 10000) / 10000
}

/** 新增圈點；超上限返回 { error }。 */
export function addPeerMark(marks, fileId, rel, t = null) {
  if (marks.length >= MARKS_MAX) return { marks, error: `圈点最多 ${MARKS_MAX} 处` }
  return { marks: [...marks, { file_id: fileId, box: boxAt(rel), t: t == null ? null : Math.round(t * 10) / 10, criterion: null, note: '' }], error: '' }
}

/** 某文件的圈點（帶全局序號），供畫框。 */
export function marksOf(marks, fileId) {
  return marks.map((m, i) => ({ ...m, idx: i + 1 })).filter((m) => m.file_id === fileId)
}

/** 圈點框 → 樣式（百分比定位）。 */
export function markStyle(m) {
  const [x, y, w, h] = m.box
  return `left:${x * 100}%;top:${y * 100}%;width:${w * 100}%;height:${h * 100}%;`
}

/** 材料中的成品清單：每項附上考生對應的文件名。 */
export function materialDeliv(d) {
  const files = Object.fromEntries((d.files || []).map((f) => [f.id, f]))
  const map = (d.draft && d.draft.deliverables) || {}
  return (d.deliverables || []).map((x) => ({
    no: x.no, name: x.name, spec: x.spec || '',
    files: (map[x.no] || map[String(x.no)] || []).map((id) => files[id]).filter(Boolean),
  }))
}

/** AI 預檢（評審員提交後才看）→ 視圖；條目名稱缺失時從評分表 rubric 補；沒有返回 null。 */
export function precheckView(pc, rubric = []) {
  if (!pc || (!pc.summary && !(pc.criteria || []).length && !(pc.doubts || []).length)) return null
  return {
    criteria: (pc.criteria || []).map((c) => ({ no: c.no, name: c.name || rubric[c.no - 1] || '', level: c.level ? `${c.level}/4` : '', reason: c.reason || '' })),
    doubts: (pc.doubts || []).filter(Boolean).map(String),
    summary: pc.summary || '',
  }
}

/** 申訴理由校驗：10–1000 字。返回錯誤文案或空串。 */
export function appealError(reason) {
  const n = String(reason || '').trim().length
  if (n < APPEAL_MIN) return `申诉理由至少 ${APPEAL_MIN} 个字`
  if (n > APPEAL_MAX) return `申诉理由不能超过 ${APPEAL_MAX} 个字`
  return ''
}

/** 結果頁申訴區：{ show, can, text }。已申訴顯示進度／仲裁結果。 */
export function appealView(state, result) {
  const ap = result && result.appeal
  if (ap) {
    const st = ap.state || ap.status
    const text = st === 'open' ? '已申诉，等待平台仲裁' : st === 'upheld' ? '申诉成立，已改判为通过' : st === 'rejected' ? '申诉未成立，维持原结论' : '已申诉'
    return { show: true, can: false, text, reply: ap.reply || '' }
  }
  if (!state) return { show: false, can: false, text: '', reply: '' }
  if (state.can) return { show: true, can: true, text: `对同行评审结论有异议，可在 ${fmtBeijing(state.deadline)} 前申诉一次，由平台仲裁。`, reply: '' }
  return { show: false, can: false, text: state.reason || '', reply: '' }
}

/** F-REV-7「待同行」標示文案（後端 peer_pending）；沒有返回空串。 */
export function peerPendingText(p) {
  return p && p.text ? p.text : ''
}

/** M10-3d（2026-12-04）：校準考核頁缺 skill 參數時的提示。 */
export const CALIB_MISSING_SKILL = '请从评审资格页进入校准考核'
