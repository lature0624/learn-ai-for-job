// 用途：M17-12b 電機調參模擬器純函數（C1-4，2026-12-14）：關節運行（必須和後端 sim_motor.run／measure 逐步一致）、點動、急停演示、曲線路徑、交卷提醒。
//       判分在後端，這裡只供試運行和顯示讀數，不判對錯。

const DT = 1 / 400
const TC = 2 * DT
const TAU = 0.012
const HOLD = 800
const TAIL = 500
const ILIM = 70
const IZONE = 10
const PUSH = [2 * HOLD + 680, 40]
const BAND = 1
export const HOLD_SEC = HOLD * DT

/** 設置齊全才跑得起來：計數和方向都要有。 */
export const ready = (c) => c.count > 0 && !!c.dir
/** 第 1 關編碼器、方向、上限是配好的。 */
export const cfgOf = (data, ans) => (data.fixed ? { ...ans, ...data.fixed } : ans)

function span(data, c) {
  const s = (data.soft || []).find((x) => x.id === c.soft)
  return s ? [s.lo, s.hi] : data.stops
}

/** 跑一遍三個角度：th 每步真實角度、read 程序讀到的角度、u 每次控制的輸出（%）、hit 撞到擋塊的步（-1＝沒撞）。 */
export function run(data, c, load) {
  const p = data.phys
  const [lo, hi] = data.stops
  const [slo, shi] = span(data, c)
  const g = p.g[load], j = p.j[load], f = p.fc / j, kp = c.kp * p.gain, ki = c.ki * p.gain, kd = c.kd * p.gain
  let th = 0, w = 0, ua = 0, integ = 0, last = 0, df = 0, u = 0, hit = -1
  const ths = [], us = [], read = []
  const n = 3 * HOLD + (data.back ? TAIL : 0)
  for (let k = 0; k < n; k++) {
    if (hit < 0) {
      if (k % 2 === 0) {
        const m = Math.floor(th / 360 * p.cpr + 0.5) * p.wire * c.dir / c.count * 360
        const e = Math.min(shi, Math.max(slo, data.targets[Math.min(2, Math.floor(k / HOLD))])) - m
        if (Math.abs(e) < IZONE) integ = Math.max(-ILIM, Math.min(ILIM, integ + ki * e * TC))
        df += 0.4 * ((m - last) / TC - df)
        last = m
        u = Math.max(-c.lim, Math.min(c.lim, kp * e + integ - kd * df))
      }
      ua += (u - ua) * DT / TAU
      let a = (p.A * ua / 100 - g * Math.cos(th * Math.PI / 180)) / j
      if (data.back && k >= PUSH[0] && k < PUSH[0] + PUSH[1]) a -= p.push / j
      if (Math.abs(w) < 2 && Math.abs(a) < f) w = 0
      else w += (a - p.D * w - (w > 0 || (w === 0 && a > 0) ? f : -f)) * DT
      th += w * DT
      if (th <= lo || th >= hi) { th = Math.min(hi, Math.max(lo, th)); hit = k; u = 0 }
    }
    if (k % 2 === 0) { us.push(u); read.push(last) }
    ths.push(th)
  }
  return { th: ths, u: us, read, hit }
}

/** 量一次運行的結果（三個角度裡最差的），和後端同一套量法；沒穩住為 null。 */
export function measure(data, r) {
  const out = { over: 0, settle: 0, err: 0, jit: 0, back: null }
  const lastBad = (s, g) => { for (let k = s.length - 1; k >= 0; k--) if (Math.abs(s[k] - g) > BAND) return k + 1; return 0 }
  let prev = 0
  data.targets.forEach((g, i) => {
    const end = data.back && i === 2 ? PUSH[0] : (i + 1) * HOLD
    const s = r.th.slice(i * HOLD, end), d = g > prev ? 1 : -1
    for (const x of s) out.over = Math.max(out.over, (x - g) * d)
    const bad = lastBad(s, g)
    out.settle = out.settle === null || bad > s.length - 80 ? null : Math.max(out.settle, bad * DT)
    out.err = Math.max(out.err, Math.abs(s.slice(-160).reduce((n, x) => n + x, 0) / 160 - g))
    const q = r.u.slice(end / 2 - 80, end / 2)
    out.jit = Math.max(out.jit, Math.max(...q) - Math.min(...q))
    prev = g
  })
  if (data.back) {
    const s = r.th.slice(PUSH[0]), bad = lastBad(s, data.targets[2])
    out.back = bad > s.length - 40 ? null : bad * DT
  }
  return out
}

