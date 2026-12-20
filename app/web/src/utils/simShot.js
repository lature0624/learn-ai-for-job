// 用途：M17-12b AI 鏡頭驗收模擬器（B1-4）前端純函數（2026-12-13）：大圖取幀、時間軸換算、標記增改、截取範圍、完成度。不依賴 Vue，便於 node:test。

/** 講評用的大圖規格，與後端 sim_shot.py 的 N、FPS、COLS 一致（有測試核對）。 */
export const SHEET = { frames: 48, fps: 10, cols: 6 }

const clamp = (v, a, b) => Math.min(b, Math.max(a, v))

/** 第 t 幀 → 背景圖樣式（大圖每行 cols 幀）。 */
export function frameStyle(src, d, t) {
  const rows = Math.ceil(d.frames / d.cols), c = t % d.cols, r = Math.floor(t / d.cols)
  const pct = (i, n) => `${n > 1 ? Math.round(i / (n - 1) * 1e5) / 1e3 : 0}%`
  return { backgroundImage: `url(${src})`, backgroundSize: `${d.cols * 100}% ${rows * 100}%`, backgroundPosition: `${pct(c, d.cols)} ${pct(r, rows)}` }
}

/** 時間軸上的橫坐標 → 幀號。 */
export const frameAt = (x, r, n) => clamp(Math.floor((x - r.left) / r.width * n), 0, n - 1)

/** 幀區間 [a, b)（不含 b）→ 時間軸上的位置。 */
export const span = (a, b, n) => ({ left: `${a / n * 100}%`, width: `${Math.max(0, b - a) / n * 100}%` })

/** 秒數文字。 */
export const sec = (frames, fps) => (frames / fps).toFixed(1)

/** 在第 t 幀標記：該幀已有標記就改類型，否則新增並按時間排序；已滿返回 false。 */
export function putMark(marks, t, cat, max) {
  const m = marks.find((x) => x.t === t)
  if (m) m.cat = cat
  else if (marks.length >= max) return false
  else { marks.push({ t, cat }); marks.sort((a, b) => a.t - b.t) }
  return true
}

/** 設截取的起點或終點；另一端會被推開，保證起點不晚於終點。 */
export function setEdge(row, edge, t) {
  row[edge] = t
  if (row.in > row.out) row[edge === 'in' ? 'out' : 'in'] = t
  row.use = 'cut'
}

/** 截取長度（幀，含首尾）。 */
export const cutLen = (row) => row.out - row.in + 1

/** 每個鏡頭的狀態：'' 沒有結論。 */
export const shotState = (r) => ({ cut: '截取', redo: '重做' }[r.use] || (r.marks.length ? `${r.marks.length} 处` : ''))

/** 還沒有結論的鏡頭（從 1 起）。 */
export const undecided = (ans) => ans.shots.map((r, i) => (r.use ? 0 : i + 1)).filter(Boolean)
