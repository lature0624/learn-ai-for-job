// 用途：M17-12b 電商主圖模擬器（A0-3，2026-12-14）的純函數：文字和產品外框（與後端 sim_listing.py 同公式）、平台遮擋區、點選命中、拖動和縮放。

export const r2 = (v) => Math.round(v * 100) / 100

/** 文案按行拆開：rows＝2 時在「|」處換行。 */
export function textLines(text, rows) { return rows === 2 ? text.split('|') : [text.replace('|', '')] }

/** 文字外框 { x, y, w, h }：中文 1 字寬，其他 0.6，行高 1.25。 */
export function textBox(text, e) {
  const ls = textLines(text, e.rows)
  const w = Math.max(...ls.map((l) => [...l].reduce((n, c) => n + (c.codePointAt(0) > 255 ? 1 : 0.6), 0)))
  return { x: e.x, y: e.y, w: w * e.size, h: ls.length * 1.25 * e.size }
}

/** 產品外框；s 為最長邊，ar 為寬高比。 */
export function prodBox(ar, p) { return ar >= 1 ? { x: p.x, y: p.y, w: p.s, h: p.s / ar } : { x: p.x, y: p.y, w: p.s * ar, h: p.s } }

/** 平台會蓋住的區域（角標、底部價格條）。 */
export function zonesOf(rule) {
  return { badge: { x: rule.badge === 'l' ? 0 : 74, y: 0, w: 26, h: 12 }, bar: { x: 0, y: 100 - rule.bar, w: 100, h: rule.bar } }
}

/** 候選文案的文字；沒選返回空串。 */
export const lineText = (lines, id) => (lines.find((x) => x.id === id) || { text: '' }).text

/** 畫面上各元素的外框：t2、t1 在上，產品在下；沒選文案的不算。 */
export function boxesOf(d, a) {
  const out = {}
  const m = lineText(d.lines, a.line), s = lineText(d.lines, a.sub)
  if (s) out.t2 = textBox(s, a.t2)
  if (m) out.t1 = textBox(m, a.t1)
  out.prod = prodBox(d.ar, a.prod)
  return out
}

/** 點中了哪個元素：文字優先，四周放寬 2 方便手指點。 */
export function hitAt(boxes, x, y) {
  for (const [k, b] of Object.entries(boxes)) if (x > b.x - 2 && x < b.x + b.w + 2 && y > b.y - 2 && y < b.y + b.h + 2) return k
  return ''
}

/** 移動：至少留 6 在畫面裡，不會拖丟。 */
export function moveTo(e, b, x, y) {
  e.x = r2(Math.min(94, Math.max(6 - b.w, x)))
  e.y = r2(Math.min(94, Math.max(6 - b.h, y)))
}

/** 換文案、字號或排列後，把文字拉回畫面內（放不下時靠左上）。 */
export function keepIn(e, b) {
  e.x = r2(Math.max(0, Math.min(100 - b.w, e.x)))
  e.y = r2(Math.max(0, Math.min(100 - b.h, e.y)))
}

/** 產品縮放：以中心為準。 */
export function scaleProd(ar, p, s, [lo, hi]) {
  const a = prodBox(ar, p)
  p.s = r2(Math.min(hi, Math.max(lo, s)))
  const b = prodBox(ar, p)
  p.x = r2(p.x + (a.w - b.w) / 2)
  p.y = r2(p.y + (a.h - b.h) / 2)
}

/** 詳情頁選屏：再點一次取消，最多 3 屏。返回是否有變化。 */
export function togglePage(page, id) {
  const i = page.indexOf(id)
  if (i >= 0) page.splice(i, 1)
  else if (page.length < 3) page.push(id)
  else return false
  return true
}

/** 交卷前還沒做完的提醒。 */
export function listingMissing(a) {
  const no = [[!a.line, '主卖点'], [!a.sub, '副卖点'], [a.page.length < 3, '详情页前三屏'], [a.out < 0, '导出格式']].filter((x) => x[0]).map((x) => x[1])
  return no.length ? `还没有选${no.join('、')}。` : ''
}
