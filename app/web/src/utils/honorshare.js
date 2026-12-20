// 榮耀分享與公開驗證（2026-12-07 M12-3（b））：勳章頁分享彈層、新榮耀提示分享、公開驗證頁的視圖（純函數，可單測）。
// 後端：POST /api/me/honors/share、GET /api/me/honors/shares、DELETE /api/me/honors/share/{token}、GET /api/badge/{token}。
import { BADGE_COLORS, starText } from './honors.js'

/** 本地記錄「已見過的榮耀」的存儲鍵（每個帳號共用一台設備時按登錄後覆蓋即可）。 */
export const SEEN_KEY = 'pp_honor_seen'

/** 公開驗證頁用的顏色（路線星級＝金、先驅＝橙）。 */
export const HONOR_HEX = { ...BADGE_COLORS, gold: '#e8b100' }

/** 從 /api/me/honors 原始結果列出本人當前持有、可分享的榮耀：{kind, ref, key, name}。
 *  key 帶級別（技能＝顏色、星級＝星數），升級後是新 key，用於「新榮耀」比較。 */
export function heldHonors(raw) {
  const out = []
  for (const r of (raw && raw.routes) || []) {
    for (const b of r.badges || []) {
      if (b.color) out.push({ kind: 'skill', ref: b.code, key: `skill:${b.code}:${b.color}`, name: `${b.name} · ${b.color_name}` })
    }
    if (r.stars > 0) out.push({ kind: 'stars', ref: r.route, key: `stars:${r.route}:${r.stars}`, name: `${r.route_name} 路线 ${r.stars} 星` })
    if (r.pioneer) out.push({ kind: 'pioneer', ref: r.route, key: `pioneer:${r.route}`, name: `先驱 · ${r.route_name}` })
  }
  return out
}

/** 讀本地已見榮耀 key；從未記錄過返回 null（首次只記錄，不提示）。 */
export function loadSeenHonors(storage) {
  const v = storage.get(SEEN_KEY)
  if (!v) return null
  try {
    const a = typeof v === 'string' ? JSON.parse(v) : v
    return Array.isArray(a) ? a : null
  } catch (e) {
    return null
  }
}

/** 保存本次持有的榮耀 key。 */
export function saveSeenHonors(storage, held) {
  storage.set(SEEN_KEY, JSON.stringify(held.map((h) => h.key)))
}

/** 新獲得或升級的榮耀（prev 為 null＝首次，不算新）；先驅、星級排前，技能勳章按高階排前。 */
export function newHonors(prev, held) {
  if (!Array.isArray(prev)) return []
  const seen = new Set(prev)
  const rank = { pioneer: 0, stars: 1, skill: 2 }
  const colorRank = { orange: 0, purple: 1, blue: 2, green: 3 }
  return held
    .filter((h) => !seen.has(h.key))
    .sort((a, b) => rank[a.kind] - rank[b.kind] || (colorRank[a.key.split(':')[2]] ?? 9) - (colorRank[b.key.split(':')[2]] ?? 9))
}

/** 新榮耀提示文案：1 項寫名稱，多項寫第一項＋共 N 項。 */
export function newHonorText(list) {
  if (!list.length) return ''
  return list.length === 1 ? `获得新荣誉：${list[0].name}` : `获得新荣誉：${list[0].name} 等 ${list.length} 项`
}

/** 已分享清單（/api/me/honors/shares）轉成「kind:ref → token」查找表，用於標「已公开」。 */
export function sharedMap(d) {
  const m = {}
  for (const x of (d && d.items) || []) m[`${x.kind}:${x.ref}`] = x.token
  return m
}

/** 分享彈層視圖：兩種版式的圖片地址、驗證鏈接、OB3 地址、說明。 */
export function shareSheet(out, fmt = 'v') {
  if (!out) return null
  const h = out.honor || {}
  return {
    token: out.token,
    title: h.name || '',
    sub: [h.color_name, h.stars ? starText(h.stars) : '', /%/.test(h.rarity) ? h.rarity : ''].filter(Boolean).join(' · '),
    fmt,
    img: (out.image || {})[fmt] || '',
    imgs: out.image || {},
    link: out.verify_url || '',
    ob3: out.ob3 || '',
    note: '任何人打开验证链接都能核实这项荣誉；验证页只显示匿名编号，不显示你的手机号或姓名。撤回后链接和图片立即失效。',
  }
}

/** 複製到剪貼板的分享文字（含驗證鏈接）。 */
export function shareText(sheet) {
  return `我在 Transkill 获得「${sheet.title}」，验证：${sheet.link}`
}

/** 日期（ISO → YYYY-MM-DD，北京時間）。 */
export function dateText(iso) {
  if (!iso) return ''
  const t = new Date(iso)
  if (isNaN(t)) return ''
  return new Date(t.getTime() + 8 * 3600 * 1000).toISOString().slice(0, 10)
}

/** 公開驗證頁失敗文案：404 不存在、410 撤回／已不滿足（按 code 區分）。 */
export function verifyErrorText(e) {
  if (!e) return ''
  if (e.status === 404) return '验证记录不存在，请检查链接是否完整。'
  if (e.status === 410) {
    return e.code === 'lapsed' ? '持有人目前已不满足这项荣誉的条件，此验证已失效。' : '这项荣誉已被持有人撤回或账号已停用，此验证已失效。'
  }
  return '暂时无法验证，请稍后再试。'
}

/** 公開驗證頁視圖（/api/badge/{token} 的結果）。 */
export function verifyView(d) {
  if (!d || !d.valid) return null
  const h = d.honor || {}
  const en = d.en || {}
  const kindName = { skill: '技能勋章', stars: '路线星级', pioneer: '先驱' }[d.kind] || '荣誉'
  return {
    kindName,
    name: h.name || '',
    color: HONOR_HEX[h.color] || '#c9ccd1',
    level: h.color_name || '',
    stars: h.stars ? starText(h.stars) : '',
    route: h.route_name || '',
    rarity: /%/.test(h.rarity) ? h.rarity : '',
    criteria: d.criteria || '',
    issued: dateText(d.issued_at),
    holder: `${(d.holder && d.holder.name) || 'Transkill 用户'} #${(d.holder && d.holder.ref) || ''}`,
    title: (d.holder && d.holder.title) || '',
    enName: en.name || '',
    enLevel: en.level || '',
    img: (d.image || {}).v || '',
    ob3: d.ob3 || '',
    issuer: (d.issuer && d.issuer.name) || 'Transkill',
  }
}
