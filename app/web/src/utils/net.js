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
