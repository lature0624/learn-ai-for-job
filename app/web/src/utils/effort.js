// 努力線（2026-12-07 M12-5（b））：把 GET /api/me/effort 的返回整理成「我的」頁摘要與努力線頁視圖（純函數，可單測）。
// 規則（後端定）：XP 只增不減、不進總榜；角色等級由 XP 決定；每日目標 10／20／30／50；連續天數今天未做仍保留到昨天。
// 畫面上與實力線（★、勳章）分開：努力線用暖色（XP 條、目標環、火焰），不出現 ★。

const WEEKDAY = ['日', '一', '二', '三', '四', '五', '六']

/** 百分比（0–100 整數，分母 0 時給 0；可超過的情況封頂 100）。 */
export function pct(have, need) {
  const n = Number(need) || 0
  if (n <= 0) return 0
  return Math.max(0, Math.min(100, Math.floor((Number(have) || 0) * 100 / n)))
}

/** 角色等級一行：「Lv 3」與 XP 條文案；滿級另給文案。 */
export function levelView(lv) {
  const l = lv || { level: 1, into: 0, need: 50, to_next: 50, max: false }
  if (l.max) return { title: `Lv ${l.level}`, bar: 100, text: '已满级' }
  return { title: `Lv ${l.level}`, bar: pct(l.into, l.need), text: `${l.into} / ${l.need} XP · 再得 ${l.to_next} XP 升级` }
}

/** 今日目標環：進度、文案、達成狀態。 */
export function goalView(t) {
  const d = t || { xp: 0, goal: 10, met: false }
  return {
    ring: pct(d.xp, d.goal),
    text: `${d.xp} / ${d.goal} XP`,
    met: !!d.met,
    tip: d.met ? '今日目标已达成' : `今天还差 ${Math.max(0, d.goal - d.xp)} XP`,
  }
}

/** 連勝火焰：天數、是否點燃（今天已有進展）、提示。 */
export function streakView(s) {
  const d = s || { current: 0, best: 0, today_done: false }
  let tip
  if (d.current === 0) tip = '今天开始第一天'
  else if (d.today_done) tip = `已连续 ${d.current} 天`
  else tip = `已连续 ${d.current} 天，今天做一点就能接上`
  return { days: d.current, lit: !!d.today_done && d.current > 0, best: d.best, tip }
}

/** 近 7 天柱圖：每天高度按 7 天內最大值或目標（取大者）縮放；標星期幾，最後一天標「今天」。 */
export function weekView(week, goal) {
  const list = week || []
  const top = Math.max(Number(goal) || 0, ...list.map((w) => w.xp || 0), 1)
  return list.map((w, i) => {
    const dt = new Date(w.day + 'T00:00:00')
    const label = i === list.length - 1 ? '今天' : WEEKDAY[dt.getDay()]
    return { day: w.day, xp: w.xp || 0, h: pct(w.xp || 0, top), label, met: (w.xp || 0) >= (Number(goal) || 0) && (w.xp || 0) > 0 }
  })
}

/** 日常成就：已完成在前（保持原順序），未完成帶進度。 */
export function achievementView(list) {
  const items = (list || []).map((a) => ({
    code: a.code, name: a.name, desc: a.desc, done: !!a.done,
    prog: a.done ? '已获得' : `${a.have} / ${a.need}`, bar: pct(a.have, a.need),
  }))
  return {
    done: items.filter((a) => a.done).length,
    total: items.length,
    items: [...items.filter((a) => a.done), ...items.filter((a) => !a.done)],
  }
}

/** 最近記錄時間：同年給「M月D日 HH:mm」。 */
export function timeText(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  if (isNaN(d.getTime())) return ''
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getMonth() + 1}月${d.getDate()}日 ${p(d.getHours())}:${p(d.getMinutes())}`
}

/** 「我的」頁努力線摘要（等級、XP 條、目標環、火焰）。 */
export function meSummary(d) {
  if (!d) return null
  return { level: levelView(d.level), goal: goalView(d.today), streak: streakView(d.streak), xp: d.xp_total || 0 }
}

/** 努力線頁整頁視圖。 */
export function effortView(d) {
  if (!d) return null
  const goal = d.today ? d.today.goal : 10
  return {
    ...meSummary(d),
    goalNow: goal,
    goalOptions: d.goal_options || [10, 20, 30, 50],
    goalDays: d.goal_days || 0,
    week: weekView(d.week, goal),
    ach: achievementView(d.achievements),
    recent: (d.recent || []).map((r) => ({ label: r.label, xp: `+${r.xp} XP`, at: timeText(r.at) })),
    rules: (d.rules || []).map((r) => ({ label: r.label, xp: `+${r.xp} XP` })),
  }
}

/** 設置目標後的提示文案。 */
export function goalToast(goal) {
  return `每日目标已设为 ${goal} XP`
}
