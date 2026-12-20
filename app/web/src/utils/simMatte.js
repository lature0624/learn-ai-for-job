// 用途：M17-12b 摳圖合成模擬器（A0-1）前端純函數（2026-12-14）：鋼筆路徑、點的增改、影子變換、色調、合成繪製。
//       路徑和色調公式與後端 sim_matte.py 一致（有測試核對）。不依賴 Vue；繪製部分需要瀏覽器的 canvas。
export const STEPS = 8
const clamp = (v, a, b) => Math.min(b, Math.max(a, v))
const r4 = (v) => Math.round(v * 1e4) / 1e4

/** 鋼筆路徑 [[x, y, 圓滑 1／尖角 0]…] → 折線；圓滑點用前後兩點的方向作切線。 */
export function curve(pts) {
  const n = pts.length, out = []
  const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1])
  const tan = (i, a, b) => {
    if (!pts[i][2]) return [b[0] - a[0], b[1] - a[1]]
    const p = pts[(i + n - 1) % n], q = pts[(i + 1) % n], d = dist(p, q) || 1e-9, ln = dist(a, b)
    return [(q[0] - p[0]) / d * ln, (q[1] - p[1]) / d * ln]
  }
  for (let i = 0; i < n; i++) {
    const a = pts[i], b = pts[(i + 1) % n]
    if (!a[2] && !b[2]) { out.push([a[0], a[1]]); continue }
    const ma = tan(i, a, b), mb = tan((i + 1) % n, a, b)
    for (let k = 0; k < STEPS; k++) {
      const s = k / STEPS, h = [2 * s ** 3 - 3 * s * s + 1, s ** 3 - 2 * s * s + s, 3 * s * s - 2 * s ** 3, s ** 3 - s * s]
      out.push([0, 1].map((j) => h[0] * a[j] + h[1] * ma[j] + h[2] * b[j] + h[3] * mb[j]))
    }
  }
  return out
}

/** 折線 → SVG 路徑（坐標放大 size 倍）。 */
export const pathD = (line, size = 1000, close = true) => (line.length ? 'M' + line.map((p) => `${(p[0] * size).toFixed(1)} ${(p[1] * size).toFixed(1)}`).join('L') + (close ? 'Z' : '') : '')

/** 點擊位置附近的已有點；沒有返回 -1。 */
export function nearPoint(pts, p, r) {
  let best = -1, d0 = r
  pts.forEach((q, i) => { const d = Math.hypot(q[0] - p[0], q[1] - p[1]); if (d < d0) { d0 = d; best = i } })
  return best
}

/** 新點應插在第幾個位置：落在已有線段中段附近就插進去，否則接在最後。 */
export function insertAt(pts, p, r) {
  const n = pts.length
  if (n < 3) return n
  const line = curve(pts), per = []
  for (let i = 0; i < n; i++) per.push(!pts[i][2] && !pts[(i + 1) % n][2] ? 1 : STEPS)
  let best = n, d0 = r, k = 0
  for (let i = 0; i < n; i++) {
    for (let s = 0; s < per[i]; s++, k++) {
      const a = line[k], b = line[(k + 1) % line.length], dx = b[0] - a[0], dy = b[1] - a[1], n2 = dx * dx + dy * dy || 1e-12
      const t = clamp(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n2, 0, 1)
      const at = (s + t) / per[i], d = Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)
      if (d < d0 && at > 0.05 && at < 0.95) { d0 = d; best = i + 1 }
    }
  }
  return best
}

/** 事件坐標 → 照片內比例坐標。 */
export const toPhoto = (x, y, r) => [r4(clamp((x - r.left) / r.width, 0, 1)), r4(clamp((y - r.top) / r.height, 0, 1))]
export const movePoint = (p, dx, dy) => { p[0] = r4(clamp(p[0] + dx, 0, 1)); p[1] = r4(clamp(p[1] + dy, 0, 1)) }

/** 放大鏡樣式：以 p 為中心放大 zoom 倍，放在對角。 */
export function loupe(p, zoom = 4, size = 0.42) {
  const pos = (v) => `${Math.round((v * zoom - size / 2) / (zoom - size) * 1e4) / 100}%`
  return { width: `${size * 100}%`, height: `${size * 100}%`, backgroundSize: `${zoom / size * 100}%`, backgroundPosition: `${pos(p[0])} ${pos(p[1])}`, ...(p[0] < 0.5 ? { right: '2%' } : { left: '2%' }), ...(p[1] < 0.5 ? { bottom: '2%' } : { top: '2%' }) }
}

/** 色溫、亮度 → 三通道倍數。 */
export function gains(temp, bright) {
  const n = Math.abs(temp), k = 0.88 ** -bright
  return (temp > 0 ? [1, 1 - 0.035 * n, 1 - 0.095 * n] : [1 - 0.085 * n, 1 - 0.025 * n, 1]).map((v) => v * k)
}

/** 影子的兩個基向量（照片寬為單位）：往影子頂端、往影子寬度方向。k＝俯角正弦，用來壓扁桌面上的縱深。 */
export function shadowAxes(tip, k) {
  const gx = tip[0], gy = -tip[1] / k, n = Math.hypot(gx, gy) || 1
  let a = -gy / n, b = gx / n
  if (a < 0) { a = -a; b = -b }
  return { tip, side: [a, -b * k] }
}

// ---------------- 繪製（瀏覽器） ----------------

