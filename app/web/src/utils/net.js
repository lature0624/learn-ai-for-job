// 用途：接口地址（2026-12-20 App）。網頁版與後端同源，用相對地址；App 把網頁打包在本機，接口要寫完整地址（構建時設 VITE_API_ORIGIN，如 https://gohk.work）。
const env = (typeof import.meta !== 'undefined' && import.meta.env) || {}

/** 去掉結尾斜杠的後端地址；網頁版為空串。 */
export const API_ORIGIN = String(env.VITE_API_ORIGIN || '').replace(/\/+$/, '')

/** 是否在 App 裡。 */
export const IN_APP = !!API_ORIGIN

/** /api 開頭的地址補上後端地址；其他（本機素材、外部鏈接）原樣返回。 */
export const apiUrl = (u, origin = API_ORIGIN) => (origin && typeof u === 'string' && u.startsWith('/api/') ? origin + u : u)

/** 接口返回的數據裡，把所有 /api/ 開頭的地址補全（題圖、聲音、分享圖等）。網頁版不處理。 */
export function absData(v, origin = API_ORIGIN) {
  if (!origin) return v
  if (typeof v === 'string') return apiUrl(v, origin)
  if (Array.isArray(v)) return v.map((x) => absData(x, origin))
  if (v && typeof v === 'object') return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, absData(x, origin)]))
  return v
}

/** 對外分享用的網站地址。 */
export const siteOrigin = () => API_ORIGIN || (typeof location !== 'undefined' ? location.origin : '')

/** 打開站外鏈接。網頁：新窗口。App：讓主頁面跳過去，外殼會攔下並交給系統瀏覽器，App 停在原頁；在確認框之後調用 window.open 會被 iOS 當成彈窗攔掉。 */
export function openOut(link, inApp = IN_APP, w = typeof window !== 'undefined' ? window : null) {
  const url = apiUrl(String(link || ''))
  const out = /^https?:\/\//.test(url)
  if (!w || (!out && (inApp || !/^\/(?!\/)/.test(url)))) return // 只開 http／https；網頁版另收本站地址
  if (inApp) w.location.href = url
  else w.open(url, '_blank', 'noopener,noreferrer')
}
