// 用途：M17-12b AI 固件把關模擬器（C1-1，2026-12-14）純函數：拼代碼、試運行一個用例並整理成曲線和記錄、交卷提醒。解釋器在 miniC.js。
import { TICK, at, run } from './miniC.js'

/** 按選的寫法拼出整段程序。 */
export function program(d, sel) {
  const out = d.lines.slice()
  d.slots.forEach((s, i) => { out[s.line] = s.opts[sel[i]] })
  return out
}
/** 顯示用的每一行：行號、縮進、文字、可換寫法的編號（不可換為 -1）、是否改過。 */
export function codeView(d, sel) {
  const src = program(d, sel), slot = Object.fromEntries(d.slots.map((s, i) => [s.line, i]))
  return src.map((x, i) => { const n = slot[i] ?? -1; return { n: i + 1, pad: x.length - x.trimStart().length, text: x.trim(), slot: n, changed: n >= 0 && sel[n] !== d.slots[n].now } })
}
export const draftOf = (d) => d.slots.map((s) => s.now)
export const changedN = (d, sel) => d.slots.filter((s, i) => s.now !== sel[i]).length

/** 輸入通道的顯示文字；模擬量換算成單位，開關量顯示狀態。 */
export function chanText(ch, v) {
  if (ch.sw) return ch.sw[v]
  const x = v * ch.k + ch.b
  return x < ch.lo - 10 ? `读数 ${ch.pin === 'TEMP' ? `${x}°` : v}` : `${ch.unit === '°' ? x.toFixed(1) : Math.round(x)}${ch.unit}`
}
/** 把每次的電平合併成一段段「開著」的區間 [起秒, 止秒]。 */
export function spans(list, on) {
  const out = []
  list.forEach((v, i) => {
    if (v !== on) return
    const l = out[out.length - 1]
    if (l && l[1] === i) l[1] = i + 1
    else out.push([i, i + 1])
  })
  return out.map(([a, b]) => [a * TICK / 1000, b * TICK / 1000])
}
/** 試運行：現在的代碼和 AI 初稿各跑一遍。 */
export function trial(d, sel, c) {
  const pins = d.outs.map((o) => o.pin)
  const now = run(program(d, sel), c, d.chans, pins)
  const old = changedN(d, sel) ? run(program(d, draftOf(d)), c, d.chans, pins) : null
  return { c, now, old, n: now[pins[0]].length }
}
/** 第 k 次 loop 時的全部狀態：[{name, text, on}]。 */
export function stateAt(d, r, k) {
  const i = Math.min(r.n - 1, Math.max(0, k)), sec = i * TICK / 1000
  return [...d.chans.map((ch) => ({ name: ch.name, text: chanText(ch, at(r.c.in[ch.pin], sec, !!ch.sw)), on: false })),
    ...d.outs.map((o) => { const on = r.now[o.pin][i] === o.on; return { name: o.name, text: o.say[on ? 1 : 0], on } })]
}
/** 串口記錄：輸出一有變化就記一行；太多時只留前 max 行並註明總次數。 */
export function logOf(d, r, max = 12) {
  const out = []
  let total = 0
  for (let k = 0; k < r.n; k++) {
    const ch = d.outs.filter((o) => k === 0 || r.now[o.pin][k] !== r.now[o.pin][k - 1])
    if (!ch.length) continue
    total++
    if (out.length < max) out.push({ t: (k * TICK / 1000).toFixed(1), text: [...stateAt(d, r, k).slice(0, d.chans.length).map((x) => `${x.name} ${x.text}`), ...ch.map((o) => `${o.name}${o.say[r.now[o.pin][k] === o.on ? 1 : 0]}`)].join('，') })
  }
  return { rows: out, more: total - out.length }
}
/** 模擬量曲線的 SVG 路徑（0–320 × 0–h）；超出量程的貼邊。 */
export function curve(ch, pts, sec, h) {
  const y = (v) => { const x = Math.min(ch.hi, Math.max(ch.lo, v * ch.k + ch.b)); return h - ((x - ch.lo) / (ch.hi - ch.lo)) * h }
  const all = pts[pts.length - 1][0] < sec ? [...pts, [sec, pts[pts.length - 1][1]]] : pts
  return all.map((p, i) => `${i ? 'L' : 'M'}${(p[0] / sec * 320).toFixed(1)} ${y(p[1]).toFixed(1)}`).join('')
}
/** 開關量的區間（值為 1 的時段）。 */
export function highs(pts, sec) {
  return pts.map((p, i) => [p[0], i + 1 < pts.length ? pts[i + 1][0] : sec, p[1]]).filter((x) => x[2]).map((x) => [x[0], x[1]])
}
/** 已經連續運行多久的提示。 */
export const uptime = (t0) => (!t0 ? '刚开机' : t0 < 1e6 ? `已运行 ${Math.round(t0 / 60000)} 分钟` : `已运行 ${Math.floor(t0 / 864e5)} 天`)

/** 交卷前提醒。 */
export function aifwMissing(ans, d) {
  if (!changedN(d, ans.sel)) return '代码一行都没有改过。'
  if (d.pick && !ans.tests.length) return '上板用例还没有选。'
  return ''
}
