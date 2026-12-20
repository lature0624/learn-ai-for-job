// 用途：M17-12b 零件檢測台模擬器（C1-3，2026-12-14）純函數：照片二值化和測量、濾波、重量換算、機器判定、曲線路徑、交卷提醒。
// measureOf() 必須和 tools/exam_art/gauge_build.py 的 measure() 一致（後端查它產出的表）；filterAt()、weightOf()、judge() 必須和後端 sim_gauge.py 一致（tests/sim-gauge.test.mjs 有比對）。

const RAYS = Array.from({ length: 48 }, (_, k) => [Math.round(1024 * Math.cos((2 * Math.PI * k) / 48)), Math.round(1024 * Math.sin((2 * Math.PI * k) / 48))])
export const SEG = 60, SIG = 64
export const full = (d) => d.edit.includes('run')

/** 從整串照片取第 i 張：Uint8Array，0～63 級。 */
export function photoOf(text, i, [w, h]) {
  const n = w * h, out = new Uint8Array(n)
  for (let k = 0; k < n; k++) out[k] = text.charCodeAt(i * n + k) - 48
  return out
}

function flood(ok, starts, w, h) {
  const seen = new Uint8Array(w * h), st = []
  for (const p of starts) if (ok[p] && !seen[p]) { seen[p] = 1; st.push(p) }
  const out = []
  while (st.length) {
    const p = st.pop(), x = p % w
    out.push(p)
    const go = (q) => { if (ok[q] && !seen[q]) { seen[q] = 1; st.push(q) } }
    if (x > 0) go(p - 1)
    if (x < w - 1) go(p + 1)
    if (p >= w) go(p - w)
    if (p < w * (h - 1)) go(p + w)
  }
  return [out, seen]
}

/** 一張照片量到的 { d 直徑像素, notch 缺口%, on 二值圖, fill 填孔後的零件 }；沒找到零件時 d 為 0。thr 為亮度 0～255。 */
export function measureOf(px, dark, thr, [w, h]) {
  const t = thr / 4, on = new Uint8Array(w * h), border = []
  for (let p = 0; p < on.length; p++) {
    on[p] = (dark ? px[p] < t : px[p] >= t) ? 1 : 0
    const x = p % w
    if (x === 0 || x === w - 1 || p < w || p >= w * (h - 1)) border.push(p)
  }
  const left = Uint8Array.from(on)
  for (const p of flood(left, border, w, h)[0]) left[p] = 0
  let best = []
  for (let p = 0; p < left.length; p++) {
    if (!left[p]) continue
    const b = flood(left, [p], w, h)[0]
    for (const q of b) left[q] = 0
    if (b.length > best.length) best = b
  }
  if (best.length < 300) return { d: 0, notch: 0, on, fill: null }
  const inv = new Uint8Array(w * h).fill(1)
  for (const p of best) inv[p] = 0
  const out = flood(inv, border, w, h)[1], fill = new Uint8Array(w * h)
  let n = 0, sx = 0, sy = 0
  for (let p = 0; p < fill.length; p++) if (!out[p]) { fill[p] = 1; n++; sx += p % w; sy += Math.floor(p / w) }
  const cx = Math.floor((sx * 2) / n), cy = Math.floor((sy * 2) / n)
  let lo = 999, hi = 0
  for (const [c, s] of RAYS) {
    let last = 0
    for (let k = 1; k < 60; k++) {
      const x = (cx * 512 + 512 + k * c) >> 10, y = (cy * 512 + 512 + k * s) >> 10
      if (x < 0 || x >= w || y < 0 || y >= h) break
      if (fill[y * w + x]) last = k
    }
    lo = Math.min(lo, last)
    hi = Math.max(hi, last)
  }
  return { d: 2 * Math.sqrt(n / Math.PI), notch: Math.floor((100 * (hi - lo)) / Math.max(hi, 1)), on, fill }
}

/** 第 end 個讀數時的濾波結果：先取最近 med 個的中值，再平均最近 avg 個。 */
export function filterAt(sig, med, avg, end) {
  let sum = 0, n = 0
  for (let j = Math.max(0, end - avg + 1); j <= end; j++, n++) {
    const w = sig.slice(Math.max(0, j - med + 1), j + 1).sort((a, b) => a - b)
    sum += w[Math.floor(w.length / 2)]
  }
  return sum / n
}
/** 空載和放砝碼兩段的平均值。 */
export const calib = (d, a) => a.win.map((s) => d.log.slice(s, s + SEG).reduce((x, y) => x + y, 0) / SEG)
/** 濾波後的讀數換成克。 */
export function toGram(d, a, v) {
  const [z, f] = calib(d, a)
  return f === z ? 0 : ((v - z) / (f - z)) * d.cal
}
export const weightOf = (d, a, sig) => toGram(d, a, filterAt(sig, a.med, a.avg, SIG - 1))
/** 每像素多少毫米；還沒標定返回 0。 */
export const scaleOf = (d, a) => (d.level === 1 ? d.scale : a.plate ? d.bar / (a.ln[1] - a.ln[0]) : 0)

/** 機器對一個零件的判定；m 為 measureOf 的結果（沒有照片時給 null），why 為空＝良品。 */
export function judge(d, a, m, sig) {
  const s = scaleOf(d, a)
  if (!m || !m.d || !s) return { dia: null, notch: null, w: null, why: ['没找到零件'] }
  const dia = m.d * s, w = sig ? weightOf(d, a, sig) : null, why = []
  if (Math.abs(dia - d.nom) > d.tol) why.push('直径')
  if (m.notch > a.notch) why.push('缺口')
  if (w !== null && w < d.min) why.push('偏轻')
  return { dia, notch: m.notch, w, why }
}
/** 試樣和卡尺對照：直徑差多少（有缺口的不比）、缺口判得對不對。 */
export function compare(d, a, x, r) {
  if (r.dia === null) return { ok: false, off: null, cut: false }
  const off = x.cut ? null : r.dia - x.dia, cut = (r.notch > a.notch) === (x.cut > d.cut)
  return { off, cut, ok: cut && (off === null || Math.abs(off) <= d.err + 1e-9) }
}

/** 讀數 → SVG 路徑；lo、hi 為縱軸範圍。 */
export const pathOf = (v, lo, hi, w, h) => v.map((y, i) => `${i ? 'L' : 'M'}${((i / (v.length - 1)) * w).toFixed(1)} ${(h - ((y - lo) / (hi - lo)) * h).toFixed(1)}`).join('')
/** 一組數的縱軸範圍，上下各留一點。 */
export function rangeOf(...lists) {
  const all = lists.flat(), lo = Math.min(...all), hi = Math.max(...all), p = (hi - lo) * 0.06 || 1
  return [lo - p, hi + p]
}
/** 照片的亮度分佈：32 格，每格佔最高格的比例。 */
export function histOf(px) {
  const b = new Array(32).fill(0)
  for (const v of px) b[v >> 1]++
  const m = Math.max(...b)
  return b.map((x) => Math.sqrt(x / m))
}

/** 交卷前還沒做完的提醒。 */
export function gaugeMissing(a, d) {
  if (!d) return ''
  const no = []
  if (full(d) && !a.plate) no.push('标准条照片')
  if (!a.light) no.push('光线')
  if (full(d) && !a.keep) no.push('开工点检')
  return `${no.length ? `${no.join('、')}还没有选。` : ''}${full(d) && !Object.keys(a.hand).length ? '还没有人工复核。' : ''}`
}
