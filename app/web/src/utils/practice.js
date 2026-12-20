// 用途：M13-2f 練習入口純函數（2026-12-11）：練習頁鏈接、選項切換（單選／判斷替換、多選增刪）、
//       提交前檢查、判分結果視圖。練習題本地判分，不計入驗證、勳章、總榜和每週次數。

/** 練習頁地址。 */
export function practiceUrl(code, qid) {
  const q = qid ? `&qid=${qid}` : ''
  return `/pages/practice/index?code=${encodeURIComponent(code)}${q}`
}

/** 題幹顯示：濾掉題庫裡寫的「（练习题，不计入验证）」一類說明（M18-5，2026-12-20；不改題庫）。 */
export const stemText = (s) => String(s || '').replace(/（[^（）]*不计入[^（）]*）/g, '')

/** 題型中文名。 */
export const TYPE_NAME = { single: '单选', multi: '多选', tf: '判断' }

/** 點選一個選項後的新作答：單選／判斷替換，多選增刪並排序。 */
export function toggle(type, cur, idx) {
  const c = Array.isArray(cur) ? cur : []
  if (type !== 'multi') return [idx]
  return c.includes(idx) ? c.filter((x) => x !== idx) : [...c, idx].sort((a, b) => a - b)
}

/** M16-3 選項就是圖片（選項依次為「图 1、图 2…」且與圖片一一對應）→ 可以直接點圖作答。 */
export function imgIsOption(it) {
  const imgs = (it && it.images) || []
  return imgs.length > 1 && imgs.length === it.options.length && it.options.every((o, i) => o.replace(/\s/g, '') === `图${imgs[i].label}`)
}

/** 圖片標籤：編號加「图」字，其餘（如「实物」）原樣顯示。 */
export const imgLabel = (l) => (/^\d$/.test(l) ? `图 ${l}` : l)

/** 空作答（每小題一個空列表）。 */
export function emptyAnswers(n) {
  return Array.from({ length: n }, () => [])
}

/** 未作答的小題號（從 1 開始）。 */
export function unanswered(answers) {
  return answers.map((a, i) => (a && a.length ? 0 : i + 1)).filter(Boolean)
}

const LETTERS = 'ABCDEF'
/** 序號列表轉字母（如 [0,2] → "A、C"；空 → "未作答"）。 */
export function letters(list) {
  return list && list.length ? list.map((i) => LETTERS[i] || '?').join('、') : '未作答'
}

/** 判分結果視圖：總分一行、逐題標記。 */
export function resultView(r) {
  if (!r) return null
  const pct = r.total ? Math.round((r.right / r.total) * 100) : 0
  return {
    summary: `答对 ${r.right} / ${r.total} 题（${pct}%）`,
    items: (r.items || []).map((x) => ({
      correct: x.correct,
      mark: x.correct ? '✓ 正确' : '✗ 错误',
      mine: `你的答案：${letters(x.mine)}`,
      answer: `正确答案：${letters(x.answer)}`,
      explain: x.explain || ''
    }))
  }
}
