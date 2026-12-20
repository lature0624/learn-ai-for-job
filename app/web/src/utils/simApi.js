// 用途：M17-3b 接口排障模擬器純函數（D0-3，2026-12-14）：請求預覽的分行、試跑結果的文字、交卷提醒。請求和試跑的結果都由服務端算，這裡不重複實現。

/** 選中的寫法文字；part 為題目的一個部位。 */
export const textOf = (part, id) => (part.opts.find((o) => o.id === id) || { text: '' }).text

/** 請求預覽：[{text, k}]，k 為可以點開修改的部位，空＝固定文字。 */
export function requestLines(data, req) {
  const by = Object.fromEntries(data.parts.map((p) => [p.k, p]))
  const t = (k) => textOf(by[k], req[k])
  const fields = data.parts.filter((p) => p.field)
  return [{ k: 'method', text: t('method') }, { k: 'url', text: t('url') }, { k: 'auth', text: t('auth') }, { k: 'ctype', text: `Content-Type: ${t('ctype')}` }, { k: '', text: '{' },
    ...fields.map((p, i) => ({ k: p.k, text: `  "${p.k}": ${t(p.k)}${i < fields.length - 1 ? ',' : ''}` })), { k: '', text: '}' }]
}

export const END = { done: '办好了', human: '转人工', held: '停下等人处理', lost: '没办成，也没记录', fake: '没确认就当作成功' }

/** 一單的經過：連續相同的返回合併，如「503 ×3 → 201」。 */
export function trail(codes) {
  const out = []
  for (const c of codes) {
    const l = out[out.length - 1]
    if (l && l.c === c) l.n += 1
    else out.push({ c, n: 1 })
  }
  return out.map((x) => `${x.c === 'timeout' ? '超时' : x.c}${x.n > 1 ? ` ×${x.n}` : ''}`).join(' → ') || '没有请求'
}

/** 試跑小結：各結局的單數、用時、有沒有被封停或鎖定。 */
export function nightSum(r) {
  const n = (e) => r.rows.filter((x) => x[2] === e).length
  return [...Object.keys(END).filter(n).map((e) => `${END[e]} ${n(e)} 单`), `用时 ${r.sec} 秒`, ...(r.ban ? ['被封停 30 分钟'] : []), ...(r.lock ? ['账号被锁定'] : [])]
}

/** AI 輸出的一條 JSON 顯示文字。 */
export const outText = (o) => JSON.stringify(o).replace(/":/g, '": ').replace(/,"/g, ', "')

/** 交卷前提醒：還沒動過的部分；全都動過返回空。 */
export function apiMissing(ans, data) {
  const same = (k) => JSON.stringify(ans[k]) === JSON.stringify(data.init[k])
  const left = [['req', '请求'], ['pol', '出错处理'], ['tools', '工具权限'], ['rules', '校验规则']].filter(([k]) => k in data.init && same(k)).map((x) => x[1])
  return left.length ? `${left.join('、')}还没有改过。` : ''
}
