// 用途：M18 目標與闖關純函數（2026-12-19，用戶：高薪用來設定職業目標 → 分階段闖關 → 每次考試成功有收穫、失敗有鼓勵和補強）。
//       目標存本機 pp_goal { route, level, market }；路線和地區仍走 pp_prefs（登錄後與服務端同步）。不依賴 uni／Vue，便於 node:test。
import { LEVELS, ROUTES, marketLabel, yuan } from './opp.js'

export const GOAL_KEY = 'pp_goal'
export const CHAPTERS = ['第一章', '第二章', '第三章', '第四章']

/** 校驗目標；不合法返回 null。 */
export function normGoal(g) {
  if (!g || !ROUTES.some((r) => r.id === g.route) || !LEVELS.includes(g.level) || !g.market) return null
  return { route: g.route, level: g.level, market: String(g.market), salary: Number(g.salary) || null, title: String(g.title || '') }
}

/** 讀本機目標；沒有或損壞返回 null。 */
export function loadGoal(storage) {
  try {
    const raw = storage.get(GOAL_KEY)
    return normGoal(typeof raw === 'string' ? JSON.parse(raw) : raw)
  } catch {
    return null
  }
}

/** 保存目標（不合法不保存，返回 null）。 */
export function saveGoal(storage, g) {
  const n = normGoal(g)
  if (n) storage.set(GOAL_KEY, JSON.stringify(n))
  return n
}

/** 目標對應的求職地區（香港→hk，其餘→mainland，與機會頁原口徑一致）。 */
export const goalRegion = (market) => (market === '香港' ? 'hk' : 'mainland')

/**
 * 一條路線的薪水卡：steps 只收有足夠數據、薪水往上走的級別，用來算起薪、最高薪。
 * rungs 固定四級（2026-12-20，用戶見有的崗位只有一兩級，以為頁面出錯）：標薪職缺不足的寫「暂无薪资」，不能選；薪水沒有高過下一級的照實寫。
 * 會 AI 的加薪只在 5%–100% 之間才寫：差一倍以上多半是兩邊崗位不同，不能說成學會 AI 就加這麼多。
 * 返回 { route, name, top, from, steps:[{ level, title, salary, num, h, boost }] }；沒有任何級別時返回 null。
 */
export function salaryCard(route, ladder, premium) {
  const r = ROUTES.find((x) => x.id === route)
  if (!r || !ladder || !ladder.levels) return null
  const up = Object.fromEntries(((premium && premium.levels) || []).filter((l) => l.shown && l.no_ai.median > 0)
    .map((l) => [l.level, Math.round((l.ai.median / l.no_ai.median - 1) * 100)]))
  const steps = []
  for (const l of ladder.levels) {
    const num = l.salary && l.salary.enough ? l.salary.median : null
    if (!num || (steps.length && num <= steps[steps.length - 1].num)) continue
    steps.push({ level: l.level, title: (l.titles || [])[0] || '', num, salary: yuan(num), boost: up[l.level] >= 5 && up[l.level] <= 100 ? `会 AI +${up[l.level]}%` : '' })
  }
  if (!steps.length) return null
  const max = steps[steps.length - 1].num
  steps.forEach((s) => { s.h = Math.max(24, Math.round((s.num / max) * 100)) })
  const rungs = LEVELS.map((level) => {
    const s = steps.find((x) => x.level === level)
    if (s) return s
    const l = ladder.levels.find((x) => x.level === level)
    const num = l && l.salary && l.salary.enough ? l.salary.median : null
    return num ? { level, title: (l.titles || [])[0] || '', num, salary: yuan(num), boost: '', h: Math.min(100, Math.max(24, Math.round((num / max) * 100))) }
      : { level, title: '', num: null, salary: '暂无薪资', boost: '', h: 24, off: true }
  })
  return { route, name: r.name, steps, rungs, from: steps[0].salary, top: steps[steps.length - 1].salary, max, boost: steps.map((s) => s.boost).filter(Boolean).pop() || '' }
}

