// 全站總榜（2026-12-07 M12-4）：把 /api/leaderboard/{route}、/api/me/ranks 的返回整理成頁面用的視圖（純函數，可單測）。
// 規則（後端定）：不分國家、每條技能路線一個總榜；實力分＝已驗證技能 ★ 之和；人數 < 20 只給百分位段；可隱藏名次（仍計入總人數）。

/** 本人名次一行文案：有名次給「第 N 名 / 總人數 · 前 X%」，人數不足給百分位段，未上榜給提示。 */
export function myRankLine(me) {
  if (!me) return ''
  return me.text || ''
}

/** 勳章頁每條路線的名次摘要：{route: 文案}。 */
export function rankSummary(d) {
  const out = {}
  for (const r of (d && d.routes) || []) out[r.route] = r.text || ''
  return out
}

/** 榜單一行的視圖：隱藏的用戶只顯示「已隐藏」；前三名帶獎牌樣式；本人高亮。 */
export function rowView(r) {
  const medal = r.rank === 1 ? 'gold' : r.rank === 2 ? 'silver' : r.rank === 3 ? 'bronze' : ''
  if (r.hidden) return { rank: r.rank, name: r.name || '已隐藏名次的用户', sub: '', score: '', cls: 'hidden', medal }
  return {
    rank: r.rank,
    name: r.name + (r.me ? '（我）' : ''),
    sub: r.label || '',
    score: `实力 ${r.score}`,
    cls: r.me ? 'me' : '',
    medal,
  }
}

/** 整頁視圖。 */
export function boardView(d) {
  if (!d) return { name: '', total: 0, me: '', score: 0, hidden: false, rows: [], note: '' }
  const me = d.me || {}
  return {
    name: d.route_name,
    total: d.total,
    totalText: d.total ? `全站 ${Number(d.total).toLocaleString('en-US')} 人参与` : '',
    me: myRankLine(me),
    score: me.score || 0,
    hidden: !!me.hidden,
    hiddenNote: me.hidden ? '其他人只会看到「已隐藏」' : '',
    rows: (d.rows || []).map(rowView),
    note: d.note ? '人数还不够，暂未开榜' : '',
  }
}

/** 隱藏開關提交後的提示文案。 */
export function hiddenToast(hidden) {
  return hidden ? '已隐藏名次' : '已公开名次'
}
