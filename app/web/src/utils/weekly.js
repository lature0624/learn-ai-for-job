// 每週挑戰（2026-12-07 M12-5（c））：把 /api/me/weekly、/api/weekly/{route} 的返回整理成頁面視圖（純函數，可單測）。
// 規則（後端定）：按技能路線分組、不分國家；只看本週努力線 XP（週一至週日，北京時間）；本週該路線累計 target XP 即完成挑戰；
// 參與人數 < 20 只給百分位段；隱藏名次沿用總榜同一開關。暖色系，不出現實力星級符號（與實力線區分）。

/** 週區間文案：12/07–12/13 · 还剩 N 天。 */
export function weekText(w) {
  if (!w || !w.start) return ''
  const md = (s) => s.slice(5).replace('-', '/')
  return `${md(w.start)}–${md(w.end)} · 还剩 ${w.days_left} 天`
}

/** 單條路線挑戰進度行。 */
export function challengeLine(c) {
  if (!c) return { bar: 0, text: '', done: false }
  return {
    bar: Math.max(0, Math.min(100, c.pct || 0)),
    text: c.done ? `本周挑战完成 · ${c.xp} XP` : `${c.xp} / ${c.target} XP · 还差 ${c.to_go}`,
    done: !!c.done,
  }
}

/** 努力線頁「本周挑战」卡：各路線進度，已參與的在前。 */
export function weeklyCard(d) {
  if (!d) return { week: '', routes: [], done: 0 }
  const routes = (d.routes || []).map((r) => ({ route: r.route, name: r.route_name, xp: r.xp, ...challengeLine(r) }))
  routes.sort((a, b) => (b.xp > 0) - (a.xp > 0))
  return { week: weekText(d.week), routes, done: routes.filter((r) => r.done).length, target: d.target }
}

/** 週榜一行：隱藏者只顯示「已隐藏」；本人高亮；前三名獎牌色。 */
export function weekRowView(r) {
  const medal = r.rank === 1 ? 'gold' : r.rank === 2 ? 'silver' : r.rank === 3 ? 'bronze' : ''
  if (r.hidden) return { rank: r.rank, name: r.name || '已隐藏名次的用户', xp: '', cls: 'hidden', medal }
  return { rank: r.rank, name: r.name + (r.me ? '（我）' : ''), xp: `${r.xp} XP`, cls: r.me ? 'me' : '', medal }
}

/** 週榜整頁視圖。 */
export function weeklyBoardView(d) {
  if (!d) return { name: '', week: '', me: '', xp: 0, ch: challengeLine(null), rows: [], note: '', last: '', totalText: '' }
  const me = d.me || {}
  const lw = d.last_week || {}
  return {
    name: d.route_name,
    week: weekText(d.week),
    totalText: d.total ? `本周 ${Number(d.total).toLocaleString('en-US')} 人参与` : '',
    me: me.text || '',
    xp: me.xp || 0,
    hiddenNote: me.hidden ? '其他人只会看到「已隐藏」' : '',
    ch: challengeLine(d.challenge),
    rows: (d.rows || []).map(weekRowView),
    note: d.note ? '人数还不够，暂未开榜' : '',
    last: lw.xp ? `上周 ${lw.xp} XP · ${lw.text}${lw.done ? ' · 挑战完成' : ''}` : '',
  }
}
