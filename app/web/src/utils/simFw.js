// 用途：M17-12b 固件調試模擬器純函數（2026-12-13）：虛擬控制板的逐毫秒運行（消抖、長按、狀態表、低電量、無人操作）、代碼預覽、波形路徑。
//       消抖算法與後端 sim_fw.events 一致；判分在後端，這裡不判對錯。

export const FLOAT = 130 // 引腳懸空時電平亂跳的間隔（毫秒），與後端一致
export const EVENT_NAME = { short: '短按', long: '长按', idle: '没人按' }
export const PULL_NAME = { none: '不接', up: '上拉', down: '下拉' }

/** 引腳此刻讀到的電平；on＝按鍵觸點是否接通。 */
export function pinLevel(wire, pull, on, t) {
  if (on) return wire === 'gnd' ? 0 : 1
  return pull === 'up' ? 1 : pull === 'down' ? 0 : Math.floor(t / FLOAT) % 2
}

/** 新的運行狀態。 */
export const boot = () => ({ t: 0, stable: false, n: 0, held: 0, fired: false, state: 0, quiet: 0, raw: 0 })

/** 電池電壓 → ADC 讀數。 */
export const adcOf = (bat, v) => Math.min(bat.max, Math.round((v * bat.r2) / (bat.r1 + bat.r2) / bat.vref * bat.max))

/** 跑 1 毫秒；返回這一毫秒發生的事件（short／long／idle／low）或空串。 */
export function tick(c, data, ans, on, volt = 4) {
  const v = pinLevel(data.wire, ans.pull, on, c.t)
  c.t += 1
  c.raw = v
  const p = v === ans.act
  const has = (e) => data.events.includes(e)
  let ev = ''
  c.n = p !== c.stable ? c.n + 1 : 0
  if (c.n && c.n >= ans.deb) {
    c.stable = p
    c.n = 0
    if (p) { c.held = 0; c.fired = false } else if (!c.fired) ev = 'short'
  } else if (c.stable) c.held += 1
  if (c.stable && !c.fired && has('long') && c.held >= ans.long) { c.fired = true; ev = 'long' }
  c.quiet = c.stable || ev ? 0 : c.quiet + 1
  if (!ev && has('idle') && c.quiet >= data.idle * 1000) { c.quiet = 0; ev = 'idle' }
  if (data.bat && adcOf(data.bat, volt) < ans.adc) { // 低電量：強制關燈，不響應操作
    const was = c.state
    c.state = 0
    return was ? 'low' : ''
  }
  if (ev) c.state = ans.table[c.state][data.events.indexOf(ev)]
  return ev
}

/** 按下、鬆開時觸點的抖動：[是否接通, 毫秒]；最長一段由示波器那次按壓得出。 */
export function bounceOf(data, down) {
  const b = data.cap[3][1]
  return down ? [[1, b], [0, b]] : [[0, b], [1, b]]
}

/** 鬆手時還差多少毫秒才到最短的一次按壓；solid＝抖動過後已按住的毫秒。 */
export const holdLack = (data, solid) => Math.max(0, data.cap[5][1] - solid)

/** 燈此刻的亮度 0–1：按比較值和燈的接法換算。 */
export function brightness(data, ans, state) {
  if (!state) return 0
  if (!data.led) return 1
  const d = Math.min(1, Math.max(0, (Number(ans.cmp[state - 1]) || 0) / data.led.top))
  return data.led.low ? 1 - d : d
}

/** 示波器波形的 SVG 路徑（寬 w、高 h，留 4 邊距）；segs＝[是否接通, 毫秒]。 */
export function scopePath(segs, wire, w, h) {
  const total = segs.reduce((n, s) => n + s[1], 0)
  const y = (on) => ((wire === 'gnd' ? !on : on) ? 4 : h - 4)
  let x = 0
  let d = ''
  for (const [on, ms] of segs) {
    d += `${d ? 'L' : 'M'}${x.toFixed(1)} ${y(on)}`
    x += (ms / total) * w
    d += `L${x.toFixed(1)} ${y(on)}`
  }
  return d
}

/** 當前設置對應的程序片段（只作展示）。 */
export function codeOf(data, ans) {
  const out = [`pinMode(KEY, ${{ none: 'INPUT', up: 'INPUT_PULLUP', down: 'INPUT_PULLDOWN' }[ans.pull]});`,
    `#define PRESSED      ${ans.act ? 'HIGH' : 'LOW'}`, `#define DEBOUNCE_MS  ${ans.deb}`]
  if (data.led) out.push(`#define LONG_MS      ${ans.long}`, `#define PWM_LOW      ${ans.cmp[0]}`, `#define PWM_HIGH     ${ans.cmp[1]}`)
  if (data.bat) out.push(`#define BAT_CUT      ${ans.adc}`)
  out.push(`next[${data.states.length}][${data.events.length}] = {${ans.table.map((r) => `{${r.join(',')}}`).join(', ')}};`)
  return out.join('\n')
}
