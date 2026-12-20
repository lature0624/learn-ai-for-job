// 用途：M8-6 每月挑戰前端純函數（2026-12-02，PRD 4.7 F-COM「每月挑戰：真實簡報，作品可同時作為一次正式作品驗證」）：
//       積分（與後端 challenges.py 一致）、說明、列表／詳情顯示、可做操作、地址。
import { resultPageUrl } from './test.js'

/** 積分（與後端一致）。 */
export const CHALLENGE_POINTS = { join: 5, pass: 20 }

/** 獎勵一行（規則在參加前的確認框 JOIN_CONFIRM）。 */
export const CHALLENGE_REWARD = `交卷 +${CHALLENGE_POINTS.join} 积分 · 通过再 +${CHALLENGE_POINTS.pass} 积分`

const day = (s) => String(s || '').slice(0, 10)

/** 北京時間「M月D日 HH:mm」。 */
export function bjTime(iso) {
  if (!iso) return ''
  const d = new Date(new Date(iso).getTime() + 8 * 3600 * 1000)
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getUTCMonth() + 1}月${d.getUTCDate()}日 ${p(d.getUTCHours())}:${p(d.getUTCMinutes())}`
}

/** 列表／詳情顯示。 */
export function challengeItem(c) {
  c = c || {}
  const m = c.mine || { state: 'none', state_name: '未参加' }
  return {
    id: c.id, title: c.title, intro: c.intro || '', skill: c.skill_name || c.skill_code, skillCode: c.skill_code,
    phase: c.phase, phaseName: c.phase_name, period: `${day(c.starts_at)} 至 ${bjTime(c.ends_at)}（北京时间）截止`,
    people: `${c.participants || 0} 人参加 · ${c.passed_count || 0} 人通过`,
    state: m.state, stateName: m.state === 'none' ? '' : m.state_name,
    deadline: m.state === 'active' && m.deadline_at ? `请在 ${bjTime(m.deadline_at)}（北京时间）前交卷` : '',
  }
}

/** 當前可做的操作：join 參加／continue 繼續作答／result 看結果／none。 */
export function challengeAction(c) {
  c = c || {}
  const st = (c.mine || {}).state || 'none'
  if (st === 'active') return 'continue'
  if (st !== 'none') return 'result'
  return c.phase === 'open' ? 'join' : 'none'
}

/** 操作按鈕文字。 */
export const ACTION_LABEL = { join: '参加挑战', continue: '继续作答', result: '查看结果', none: '' }

/** 參加確認文案。 */
export const JOIN_CONFIRM = '参加后立即开始计时（48 小时，且不晚于挑战截止），占用这项技能 1 次测试次数，不能撤回。'

/** 挑戰詳情地址。 */
export const challengeUrl = (id) => `/pages/challenge/detail?id=${id}`

/** 作答／結果頁沿用作品題頁面（帶 attempt 只讀取該次記錄，不會另開新題）；未參加返回空串。 */
export function challengeTestUrl(c) {
  const aid = (c.mine || {}).attempt_id
  return aid ? resultPageUrl(aid, c.skill_code) : ''
}
