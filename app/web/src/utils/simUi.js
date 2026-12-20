// 用途：M17-11③ 界面把關純函數（G0-4，2026-12-20）：對比度計算、檢查方式、按鈕文字、交卷提醒。對錯只由後端判（sim_ui.py）；對比度和後端是同一套算法，改一邊要同時改另一邊。

export const VIEWS = { normal: '正常', gray: '去掉颜色', big: '大字', tap: '点击区' }
export const CTL = { fg: '文字颜色', shade: '照片上盖一层黑色', line: '边框颜色', err: '填错时', cue: '怎样区分状态', box: '按钮大小', gap: '两个按钮之间', name: '右边按钮的读屏名称', h: '高度', grow: '调大字号时' }
const CUE = { color: '只用颜色', big: '颜色，圆点加大', text: '颜色加文字' }
const ERR = { red: '边框变红', shake: '边框变红并抖动', tip: '边框变红，写明原因' }

/** 選項按鈕上的字；顏色只顯示色塊和色值。 */
export function optText(k, v) {
  if (k === 'cue') return CUE[v]
  if (k === 'err') return ERR[v]
  if (k === 'shade') return v ? `${v}%` : '不盖'
  if (k === 'grow') return v ? '高度跟着变' : '高度不变'
  return String(v)
}

const rgb = (c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16))
const lum = (c) => {
  const [r, g, b] = (typeof c === 'string' ? rgb(c) : c).map((x) => x / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

/** 兩個顏色的對比度，1–21（WCAG 2）。 */
export function ratio(a, b) {
  const [x, y] = [lum(a), lum(b)].sort((m, n) => m - n)
  return (y + 0.05) / (x + 0.05)
}

/** 對比度讀數：[{ name, text }]；捨去到兩位，避免 4.499 顯示成 4.5；沒有顏色設定的返回空。 */
export function readings(p, a, page) {
  const one = (name, x, y) => ({ name, r: ratio(x, y), text: `${Math.floor(ratio(x, y) * 100 + 1e-9) / 100}:1` })
  if (p.kind === 'hero') return p.photo.map((c, i) => one(i ? '照片最亮处' : '照片最暗处', a.fg, rgb(c).map((v) => (v * (100 - a.shade)) / 100)))
  if (p.kind === 'field') return [one('边框和背景', a.line, page)]
  return a.fg ? [one('文字和背景', a.fg, p.bg || page)] : []
}

/** 這一處和初稿比有沒有改過。 */
export const changed = (a, init) => Object.keys(init).some((k) => a[k] !== init[k])

/** 交卷前提醒：一處都沒改。 */
export const uiMissing = (ans, data) => (ans.parts.some((a, i) => changed(a, data.init.parts[i])) ? '' : '还没有改任何地方。')
