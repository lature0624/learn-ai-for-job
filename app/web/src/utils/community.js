// 用途：M8-3 社群前端純函數（2026-12-02，PRD 4.7 F-COM）：類型、舉報原因、表單校驗、列表／詳情顯示、技能篩選選項、常見問題。
import { fmtBeijing } from './test.js'

/** 帖子類型（與後端 KINDS 一致）；首項「全部」只用於篩選。 */
export const KINDS = [
  { value: 'qa', name: '技能问答' },
  { value: 'share', name: '提示词／参数／模板分享' },
  { value: 'critique', name: '练习作品求点评' },
]

/** 列表篩選多一類「作品」：由「我的作品」發佈，不能在發帖頁選。 */
export const FEED_KINDS = [{ value: 'work', name: '作品' }, ...KINDS]

/** 舉報原因（與後端 REPORT_REASONS 一致）。 */
export const REPORT_REASONS = [
  { value: 'ad', name: '广告或引流' },
  { value: 'abuse', name: '辱骂或人身攻击' },
  { value: 'leak', name: '泄露或索要测试题目答案' },
  { value: 'off_topic', name: '和技能学习无关' },
  { value: 'other', name: '其他问题' },
]

/** 字數限制（與後端一致）。 */
export const LIMITS = { titleMin: 4, titleMax: 60, bodyMin: 10, bodyMax: 2000, replyMin: 2, replyMax: 1000 }

/** 發帖提示：先審後發、不留聯繫方式（安全提示，保留）。 */
export const NOTICE = '审核后公开，请勿留联系方式或发广告'

const len = (s) => [...String(s || '').trim()].length

/** 發帖表單校驗：返回 { ok, error, body }。 */
export function validatePost(f) {
  const title = String(f.title || '').trim()
  const body = String(f.body || '').trim()
  if (!f.skill_code) return { ok: false, error: '请选择技能' }
  if (!KINDS.some((k) => k.value === f.kind)) return { ok: false, error: '请选择帖子类型' }
  if (len(title) < LIMITS.titleMin || len(title) > LIMITS.titleMax)
    return { ok: false, error: `标题需 ${LIMITS.titleMin}–${LIMITS.titleMax} 字` }
  if (len(body) < LIMITS.bodyMin || len(body) > LIMITS.bodyMax)
    return { ok: false, error: `正文需 ${LIMITS.bodyMin}–${LIMITS.bodyMax} 字` }
  return { ok: true, error: '', body: { skill_code: f.skill_code, kind: f.kind, title, body } }
}

/** 回覆校驗：返回 { ok, error, body }。 */
export function validateReply(text) {
  const body = String(text || '').trim()
  if (len(body) < LIMITS.replyMin || len(body) > LIMITS.replyMax)
    return { ok: false, error: `回复需 ${LIMITS.replyMin}–${LIMITS.replyMax} 字` }
  return { ok: true, error: '', body: { body } }
}

/** 狀態提示：已發佈不提示；審核中／待人工處理只作者看得到。 */
export function statusNote(status) {
  if (status === 'pending') return '审核中，通过后公开'
  if (status === 'hidden') return '未公开，等待人工处理'
  return ''
}

/** 正文摘要：去多餘空白，超出 n 字加省略號。 */
export function excerpt(text, n = 80) {
  const s = String(text || '').replace(/\s+/g, ' ').trim()
  const a = [...s]
  return a.length > n ? a.slice(0, n).join('') + '…' : s
}

/** 列表項顯示。 */
export function postItem(p) {
  return {
    id: p.id, title: p.title, excerpt: excerpt(p.body),
    meta: [p.author, p.skill_name || p.skill_code, p.kind_name, fmtBeijing(p.created_at)].filter(Boolean).join(' · '), unit: p.kind === 'work' ? '点评' : '回复',
    replies: p.replies || 0, isFaq: !!p.is_faq, mine: !!p.mine, note: statusNote(p.status),
  }
}

/** 鏈接的域名；不是 http(s) 網址返回空，不顯示。 */
export const hostOf = (u) => (/^https?:\/\/([^/?#]+)/i.exec(u || '') || [])[1] || ''

/** 詳情頁：{ post, replies, canReply }；回覆附時間、樓主標記、狀態提示。 */
export function detailView(d) {
  if (!d || !d.post) return null
  const p = d.post
  return {
    post: { ...p, when: fmtBeijing(p.created_at), note: statusNote(p.status), unit: p.kind === 'work' ? '点评' : '回复', host: hostOf(p.url) },
    replies: (d.replies || []).map((r) => ({ ...r, when: fmtBeijing(r.created_at), note: statusNote(r.status) })),
    canReply: !!d.can_reply,
  }
}

/** 列表接口查詢串：skill、kind、mine、page（空值不帶）。 */
export function listQuery({ skill = '', kind = '', mine = false, page = 1 } = {}) {
  const q = ['script=hans', `page=${page}`]
  if (skill) q.push(`skill=${encodeURIComponent(skill)}`)
  if (kind) q.push(`kind=${kind}`)
  if (mine) q.push('mine=true')
  return q.join('&')
}

/** 是否還有下一頁。 */
export const hasMore = (r) => !!r && r.page * r.page_size < r.total

/** 把多條路線的技能樹壓平成篩選選項（只取未標「即將開放」的級）：[{ value, name }]，首項為「全部技能」。 */
export function skillOptions(trees, withAll = true) {
  const out = withAll ? [{ value: '', name: '全部技能' }] : []
  const seen = new Set()
  for (const t of trees || []) {
    for (const tier of (t && t.tiers) || []) {
      if (tier.coming_soon) continue
      for (const s of tier.skills || []) {
        if (seen.has(s.code)) continue
        seen.add(s.code)
        out.push({ value: s.code, name: `${s.code} ${s.name}` })
      }
    }
  }
  return out
}

/** 常見問題區：[{ id, title, body }]。 */
export const faqView = (r) => ((r && r.items) || []).map((x) => ({ id: x.id, title: x.title, body: excerpt(x.body, 300) }))

/** 詳情頁地址。 */
export const detailUrl = (id) => `/pages/community/detail?id=${id}`

/** 發帖頁地址（可預選技能和類型）。 */
export function postUrl(skill = '', kind = '', title = '') {
  const q = []
  if (skill) q.push(`skill=${encodeURIComponent(skill)}`)
  if (kind) q.push(`kind=${kind}`)
  if (title) q.push(`title=${encodeURIComponent(title)}`) // M18-3 考後求助預填
  return '/pages/community/post' + (q.length ? '?' + q.join('&') : '')
}
