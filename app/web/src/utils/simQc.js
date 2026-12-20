// 用途：M17-12b AI 圖質檢模擬器（A1-3）前端純函數（2026-12-13）：點擊位置換算、放大鏡取景、命中已有標記、完成度。不依賴 Vue，便於 node:test。

export const ZOOM = 3.2
const clamp = (v, a, b) => Math.min(b, Math.max(a, v))

/** 點擊事件坐標 → 圖上比例坐標（0–1，保留 4 位）。 */
export function toPoint(clientX, clientY, r) {
  const f = (v) => Math.round(clamp(v, 0, 1) * 1e4) / 1e4
  return { x: f((clientX - r.left) / r.width), y: f((clientY - r.top) / r.height) }
}

/** 離點擊處最近、且在手指範圍內的標記序號；沒有返回 -1。r＝半徑（佔圖寬比例），圖為 3:4。 */
export function nearMark(marks, p, r = 0.045) {
  let best = -1, d0 = r
  marks.forEach((m, i) => { const d = Math.hypot(m.x - p.x, (m.y - p.y) * 4 / 3); if (d < d0) { d0 = d; best = i } })
  return best
}

/** 放大鏡樣式：背景圖放大 ZOOM 倍、以 p 為中心；放在點擊處的對角，不擋住要看的地方。size＝放大鏡邊長（佔圖寬比例）。 */
export function lens(p, size = 0.46) {
  const h = size * 3 / 4 // 佔圖高比例（正方形）
  const pos = (v, s) => Math.round((v * ZOOM - s / 2) / (ZOOM - s) * 1e4) / 100 // CSS 百分比定位
  return {
    width: `${size * 100}%`, height: `${h * 100}%`, backgroundSize: `${ZOOM / size * 100}% ${ZOOM / h * 100}%`,
    backgroundPosition: `${pos(p.x, size)}% ${pos(p.y, h)}%`,
    ...(p.x < 0.5 ? { right: '2%' } : { left: '2%' }), ...(p.y < 0.5 ? { bottom: '2%' } : { top: '2%' }),
  }
}

/** 判定框 → 定位樣式。 */
export const boxStyle = (b) => ({ left: `${b[0] * 100}%`, top: `${b[1] * 100}%`, width: `${(b[2] - b[0]) * 100}%`, height: `${(b[3] - b[1]) * 100}%` })

/** 每張圖的狀態：'' 未檢查、'ok' 可交付、'n' 有 n 處標記。 */
export const imgState = (r) => (r.marks.length ? `${r.marks.length} 处` : r.ok ? '可交付' : '')

/** 還沒有結論的圖（從 1 起）。 */
export const undone = (ans) => ans.images.map((r, i) => (r.ok || r.marks.length ? 0 : i + 1)).filter(Boolean)
