// M2-3 技能頁純函數測試（2026-12-01）：偏好規範／本地存取／登錄後合併、多選路線至少 1 條、技能樹與詳情顯示整理。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, existsSync } from 'node:fs'
import {
  PREFS_KEY, normPrefs, loadPrefs, savePrefs, mergePrefs, toggleRoute, stageLevel, pctText, treeView, basisView,
  ladderView, sourcesView,
} from '../src/utils/skills.js'

function mem(init = {}) {
  const m = { ...init }
  return { m, get: (k) => (k in m ? m[k] : null), set: (k, v) => { m[k] = v }, remove: (k) => { delete m[k] } }
}

test('偏好規範：去重排序、非法路線過濾、空或地區不合法返回 null', () => {
  assert.deepEqual(normPrefs({ routes: ['C', 'A', 'C', 'Z'], region: 'hk' }), { routes: ['A', 'C'], region: 'hk' })
  assert.equal(normPrefs({ routes: [], region: 'hk' }), null)
  assert.equal(normPrefs({ routes: ['A'], region: 'tw' }), null)
  assert.equal(normPrefs(null), null)
})

test('本地存取：保存後可讀回；損壞數據返回 null；不合法不保存', () => {
  const s = mem()
  assert.equal(loadPrefs(s), null)
  savePrefs(s, { routes: ['B'], region: 'mainland' })
  assert.deepEqual(loadPrefs(s), { routes: ['B'], region: 'mainland' })
  assert.equal(savePrefs(s, { routes: [], region: 'hk' }), null)
  assert.deepEqual(loadPrefs(s), { routes: ['B'], region: 'mainland' })
  assert.equal(loadPrefs(mem({ [PREFS_KEY]: '{bad' })), null)
})

test('登錄後合併：服務端優先；服務端無而本地有則上傳；都沒有返回 null', () => {
  const local = { routes: ['A'], region: 'hk' }
  const server = { routes: ['B'], region: 'mainland' }
  assert.deepEqual(mergePrefs(local, server), { prefs: server, upload: false })
  assert.deepEqual(mergePrefs(local, null), { prefs: local, upload: true })
  assert.deepEqual(mergePrefs(null, null), { prefs: null, upload: false })
})

test('多選路線：可加可減，至少保留 1 條', () => {
  assert.deepEqual(toggleRoute(['A'], 'B'), ['A', 'B'])
  assert.deepEqual(toggleRoute(['A', 'B'], 'A'), ['B'])
  assert.deepEqual(toggleRoute(['A'], 'A'), ['A'])
})

test('狀態級別與比例格式', () => {
  assert.equal(stageLevel('not_started'), 0)
  assert.equal(stageLevel('platform_verified'), 3)
  assert.equal(stageLevel('???'), 0)
  assert.equal(pctText(0.386), '39%')
  assert.equal(pctText(null), '')
})

const TREE = {
  jd_total: 145, region_name: '内地', logged_in: true,
  stages: [{ code: 'not_started', name: '未开始' }, { code: 'passed_1', name: '已过 1 题' }],
  tiers: [
    { code: 'A0', name: '基本功', coming_soon: false, skills: [
      { code: 'A0-1', name: 'Photoshop 抠图合成', verify: '微验证 1 题＋作品验证 1 题', needs_desktop: true,
        tools: ['Photoshop'], jd_count: 89, my: { stage: 'passed_1', stage_name: '已过 1 题' } }] },
    { code: 'A2', name: '第二级', coming_soon: true, skills: [] },
  ],
}

test('技能樹顯示：工具、狀態級別、即將開放層', () => {
  const v = treeView(TREE)
  assert.equal(v.total, 145)
  assert.equal(v.loggedIn, true)
  const s = v.tiers[0].skills[0]
  assert.equal(s.tools, 'Photoshop')
  assert.equal(s.level, 1)
  assert.equal(s.desktop, true)
  assert.equal(v.tiers[1].comingSoon, true)
  const anon = treeView({ ...TREE, logged_in: false, tiers: [{ ...TREE.tiers[0], skills: [{ ...TREE.tiers[0].skills[0], my: null }] }] })
  assert.equal(anon.tiers[0].skills[0].stage, null)
  assert.deepEqual(treeView(null).tiers, [])
})

test('市場依據：每地份數、條寬、原句（譯文有才給）、剩餘條數', () => {
  const v = basisView({
    markets: [{ region: 'hk', region_name: '香港', hit: 34, total: 41, share: 0.8293 },
      { region: 'mainland', region_name: '内地', hit: 0, total: 0, share: null }],
    quotes: [{ text: 'Proficient in Photoshop', text_zh: '精通 Photoshop', title: '设计师', platform: 'jobsdb', date: '2026-11-20' }],
    quotes_total: 3, note: 'n',
  })
  assert.equal(v.rows[0].text, '34 / 41 份（83%）')
  assert.equal(v.rows[0].width, 83)
  assert.equal(v.rows[1].text, '暂无样本')
  assert.equal(v.rows[1].width, 0)
  assert.equal(v.quotes[0].zh, '精通 Photoshop')
  assert.equal(v.quotes[0].meta, '设计师 · jobsdb · 2026-11-20')
  assert.equal(v.more, 2)
})

test('狀態階梯與來源：未登錄全部未達到；登錄後標記當前級', () => {
  const st = [{ code: 'not_started' }, { code: 'passed_1' }, { code: 'platform_initial' }]
  assert.ok(ladderView(st, null).every((s) => !s.reached && !s.current))
  const v = ladderView(st, { stage: 'passed_1' })
  assert.deepEqual(v.map((s) => [s.reached, s.current]), [[true, false], [true, true], [false, false]])
  assert.deepEqual(sourcesView(null), [])
  const src = sourcesView({ sources: { platform: 1, peer: null, employer: null } })
  assert.deepEqual(src.map((x) => x.text), ['已通过 1 题', '暂无', '暂无'])
  // M10-3a：無通過記錄（含從未測過）顯示「暂无」，不顯示「未通过」
  const none = sourcesView({ sources: { platform: 0, peer: null, employer: null } })
  assert.equal(none[0].text, '暂无')
  assert.ok(!sourcesView({ sources: {} }).some((x) => x.text === '未通过'))
})

test('技能詳情頁已註冊（非底部入口）', () => {
  const pages = JSON.parse(readFileSync(new URL('../src/pages.json', import.meta.url), 'utf8'))
  assert.ok(pages.pages.some((p) => p.path === 'pages/skills/detail'))
  assert.ok(existsSync(new URL('../src/pages/skills/detail.vue', import.meta.url)))
  assert.ok(!pages.tabBar.list.some((t) => t.pagePath === 'pages/skills/detail'))
})
