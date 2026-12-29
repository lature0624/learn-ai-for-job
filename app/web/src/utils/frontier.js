// 用途：M17-4「前沿」頁純函數（2026-12-29）：接口分組 → 頁面區塊；沒有內容的組不顯示。不依賴 uni／Vue。

const GROUPS = [['fresh', '本周新见'], ['tools', '工具刚更新'], ['early', '刚起步'], ['up', '正在升温'], ['top', '雇主要得最多'], ['gap', '有人要，我们还没有课'], ['retire', '快过时']]

/** 接口數據 → [{id, name, items}]；route 有值時只留這條路線的。 */
export function frontierView(d, route = '') {
  const g = (d && d.groups) || {}
  return GROUPS.map(([id, name]) => ({ id, name, items: (g[id] || []).filter((x) => !route || (x.routes || []).includes(route)) })).filter((x) => x.items.length)
}

/** 一項的僱主數和地區數；工具更新則是版本和日期。 */
export const firmsText = (x) => x.on ? [x.version, `${Number(x.on.slice(5, 7))} 月 ${Number(x.on.slice(8))} 日`].filter(Boolean).join(' · ') : `${x.firms} 家雇主${x.markets > 1 ? ` · ${x.markets} 个地区` : ''}`

/** 快照日期：2026-12-28 → 12 月 28 日。 */
export function weekText(d) {
  const m = /^\d+-(\d+)-(\d+)$/.exec((d && d.as_of) || '')
  return m ? `${Number(m[1])} 月 ${Number(m[2])} 日更新` : ''
}
