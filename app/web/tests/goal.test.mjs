// 用途：M18 目標、闖關地圖、考後收穫和圖標的純函數測試（2026-12-19）。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { distance, GOAL_KEY, goalPlace, goalRegion, goalText, helpTitle, loadGoal, normGoal, outcome, passShareText, questMap, salaryCard, saveGoal, sortCards } from '../src/utils/goal.js'
import { routeIcon, skillIcon, uiIcon } from '../src/utils/icons.js'
import { postUrl } from '../src/utils/community.js'
import { ROUTES } from '../src/utils/opp.js'

const mem = (init = {}) => ({ d: { ...init }, get(k) { return this.d[k] }, set(k, v) { this.d[k] = v } })
const G = { route: 'A', level: '资深', market: '中國內地', salary: 17500, title: '资深平面设计师' }
const lv = (level, median, enough = true, titles = ['x']) => ({ level, titles, salary: { median, n: 20, enough } })
const pre = (level, ai, no) => ({ level, shown: true, ai: { median: ai }, no_ai: { median: no } })

test('目標：存取往返；不合法不保存；損壞返回 null', () => {
  const s = mem()
  assert.deepEqual(saveGoal(s, G), G)
  assert.deepEqual(loadGoal(s), G)
  assert.equal(saveGoal(mem(), { ...G, route: 'Z' }), null)
  assert.equal(normGoal({ ...G, level: '总裁' }), null)
  assert.equal(loadGoal(mem({ [GOAL_KEY]: '{坏' })), null)
  assert.equal(loadGoal(mem()), null)
  assert.equal(goalText(G), '¥17,500/月')
  assert.equal(goalText({ ...G, salary: null }), '资深')
  assert.equal(goalPlace(G), '中国内地 · 资深平面设计师')
  assert.equal(goalRegion('香港'), 'hk'); assert.equal(goalRegion('日本'), 'mainland')
})

test('薪水卡：數據不足和往下走的級別不列；全部不足返回 null', () => {
  const c = salaryCard('B', { levels: [lv('入门', 8000), lv('中级', 9500), lv('资深', 9000), lv('管理', null, false)] }, null)
  assert.deepEqual(c.steps.map((s) => s.level), ['入门', '中级'])
  assert.equal(c.from, '¥8,000'); assert.equal(c.top, '¥9,500'); assert.equal(c.steps[1].h, 100)
  assert.deepEqual(c.rungs.map((s) => [s.level, s.salary, !!s.off]), [['入门', '¥8,000', false], ['中级', '¥9,500', false], ['资深', '¥9,000', false], ['管理', '暂无薪资', true]])
  assert.equal(salaryCard('B', { levels: [lv('入门', 8000, false)] }, null), null)
  assert.equal(salaryCard('Z', { levels: [] }, null), null)
  assert.equal(salaryCard('A', null, null), null)
  assert.deepEqual(sortCards([{ max: 1 }, null, { max: 3 }]).map((x) => x.max), [3, 1])
})

test('會 AI 的加薪：只寫 5%–100%；離譜的差距不顯示', () => {
  const ladder = { levels: [lv('中级', 15000), lv('资深', 30000), lv('管理', 52500)] }
  const c = salaryCard('C', ladder, { levels: [pre('中级', 15300, 15000), pre('资深', 55000, 30000), pre('管理', 92500, 18750)] })
  assert.deepEqual(c.steps.map((s) => s.boost), ['', '会 AI +83%', ''])
  assert.equal(c.boost, '会 AI +83%')
})

const tree = (levels) => ({ tiers: [
  { code: 'A0', name: '基本功', skills: ['A0-1', 'A0-2'].map((code) => ({ code, name: code, level: levels[code] || 0 })) },
  { code: 'A1', name: '会用', skills: ['A1-1'].map((code) => ({ code, name: code, level: levels[code] || 0 })) },
  { code: 'A2', name: '未开放', comingSoon: true, skills: [{ code: 'A2-1', name: 'x', level: 0 }] },
] })
const PRE = { 'A1-1': ['A0-1', 'A0-2'] }