/** 卡片排序：最高薪水在前。 */
export const sortCards = (cards) => cards.filter(Boolean).sort((a, b) => b.max - a.max)

/** 目標一句話：「资深 · ¥17,500/月」；沒有薪水時只寫級別。 */
export function goalText(g) {
  if (!g) return ''
  return g.salary ? `${yuan(g.salary)}/月` : g.level
}
export const goalPlace = (g) => (g ? `${marketLabel(g.market)} · ${g.title || g.level}` : '')

/**
 * 闖關地圖：技能樹（treeView 結果）＋前置＋路徑接口 → 章節和關卡。
 * 關卡狀態：done（平台初評以上）、half（已過 1 題）、now（當前關，全圖只有 1 個）、open、lock（前置未過）。
 * next 為路徑接口給的下一關代碼；沒有（未登錄）時取第一個未完成且未鎖的關。
 */
export function questMap(tree, prereqs = {}, next = '') {
  const all = ((tree && tree.tiers) || []).filter((t) => !t.comingSoon && t.skills.length)
  const level = {}
  all.forEach((t) => t.skills.forEach((s) => { level[s.code] = s.level || 0 }))
  const locked = (c) => (prereqs[c] || []).some((p) => p in level && level[p] < 1)
  const order = all.flatMap((t) => t.skills.map((s) => s.code))
  const now = order.includes(next) && level[next] < 2 ? next : order.find((c) => level[c] < 2 && !locked(c)) || ''
  let no = 0
  const chapters = all.map((t, i) => {
    const nodes = t.skills.map((s, k) => {
      no += 1
      const lv = level[s.code]
      const state = s.code === now ? 'now' : lv >= 2 ? 'done' : lv === 1 ? 'half' : locked(s.code) ? 'lock' : 'open'
      return { code: s.code, name: s.name, no, state, stars: Math.min(3, lv), shift: [0, 1, 0, -1][k % 4],
        needs: (prereqs[s.code] || []).filter((p) => p in level && level[p] < 1) }
    })
    return { code: t.code, title: CHAPTERS[i] || `第 ${i + 1} 章`, name: t.name, nodes, done: nodes.filter((n) => n.state === 'done').length, total: nodes.length }
  })
  const total = no
  const done = chapters.reduce((n, c) => n + c.done, 0)
  return { chapters, total, done, now, pct: total ? Math.round((done / total) * 100) : 0, nowNode: chapters.flatMap((c) => c.nodes).find((n) => n.state === 'now') || null }
}

const clip = (t, n) => { const a = [...String(t || '').replace(/\s+/g, ' ').trim()]; return a.length > n ? a.slice(0, n).join('') + '…' : a.join('') }

/** 各題型統一成 [{ ok, name, tip }]：選擇題逐題、模擬／規格逐項、固件逐組、評審逐條；找錯題沒有逐項，返回 []。 */
function parts(r, choice) {
  if (r.choice) return (r.raw || []).map((x, i) => ({ ok: !!x.correct, name: ((choice || [])[i] || {}).q || `第 ${i + 1} 题`, tip: ((r.items || [])[i] || {}).explain }))
  if (r.ai) return r.ai.criteria.map((c) => ({ ok: c.ok, name: c.name, tip: c.reason }))
  if (r.firmware) return r.compileError ? [{ ok: false, name: '代码还没编译通过', tip: r.compileError }] : r.cases.map((c) => ({ ok: c.ok, name: `第 ${c.no} 组测试`, tip: c.msg }))
  return (r.checks || []).map((c) => ({ ok: c.ok === true, name: c.name, tip: c.msg }))
}

/**
 * 考後的收穫／鼓勵：r 為 resultView 結果，j 為 journeyView 結果（可為 null），report 為 reportView 結果，choice 為選擇題題面。
 * pass：收穫清單；fail：先肯定做對的部分，再給最該補的一兩點（附講解）。只說數據裡有的事，不編造。
 */
