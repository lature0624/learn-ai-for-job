// 用途：M17-8 機櫃布線模擬器純函數（E0-2，2026-12-14）：端口清單、線長估算、標籤文字、機櫃圖和線的走向、完成情況。鏈路通不通由服務端算，這裡不重複實現。

export const COLORS = { cat6: '#b8c2d3', om4: '#3fd6d0', os2: '#ffd84a', tel: '#ffffff', '': '#ff9f5a' }
export const WIRE_BG = { wo: ['#fff', '#f08a24'], o: ['#f08a24', '#f08a24'], wg: ['#fff', '#2f9e53'], b: ['#2f6fe0', '#2f6fe0'], wb: ['#fff', '#2f6fe0'], g: ['#2f9e53', '#2f9e53'], wn: ['#fff', '#8a5a33'], n: ['#8a5a33', '#8a5a33'] }
export const isPower = (x) => x === 'p1' || x === 'p2'
export const isFiber = (x) => x === 'n1' || x === 'n2'

/** 端口代碼 → [設備代碼, 口號]。 */
export const split = (to) => [to.slice(0, -1), Number(to.slice(-1))]
/** 這條線可以接的設備：電源線只能插插座，數據線只能接交換機和配線架。 */
export const devsFor = (data, x) => data.devs.filter((d) => isPower(x) === (d[2] === 0))
/** 一台設備的端口：busy＝已有線，taken＝被自己別的線佔了。 */
export function portsOf(data, ans, x, dev) {
  const mine = Object.entries(ans.links).filter(([k, y]) => k !== x && y.to).map(([, y]) => y.to)
  return Array.from({ length: dev[3] }, (_, i) => `${dev[0]}${i + 1}`).map((id, i) => ({ id, n: i + 1, busy: data.used.includes(id), taken: mine.includes(id) }))
}

/** 現在選的機櫃。 */
export const rackOf = (data, ans) => data.racks.find((r) => r.id === ans.rack) || null
/** 選的 U 位能不能放下（只看有沒有空位，其餘由自己判斷）。 */
export function roomy(data, ans) {
  const r = rackOf(data, ans)
  if (!r || ans.u + data.new.h > 20) return false
  return r.blocks.every((b) => b.u + b.h <= ans.u || b.u >= ans.u + data.new.h)
}
/** 連續空位：["U3–U5（3U）"]。 */
export function gaps(rack) {
  const out = []
  let from = 0
  for (let u = 1; u <= 20; u++) {
    const full = u === 20 || rack.blocks.some((b) => u >= b.u && u < b.u + b.h)
    if (!full && !from) from = u
    if (full && from) { out.push(u - 1 > from ? `U${from}–U${u - 1}（${u - from}U）` : `U${from}（1U）`); from = 0 }
  }
  return out
}

/** 走線長度（米，未含餘量）；高手關不顯示。 */
export function needLen(data, ans, x) {
  const to = ans.links[x].to
  if (!to || isPower(x)) return 0
  const d = data.devs.find((k) => k[0] === split(to)[0])
  return 1 + Math.abs(d[2] - ans.u) * 0.045
}

/** 標籤兩端各寫什麼：[服務器端, 對端]。 */
export function labelText(data, ans, x, kind) {
  const to = ans.links[x].to
  if (!to || !kind) return ['', '']
  const [dev, n] = split(to)
  const port = data.new.ports.find((p) => p[0] === x)[1]
  const a = `${ans.rack}-U${kind === 'top' ? ans.u + data.new.h - 1 : ans.u}-${port}`
  const b = `${ans.rack}-U${data.devs.find((k) => k[0] === dev)[2]}-${n}口`
  return [`${a} → ${b}`, kind === 'one' ? '没有标签' : kind === 'same' ? `${a} → ${b}` : `${b} → ${a}`]
}

/** 一條線還差什麼沒選；都選了返回空。 */
export function lack(x, y) {
  if (!y.to) return '未接'
  if (isPower(x)) return y.path ? '' : '未选走线'
  if (isFiber(x) && !y.mod) return '未装模块'
  return !y.cable ? '未选线' : !y.len ? '未选线长' : !y.path ? '未选走线' : !y.label ? '未贴标签' : ''
}

const ROW = 14
/** 機櫃圖裡某一 U 的頂邊（像素）。 */
export const uTop = (u, h = 1) => (24 - (u + h - 1)) * ROW
/** 機櫃圖裡的線：從服務器出來，沿所選理線槽（或橫在機器背後）到對端。 */
export function wires(data, ans) {
  if (!roomy(data, ans)) return []
  const from = uTop(ans.u, data.new.h) + (data.new.h * ROW) / 2
  return Object.entries(ans.links).filter(([, y]) => y.to).map(([x, y], i) => {
    const [dev, n] = split(y.to)
    const d = data.devs.find((k) => k[0] === dev)
    const x0 = isPower(x) ? 40 + i * 8 : 130 + i * 10
    const y0 = from - 4 + i * 2
    const side = y.path === 'R' ? 204 + i * 3 : y.path === 'L' ? 22 - i * 3 : 0
    const [x1, y1] = d[2] ? [52 + n * 14, uTop(d[2]) + ROW / 2] : [dev === 'A' ? 5 : 13, 60 + n * 34]
    return { id: x, color: isPower(x) || (data.hard && y.cable) ? '#8fa0bd' : COLORS[y.cable], d: side ? `M${x0} ${y0} H${side} V${y1} H${x1}` : `M${x0} ${y0} L${x1} ${y1}` }
  })
}

/** 交卷前提醒：第一件還沒做的事。 */
export function rackMissing(ans, data) {
  if (!ans.rack) return '还没有选机柜。'
  const x = data.new.ports.find((p) => lack(p[0], ans.links[p[0]]))
  if (x) return `${x[1]}：${lack(x[0], ans.links[x[0]])}。`
  if (data.far_wire.length && ans.wire.length < 8) return '水晶头还没有压完。'
  return ans.tie ? '' : '还没有选绑扎方式。'
}
