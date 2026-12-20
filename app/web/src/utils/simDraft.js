// 用途：M17-12b AI 腳本把關模擬器（B1-1，2026-12-14）的純函數：按要求得出 AI 初稿、成稿、口播秒數、交卷提醒。
// 初稿算法與後端 sim_draft.draft 一致。

/** AI 初稿：{ parts: {部位: 候選編號}, sec: [每格秒數] }。 */
export function draftOf(data, ask) {
  const parts = { ...data.base }
  let sec = data.sec
  for (const s of data.slots) {
    const { sec: x, ...rest } = data.fx[ask[s.id]] || {}
    if (x) sec = x
    Object.assign(parts, rest)
  }
  return { parts, sec }
}

/** 要求是否都寫了。 */
export const asked = (data, ask) => data.slots.every((s) => ask[s.id])

/** 某個部位的候選內容。 */
export const itemOf = (data, p, id) => data.pool[p].find((x) => x.id === id)

/** 某個部位是否真的改過（換成原稿同一句不算）。 */
export const changed = (ans, parts, p) => !!ans.edits[p] && ans.edits[p].to !== parts[p]

/** 現在用的候選編號。 */
export const nowOf = (ans, parts, p) => (changed(ans, parts, p) ? ans.edits[p].to : parts[p])

/** 說完一句要多少秒（只數漢字，與後端一致）。 */
export const needSec = (text, rate) => (text.match(/[一-鿿]/g) || []).length / rate

export const sumSec = (sec) => sec.reduce((a, b) => a + b, 0)

/** 秒數加減 0.5，夾在範圍內。 */
export const stepSec = (v, d, range) => Math.min(range[1], Math.max(range[0], v + d))

/** 交卷前還沒做完的提醒。 */
export function draftMissing(ans, data) {
  if (!data) return ''
  if (!asked(data, ans.ask)) return '给 AI 的要求还没有写完。'
  const { parts } = draftOf(data, ans.ask)
  const ed = Object.keys(ans.edits).filter((p) => changed(ans, parts, p))
  if (!ed.length) return '初稿还没有改过。'
  return ed.some((p) => !ans.edits[p].why) ? '有的修改还没有选理由。' : ''
}
