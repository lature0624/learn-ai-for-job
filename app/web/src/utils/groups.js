// 用途：M8-4 學習小組前端純函數（2026-12-02，PRD 4.7 F-COM「學習小組 3–5 人」）：限制、表單校驗、邀請碼規整、列表顯示、地址。
/** 限制（與後端 groups.py 一致）。 */
export const GROUP_LIMITS = { nameMin: 2, nameMax: 20, introMax: 200, minSize: 3, maxSize: 5, maxGroups: 3, codeLen: 8 }

/** 小組說明。 */
export const GROUP_NOTICE = '组内帖子只有组员能看到'

const len = (s) => [...String(s || '').trim()].length

/** 建組校驗：返回 { ok, error, body }。 */
export function validateGroup(f) {
  const name = String(f.name || '').trim()
  const intro = String(f.intro || '').trim()
  if (!f.skill_code) return { ok: false, error: '请选择技能' }
  if (len(name) < GROUP_LIMITS.nameMin || len(name) > GROUP_LIMITS.nameMax)
    return { ok: false, error: `组名需 ${GROUP_LIMITS.nameMin}–${GROUP_LIMITS.nameMax} 字` }
  if (len(intro) > GROUP_LIMITS.introMax) return { ok: false, error: `简介最多 ${GROUP_LIMITS.introMax} 字` }
  return { ok: true, error: '', body: { skill_code: f.skill_code, name, intro } }
}

/** 邀請碼規整：去空白、轉大寫；長度不對返回空串。 */
export function normCode(s) {
  const c = String(s || '').replace(/\s+/g, '').toUpperCase()
  return c.length === GROUP_LIMITS.codeLen ? c : ''
}

/** 列表／詳情顯示。 */
export function groupItem(g) {
  return {
    id: g.id, name: g.name, intro: g.intro || '', skill: g.skill_name || g.skill_code, skillCode: g.skill_code,
    size: `${g.members}/${g.max_size} 人`, sizeNote: g.size_note || '', forming: !!g.forming, full: !!g.full,
    role: g.is_owner ? '组长' : '组员', isOwner: !!g.is_owner, code: g.invite_code || '', posts: g.posts || 0,
  }
}

/** 小組詳情頁地址。 */
export const groupUrl = (id) => `/pages/groups/detail?id=${id}`

/** 組內發帖頁地址。 */
export const groupPostUrl = (id) => `/pages/community/post?group=${id}`

/** 組內帖子列表查詢串。 */
export const groupPostsQuery = (id, page = 1) => `script=hans&group=${id}&page=${page}`
