// 用途：M17-12b 腳本與分鏡模擬器（B0-3，2026-12-14）的純函數：台詞、取景框移動和縮放、景別名稱、說話進度、試播定位。
// 取景框寬高比 9:16，坐標和字數算法與後端 sim_story.py 一致。

export const AR = 9 / 16
const r2 = (v) => Math.round(v * 100) / 100

/** 取景框夾在草圖和大小範圍內。 */
export function clampFrame(c, size, [lo, hi]) {
  c.h = r2(Math.min(hi, Math.max(lo, c.h)))
  c.x = r2(Math.min(size[0] - c.h * AR, Math.max(0, c.x)))
  c.y = r2(Math.min(size[1] - c.h, Math.max(0, c.y)))
  return c
}

/** 縮放：以框中心為準，k<1 推近。 */
export function zoomFrame(c, k, size, range) {
  const h = Math.min(range[1], Math.max(range[0], c.h * k))
  c.x += ((c.h - h) * AR) / 2
  c.y += (c.h - h) / 2
  c.h = h
  return clampFrame(c, size, range)
}

/** 換畫面：取景框回到正中、最大。 */
export function resetFrame(c, size, range) {
  Object.assign(c, { h: range[1], x: (size[0] - range[1] * AR) / 2, y: 0 })
  return clampFrame(c, size, range)
}

/** 景別：框高相對一個人站直的高度。 */
export function shotName(h, ph) {
  const k = h / ph
  return k >= 2.2 ? '远景' : k >= 1.1 ? '全景' : k >= 0.55 ? '中景' : k >= 0.3 ? '近景' : '特写'
}

const han = (ch) => ch >= '一' && ch <= '鿿'
export const charCount = (text) => [...text].filter(han).length
export const needSec = (text, rate) => charCount(text) / rate

/** 說了 t 秒時已說出的文字。 */
export function spoken(text, rate, t) {
  let left = Math.floor(rate * t + 1e-6), out = ''
  for (const ch of text) {
    if (han(ch) && left-- <= 0) break
    out += ch
  }
  return out
}

/** 六格台詞；還沒選的為空串。 */
export function linesOf(d, a) {
  const tx = (k, id) => (d[k].find((x) => x.id === id) || { text: '' }).text
  return [tx('hooks', a.hook), d.reveal, ...[0, 1, 2].map((i) => tx('points', a.points[i])), tx('ctas', a.cta)]
}

/** 六格分鏡；入門關的畫面和秒數已配好，按所選台詞帶出。 */
export function cellsOf(d, a) {
  if (!d.auto) return a.cells
  const none = d.init.cells[0]
  return [a.hook ? d.auto.hook : none, d.auto.show, ...[0, 1, 2].map((i) => d.auto[a.points[i]] || none), a.cta ? d.auto.cta : none]
}

export const totalOf = (cells) => cells.reduce((n, c) => n + c.sec, 0)

/** 試播到第 t 秒：第幾格、這格過了幾秒；播完返回 null。 */
export function cellAt(cells, t) {
  let s = 0
  for (let i = 0; i < cells.length; i++) {
    if (t < s + cells[i].sec) return { i, t: t - s }
    s += cells[i].sec
  }
  return null
}

/** 交卷前還沒做完的提醒。 */
export function storyMissing(a, d) {
  const no = [[!a.hook, '开头'], [a.points.length < 3, '三个卖点'], [!a.cta, '结尾']].filter((x) => x[0]).map((x) => x[1])
  const n = d && d.auto ? 0 : a.cells.filter((c) => !c.pic).length
  return (no.length ? `还没有选${no.join('、')}。` : '') + (n ? `还有 ${n} 格没有选画面。` : '')
}
