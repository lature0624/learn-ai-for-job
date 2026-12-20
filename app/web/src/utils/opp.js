// 機會頁的純數據處理（2026-11-30 M1-4）：市場名簡繁對照、金額與比例格式、把 /api/opp/* 返回轉成頁面要顯示的結構。
// 不依賴 uni／Vue，便於 node:test 單測。口徑跟後端 pathpilot/opportunity.py 一致：樣本不足由後端判斷（enough／shown）。

/** 後端市場名（繁體）→ 用戶端顯示名（簡體）。未列出的原樣顯示。 */
export const MARKET_LABEL = {
  中國內地: '中国内地', 香港: '香港', 日本: '日本', 美國: '美国', 加拿大: '加拿大',
  法國: '法国', 英國: '英国', 新加坡: '新加坡', 澳大利亞: '澳大利亚', 德國: '德国',
}

/** 默認市場（本期只服務中國用戶，先看內地）。 */
export const DEFAULT_MARKET = '中國內地'

/** 四個級別（與後端 opportunity.LEVELS 一致）。 */
export const LEVELS = ['入门', '中级', '资深', '管理']

/** 市場顯示名。 */
export function marketLabel(m) {
  return MARKET_LABEL[m] || m
}

/** 月薪：12500 → ¥12,500；null → null。 */
export function yuan(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return null
  return '¥' + Math.round(Number(v)).toLocaleString('en-US')
}

/** 比例：0.3241 → 32%。 */
export function pct(v) {
  if (v === null || v === undefined) return '—'
  return Math.round(Number(v) * 100) + '%'
}

/** 年資：1.0 → 约 1 年；2.5 → 约 2.5 年；null → ''。 */
export function yearsText(y) {
  if (y === null || y === undefined) return ''
  const n = Number(y)
  return '约 ' + (Number.isInteger(n) ? n : n.toFixed(1)) + ' 年'
}

/** 日期：取 ISO 時間的日期部分。 */
export function dateOnly(s) {
  return s ? String(s).slice(0, 10) : ''
}

/** 樣本門檻（與後端 opportunity.MIN_CELL 一致）：低於此數的市場標籤置灰。 */
export const MIN_CELL = 5

/** 路線（M11-1，2026-12-06 加 C）：id、名稱、文案中的崗位稱呼。 */
export const ROUTES = [
  { id: 'A', name: 'AI 视觉设计', family: '设计' },
  { id: 'B', name: 'AI 视频内容', family: '视频' },
  { id: 'C', name: 'AI 硬件与端侧', family: '硬件' },
  { id: 'D', name: 'AI 应用与自动化', family: '软件与 AI 应用' }, // 2026-12-14 M17-3b
  { id: 'E', name: '算力与机房运维', family: '机房运维' }, // 2026-12-19 M17-8
  { id: 'F', name: 'AI 协同数据分析', family: '数据分析' }, // 2026-12-19 M17-9
  { id: 'G', name: 'AI 协同 UI/UX', family: 'UI/UX 设计' }, // 2026-12-20 M17-11
]

/** 市場列表：按該路線樣本數從多到少，內地固定第一；M11-1 起採集的市場全部顯示，樣本 < 5 的 dim=true（置灰）。 */
export function marketChips(meta, route) {
  if (!meta || !meta.markets) return []
  return meta.markets
    .map((m) => {
      const n = (m.counts && m.counts[route]) || 0
      return { name: m.name, label: marketLabel(m.name), n, dim: n < MIN_CELL }
    })
    .sort((a, b) => (a.name === DEFAULT_MARKET ? -1 : b.name === DEFAULT_MARKET ? 1 : b.n - a.n))
}

/** 後端說明文字（繁體）轉簡體：只覆蓋 fx_note／premium note 用到的字，未列出的字原樣保留。 */
const T2S = { 匯: '汇', 為: '为', 參: '参', 於: '于', 對: '对', 兩: '两', 邊: '边', 樣: '样', 資: '资', 學: '学', 會: '会', 後: '后', 價: '价', 數: '数', 據: '据' }
export function toSimp(s) {
  return s ? String(s).replace(/[匯為參於對兩邊樣資學會後價數據]/g, (c) => T2S[c]) : ''
}

/** 組 API 查詢串（值做 URL 編碼，空值略過）。 */
export function qs(params) {
  return Object.entries(params)
    .filter(([, v]) => v !== undefined && v !== null && v !== '')
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`)
    .join('&')
}
