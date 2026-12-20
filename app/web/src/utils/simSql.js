// 用途：M17-9③ SQL 取數訓練純函數（F0-2，2026-12-19）：點按鈕插入詞語、單元格顯示、交卷提醒。查詢由服務端執行，這裡不解析 SQL。

export const WORDS = ['SELECT', 'FROM', 'WHERE', 'GROUP BY', 'ORDER BY', 'JOIN', 'LEFT JOIN', 'ON', 'AND', 'OR', 'AS', 'IN', 'NOT EXISTS', 'IS NULL', 'IS NOT NULL', 'DISTINCT', 'CASE WHEN', 'THEN', 'ELSE', 'END', 'WITH', 'OVER', 'PARTITION BY']
export const FUNCS = ['COUNT(', 'SUM(', 'COALESCE(', 'ROUND(', 'ROW_NUMBER()']
export const MARKS = ['*', ',', '.', '(', ')', '=', '<>', '>=', '<', '+', '/', "'"]

/** 在 pos 處插入 token，需要時補空格；返回 { text, pos }（pos＝插入後的光標）。 */
export function insertAt(text, pos, token) {
  const at = Math.max(0, Math.min(Number.isFinite(pos) ? pos : text.length, text.length))
  const a = text.slice(0, at)
  const b = text.slice(at)
  const word = /^[A-Za-z_]/.test(token)
  const pre = a && ((word && /[\w)',*]$/.test(a)) || (/^[=<>*+/]/.test(token) && /[\w)']$/.test(a))) ? ' ' : ''
  const post = word && !token.endsWith('(') && /^[\w(']/.test(b) ? ' ' : ''
  return { text: a + pre + token + post + b, pos: at + pre.length + token.length + post.length }
}

/** 單元格文字：空值寫 NULL，和空字符串分開。 */
export const cellText = (v) => (v === null || v === undefined ? 'NULL' : v === '' ? '（空字符串）' : String(v))

/** 交卷前提醒：還沒寫，或初稿一字未改。 */
export function sqlMissing(ans, data) {
  const no = data.tasks.map((_, i) => (ans.sql[i].trim() ? 0 : i + 1)).filter(Boolean)
  if (no.length) return `第 ${no.join('、')} 题还没有写查询。`
  const raw = data.tasks.findIndex((t, i) => t.draft && ans.sql[i].trim() === data.init.sql[i].trim())
  return raw < 0 ? '' : `第 ${raw + 1} 题的初稿还没有改。`
}
