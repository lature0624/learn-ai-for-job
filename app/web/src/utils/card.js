// 技能卡前端純函數（2026-12-02 M7-5，PRD 4.8 F-CARD、4.11 F-WYL）：本人技能卡匯總、逐項來源、下一步、
// 重新驗證提示、可見範圍、分享鏈接、wylao 授權；公開分享頁（僱主視角）。
// 不依賴 uni，供頁面和 node:test 共用；各來源分開顯示、不合成總分（F-STA）。
import { fmtBeijing } from './test.js'
import { collabRows } from './ailog.js'
import { profileSections } from './profile.js'

/** 帶年份的北京時間日期（跨年的有效期、重驗日期用）。 */
export function fmtDateY(iso) {
  const t = Date.parse(iso)
  if (Number.isNaN(t)) return ''
  const d = new Date(t + 8 * 3600 * 1000)
  return `${d.getUTCFullYear()}年${d.getUTCMonth() + 1}月${d.getUTCDate()}日`
}

export const SUMMARY_KEYS = [
  { k: 'employer_confirmed', name: '雇主确认' },
  { k: 'platform_verified', name: '平台验证' },
  { k: 'platform_initial', name: '平台初评' },
  { k: 'practicing', name: '已过 1 题' },
]

/** 頂部匯總：四格分別計數。 */
export function summaryView(summary) {
  const s = summary || {}
  return SUMMARY_KEYS.map(({ k, name }) => ({ k, name, n: Number(s[k] || 0) }))
}

/** 各來源分開列的文字行（本人視角，含失敗／待評，只本人可見）。 */
export function sourceLines(item) {
  const src = (item && item.sources) || {}
  const p = src.platform || {}
  const r = src.review || {}
  const e = src.employer || {}
  const lines = [
    { name: '平台题目', text: `微验证 ${p.micro || 0} 道、作品验证 ${p.work || 0} 道` },
    { name: '人工评审', text: r.admin ? `通过 ${r.admin} 次` : '暂无' },
    { name: '同行评审', text: item && item.peer_pending ? '待评审' : r.peer ? `通过 ${r.peer} 次` : '暂无' },
    { name: '雇主确认', text: e.confirmed ? `${e.confirmed} 次（面试 ${e.interview || 0}、入职回访 ${e.onboard || 0}）` : '暂无' },
  ]
  const priv = []
  if (p.failed) priv.push(`未通过 ${p.failed} 次`)
  if (p.pending) priv.push(`待评 ${p.pending} 份`)
  if (priv.length) lines.push({ name: '仅自己可见', text: priv.join('、'), private: true })
  return lines
}

/** 評審要點：評分表＋最近一次作品評審逐條級別（本人可見，不含理由）。 */
export function reviewPoints(rp) {
  if (!rp) return { rubric: [], last: null }
  const last = rp.last
  return {
    rubric: (rp.rubric || []).map((x) => (typeof x === 'string' ? x : x && (x.name || x.text)) || '').filter(Boolean),
    last: last && last.criteria && last.criteria.length ? {
      passed: last.passed,
      title: `最近一次作品评审（${last.passed === true ? '通过' : last.passed === false ? '未通过' : '待定'}${last.reviewer_type === 'peer' ? '，同行' : last.reviewer_type ? '，平台评审员' : ''}）`,
      criteria: last.criteria.map((c) => ({ no: c.no, name: c.name, level: c.level, levelName: c.level_name || '' })),
    } : null,
  }
}

/** 作品清單一行。 */
export function workRow(w) {
  const st = w.passed === true ? '通过' : w.passed === false ? '未通过' : '待评'
  return { id: w.attempt_id, when: fmtBeijing(w.finished_at), status: st, files: w.n_files || 0, passed: w.passed === true }
}

/** 本人技能卡一項 → 頁面行。 */
export function skillRow(item) {
  const vis = item.visibility || {}
  return {
    code: item.code, name: item.name, route: item.route_name, tier: item.tier_name,
    stage: item.stage, stageName: item.stage_name, started: item.stage !== 'not_started',
    since: item.stage_at ? fmtBeijing(item.stage_at) : '',
    sources: sourceLines(item),
    next: item.next || '',
    recheck: item.recheck || null, rechecked: !!item.rechecked, advanced: item.advanced_proof || [], // M17-12
    reverify: item.reverify && item.reverify.due ? item.reverify.text : '',
    points: reviewPoints(item.review_points),
    works: (item.works || []).map(workRow),
    collab: collabRows(item.ai_collab), // M11-3：AI 協作方式（已通過作答）
    employerVisible: vis.employer_visible !== false,
    peerVisible: vis.works_peer_visible === true,
  }
}

/** 技能列表分組：有記錄的在前（按階段由高到低），未開始的收在後面。 */
const RANK = { employer_confirmed: 4, platform_verified: 3, platform_initial: 2, passed_1: 1, not_started: 0 }
export function groupSkills(items) {
  const rows = (items || []).map(skillRow)
  const active = rows.filter((r) => r.started).sort((a, b) => (RANK[b.stage] || 0) - (RANK[a.stage] || 0))
  return { active, idle: rows.filter((r) => !r.started) }
}

