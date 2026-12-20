// 用途：M16 考後路徑純函數（2026-12-13）：把 /test/attempts/{id}/journey 整理成頁面顯示（目標、進度前後、剩餘關卡、下一步）。
import { treeView } from './skills.js'
import { fmtBeijing } from './test.js'
import { prereqMap, starMap } from './starmap.js'

const SHOW = 5 // 預設展開的剩餘關卡數

/** 下一步按鈕：{ label, sub, code, action }；action：test 去測試、learn 去技能頁學習。 */
export function nextView(n) {
  if (!n) return null
  const when = n.next_at ? `${fmtBeijing(n.next_at)} 后可测` : ''
  if (n.kind === 'retry') {
    return n.allowed ? { label: `再挑战一次「${n.name}」`, sub: '', code: n.code, action: 'test' }
      : { label: `先补强「${n.name}」`, sub: when || n.reason || '', code: n.code, action: 'learn' }
  }
  return n.allowed ? { label: `下一关：${n.name}`, sub: n.text, code: n.code, action: 'learn' }
    : { label: `下一关：${n.name}`, sub: [n.text, when].filter(Boolean).join(' · '), code: n.code, action: 'learn' }
}

/** 整理接口數據。 */
export function journeyView(d, expand = false, show = SHOW) {
  if (!d) return null
  const map = starMap(treeView(d.tree), prereqMap(d.tree))
  const p = d.progress
  const g = d.goal
  const steps = (d.steps || []).map((s, i) => ({
    ...s, no: i + 1, pct: Math.round(((s.need - s.remaining) / s.need) * 100),
    sub: s.locked ? `先点亮：${s.needs.join('、')}` : s.testable === false ? '先做练习，正式考试准备中' : `还差 ${s.text}`,
  }))
  return {
    map, current: d.skill_code,
    goalName: g.custom ? `我的目标 · ${d.route_name}` : d.route_name,
    pct: p.pct, before: p.pct_before, gain: p.done - p.before,
    doneSkills: `${g.n_done} / ${g.n_skills}`, left: p.left,
    steps: expand ? steps : steps.slice(0, show), more: expand ? 0 : Math.max(0, steps.length - show),
    next: nextView(d.next),
  }
}
