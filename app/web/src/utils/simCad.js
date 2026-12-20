// 用途：M17-12b 外殼建模模擬器純函數（C0-4，2026-12-13）：按尺寸生成 3D 網格、正交投影、塑料用量、電路板圖紙（圖形數據）。
//       坐標與後端 sim_cad.py 一致：外殼左前下角為原點，X 向右、Y 向後、Z 向上，單位 mm。判分在後端，這裡不判對錯。

export const COLORS = { shell: [0.62, 0.72, 0.86], post: [1, 0.82, 0.4], board: [0.16, 0.62, 0.42], port: [0.82, 0.85, 0.9], part: [0.25, 0.28, 0.36] }
const along = (f) => f === 'front' || f === 'back'
const near = (from, v, span, pitch = 0) => (from === 'left' || from === 'front' ? v : span - v - pitch)

/** 最靠左前的孔離電路板左邊、前邊的距離。 */
export const holes0 = (b) => [near(b.mx.from, b.mx.v, b.L, b.dx), near(b.my.from, b.my.v, b.W, b.dy)]

/** 塑料用量（mm³），與後端 volume() 同公式。 */
export function volume(c) {
  const z = (v) => Math.max(0, v)
  let v = c.L * c.W * c.H - z(c.L - 2 * c.t) * z(c.W - 2 * c.t) * z(c.H - c.t) + Math.PI * z(c.D ** 2 - c.d ** 2) * c.h
  for (const k of c.cuts) {
    if (!k.f) continue
    const span = along(k.f) ? c.L : c.W
    v -= z(Math.min(span, k.p + k.w / 2) - z(k.p - k.w / 2)) * z(Math.min(c.H, k.z + k.h / 2) - z(k.z - k.h / 2)) * c.t
  }
  return v
}

/** 一面牆去掉開口後的小塊 [u0, u1, z0, z1]。 */
export function wallCells(u0, u1, z0, z1, cuts) {
  const clip = (v, a, b) => Math.min(b, Math.max(a, v))
  const hs = cuts.map((k) => [clip(k.p - k.w / 2, u0, u1), clip(k.p + k.w / 2, u0, u1), clip(k.z - k.h / 2, z0, z1), clip(k.z + k.h / 2, z0, z1)])
  const uniq = (a) => [...new Set(a)].sort((x, y) => x - y)
  const us = uniq([u0, u1, ...hs.flatMap((h) => [h[0], h[1]])])
  const zs = uniq([z0, z1, ...hs.flatMap((h) => [h[2], h[3]])])
  const out = []
  for (let i = 0; i + 1 < us.length; i++) {
    for (let j = 0; j + 1 < zs.length; j++) {
      const [u, z] = [(us[i] + us[i + 1]) / 2, (zs[j] + zs[j + 1]) / 2]
      if (!hs.some((h) => u > h[0] && u < h[1] && z > h[2] && z < h[3])) out.push([us[i], us[i + 1], zs[j], zs[j + 1]])
    }
  }
  return out
}