/** 每隔 n 個取一個點。 */
export const thin = (list, n) => list.filter((_, i) => i % n === 0)
export const PUSH_SEC = PUSH[0] * DT
export const totalSec = (data) => (3 * HOLD + (data.back ? TAIL : 0)) * DT

/** 點動：空載給 25% 輸出 0.35 秒；返回每步角度和最後的編碼器原始計數。 */
export function jog(data) {
  const p = data.phys
  let th = 0, w = 0, ua = 0
  const ths = []
  for (let k = 0; k < 140; k++) {
    ua += (25 - ua) * DT / TAU
    const a = p.A * ua / 100 - p.g[0] * Math.cos(th * Math.PI / 180)
    if (Math.abs(w) < 2 && Math.abs(a) < p.fc) w = 0
    else w += (a - p.D * w - (w > 0 || a > 0 ? p.fc : -p.fc)) * DT
    th += w * DT
    ths.push(th)
  }
  return { th: ths, deg: th, count: Math.floor(th / 360 * p.cpr + 0.5) * p.wire }
}

/** 急停演示：手臂停在 60° 時按下急停；返回 { th 每步角度, live 電機是否還通電 }。 */
export function estop(data, act) {
  const p = data.phys, lo = data.stops[0]
  let th = 60, w = 0
  const ths = []
  for (let k = 0; k < 480; k++) {
    if (act === 'cut' && th > lo) {
      w += (-p.g[0] * Math.cos(th * Math.PI / 180) - p.D * 0.15 * w + p.fc * 0.3) * DT
      th = Math.max(lo, th + w * DT)
    } else if (act === 'reverse' && k < 100) th = 60 - 30 * (1 - Math.cos(k / 100 * Math.PI)) / 2
    ths.push(th)
  }
  return { th: ths, live: act === 'hold' || act === 'reverse' }
}

/** 數列 → SVG 路徑；v0、v1 為縱軸下、上限，total 為整條橫軸的點數。 */
export function pathOf(pts, v0, v1, total, w, h) {
  const y = (v) => ((v1 - Math.min(v1, Math.max(v0, v))) / (v1 - v0)) * h
  return pts.map((v, i) => `${i ? 'L' : 'M'}${((i / (total - 1)) * w).toFixed(1)} ${y(v).toFixed(1)}`).join('')
}

/** 加減一步，夾在範圍內並消掉小數誤差。 */
export const stepVal = (v, d, [lo, hi]) => Math.round(Math.min(hi, Math.max(lo, v + d)) * 100) / 100

/** 讀數顯示。 */
export const show = (v, unit, n = 1) => (v === null ? '没稳住' : `${v.toFixed(n)}${unit}`)

/** 交卷前還沒做完的提醒。 */
export function motorMissing(ans, data) {
  if (data.edit.includes('enc')) {
    if (!(ans.count > 0)) return '编码器的每圈计数还没填。'
    if (!ans.dir) return '编码器方向还没选。'
  }
  if (ans.kp === data.init.kp && ans.ki === data.init.ki && ans.kd === data.init.kd) return 'P、I、D 还没有调过。'
  if (data.edit.includes('safe') && (!ans.soft || ans.wd < 0 || !ans.stop)) return '安全设置还没选完。'
  return ''
}
