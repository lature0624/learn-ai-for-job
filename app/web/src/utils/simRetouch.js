// 用途：M17-12b AI 初稿修圖模擬器（A1-2）前端純函數（2026-12-14）：框選換算、圖片地址、標誌外框、提醒。不依賴 Vue，便於 node:test。
// 圖片地址和外框算法與後端 sim_retouch.py 一致。

const clamp = (v, a, b) => Math.min(b, Math.max(a, v))

/** 兩個點（0～1）→ 框（千分比整數，左上右下）。 */
export function toBox(p, q) {
  const f = (v) => Math.round(clamp(v, 0, 1) * 1000)
  return [f(Math.min(p.x, q.x)), f(Math.min(p.y, q.y)), f(Math.max(p.x, q.x)), f(Math.max(p.y, q.y))]
}

/** 框能不能用：'' 可用、'small' 太小（當作點一下）、'big' 超過一次能改的面積。 */
export function boxState(b, max) {
  const w = b[2] - b[0], h = b[3] - b[1]
  return w < 15 || h < 15 ? 'small' : w * h > max * 1e6 ? 'big' : ''
}

/** 作答 → 圖片地址的參數。 */
export const query = (a) => `?o=${a.ops.map((o) => [o.tool[0], ...o.box].join('.')).join('~')}&t=${a.temp}&e=${a.expo}`

/** 框 → 定位樣式。 */
export const rectStyle = (b) => ({ left: `${b[0] / 10}%`, top: `${b[1] / 10}%`, width: `${(b[2] - b[0]) / 10}%`, height: `${(b[3] - b[1]) / 10}%` })

/** 已改面積佔畫面的百分比（重疊只算一次）。 */
export function spent(ops) {
  const xs = [...new Set(ops.flatMap((o) => [o.box[0], o.box[2]]))].sort((a, b) => a - b)
  let sum = 0
  for (let i = 0; i + 1 < xs.length; i++) {
    const seg = ops.filter((o) => o.box[0] <= xs[i] && o.box[2] >= xs[i + 1]).map((o) => [o.box[1], o.box[3]]).sort((a, b) => a[0] - b[0])
    let end = -1, len = 0
    for (const [a, b] of seg) { if (b > end) { len += b - Math.max(a, end); end = b } }
    sum += len * (xs[i + 1] - xs[i])
  }
  return sum / 1e4
}

/** 標誌或標識的外框（單位：畫面寬的百分比）。 */
export const elSize = (el, k, s) => [el[k][0] * s, el[k][1] * s]
export const TALL = 400 / 3

/** 拖動後的位置：留在畫面內，取到 0.1。 */
export function moveTo(el, k, e, x, y) {
  const [w, h] = elSize(el, k, e.s), r = (v) => Math.round(v * 10) / 10
  e.x = r(clamp(x, 0, Math.max(0, 100 - w)))
  e.y = r(clamp(y, 0, TALL - h))
}

/** 重打的文字：空格處換行；字號按框的寬高取小的。w、h 為框的像素。 */
export function copyStyle(text, w, h) {
  const rows = text.split(' '), n = Math.max(...rows.map((r) => r.length))
  return { rows, size: Math.max(6, Math.min((w * 0.9) / n, (h * 0.86) / (rows.length * 1.15))) }
}

/** 交卷前還沒做完的提醒。 */
export function retouchMissing(a, d) {
  if (!a.ops.length) return '还没有修任何瑕疵。'
  if (!d || d.level === 1) return ''
  const no = [], same = (k) => a[k].x === d.init[k].x && a[k].y === d.init[k].y
  if (!a.temp && !a.expo) no.push('贴上去的部分还没调颜色')
  if (same('logo')) no.push('品牌标志还没放好')
  if (same('tag')) no.push('“AI 生成”标识还没放好')
  return no.length ? `${no.join('；')}。` : ''
}
