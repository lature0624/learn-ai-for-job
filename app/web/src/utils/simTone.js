// 用途：M17-12b 調色與裁切模擬器（A0-4，2026-12-14）的純函數：調色（與後端 sim_tone.adjust 同公式）、裁切框換算、拖動縮放、繪製。
//       坐標：照片中心為原點、照片寬為 1；裁切 { x, y, w }＝框中心和框寬，在轉正後的坐標系裡。繪製部分需要瀏覽器的 canvas。
const clamp = (v, a, b) => Math.min(b, Math.max(a, v))
export const r4 = (v) => Math.round(v * 1e4) / 1e4
export const COLORS = [['temp', '冷暖', '偏冷', '偏暖'], ['expo', '明暗', '压暗', '提亮'], ['con', '对比', '减弱', '加强'], ['sat', '饱和', '变淡', '变浓']]

const lin = (v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)
const srgb = (v) => { const x = clamp(v, 0, 1); return x <= 0.0031308 ? x * 12.92 : 1.055 * x ** (1 / 2.4) - 0.055 }

/** 紅、綠、藍三條查表（0～255 → 0～1）：先冷暖明暗，再以 0.45 為中心拉對比。 */
export function luts(a) {
  const e = 2 ** (a.expo / 6), k = 1.07 ** a.con
  return [e * 1.07 ** a.temp, e, e * 1.07 ** -a.temp].map((g) => Float32Array.from({ length: 256 }, (_, v) => clamp(0.45 + (srgb(lin(v / 255) * g) - 0.45) * k, 0, 1)))
}

/** 就地調整 RGBA 像素：查表後調飽和。 */
export function tone(px, a) {
  const [R, G, B] = luts(a), s = 1.09 ** a.sat * 255
  for (let i = 0; i < px.length; i += 4) {
    const r = R[px[i]], g = G[px[i + 1]], b = B[px[i + 2]], y = 0.299 * r + 0.587 * g + 0.114 * b, y2 = y * 255
    px[i] = y2 + (r - y) * s; px[i + 1] = y2 + (g - y) * s; px[i + 2] = y2 + (b - y) * s   // Uint8ClampedArray 自動截斷取整
  }
  return px
}

/** 在容器（寬 W、高 H）裡放得下的最大裁切框，四周留 pad 比例。 */
export function frameIn(W, H, [a, b], pad = 0.06) {
  const w = Math.min(W * (1 - 2 * pad), H * (1 - 2 * pad) * a / b)
  return { w, h: w * b / a, x: (W - w) / 2, y: (H - w * b / a) / 2 }
}

/** 拖動畫面：手指移動 (dx, dy) 像素，框寬 fw 像素。 */
export function pan(c, from, dx, dy, fw) {
  c.x = r4(clamp(from.x - dx / fw * c.w, -0.7, 0.7))
  c.y = r4(clamp(from.y - dy / fw * c.w, -0.5, 0.5))
}

/** 放大（d > 0）或縮小一級。 */
export function zoomBy(c, d, [lo, hi]) { c.w = r4(clamp(c.w * 1.03 ** -d, lo, hi)) }

/** 交卷前還沒做完的提醒。 */
export function toneMissing(a) {
  const no = [[!a.temp && !a.expo && !a.con && !a.sat, '颜色还没有调'], [a.ink < 0, '横幅标题还没有选颜色']].filter((x) => x[0]).map((x) => x[1])
  return no.length ? `${no.join('，')}。` : ''
}

// ---- 以下需要瀏覽器 ----
export const mkCanvas = (w, h) => Object.assign(document.createElement('canvas'), { width: Math.round(w), height: Math.round(h) })

/** 照片縮到指定寬度並調色；參數全為 0 時只縮放。 */
export function toned(img, a, w) {
  const c = mkCanvas(w, w * img.height / img.width), g = c.getContext('2d', { willReadFrequently: true })
  g.drawImage(img, 0, 0, c.width, c.height)
  if (a.temp || a.expo || a.con || a.sat) {
    const d = g.getImageData(0, 0, c.width, c.height)
    tone(d.data, a)
    g.putImageData(d, 0, 0)
  }
  return c
}

/** 把調好色的照片畫進畫布：f＝裁切框在畫布上的位置，c＝裁切，rot＝旋轉度數。 */
export function paint(g, pic, c, rot, f, ph) {
  const s = f.w / c.w
  g.setTransform(1, 0, 0, 1, 0, 0)
  g.fillStyle = '#05070d'
  g.fillRect(0, 0, g.canvas.width, g.canvas.height)
  g.translate(f.x + f.w / 2 - c.x * s, f.y + f.h / 2 - c.y * s)
  g.rotate(rot * Math.PI / 180)
  g.imageSmoothingQuality = 'high'
  g.drawImage(pic, -s / 2, -s * ph / 2, s, s * ph)
  g.setTransform(1, 0, 0, 1, 0, 0)
}

/** 畫布上 (x, y) 附近 5×5 的平均顏色。 */
export function pickAt(cv, x, y) {
  const d = cv.getContext('2d').getImageData(clamp(Math.round(x) - 2, 0, cv.width - 5), clamp(Math.round(y) - 2, 0, cv.height - 5), 5, 5).data
  const s = [0, 0, 0]
  for (let i = 0; i < d.length; i += 4) { s[0] += d[i]; s[1] += d[i + 1]; s[2] += d[i + 2] }
  return s.map((v) => Math.round(v / 25))
}