/** 生成網格：tri／glass（半透明，電路板）為 [x,y,z, nx,ny,nz, r,g,b]×頂點，line 為 [x,y,z]×頂點。fit＝把電路板裝進去看。 */
export function mesh(data, ans, fit) {
  const tri = [], glass = [], line = []
  const quad = (to, p, n, c) => { for (const i of [0, 1, 2, 0, 2, 3]) to.push(...p[i], ...n, ...c) }
  // skip：不生成的面（x-、x+、y-、y+、z-、z+），牆體小塊之間的接縫不畫，否則剖開時會露出雜線
  const box = (to, x0, y0, z0, x1, y1, z1, c, skip = '') => {
    if (x1 <= x0 || y1 <= y0 || z1 <= z0) return
    const face = (k, p, n) => { if (!skip.includes(k)) quad(to, p, n, c) }
    face('y-', [[x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1]], [0, -1, 0]); face('y+', [[x0, y1, z0], [x1, y1, z0], [x1, y1, z1], [x0, y1, z1]], [0, 1, 0])
    face('x-', [[x0, y0, z0], [x0, y1, z0], [x0, y1, z1], [x0, y0, z1]], [-1, 0, 0]); face('x+', [[x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [x1, y0, z1]], [1, 0, 0])
    face('z-', [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0]], [0, 0, -1]); face('z+', [[x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]], [0, 0, 1])
  }
  const loop = (ps) => ps.forEach((p, i) => line.push(...p, ...ps[(i + 1) % ps.length]))
  const rect = (x0, y0, x1, y1, z) => loop([[x0, y0, z], [x1, y0, z], [x1, y1, z], [x0, y1, z]])
  const frame = (x0, y0, z0, x1, y1, z1) => { rect(x0, y0, x1, y1, z0); rect(x0, y0, x1, y1, z1); for (const [x, y] of [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]) line.push(x, y, z0, x, y, z1) }
  const N = 28
  const ring = (cx, cy, r) => Array.from({ length: N }, (_, i) => [cx + r * Math.cos((i / N) * 2 * Math.PI), cy + r * Math.sin((i / N) * 2 * Math.PI)])

  const { L, W, H, t } = ans
  box(tri, 0, 0, 0, L, W, Math.min(t, H), COLORS.shell)
  const ty = Math.min(t, W / 2), tx = Math.min(t, L / 2)
  for (const f of ['front', 'back', 'left', 'right']) {
    const cuts = ans.cuts.filter((k) => k.f === f)
    const [a, b] = along(f) ? [0, L] : [ty, W - ty]
    const lo = f === 'back' ? W - ty : f === 'right' ? L - tx : 0
    const cells = wallCells(a, b, Math.min(t, H), H, cuts)
    for (const [u0, u1, z0, z1] of cells) {
      const u = along(f) ? 'x' : 'y'
      const has = (fn) => cells.some(fn)
      const skip = [has((k) => k[1] === u0 && k[2] === z0) || (!along(f) && u0 === a) ? `${u}-` : '', has((k) => k[0] === u1 && k[2] === z0) || (!along(f) && u1 === b) ? `${u}+` : '',
        has((k) => k[3] === z0 && k[0] === u0) || z0 === Math.min(t, H) ? 'z-' : '', has((k) => k[2] === z1 && k[0] === u0) ? 'z+' : ''].join()
      if (along(f)) box(tri, u0, lo, z0, u1, lo + ty, z1, COLORS.shell, skip)
      else box(tri, lo, u0, z0, lo + tx, u1, z1, COLORS.shell, skip)
    }
    for (const k of cuts) {
      const [u0, u1, z0, z1] = [k.p - k.w / 2, k.p + k.w / 2, Math.max(t, k.z - k.h / 2), Math.min(H, k.z + k.h / 2)]
      if (u1 <= u0 || z1 <= z0) continue
      for (const d of [lo, lo + (along(f) ? ty : tx)]) loop([[u0, z0], [u1, z0], [u1, z1], [u0, z1]].map(([u, z]) => (along(f) ? [u, d, z] : [d, u, z])))
    }
  }
  frame(0, 0, 0, L, W, H)
  if (L > 2 * t && W > 2 * t && H > t) frame(t, t, t, L - t, W - t, H)

  for (const px of [ans.x, ans.x + ans.dx]) {
    for (const py of [ans.y, ans.y + ans.dy]) {
      const [R, r] = [ans.D / 2, Math.min(ans.d, ans.D) / 2]
      const [o, n, z0, z1] = [ring(px, py, R), ring(px, py, r), Math.min(t, H), t + ans.h]
      if (R <= 0 || ans.h <= 0) continue
      for (let i = 0; i < N; i++) {
        const j = (i + 1) % N
        const m = ((i + 0.5) / N) * 2 * Math.PI
        const v = [Math.cos(m), Math.sin(m), 0]
        quad(tri, [[...o[i], z0], [...o[j], z0], [...o[j], z1], [...o[i], z1]], v, COLORS.post)
        quad(tri, [[...n[i], z0], [...n[j], z0], [...n[j], z1], [...n[i], z1]], [-v[0], -v[1], 0], COLORS.part)
        quad(tri, [[...o[i], z1], [...o[j], z1], [...n[j], z1], [...n[i], z1]], [0, 0, 1], COLORS.post)
        line.push(...o[i], z1, ...o[j], z1, ...n[i], z1, ...n[j], z1)
      }
    }
  }
  if (fit) {
    const b = data.board
    const [hx, hy] = holes0(b)
    const [bx, by, z] = [ans.x - hx, ans.y - hy, t + ans.h]
    const top = z + b.T
    box(glass, bx, by, z, bx + b.L, by + b.W, top, COLORS.board)
    frame(bx, by, z, bx + b.L, by + b.W, top)
    for (const x of [hx, hx + b.dx]) for (const y of [hy, hy + b.dy]) loop(ring(bx + x, by + y, b.hole / 2).map((p) => [...p, top]))
    const part = (x0, y0, z0, x1, y1, z1, c) => { box(tri, x0, y0, z0, x1, y1, z1, c); frame(x0, y0, z0, x1, y1, z1) }
    const [mx, my] = [bx + b.L / 2, by + b.W / 2]
    part(mx - 6, my - 5, top, mx + 6, my + 5, top + b.tall, COLORS.part)
    for (const d of [-4, 0, 4]) part(mx + d - 0.4, my - 0.4, z - b.pin, mx + d + 0.4, my + 0.4, z, COLORS.port)
    for (const p of data.ports) {
      const [x0, y0, x1, y1] = portRect(b, p)
      part(bx + x0, by + y0, top, bx + x1, by + y1, top + p.h, COLORS.port)
    }
  }
  return { tri: new Float32Array(tri), glass: new Float32Array(glass), line: new Float32Array(line) }
}