const imgs = new Map()
/** 載入圖片（同一地址只載一次；失敗可重試）。 */
export function loadImg(src, retry = 0) {
  if (!imgs.has(src)) {
    const p = new Promise((ok, no) => { const i = new Image(); i.crossOrigin = 'anonymous';  i.onload = () => ok(i); i.onerror = () => { imgs.delete(src); no(new Error(src)) }; i.src = retry ? `${src}?r=${retry}` : src })
    if (imgs.size > 16) imgs.delete(imgs.keys().next().value)
    imgs.set(src, p)
  }
  return imgs.get(src)
}
const canvas = (w, h) => Object.assign(document.createElement('canvas'), { width: w, height: h })
const CUT = 720

/** 按路徑摳出的產品（透明底）並調色；沒有輪廓時是整張照片。 */
export function cutout(img, cut, temp, bright) {
  const c = canvas(CUT, CUT), g = c.getContext('2d', { willReadFrequently: true })
  if (cut.outer.length > 2) {
    const trace = (line) => { line.forEach((p, i) => g[i ? 'lineTo' : 'moveTo'](p[0] * CUT, p[1] * CUT)); g.closePath() }
    g.beginPath(); trace(curve(cut.outer)); g.fill()
    if (cut.hole.length > 2) { g.globalCompositeOperation = 'destination-out'; g.beginPath(); trace(curve(cut.hole)); g.fill() }
    g.globalCompositeOperation = 'source-in'
  }
  g.drawImage(img, 0, 0, CUT, CUT)
  if (temp || bright) {
    const d = g.getImageData(0, 0, CUT, CUT), px = d.data
    const lut = gains(temp, bright).map((k) => Uint8ClampedArray.from({ length: 256 }, (_, v) => Math.round(v * k)))
    for (let i = 0; i < px.length; i += 4) if (px[i + 3]) { px[i] = lut[0][px[i]]; px[i + 1] = lut[1][px[i + 1]]; px[i + 2] = lut[2][px[i + 2]] }
    g.putImageData(d, 0, 0)
  }
  return c
}

/** 透明度通道的盒式模糊（三次近似高斯）；不用 ctx.filter，Safari 不支持。 */
export function blurAlpha(px, w, h, r) {
  let a = new Float32Array(w * h), b = new Float32Array(w * h)
  for (let i = 0; i < a.length; i++) a[i] = px[i * 4 + 3]
  const n = 2 * r + 1
  for (let pass = 0; pass < 3; pass++) {
    for (const [len, cnt, st, gap] of [[w, h, 1, w], [h, w, w, 1]]) {
      for (let j = 0; j < cnt; j++) {
        let sum = 0
        for (let i = -r; i < len; i++) {
          if (i + r < len) sum += a[j * gap + (i + r) * st]
          if (i - r - 1 >= 0) sum -= a[j * gap + (i - r - 1) * st]
          if (i >= 0) b[j * gap + i * st] = sum / n
        }
      }
      [a, b] = [b, a]
    }
  }
  for (let i = 0; i < a.length; i++) px[i * 4 + 3] = a[i]
}

/** 合成：場景 → 影子 → 產品。d＝{w, h, darks, photos}，row＝作答，cut＝cutout() 的結果。 */
export function compose(ctx, d, row, scene, cut) {
  const { w, h } = d, ph = d.photos[row.photo], s = row.size * w, X = row.x * w, Y = row.y * h, f = row.flip ? -1 : 1
  ctx.setTransform(1, 0, 0, 1, 0, 0)
  ctx.drawImage(scene, 0, 0, w, h)
  if (row.cuts[row.photo].outer.length > 2) {
    const q = row.soft ? 0.4 : 0.75, lw = Math.round(w * q), lh = Math.round(h * q), lay = canvas(lw, lh), g = lay.getContext('2d', { willReadFrequently: true })
    const { tip, side } = shadowAxes(row.tip, ph.k), e = s * q
    // 照片裡的點 (u, v)：橫向偏移 → side，高度 (base−v)/hh → tip
    g.setTransform(f * side[0] * e, f * side[1] * e, -tip[0] / ph.hh * e, -tip[1] / ph.hh * e, X * q, Y * q)
    g.drawImage(cut, -ph.base[0], -ph.base[1], 1, 1)
    const im = g.getImageData(0, 0, lw, lh), px = im.data
    blurAlpha(px, lw, lh, row.soft ? 6 : 1)
    for (let i = 0; i < px.length; i += 4) px[i] = px[i + 1] = px[i + 2] = 0
    g.putImageData(im, 0, 0)
    ctx.globalAlpha = d.darks[row.dark] / 100
    ctx.drawImage(lay, 0, 0, w, h)
    ctx.globalAlpha = 1
  }
  ctx.setTransform(f * s, 0, 0, s, X, Y)
  ctx.drawImage(cut, -ph.base[0], -ph.base[1], 1, 1)
  ctx.setTransform(1, 0, 0, 1, 0, 0)
}

/** 影子控制點在場景中的位置（佔寬、高的比例）。 */
export const tipAt = (d, row) => ({ x: row.x + row.tip[0] * row.size, y: row.y + row.tip[1] * row.size * d.w / d.h })
/** 由控制點位置反推 tip。 */
export const tipFrom = (d, row, x, y) => [r4(clamp((x - row.x) / row.size, -4, 4)), r4(clamp((y - row.y) * d.h / d.w / row.size, -4, 4))]