export function outcome(r, j, report, choice) {
  if (!r || r.pending || r.void) return null
  if (r.passed) {
    const loot = []
    if (j && j.gain > 0) loot.push({ icon: 'peak', text: `向目标前进 ${j.gain} 步`, sub: `${j.before}% → ${j.pct}%` })
    if (report && report.stage && report.stage.up) loot.push({ icon: 'trophy', text: '技能升级', sub: report.stage.text.replace(/^状态升级：/, '') })
    if (j && !j.left) loot.push({ icon: 'trophy', text: '整条路线通关', sub: '' })
    return { kind: 'pass', title: '过关！', loot }
  }
  const list = r.expired ? [] : parts(r, choice)
  const cats = !list.length && !r.expired ? r.byCat || [] : [] // 找錯題：按問題類型算找到幾處
  const good = list.length ? list.filter((c) => c.ok).length : cats.reduce((n, c) => n + c.found, 0)
  const all = list.length || cats.reduce((n, c) => n + c.total, 0)
  const bad = all - good
  const more = r.choice ? Math.ceil((r.passLine || 0.8) * all - 1e-9) - good : 0
  const title = r.expired ? '时间到了，下一局更从容' : !all ? '先记下来，再来一次' : !good ? (report && report.passedCount > 0 ? '这局没拿下，补完再来' : '第一步最难，你已经迈出去了')
    : more > 0 ? `再对 ${more} 题就过关` : bad && good / all >= 0.6 ? `只差 ${bad} 处就过关` : `已经拿下 ${good} 处`
  const weak = list.filter((c) => !c.ok).map((c) => ({ name: clip(c.name, 60), tip: clip(c.tip, 120) }))
  return {
    kind: 'fail', title, good, all,
    goodNames: r.choice || r.firmware ? [] : list.filter((c) => c.ok).map((c) => clip(c.name, 24)).slice(0, 3),
    weak: (weak.length ? weak : ((report && report.weak) || []).map((w) => ({ name: w.name, tip: w.text }))).slice(0, 2),
  }
}

/** M20（2026-12-28，用戶：每次考完都要看到離目標多遠、自己的進步和價值）：過或不過都顯示。d 為 journey 接口數據，j 為 journeyView 結果。沒有數據的行不出現。 */
export function distance(d, j) {
  if (!d || !j) return null
  const c = d.compare
  const cur = d.tree.tiers.flatMap((t) => t.skills).find((s) => s.code === d.skill_code)
  const jobs = cur ? cur.jd_count : 0
  return {
    name: j.goalName, before: j.before, pct: j.pct, left: j.left ? `还差 ${j.left} 题` : '全部完成',
    next: j.steps.slice(0, 3).map((s) => ({ code: s.code, name: s.name, sub: s.sub })), more: Math.max(0, d.steps.length - 3),
    grow: !c ? '' : c.now > c.before ? `比上次多 ${c.now - c.before} 分（${c.before} → ${c.now}）` : c.now === c.before ? `和上次一样，${c.now} 分` : `上次 ${c.before} 分，这次 ${c.now} 分`,
    up: !!c && c.now > c.before, fixed: c ? c.fixed.slice(0, 3).map((x) => clip(x, 24)) : [],
    value: jobs ? `${d.region_name} · ${jobs} 份招聘` : '',
  }
}

/** 求助帖預填標題：選擇題不帶題目原文，避免洩題。 */
export function helpTitle(skillName, o, isChoice) {
  const w = !isChoice && o && o.weak && o.weak[0]
  return clip(w ? `「${skillName}」卡在：${w.name}` : `「${skillName}」没过，怎么补？`, 58)
}

/** 過關後分享的文字。 */
export const passShareText = (skillName, j, url) => `我在 Transkill 闯过了「${skillName}」${j && j.left > 0 ? `，离目标还有 ${j.left} 步` : ''}。${url}`
