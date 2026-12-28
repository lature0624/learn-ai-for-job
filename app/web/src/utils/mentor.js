// 用途：M8-5 一對一幫扶前端純函數（2026-12-02，PRD 4.7 F-COM「一對一幫扶」）：限制、說明、帮扶码規整、校驗、列表顯示、可做操作、地址。
/** 限制（與後端 mentoring.py 一致）。 */
export const MENTOR_LIMITS = { codeLen: 8, noteMax: 200, msgMax: 500, maxActive: 3, pendingDays: 7, successPoints: 20 }

const len = (s) => [...String(s || '').trim()].length

/** M21 解鎖帮扶码的三步和下一步按鈕（u 為接口的 unlock；step＝已完成幾步）。 */
export function unlockView(u) {
  if (!u) return null
  const names = ['通过第 1 道题', '再过 1 道不同的题，到「平台初评」', '交一件作品，评审通过']
  return {
    title: u.name ? `最接近解锁：${u.name}` : '任选一项技能，走完三步就解锁',
    steps: names.map((name, i) => ({ name, done: i < u.step, now: i === u.step })),
    label: ['去闯第一关', '去过下一道题', '去交作品'][u.step] || '继续闯关', code: u.code || '',
  }
}

/** 帮扶码規整：去空白、轉大寫；長度不對返回空串。 */
export function normCode(s) {
  const c = String(s || '').replace(/\s+/g, '').toUpperCase()
  return c.length === MENTOR_LIMITS.codeLen ? c : ''
}

/** 申請校驗：返回 { ok, error, body }。 */
export function validateApply(f) {
  const code = normCode(f.code)
  if (!code) return { ok: false, error: `请输入 ${MENTOR_LIMITS.codeLen} 位帮扶码` }
  if (!f.skill_code) return { ok: false, error: '请选择技能' }
  const note = String(f.note || '').trim()
  if (len(note) > MENTOR_LIMITS.noteMax) return { ok: false, error: `说明最多 ${MENTOR_LIMITS.noteMax} 字` }
  return { ok: true, error: '', body: { code, skill_code: f.skill_code, note } }
}

/** 留言校驗：返回 { ok, error, body }。 */
export function validateMsg(s) {
  const body = String(s || '').trim()
  if (!body) return { ok: false, error: '请输入留言' }
  if (len(body) > MENTOR_LIMITS.msgMax) return { ok: false, error: `留言最多 ${MENTOR_LIMITS.msgMax} 字` }
  return { ok: true, error: '', body: { body } }
}

/** 當前角色和狀態下可做的操作（與後端權限一致）。 */
export function actions(m) {
  if (m.status === 'pending') return m.role === 'mentor' ? ['accept', 'decline'] : ['cancel']
  if (m.status === 'active') return ['end']
  return []
}

/** 操作中文名和確認文案。 */
export const ACTION_TEXT = {
  accept: { name: '接受', confirm: `接受后对方可以给你留言；你同时最多帮扶 ${MENTOR_LIMITS.maxActive} 人。` },
  decline: { name: '拒绝', confirm: '拒绝后对方需重新申请。' },
  cancel: { name: '撤回申请', confirm: '撤回后可以重新申请。' },
  end: { name: '结束帮扶', confirm: '结束后不能再留言，之后对方通过平台验证也不再计为帮扶成功。' },
}

/** 列表／詳情顯示。 */
export function mentorItem(m) {
  return {
    id: m.id, role: m.role, roleName: m.role_name, skill: m.skill_name || m.skill_code, status: m.status,
    statusName: m.status_name, note: m.note || '', otherGone: !!m.other_gone, menteeStage: m.mentee_stage_name || '',
    date: String(m.created_at || '').slice(0, 10), canChat: m.status === 'active' && !m.other_gone,
  }
}

/** 幫扶詳情頁地址。 */
export const mentorUrl = (id) => `/pages/mentor/detail?id=${id}`
