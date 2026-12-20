// 用途：M17-12b 數據復盤模擬器（B0-5，2026-12-14）的純函數：時間線定位、留存讀數、曲線路徑、比率和平時水平的計算、交卷提醒。
// 比率和中位數算法與後端 sim_recap.py 一致。

/** 第 t 秒在哪一段（末尾算最後一段）。 */
export function segAt(segs, t) {
  let s = 0
  for (let i = 0; i < segs.length; i++) {
    s += segs[i].sec
    if (t < s) return i
  }
  return segs.length - 1
}

/** 某段從第幾秒開始。 */
export const segStart = (segs, i) => segs.slice(0, i).reduce((n, s) => n + s.sec, 0)

/** 第 t 秒的留存（兩秒之間按直線取值）。 */
export function keepAt(curve, t) {
  const i = Math.min(curve.length - 1, Math.max(0, Math.floor(t)))
  return i + 1 < curve.length ? curve[i] + (curve[i + 1] - curve[i]) * (t - i) : curve[i]
}

/** 留存曲線的 SVG 路徑（畫布 w×h，縱軸 0～100%）。 */
export const pathOf = (curve, w, h) => curve.map((v, i) => `${i ? 'L' : 'M'}${((i / (curve.length - 1)) * w).toFixed(2)} ${((1 - v / 100) * h).toFixed(2)}`).join('')

/** 時間夾在影片範圍內，取到 0.5 秒。 */
export const clampT = (t, total) => Math.min(total, Math.max(0, Math.round(t * 2) / 2))

export const rateOf = (row, n, d) => (row[d] ? row[n] / row[d] : 0)
export const pct = (v) => `${(v * 100).toFixed(1)}%`
/** 表格裡的大數：十萬以上寫成「萬」。 */
export const big = (v) => (v >= 100000 ? `${(v / 10000).toFixed(1)}万` : String(v))

/** 平時水平：rates 按表格順序（第一個＝上一條）。 */
export function baseOf(kind, rates) {
  if (!rates.length) return 0
  if (kind === 'mean') return rates.reduce((a, b) => a + b, 0) / rates.length
  if (kind === 'max') return Math.max(...rates)
  if (kind === 'last') return rates[0]
  const s = [...rates].sort((a, b) => a - b), m = s.length >> 1
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2
}

/** 交卷前還沒做完的提醒。 */
export function recapMissing(a, d) {
  const no = []
  if (a.drops.some((x) => x.t === null)) no.push('掉点')
  if (a.drops.some((x) => !x.cause || !x.fix)) no.push('掉点的原因和改法')
  if (d && d.level > 1) {
    if (!a.base) no.push('平时水平')
    if (Object.values(a.steps).some((x) => !x)) no.push('每一步是否偏低')
    if (!a.why || !a.proof || !a.cure) no.push('偏低那一步的原因、证据和改法')
    if (a.gain === null) no.push('影响估算')
    if (Object.values(a.plan).some((x) => !x)) no.push('验证办法')
  }
  return no.length ? `还没有完成：${no.join('、')}。` : ''
}