/** 插座在電路板上佔的範圍 [x0, y0, x1, y1]（離板左前角），插口與板邊齊平，深 7 mm。 */
export function portRect(b, p) {
  const c = near(p.from, p.v, along(p.f) ? b.L : b.W)
  const lo = p.f === 'back' ? b.W - 7 : p.f === 'right' ? b.L - 7 : 0
  return along(p.f) ? [c - p.w / 2, lo, c + p.w / 2, lo + 7] : [lo, c - p.w / 2, lo + 7, c + p.w / 2]
}

/** 正交投影矩陣（列優先 16 個數）：繞 Z 轉 yaw，俯角 pitch，外形居中縮放到畫面內；aspect＝寬／高。 */
export function camera(size, yaw, pitch, aspect) {
  const [L, W, H] = size
  const r = Math.hypot(L, W, H) / 2 || 1
  const [cy, sy, cp, sp] = [Math.cos(yaw), Math.sin(yaw), Math.cos(pitch), Math.sin(pitch)]
  const rows = [[cy, -sy, 0], [sy * sp, cy * sp, cp], [sy * cp, cy * cp, -sp]]
  const ext = rows.map((v) => (Math.abs(v[0]) * L + Math.abs(v[1]) * W + Math.abs(v[2]) * H) / 2) // 外形投影後的半寬、半高
  const s = 0.82 / Math.max(ext[0] / aspect, ext[1], r * 0.3)
  const k = [s / aspect, s, 0.25 / r]
  const m = new Float32Array(16)
  rows.forEach((v, i) => {
    v.forEach((x, j) => { m[j * 4 + i] = x * k[i] })
    m[12 + i] = -(v[0] * L + v[1] * W + v[2] * H) / 2 * k[i]
  })
  m[15] = 1
  return m
}

/** 把一點投到畫面百分比 [left, top]。 */
export function project(m, [x, y, z]) {
  const at = (i) => m[i] * x + m[4 + i] * y + m[8 + i] * z + m[12 + i]
  return [(at(0) + 1) * 50, (1 - at(1)) * 50]
}

// ---- 圖紙 ----
// 返回 { w, h, shapes: [{t: line|rect|circle, …SVG 屬性}], texts: [{x, y, s, a: 對齊, r: 是否豎排}] }；由模板渲染，不拼 HTML 字符串（安全測試不允許）

const INK = '#dcecff', DIM = '#ffd166'
const ln = (x1, y1, x2, y2) => ({ t: 'line', x1, y1, x2, y2, stroke: DIM, 'stroke-width': 1 })
const tx = (x, y, s, a = 'm', r = false) => ({ t: 'text', x, y, s: String(s), a, r })
const bx = (x, y, width, height, fill) => ({ t: 'rect', x, y, width, height, fill, stroke: INK, 'stroke-width': 1.2 })
const sheet = (w, h, all) => ({ w, h, shapes: all.filter((q) => q.t !== 'text'), texts: all.filter((q) => q.t === 'text') })
/** 水平尺寸線：標註放不下時放到靠外的一側（out＝-1 左、1 右）。 */
function dimH(a, b, y, from, s, out = -1) {
  const small = b - a < 24
  return [ln(a, from, a, y), ln(b, from, b, y), ln(a, y, b, y), ln(a - 3, y + 3, a + 3, y - 3), ln(b - 3, y + 3, b + 3, y - 3),
    small ? (out < 0 ? tx(a - 5, y, s, 'e') : tx(b + 5, y, s, 's')) : tx((a + b) / 2, y - 8, s)]
}
/** 垂直尺寸線：a 在上、b 在下；out＝-1 上、1 下。 */
function dimV(a, b, x, from, s, out = 1) {
  const small = b - a < 24
  return [ln(from, a, x, a), ln(from, b, x, b), ln(x, a, x, b), ln(x - 3, a + 3, x + 3, a - 3), ln(x - 3, b + 3, x + 3, b - 3),
    small ? tx(x, out > 0 ? b + 9 : a - 10, s) : tx(x - 8, (a + b) / 2, s, 'm', true)]
}

