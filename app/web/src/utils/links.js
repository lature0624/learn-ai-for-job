// 學習視頻鏈接區純函數（2026-12-02 M5-4，PRD F-LNK-1～5）：接口數據 → 顯示結構、新增表單校驗、投票切換、舉報原因。
// 不依賴 uni／Vue，便於 node:test 單測。欄位限制與後端 pathpilot/links.py 保持一致。

/** 語言代碼 → 顯示名。 */
export const LANG_NAMES = { zh: '普通话', yue: '粤语', en: '英语', other: '其他' }
export const LANG_OPTIONS = ['zh', 'yue', 'en', 'other'].map((v) => ({ value: v, name: LANG_NAMES[v] }))

/** 舉報原因（與後端 REPORT_REASONS 一致）。 */
export const REPORT_REASONS = [
  { value: 'ad', name: '广告或引流' },
  { value: 'dead', name: '链接失效' },
  { value: 'off_topic', name: '和这项技能无关' },
  { value: 'other', name: '其他问题' },
]

/** 新增欄位限制（與後端一致：標題 4–80 字、理由 10–300 字、時長 1–600 分鐘）。 */
export const LIMITS = { titleMin: 4, titleMax: 80, reasonMin: 10, reasonMax: 300, minMin: 1, minMax: 600 }

/** 時長文字：秒 → 「12 分钟」／「1 小时 5 分钟」；無值返回 ''。 */
export function durationText(sec) {
  if (!sec || sec < 0) return ''
  const m = Math.max(1, Math.round(sec / 60))
  if (m < 60) return `${m} 分钟`
  const h = Math.floor(m / 60)
  const r = m % 60
  return r ? `${h} 小时 ${r} 分钟` : `${h} 小时`
}

/** 單條鏈接的顯示結構。 */
export function linkItem(x) {
  const meta = [x.platform_name, LANG_NAMES[x.lang] || '', durationText(x.duration_sec), x.is_free ? '免费' : '付费']
  if (x.verified_on) meta.push(`${x.verified_on} 核实`)
  if (x.views) meta.push(`${x.views} 人看过`)
  return {
    id: x.id,
    url: x.url,
    title: x.title,
    lang: x.lang || '',
    reason: x.reason,
    meta: meta.filter(Boolean).join(' · '),
    up: x.up || 0,
    down: x.down || 0,
    myVote: x.my_vote || 0,
    mine: !!x.mine,
    official: !!x.official, // M13-4 平台初始推荐
    reported: !!x.reported,
    dead: !!x.dead,
    favs: x.favs || 0,
    myFav: !!x.my_fav,
  }
}

/** 接口 /api/skills/{code}/links → 頁面結構：三區、我的未展示鏈接、權限、是否全空。 */
export function linksView(d) {
  const empty = { fresh: [], main: [], sunk: [], hidden: [], perm: { logged_in: false }, total: 0 }
  if (!d) return empty
  const s = d.sections || {}
  const fresh = (s.new || []).map(linkItem)
  const main = (s.main || []).map(linkItem)
  const sunk = (s.sunk || []).map(linkItem)
  return {
    fresh,
    main,
    sunk,
    hidden: (d.mine_hidden || []).map((h) => ({ id: h.id, title: h.title, status: h.status_name })),
    perm: d.perm || { logged_in: false },
    total: fresh.length + main.length + sunk.length,
  }
}

/** 首屏和考後頁只放幾條時挑哪幾條（2026-12-20）：中文先於外文；同語言裡已獲好評的在前（保持評分順序），再到平台推薦（按編排順序）、用戶新推薦（新的在前）；失效的不放。 */
export function topLinks(v, n = 2) {
  const foreign = (l) => (l.lang === 'zh' || l.lang === 'yue' ? 0 : 1)
  const fresh = [...v.fresh].sort((a, b) => (b.official - a.official) || (a.official ? a.id - b.id : b.id - a.id))
  return [...v.main, ...fresh].filter((l) => !l.dead).sort((a, b) => foreign(a) - foreign(b)).slice(0, n)
}

/** 點讚／點踩切換：再點同一個＝撤回（0），點另一個＝改票。 */
export function nextVote(current, clicked) {
  return current === clicked ? 0 : clicked
}

/** 本地更新一條鏈接的票數（接口返回 up／down／my_vote 後套用）。 */
export function applyVote(item, res) {
  return { ...item, up: res.up, down: res.down, myVote: res.my_vote }
}

/** 本地更新收藏狀態（接口 /api/links/{id}/favorite 返回 my_fav／favs 後套用；M5-5）。 */
export function applyFav(item, res) {
  return { ...item, favs: res.favs, myFav: res.my_fav }
}

/** 空白新增表單。 */
export function emptyForm() {
  return { url: '', title: '', lang: 'zh', minutes: '', is_free: true, reason: '' }
}

/** 校驗新增表單：返回 { ok, msg, body }；body 為提交給後端的字段（時長轉秒）。網址白名單由後端判。 */
export function validateForm(f) {
  const url = (f.url || '').trim()
  const title = (f.title || '').trim()
  const reason = (f.reason || '').trim()
  const minutes = Number(String(f.minutes || '').trim())
  const L = LIMITS
  if (!/^https?:\/\/\S+$/i.test(url) && !/^[\w.-]+\.[a-z]{2,}\/\S*/i.test(url)) return { ok: false, msg: '请粘贴视频链接' }
  if (title.length < L.titleMin || title.length > L.titleMax) return { ok: false, msg: `标题需 ${L.titleMin}–${L.titleMax} 字` }
  if (!LANG_NAMES[f.lang]) return { ok: false, msg: '请选择语言' }
  if (!Number.isInteger(minutes) || minutes < L.minMin || minutes > L.minMax) {
    return { ok: false, msg: `时长请填 ${L.minMin}–${L.minMax} 的整数分钟` }
  }
  if (reason.length < L.reasonMin || reason.length > L.reasonMax) {
    return { ok: false, msg: `推荐理由需 ${L.reasonMin}–${L.reasonMax} 字` }
  }
  return { ok: true, msg: '', body: { url, title, lang: f.lang, duration_sec: minutes * 60, is_free: !!f.is_free, reason } }
}
