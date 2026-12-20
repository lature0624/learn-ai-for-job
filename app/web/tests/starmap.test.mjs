// M12-1 技能樹星圖與音效偏好測試（2026-12-07）：佈局、前置點亮規則、新點亮比較、音效檔位、頁面接線。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { treeView } from '../src/utils/skills.js'
import {
  starMap, prereqMap, newlyLit, loadSeen, saveSeen, celebrateText, lockedHint, edgeStyle, BAND, SOON_BAND, litKey,
} from '../src/utils/starmap.js'
import { loadSfx, saveSfx, shouldPlaySound, shouldAnimate, chimeNotes, SFX_KEY, playChime } from '../src/utils/sfx.js'

function mem(init = {}) {
  const m = { ...init }
  return { m, get: (k) => (k in m ? m[k] : null), set: (k, v) => { m[k] = v }, remove: (k) => { delete m[k] } }
}

const sk = (code, stage, prereqs = []) => ({ code, name: '技能' + code, verify: '', tools: [], jd_count: 0, prereqs,
  my: stage ? { stage, stage_name: stage } : null })
const RAW = {
  logged_in: true, jd_total: 0, stages: [],
  tiers: [
    { code: 'A0', name: '基本功', coming_soon: false, skills: [sk('A0-1', 'platform_verified'), sk('A0-2', 'not_started')] },
    { code: 'A1', name: '第一级', coming_soon: false, skills: [sk('A1-1', 'passed_1'), sk('A1-2', 'not_started'),
      sk('A1-3', 'platform_initial'), sk('A1-4', 'not_started', ['A1-1', 'A1-2', 'A1-3'])] },
    { code: 'A2', name: '第二级', coming_soon: true, skills: [] },
  ],
}

test('星圖佈局：每層高度、節點在 0–100 內、即將開放只畫窄帶', () => {
  const m = starMap(treeView(RAW), prereqMap(RAW))
  assert.equal(m.aspect, BAND * 2 + SOON_BAND)
  assert.deepEqual(m.bands.map((b) => b.soon), [false, false, true])
  assert.equal(m.nodes.length, 6)
  for (const n of m.nodes) assert.ok(n.x >= 0 && n.x <= 100 && n.y > 0 && n.y < m.aspect)
  const a1 = m.nodes.filter((n) => n.code.startsWith('A1'))
  assert.ok(a1.every((n) => n.y >= BAND && n.y < BAND * 2))
  assert.equal(m.litCount, 3)
  assert.deepEqual(m.nodes.map((n) => n.rarity), ['blue', 'dark', 'white', 'dark', 'green', 'dark'])
})

test('錯落節點的名稱換三行也不越出本層（360px 屏，1 單位約 2.9px）', () => {
  const m = starMap(treeView(RAW), prereqMap(RAW))
  const label = (9 + 3 + 12.5 * 3) / 2.9 // 圓點半徑＋間距＋三行 10px 字
  for (const n of m.nodes) {
    const b = m.bands.find((x) => n.code.startsWith(x.code))
    assert.ok(n.y + label <= b.top + b.height + 0.5, n.code)
  }
})

test('前置規則：前置未全點亮＝未解鎖並列出缺哪些；已點亮的不算未解鎖', () => {
  const m = starMap(treeView(RAW), prereqMap(RAW))
  const a14 = m.nodes.find((n) => n.code === 'A1-4')
  assert.equal(a14.locked, true)
  assert.deepEqual(a14.needs, ['技能A1-2'])
  assert.equal(lockedHint(a14), '建议先点亮：技能A1-2')
  assert.equal(m.nodes.find((n) => n.code === 'A0-2').locked, false)
  // 全部前置點亮後解鎖
  const raw2 = structuredClone(RAW)
  raw2.tiers[1].skills[1].my.stage = 'passed_1'
  const m2 = starMap(treeView(raw2), prereqMap(raw2))
  assert.equal(m2.nodes.find((n) => n.code === 'A1-4').locked, false)
  assert.equal(lockedHint(m2.nodes.find((n) => n.code === 'A1-4')), '')
})

