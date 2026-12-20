// 用途：M17-3b 智能體把關模擬器純函數（D1-2，2026-12-14）：費用和時間文字、試跑小結、看記錄的進度、交卷提醒。試跑由服務端算，這裡不重複實現。

export const END = { done: '办好了', human: '停下，转给人', lost: '重来 3 次，没办成，没人知道', close: '没办成，却回复已处理' }
export const yuan = (fen) => `¥${(fen / 100).toFixed(2)}`

/** 秒數顯示：不到一分鐘寫秒，其餘寫分和秒。 */
export const span = (s) => (s < 60 ? `${s} 秒` : `${Math.floor(s / 60)} 分${s % 60 ? ` ${s % 60} 秒` : '钟'}`)

/** 試跑小結：各種結局的件數、請人確認次數、總費用。 */
export function runSum(r) {
  const n = (e) => r.rows.filter((x) => x.end === e).length
  const asked = r.rows.reduce((s, x) => s + x.asked, 0)
  return [...Object.keys(END).filter(n).map((e) => `${END[e]} ${n(e)} 件`), ...(asked ? [`请人确认 ${asked} 次`] : []), `共花 ${yuan(r.fen)}`]
}

/** 一份記錄填完沒有：辦好了，或有問題且步驟和原因都選了。 */
export const recDone = (a) => !!a && (a.ok || (Number.isInteger(a.step) && !!a.why))

/** 交卷前提醒：沒看完的記錄、沒改過的設置；都做了返回空。 */
export function agentMissing(ans, data) {
  const left = data.recs.filter((r) => !recDone(ans.recs[r.id])).length
  return (left ? `还有 ${left} 份记录没判断完。` : '') + (data.init.cfg && JSON.stringify(ans.cfg) === JSON.stringify(data.init.cfg) ? '上限和权限还没有改过。' : '')
}