test('闖關地圖：只有一個當前關；前置未過為鎖；未開放的章節不列', () => {
  const m = questMap(tree({}), PRE)
  assert.equal(m.total, 3); assert.equal(m.pct, 0)
  assert.deepEqual(m.chapters.flatMap((c) => c.nodes).map((n) => n.state), ['now', 'open', 'lock'])
  assert.deepEqual(m.chapters[1].nodes[0].needs, ['A0-1', 'A0-2'])
  assert.equal(m.nowNode.no, 1)
})

test('闖關地圖：接口給的下一關優先；已完成的下一關不採用；全部通關沒有當前關', () => {
  assert.equal(questMap(tree({}), PRE, 'A0-2').now, 'A0-2')
  assert.equal(questMap(tree({ 'A0-1': 2 }), PRE, 'A0-1').now, 'A0-2')
  const half = questMap(tree({ 'A0-1': 1, 'A0-2': 2 }), PRE, 'A1-1')
  assert.deepEqual(half.chapters.flatMap((c) => c.nodes).map((n) => n.state), ['half', 'done', 'now'])
  const all = questMap(tree({ 'A0-1': 2, 'A0-2': 4, 'A1-1': 2 }), PRE)
  assert.equal(all.now, ''); assert.equal(all.nowNode, null); assert.equal(all.pct, 100)
  assert.equal(all.chapters[0].nodes[1].stars, 3)
  assert.equal(questMap(null).total, 0)
})

test('考後：通過列收穫；沒過先肯定再指出最多兩處；待評不給結論', () => {
  assert.equal(outcome({ pending: true }), null)
  const ok = outcome({ passed: true }, { gain: 1, before: 0, pct: 11, left: 8, next: { label: '第 2 关' } }, { stage: { up: true, text: '状态升级：未开始 → 已过 1 题' } })
  assert.equal(ok.kind, 'pass')
  assert.deepEqual(ok.loot.map((x) => x.icon), ['peak', 'trophy']) // 還差多少由 distance 顯示
  assert.equal(ok.loot[1].sub, '未开始 → 已过 1 题')
  const bad = outcome({ passed: false, checks: [{ ok: true, name: 'a' }, { ok: true, name: 'b' }, { ok: false, name: 'c', msg: 'why' }] }, null, null)
  assert.deepEqual([bad.kind, bad.title, bad.good, bad.weak], ['fail', '只差 1 处就过关', 2, [{ name: 'c', tip: 'why' }]])
  assert.equal(outcome({ passed: false, expired: true }, null, null).title, '时间到了，下一局更从容')
})

test('考後：各題型都能說出做對幾處、最該補的兩點和講解', () => {
  const q = (n) => ({ choice: true, passed: false, passLine: 0.8, raw: [0, 1, 2, 3, 4].map((i) => ({ correct: i < n })), items: [0, 1, 2, 3, 4].map((i) => ({ explain: `解析${i}` })) })
  const ask = [0, 1, 2, 3, 4].map((i) => ({ q: `题${i}` }))
  const c = outcome(q(2), null, null, ask)
  assert.deepEqual([c.title, c.good, c.all, c.goodNames, c.weak], ['再对 2 题就过关', 2, 5, [], [{ name: '题2', tip: '解析2' }, { name: '题3', tip: '解析3' }]])
  assert.equal(outcome(q(3), null, null, ask).title, '再对 1 题就过关'); assert.equal(outcome(q(0), null, null, ask).title, '第一步最难，你已经迈出去了')
  assert.equal(outcome(q(0), null, { passedCount: 1 }, ask).title, '这局没拿下，补完再来') // 這一關過過題的人不說「第一步」
  assert.equal(outcome(q(0), null, { passedCount: 0 }, ask).title, '第一步最难，你已经迈出去了')
  const f = outcome({ passed: false, byCat: [{ name: '手指', found: 1, total: 3 }] }, null, { weak: [{ name: '手指', text: '找到 1 / 3' }] })
  assert.deepEqual([f.title, f.good, f.all, f.weak], ['已经拿下 1 处', 1, 3, [{ name: '手指', tip: '找到 1 / 3' }]])
  const fw = outcome({ firmware: true, passed: false, compileError: 'x.ino:3 error', cases: [] }, null, null)
  assert.equal(fw.weak[0].tip, 'x.ino:3 error')
  const ai = outcome({ prompt: true, passed: false, checks: [], ai: { criteria: [{ ok: true, name: '构图' }, { ok: false, name: '光线', reason: '没写方向' }] } }, null, null)
  assert.deepEqual([ai.goodNames, ai.weak], [['构图'], [{ name: '光线', tip: '没写方向' }]])
  assert.deepEqual(outcome({ passed: false, expired: true }, null, null).weak, [])
})