test('連線：前置線 3 條＋同層星座線不重複；角度和長度正確', () => {
  const m = starMap(treeView(RAW), prereqMap(RAW))
  const req = m.edges.filter((e) => e.kind === 'req')
  assert.equal(req.length, 3)
  assert.ok(req.every((e) => e.to === 'A1-4'))
  // A1-3 → A1-4 已有前置線，不再畫星座線
  const link = m.edges.filter((e) => e.kind === 'link')
  assert.ok(!link.some((e) => e.from === 'A1-3' && e.to === 'A1-4'))
  assert.equal(link.length, 1 + 2) // A0 一條、A1 兩條（1-2、2-3）
  const e = link[0]
  const a = m.nodes[0], b = m.nodes[1]
  assert.ok(Math.abs(e.len - Math.hypot(b.x - a.x, b.y - a.y)) < 1e-9)
  assert.match(edgeStyle(e, m.aspect), /^left:12%;top:[\d.]+%;width:[\d.]+%;transform:rotate\([-\d.]+deg\)$/)
  // 兩端都點亮的線才亮
  assert.equal(m.edges.find((x) => x.from === 'A1-1' && x.to === 'A1-4').lit, false)
})

test('新點亮：首次只記錄不播放；升級的按等級高到低；未點亮不算', () => {
  const st = mem()
  const m = starMap(treeView(RAW), prereqMap(RAW))
  assert.equal(loadSeen(st, 'A'), null)
  assert.deepEqual(newlyLit(null, m.nodes), [])
  saveSeen(st, 'A', m.nodes)
  assert.ok(st.m[litKey('A')])
  const prev = loadSeen(st, 'A')
  assert.deepEqual(newlyLit(prev, m.nodes), [])
  const raw2 = structuredClone(RAW)
  raw2.tiers[1].skills[0].my.stage = 'platform_initial' // A1-1 白→綠
  raw2.tiers[0].skills[1].my.stage = 'employer_confirmed' // A0-2 0→紫
  const lit = newlyLit(prev, starMap(treeView(raw2), prereqMap(raw2)).nodes)
  assert.deepEqual(lit.map((x) => x.code), ['A0-2', 'A1-1'])
  assert.deepEqual(celebrateText(lit), { title: '点亮 技能A0-2 等 2 项', sub: '雇主确认', rarity: 'purple' })
  assert.equal(celebrateText([]), null)
  assert.equal(loadSeen(mem({ [litKey('A')]: '{bad' }), 'A'), null)
  assert.equal(loadSeen(mem({ [litKey('A')]: '[1]' }), 'A'), null)
})

test('音效偏好：默認跟隨系統、非法不存；減少動態效果時跟隨系統不播、開仍播', () => {
  const st = mem()
  assert.equal(loadSfx(st), 'follow')
  assert.equal(saveSfx(st, 'off'), 'off')
  assert.equal(st.m[SFX_KEY], 'off')
  assert.equal(saveSfx(st, 'loud'), 'off')
  assert.equal(shouldPlaySound('off', {}), false)
  assert.equal(shouldPlaySound('on', { reducedMotion: true }), true)
  assert.equal(shouldPlaySound('follow', {}), true)
  assert.equal(shouldPlaySound('follow', { reducedMotion: true }), false)
  assert.equal(shouldAnimate({ reducedMotion: true }), false)
})

test('點亮音效 ≤ 1 秒、稀有度越高結尾音越高；無 AudioContext 靜默', () => {
  for (const lv of [1, 2, 3, 4]) {
    const end = Math.max(...chimeNotes(lv).map((n) => n.t + n.d))
    assert.ok(end <= 0.9)
  }
  assert.ok(chimeNotes(4).at(-1).f > chimeNotes(1).at(-1).f)
  assert.equal(playChime(2), false)
})

test('頁面接線：技能頁用星圖、點亮彈層 1 秒內可點擊跳過；我的頁有音效設置', () => {
  const page = readFileSync(new URL('../src/pages/skills/index.vue', import.meta.url), 'utf8')
  assert.match(page, /starMap\(/)
  assert.match(page, /newlyLit\(/)
  assert.match(page, /@click="skipCelebrate"/)
  assert.match(page, /CELEBRATE_MS = (\d+)/)
  assert.ok(Number(page.match(/CELEBRATE_MS = (\d+)/)[1]) <= 1000)
  const me = readFileSync(new URL('../src/pages/me/index.vue', import.meta.url), 'utf8')
  assert.match(me, /SFX_OPTIONS/)
  assert.match(me, /saveSfx\(/)
})
