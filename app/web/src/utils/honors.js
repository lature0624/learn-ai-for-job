// 實力勳章牆與稱號（2026-12-07 M12-2）：把 /api/me/honors 的返回整理成頁面用的視圖（純函數，可單測）。
// M12-5（d）2026-12-07：滿 12 個月未再證明的勳章褪色（只改展示，顏色／★／總榜不變），到期前 30 天提示續證。
// 顏色：平台初評＝綠、驗證通過＝藍、僱主確認＝紫、超級勳章＝橙（與 M12-1 星圖同一色值）；★＝技能所在層級＋1。

export const BADGE_COLORS = {
  green: '#3ccf6e',
  blue: '#3d8bff',
  purple: '#a95cff',
  orange: '#ff9f1c',
}

/** n 顆星的文字（最多 5 顆，超出寫數字）。 */
export function starText(n) {
  const k = Math.max(0, Number(n) || 0)
  return k <= 5 ? '★'.repeat(k) : `★×${k}`
}

/** 單枚勳章的視圖：已獲得帶顏色與獲得率，未獲得為灰；未開放技能標「即将开放」。 */
export function badgeView(b) {
  const earned = !!b.color
  const rs = earned && b.renew ? b.renew.state : 'ok'
  return {
    code: b.code,
    name: b.name,
    stars: starText(b.stars),
    earned,
    cls: (earned ? 'b-' + b.color : b.open === false ? 'b-soon' : 'b-none') + (rs === 'faded' ? ' faded' : ''),
    color: earned ? BADGE_COLORS[b.color] : '#3a4768',
    label: earned ? b.color_name : b.open === false ? '即将开放' : '未获得',
    rarity: earned && b.rarity && /%/.test(b.rarity.text) ? b.rarity.text : '', // 人數不足時沒有百分比，不顯示
    faded: rs === 'faded',
    version: (earned && b.version) || '', // M17-6 補新
    update: earned && b.update ? `有新内容 · 补 ${b.update.n} 题` : '',
    renew: rs === 'faded' ? '已褪色 · 去续证' : rs === 'soon' ? '即将褪色 · 去续证' : '',
  }
}

/** 整頁視圖：每條路線的星級、進度、先驅、勳章（已獲得排前，保持原順序）；稱號清單標出佩戴中。 */
export function honorsView(d) {
  if (!d) return { routes: [], titles: [], worn: null, renew: [] }
  const routes = (d.routes || []).map((r) => {
    const all = (r.badges || []).map(badgeView)
    const badges = [...all.filter((x) => x.earned), ...all.filter((x) => !x.earned)]
    return {
      route: r.route,
      name: r.route_name,
      stars: r.stars,
      starLine: r.stars > 0 ? `${starText(r.stars)} 路线 ${r.stars} 星` : '还没有星级',
      progress: `${r.earned}/${r.total}`,
      fadeLine: r.faded || r.renew_soon ? [r.faded ? `${r.faded} 枚已褪色` : '', r.renew_soon ? `${r.renew_soon} 枚即将褪色` : ''].filter(Boolean).join('，') : '',
      pioneer: r.pioneer ? `先驱 第 ${r.pioneer.rank} 名` : '',
      badges,
      super: (r.super || []).map((s) => ({ ...s, cls: s.earned ? 'b-orange' : 'b-none' })),
    }
  })
  const wornKey = d.worn ? d.worn.key : null
  const titles = (d.titles || []).map((t) => ({ key: t.key, name: t.name, on: t.key === wornKey }))
  return { routes, titles, worn: d.worn ? d.worn.name : null, renew: renewList(d.renew) }
}

/** 續證提示清單（已褪色在前，再按到期日）：每項一句話＋去技能詳情頁的鏈接。 */
export function renewList(items) {
  const xs = (items || []).map((x) => ({
    code: x.code,
    name: x.name,
    faded: x.state === 'faded',
    text: x.text || '',
    due: (x.due_at || '').slice(0, 10),
    url: `/pages/skills/detail?code=${encodeURIComponent(x.code)}`,
  }))
  return [...xs.filter((x) => x.faded), ...xs.filter((x) => !x.faded)]
}

/** 點擊稱號後要提交的 key：點佩戴中的＝取下（null），否則換成它。 */
export function nextTitleKey(titles, key) {
  const t = (titles || []).find((x) => x.key === key)
  return t && t.on ? null : key
}
