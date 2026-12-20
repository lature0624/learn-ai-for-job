// 用途：M8-1 我的積分頁純函數（2026-12-02）：積分流水顯示（正負號、來源、北京時間）、兌換說明。
import { fmtBeijing } from './test.js'

/** 一條流水的顯示：{ amount: '+1'／'-20', label, when, minus }；兌換附技能代碼。 */
export function ledgerItem(it) {
  const n = Number(it.delta) || 0
  const label = it.skill_code ? `${it.label}（${it.skill_code}）` : it.label
  return { amount: n > 0 ? `+${n}` : String(n), label, when: it.at ? fmtBeijing(it.at) : '', minus: n < 0 }
}

/** 積分頁：{ balance, items }；summary 為接口 points 字段。 */
export function pointsView(summary) {
  if (!summary) return null
  return {
    balance: summary.balance,
    items: (summary.items || []).map(ledgerItem),
  }
}
