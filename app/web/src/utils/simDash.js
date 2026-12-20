// 用途：M17-9③ 看板把關純函數（F0-4，2026-12-19）：按設定算出圖形（0–100 的座標）、數字顯示、交卷提醒。對錯只由後端判（sim_dash.py）。

export const TYPE_NAME = { line: '折线图', bar: '柱形图', pie: '饼图' }
export const TAIL_NAME = { same: '和其他月一样画', mark: '标明没过完', drop: '不画这个月' }
export const COLORS = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac']     // 淺色底上驗過色盲可分的固定順序

/** 數字顯示：整數不帶小數點，空的顯示問號。 */
export const numText = (v) => (v === null || v === undefined ? '？' : String(Math.round(v * 10) / 10))

/** 輸入框文字 → 數字；空的或寫了一半返回 null。 */
export function readNum(s) {
  const t = String(s).trim().replace(/[，,\s]/g, '').replace('。', '.')
  return /^-?(\d+\.?\d*|\.\d+)$/.test(t) && Math.abs(Number(t)) < 1e9 ? Number(t) : null
}

/** 縱軸上限：比最大值略高的整齊數。 */
function nice(v) {
  if (v <= 0) return 1
  const p = 10 ** Math.floor(Math.log10(v))
  return [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].map((k) => k * p).find((x) => x >= v * 1.02) || 10 * p
}

/** 一張圖的幾何：{ type, marks:[{ label, text, x, w, y, h, part }], line, dash, slices, lo, hi }；x、y 是百分比，y 由上往下。 */
export function chart(card, a) {
  const all = card.labels.map((label, i) => ({ label, v: a.vals[i], text: numText(a.vals[i]), part: !!card.part && i === card.labels.length - 1 && a.tail === 'mark' }))
  const pts = card.part && a.tail === 'drop' ? all.slice(0, -1) : all
  const num = pts.map((p) => Math.max(0, p.v ?? 0))
  if (a.type === 'pie') {
    const sum = num.reduce((x, y) => x + y, 0)
    let t = 0
    const at = (k) => [50 + 46 * Math.sin(2 * Math.PI * k), 50 - 46 * Math.cos(2 * Math.PI * k)].map((x) => x.toFixed(2)).join(' ')
    const slices = pts.map((p, i) => {
      const k = sum ? num[i] / sum : 0
      const d = k <= 0 ? '' : k > 0.9999 ? 'M50 4A46 46 0 1 1 49.99 4Z' : `M50 50L${at(t)}A46 46 0 ${k > 0.5 ? 1 : 0} 1 ${at(t + k)}Z`
      t += k
      return { ...p, d, color: COLORS[i % COLORS.length] }
    })
    return { type: 'pie', marks: [], slices, lo: 0, hi: sum }
  }
  const max = Math.max(...num)
  const min = Math.min(...num)
  const lo = a.zero ? 0 : Math.round(Math.max(min - (max - min) * 0.3, min * 0.6, 0) * 10) / 10      // 有一個特別小的數時也要看得出截斷
  const hi = Math.max(nice(max), lo + 0.1)
  const step = 100 / pts.length
  const marks = pts.map((p, i) => {
    const h = Math.max(0, (num[i] - lo) / (hi - lo)) * 100
    return { ...p, x: step * (i + 0.5), w: step * 0.56, h, y: 100 - h }
  })
  marks.forEach((p, i) => { p.below = a.type === 'line' && p.h > 12 && [marks[i - 1], marks[i + 1]].every((q) => !q || q.h > p.h) })      // 谷底的數字放在點的下面，不和線疊在一起
  const path = (ms) => ms.map((p, i) => `${i ? 'L' : 'M'}${p.x.toFixed(2)} ${p.y.toFixed(2)}`).join('')
  const cut = marks.length && marks[marks.length - 1].part ? marks.length - 1 : marks.length       // 沒過完的一段畫虛線
  return { type: a.type, marks, line: path(marks.slice(0, cut)), dash: cut < marks.length ? path(marks.slice(cut - 1)) : '', slices: [], lo, hi }
}

/** 這張卡片和初稿比有沒有改過。 */
export const changed = (a, init) => JSON.stringify(a) !== JSON.stringify(init)

/** 交卷前提醒：有數字沒填，或一處都沒改。 */
export function dashMissing(ans, data) {
  const i = ans.cards.findIndex((a) => (a.vals || [a.val]).some((v) => v === null))
  if (i >= 0) return `“${data.cards[i].name}”还有数字没有填好。`
  return ans.cards.some((a, k) => changed(a, data.init.cards[k])) ? '' : '还没有改任何地方。'
}
