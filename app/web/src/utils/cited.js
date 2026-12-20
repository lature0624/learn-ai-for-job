// 用途：M13-2（b）引用題出處顯示（2026-12-11）。後端作答視圖下發 attribution（source/author/license/url/modified），
//       作答頁和結果頁在題目標題下顯示一行「改编自…」，滿足 CC BY／Apache-2.0 的署名、許可、原文鏈接與修改說明要求。

/** 只接受 https 原文鏈接，其他一律不給可點鏈接。 */
export function safeUrl(u) {
  return typeof u === 'string' && /^https:\/\/[^\s]+$/.test(u) ? u : ''
}

/** 出處視圖：非引用題返回 null；否則返回 { text, license, url, modified }。 */
export function citedView(a) {
  if (!a || typeof a !== 'object' || !a.source) return null
  const who = a.author ? `（${a.author}）` : ''
  return {
    text: `本题改编自 ${a.source}${who}`,
    license: a.license ? `许可：${a.license}` : '',
    url: safeUrl(a.url),
    modified: a.modified ? `修改说明：${a.modified}` : '已修改'
  }
}