/** 電路板俯視圖（上方為後面）。 */
export function drawTop(data) {
  const b = data.board
  const [M, V, w] = [52, 62, 236] // 左右、上下邊距，圖寬
  const k = w / b.L
  const h = b.W * k
  const X = (x) => M + x * k
  const Y = (y) => V + h - y * k
  const [hx, hy] = holes0(b)
  const s = [bx(M, V, w, h, '#17643f')]
  s.push(bx(X(b.L / 2 - 6), Y(b.W / 2 + 5), 12 * k, 10 * k, '#2b3442'))
  for (const x of [hx, hx + b.dx]) for (const y of [hy, hy + b.dy]) s.push({ t: 'circle', cx: X(x), cy: Y(y), r: (b.hole / 2) * k, fill: '#0f2f57', stroke: INK, 'stroke-width': 1.2 })
  for (const p of data.ports) { const [x0, y0, x1, y1] = portRect(b, p); s.push(bx(X(x0), Y(y1), (x1 - x0) * k, (y1 - y0) * k, '#8f9bab')) }
  s.push(...dimH(X(0), X(b.L), V - 42, V, b.L), ...dimV(Y(b.W), Y(0), M + w + 46, M + w, b.W))
  // 孔：從標註的那條邊量到最近的孔，再標孔距
  const [far, back] = [b.mx.from === 'right', b.my.from === 'back']
  const [yl, xl] = [V + h + 30, M - 18]
  s.push(...(far ? dimH(X(hx + b.dx), X(b.L), yl, Y(hy), b.mx.v, 1) : dimH(X(0), X(hx), yl, Y(hy), b.mx.v, -1)))
  s.push(...dimH(X(hx), X(hx + b.dx), yl, Y(hy), b.dx))
  s.push(...(back ? dimV(Y(b.W), Y(hy + b.dy), xl, X(hx), b.my.v, -1) : dimV(Y(hy), Y(0), xl, X(hx), b.my.v, 1)))
  s.push(...dimV(Y(hy + b.dy), Y(hy), xl, X(hx), b.dy))
  for (const p of data.ports) {
    const c = near(p.from, p.v, along(p.f) ? b.L : b.W)
    if (along(p.f)) {
      const [y, e] = p.f === 'front' ? [V + h + 52, V + h] : [V - 18, V]
      s.push(...(p.from === 'left' ? dimH(X(0), X(c), y, e, p.v) : dimH(X(c), X(b.L), y, e, p.v)))
    } else {
      const [x, e] = p.f === 'left' ? [M - 38, M] : [M + w + 22, M + w]
      s.push(...(p.from === 'front' ? dimV(Y(c), Y(0), x, e, p.v) : dimV(Y(b.W), Y(c), x, e, p.v)))
    }
  }
  return sheet(340, Math.round(h + 2 * V), s)
}

/** 電路板側視圖：元件高、板厚、焊腳長。 */
export function drawSide(data) {
  const b = data.board
  const k = 5
  const top = 14 + b.tall * k
  const bot = top + b.T * k
  const s = [bx(60, top, 200, b.T * k, '#17643f'), bx(150, 14, 50, b.tall * k, '#2b3442')]
  for (const x of [158, 175, 192]) s.push(bx(x - 2, bot, 4, b.pin * k, '#8f9bab'))
  s.push(...dimV(14, top, 226, 200, b.tall), ...dimV(bot, bot + b.pin * k, 130, 156, b.pin))
  s.push(ln(260, top, 284, top), ln(260, bot, 284, bot), tx(306, (top + bot) / 2, `厚 ${b.T}`))
  data.ports.forEach((p, i) => { const x = 66 + i * 34; s.push(bx(x, top - p.h * k, 28, p.h * k, '#8f9bab'), tx(x + 14, top - p.h * k - 9, p.h)) })
  return sheet(340, bot + b.pin * k + 22, s)
}