/** 分享鏈接完整地址（H5 hash 路由）。origin 如 https://gohk.work。 */
export function shareUrl(link, origin) {
  if (!link || !link.path) return ''
  return `${String(origin || '').replace(/\/+$/, '')}/#${link.path}`
}

/** 分享鏈接狀態視圖。 */
export function shareView(data, origin) {
  const d = data || {}
  const l = d.link
  return {
    has: !!l,
    url: l ? shareUrl(l, origin) : '',
    expires: l ? fmtDateY(l.expires_at) + ' ' + fmtBeijing(l.expires_at).split(' ')[1] : '',
    views: l ? `已被打开 ${l.view_count || 0} 次` + (l.last_viewed_at ? `，最近 ${fmtBeijing(l.last_viewed_at)}` : '') : '',
    options: (d.days_options || [7, 30, 90]).map((n) => ({ days: n, name: `${n} 天` })),
    defaultDays: d.default_days || 30,
  }
}

/** wylao 授權狀態視圖。 */
export function wylaoView(data) {
  const d = data || {}
  const g = d.grant
  return {
    granted: !!g,
    ref: g ? g.ref : '',
    since: g ? fmtBeijing(g.created_at) : '',
    reads: g ? `雇主已读取 ${g.read_count || 0} 次` + (g.last_read_at ? `，最近 ${fmtBeijing(g.last_read_at)}` : '') : '',
    consent: d.consent_text || '',
    confirmed: Number(d.confirmed_skills || 0),
  }
}

/** 公開分享頁（僱主視角）一項。 */
export function employerRow(it) {
  const s = it.sources || {}
  const p = s.platform || {}
  const r = s.review || {}
  const e = s.employer || {}
  const src = []
  if (p.micro) src.push(`平台微验证 ${p.micro} 道`)
  if (p.work) src.push(`平台作品验证 ${p.work} 道`)
  if (r.admin) src.push(`平台评审员评审 ${r.admin} 次`)
  if (r.peer) src.push(`同行评审 ${r.peer} 次`)
  if (e.confirmed) src.push(`雇主确认 ${e.confirmed} 次`)
  const rp = it.review_points || {}
  return {
    code: it.code, name: it.name, route: it.route_name, tier: it.tier_name, stageName: it.stage_name,
    updating: it.stage === 'updating', rechecked: !!it.rechecked, advanced: it.advanced_proof || [], // M17-12
    highlight: !!it.highlight, since: it.stage_at ? fmtBeijing(it.stage_at) : '',
    sources: src, how: it.how_verified || [],
    points: (rp.last || []).map((c) => ({ no: c.no, name: c.name, levelName: c.level_name || '' })),
    files: (it.works || []).flatMap((w) => w.files || []).map((f) => ({ id: f.id, url: f.url, media: f.media })),
    collab: collabRows(it.ai_collab), // M11-3：AI 協作方式（只摘要，無對話原文）
  }
}

/** 公開分享頁整體視圖。 */
export function publicView(d) {
  const x = d || {}
  const sum = x.summary || {}
  return {
    rows: (x.skills || []).map(employerRow),
    summary: (x.stages || []).map((s) => ({ name: s.name, n: Number(sum[s.code] || 0) })).reverse(), // 高階段在前，與本人頁一致
    consistent: Number(x.consistent || 0), // 經複核一致的技能數（只做正面展示）
    note: x.note || '',
    expires: x.expires_at ? fmtDateY(x.expires_at) : '',
    badges: badgeLines(x.badges),
    profile: profileSections(x.profile), // M19-13：本人打開開關才有
  }
}

/** 公開分享頁錯誤文案（按 HTTP 狀態）。 */
export function shareErrorText(err) {
  const st = err && err.status
  if (st === 404) return '链接不存在，请向对方确认链接是否完整'
  if (st === 410) return '链接已失效（已过期或已被本人撤回）'
  return (err && err.message) || '加载失败，请稍后再试'
}

/** M8-10 身份展示：把後端身份匯總轉成一行一條的文案（評審員類、幫扶成功數、已驗證工作身份）；優先用後端 labels。 */
export function badgeLines(b) {
  if (!b) return []
  if (Array.isArray(b.labels)) return b.labels.filter(Boolean)
  const out = (b.roles || []).map((r) => `${r.name}（${(r.skills || []).join('、')}）`)
  if (b.mentor_success) out.push(`帮扶成功 ${b.mentor_success} 人`)
  for (const w of b.work_identities || []) if (w.label) out.push(w.label)
  return out
}

/** M8-10 本人身份區視圖：文案行、對雇主顯示開關、無身份時的提示。 */
export function badgesView(b) {
  const lines = badgeLines(b)
  return {
    lines,
    has: lines.length > 0,
    employerVisible: !!(b && b.employer_visible),
    empty: '还没有身份',
  }
}
