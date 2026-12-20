// 用途：M16-4 布光模擬器純函數（2026-12-13）：照度、測光讀數（與後端 sim_light.py 同公式）、俯視圖坐標與方位換算、照明圖集取格和成像。
//       不依賴 uni／Vue，便於 node:test。圖集由 tools/exam_art/light_atlas.py 生成。

export const E0 = 0.25 / 4 // F5.6 對應的照度：25% 功率、2 米、正對
const DARK = 1e-6 // 低於此照度視為沒有光
const F_STOPS = { 4: -1, 5.6: 0, 8: 1 }
const rad = (d) => (d * Math.PI) / 180

/** 燈打到人物位置的照度（不計入射角）。 */
export const strength = (x) => (x.on ? x.p / 100 / (x.d * x.d) : 0)

/** 臉部一側測光點的照度；side＝1 畫面右側、-1 左側。 */
export function faceE(lights, side) {
  return Object.values(lights).reduce((s, x) => s + strength(x) * Math.max(0, Math.cos(rad(x.az - 45 * side)) * Math.cos(rad(x.el))), 0)
}

/** 測光表：畫面左右兩側臉的光圈讀數和相差檔數。 */
export function meter(lights) {
  const l = faceE(lights, -1)
  const r = faceE(lights, 1)
  const f = (e) => (e > DARK ? `F${(5.657 * Math.sqrt(e / E0)).toFixed(1)}` : '无光')
  return { left: f(l), right: f(r), gap: l > DARK && r > DARK ? Math.abs(Math.log2(l / r)).toFixed(1) : '' }
}

// ---- 俯視圖（300×250，人物在 C，1 米＝SCALE） ----
export const PLAN = { w: 300, h: 250, x: 150, y: 112, scale: 33 }

/** 燈在俯視圖上的位置。 */
export const lampXY = (x) => ({ x: PLAN.x + Math.sin(rad(x.az)) * x.d * PLAN.scale, y: PLAN.y + Math.cos(rad(x.az)) * x.d * PLAN.scale })

/** 俯視圖坐標 → 最近的方位（15° 一格）和距離檔位。 */
export function fromXY(px, py, ds) {
  const dx = px - PLAN.x
  const dy = py - PLAN.y
  const a = Math.round((Math.atan2(dx, dy) * 180) / Math.PI / 15) * 15
  const m = Math.hypot(dx, dy) / PLAN.scale
  return { az: a === -180 ? 180 : a || 0, d: ds.reduce((b, v) => (Math.abs(v - m) < Math.abs(b - m) ? v : b), ds[0]) }
}

/** 方位加減一格（-165…180 循環）。 */
export function turn(az, step) {
  const a = az + step
  return a > 180 ? a - 360 : a <= -180 ? a + 360 : a
}

/** 方位的文字說明。 */
export const azText = (a) => (a === 0 ? '相机方向' : a === 180 ? '正后方' : `${a > 0 ? '右' : '左'} ${Math.abs(a)}°`)

/** 燈入鏡：'back' 在人物背後露出、'front' 擋鏡頭、'' 沒問題（與後端 seen 一致）。 */
export const seenAt = (x) => (!x.on || x.el ? '' : Math.abs(x.az) >= 150 ? 'back' : Math.abs(x.az) <= 15 ? 'front' : '')

// ---- 成像 ----
export const TILE = { w: 240, h: 300, els: [0, 40, 75] }
/** 燈 → 圖集中的格子：文件、列、行、是否左右鏡像。 */
export const tileOf = (x) => ({ file: x.soft ? 'soft' : 'hard', col: Math.abs(x.az) / 15, row: TILE.els.indexOf(x.el), flip: x.az < 0 })

const LIN = Float32Array.from({ length: 256 }, (_, i) => (i / 255) ** 2.2)
/** RGBA 像素 → 單通道線性亮度。 */
export function toLinear(rgba) {
  const out = new Float32Array(rgba.length / 4)
  for (let i = 0; i < out.length; i++) out[i] = LIN[rgba[i * 4]]
  return out
}
const enc = (v) => 255 * Math.min(1, v > 0.7 ? 0.7 + 0.3 * (1 - Math.exp((0.7 - v) / 0.3)) : v) ** (1 / 2.2)

/** 合成一幀到 out（RGBA）：layers＝[{ px, gain, flip }]，base＝環境光圖（兼遮罩），lamps＝入鏡的燈。 */
export function compose(out, base, layers, lamps = []) {
  const { w, h } = TILE
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = y * w + x
      const o = i * 4
      out[o + 3] = 255
      // 背景紙：中間略亮的深藍灰；人像邊緣按遮罩過渡
      const bg = 0.035 * Math.max(0.15, 1 - Math.hypot(x - w / 2, y - h * 0.42) / 210)
      let [r, g, b] = [bg * 0.75, bg * 0.95, bg * 1.3]
      for (const l of lamps) {
        if (l.kind !== 'back') continue
        const d = Math.hypot(x - l.x, y - 96)
        const v = d < 24 ? 1.4 : 0.9 * Math.exp((24 - d) / 22)
        r += v; g += v * 0.96; b += v * 0.86
      }
      const m = Math.min(1, base[i] * 6)
      if (m > 0.02) {
        let s = base[i] * 0.008
        for (const l of layers) s += l.gain * l.px[l.flip ? y * w + w - 1 - x : i]
        r = r * (1 - m) + s * m; g = g * (1 - m) + s * 0.94 * m; b = b * (1 - m) + s * 0.87 * m
      }
      for (const l of lamps) {
        if (l.kind === 'front' && Math.hypot((x - w / 2) / 1.15, y - h * 0.82) < 78) { r = g = b = 0.004 }
      }
      out[o] = enc(r); out[o + 1] = enc(g); out[o + 2] = enc(b)
    }
  }
  return out
}

/** 相機光圈下的成像增益：測光等於光圈時，臉的亮面落在正常亮度。 */
export const gainOf = (x, f) => (0.6 * strength(x)) / (E0 * 2 ** (F_STOPS[f] || 0))
/** 入鏡燈在畫面上的橫坐標。 */
export const lampX = (x) => Math.max(18, Math.min(TILE.w - 18, TILE.w / 2 + Math.sin(rad(x.az)) * x.d * 130))