test('考後求助和分享：選擇題求助不帶題目原文，標題不超過發帖上限', () => {
  const o = { weak: [{ name: '很'.repeat(80), tip: '' }] }
  assert.equal(helpTitle('布线', o, true), '「布线」没过，怎么补？')
  assert.ok([...helpTitle('布线', o, false)].length <= 60)
  assert.match(postUrl('E0-2', 'qa', 'a&b'), /title=a%26b$/)
  assert.equal(passShareText('布线', { left: 3 }, 'u'), '我在 Transkill 闯过了「布线」，离目标还有 3 步。u')
})

test('圖標：每項技能、路線和界面圖標都有文件', () => {
  const N = { A: [4, 4], B: [5, 5], C: [5, 5], D: [4, 5], E: [5, 5], F: [5, 5], G: [4, 5] }
  const has = (u) => { assert.match(u, /^\//, '要用絕對路徑，否則 image 組件按頁面目錄解析'); assert.ok(existsSync(new URL(`../src${u}`, import.meta.url)), u) }
  const seen = new Set()
  for (const [r, ns] of Object.entries(N)) ns.forEach((n, t) => { for (let i = 1; i <= n; i++) { const u = skillIcon(`${r}${t}-${i}`); has(u); seen.add(u) } })
  assert.equal(seen.size, 66)
  assert.equal(skillIcon('A1-1'), '/static/icon/a5.webp'); assert.equal(skillIcon('E0-5'), '/static/icon/e5.webp')
  ROUTES.forEach((r) => has(routeIcon(r.id)))
  for (const n of ['peak', 'map', 'camp', 'hero', 'coin', 'lock', 'train', 'learn', 'exam', 'trophy', 'retry', 'flame']) has(uiIcon(n))
  has('/static/icon/hero-peak.jpg'); assert.equal(skillIcon('??'), uiIcon('map'))
})

test('M20 考後離目標多遠：過或不過都給；沒有上次、沒有招聘數就不顯示', () => {
  const step = (i) => ({ code: `C${i}`, name: `技能${i}`, sub: '还差 小测 1 题' })
  const d = { skill_code: 'C1', region_name: '香港', tree: { tiers: [{ skills: [{ code: 'C1', name: '版式', jd_count: 12 }] }] }, steps: [1, 2, 3, 4, 5].map(step), compare: { before: 50, now: 75, fixed: ['对齐'] } }
  const j = { goalName: '我的目标', before: 10, pct: 20, left: 8, steps: d.steps }
  const v = distance(d, j)
  assert.deepEqual([v.left, v.next.length, v.more, v.grow, v.up, v.fixed, v.value], ['还差 8 题', 3, 2, '比上次多 25 分（50 → 75）', true, ['对齐'], '香港 · 12 份招聘'])
  assert.equal(distance({ ...d, compare: { before: 80, now: 60, fixed: [] } }, j).grow, '上次 80 分，这次 60 分')
  const n = distance({ ...d, compare: null, tree: { tiers: [{ skills: [{ code: 'C1', name: '版式', jd_count: 0 }] }] }, steps: [] }, { ...j, left: 0, steps: [] })
  assert.deepEqual([n.left, n.grow, n.value, n.more], ['全部完成', '', '', 0])
  assert.equal(distance(null, j), null)
})
