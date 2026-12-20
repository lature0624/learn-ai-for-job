// 用途：M18-4「我的」角色卡、「伙伴」篩選和「数据说明」的純函數（2026-12-19）。不依賴 uni／Vue，便於 node:test。
import { levelView, goalView, streakView } from './effort.js'
import { ROUTES, dateOnly, marketLabel } from './opp.js'

/** 「我的」頁次要入口（圖標格）。小組和幫扶在「伙伴」頁。 */
export const MENU = [
  { icon: 'trophy', name: '勋章称号', url: '/pages/me/honors' },
  { icon: 'hero', name: '技能卡', url: '/pages/card/index' },
  { icon: 'flame', name: '本周挑战', url: '/pages/me/weekly' },
  { icon: 'peak', name: '总榜', url: '/pages/me/rank' },
  { icon: 'coin', name: '积分', url: '/pages/me/points' },
  { icon: 'exam', name: '评审任务', url: '/pages/review/index' },
  { icon: 'lock', name: '身份验证', url: '/pages/identity/index' },
  { icon: 'retry', name: '意见反馈', url: '/pages/me/feedback' },
  { icon: 'map', name: '数据说明', url: '/pages/me/data' },
]

const RANK = { green: 1, blue: 2, purple: 3 }

/** 角色卡：稱號、等級、連續天數、勳章數。接口失敗的部分不顯示，不用 0 代替。 */
export function heroView(user, effort, honors) {
  if (!user) return null
  const worn = honors && honors.worn ? honors.worn.name : ''
  return {
    name: worn || user.phone_masked || '', sub: worn ? user.phone_masked || '' : '',
    level: effort ? levelView(effort.level) : null,
    today: effort ? goalView(effort.today) : null,
    streak: effort ? streakView(effort.streak) : null,
    medals: honors ? (honors.routes || []).reduce((n, r) => n + (r.earned || 0), 0) : null,
  }
}

/** 展示架：已獲得的技能勳章，高級別在前，最多 n 枚。 */
export function medalShelf(honors, n = 4) {
  return ((honors && honors.routes) || []).flatMap((r) => r.badges || []).filter((b) => b.color)
    .sort((a, b) => (RANK[b.color] || 0) - (RANK[a.color] || 0)).slice(0, n)
    .map((b) => ({ code: b.code, name: b.name, color: b.color }))
}

/** 目標進度：j 為 /me/journey 原始返回。 */
export function questLine(j) {
  if (!j || !j.progress) return null
  return { pct: j.progress.pct, next: j.next ? j.next.name : '', label: j.next ? '继续闯关' : '看看我的地图' }
}

/** 伙伴頁篩選：同關、我的、各類型只選一個。cur 為當前關 { code, name }，沒有時不給「同一关」。 */
export function feedTabs(kinds, cur) {
  return [{ id: '', name: '全部' }, ...(cur ? [{ id: 'same', name: '同一关' }] : []), { id: 'mine', name: '我的帖子' },
    ...kinds.map((k) => ({ id: k.value, name: k.name }))]
}

/** 篩選 → listQuery 參數；「同一关」用當前關，不用下拉選的技能。 */
export function feedQuery(tab, skill, cur, page) {
  const same = tab === 'same'
  return { skill: same ? (cur && cur.code) || '' : skill, kind: ['', 'same', 'mine'].includes(tab) ? '' : tab, mine: tab === 'mine', page }
}

/** 要放上伙伴頁的一個挑戰：進行中優先，其次未開始；都沒有返回 null（不顯示卡片）。 */
export const pickChallenge = (items) => ['open', 'upcoming'].map((p) => (items || []).find((c) => c.phase === p)).find(Boolean) || null

const CUR = { HKD: '港元', USD: '美元', GBP: '英镑', EUR: '欧元', JPY: '日元', CAD: '加元', AUD: '澳元', SGD: '新加坡元' }

/** 数据说明頁：日期、匯率表、各地各路線份數。 */
export function dataView(m) {
  if (!m) return null
  const est = m.fx_estimated || []
  return {
    date: dateOnly(m.collected), fxDate: m.fx_date || '', minCell: m.min_cell, minPremium: m.min_premium,
    fx: Object.entries(m.fx || {}).filter(([k]) => k !== 'CNY').map(([k, v]) => ({ name: CUR[k] || k, rate: String(v), est: est.includes(k) })),
    routes: ROUTES.map((r) => ({ id: r.id, name: r.name })),
    rows: (m.markets || []).map((x) => ({ name: marketLabel(x.name), cells: ROUTES.map((r) => (x.counts && x.counts[r.id]) || 0) })),
  }
}
