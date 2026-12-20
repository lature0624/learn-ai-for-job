// 用途：M18-4「我的」角色卡、「伙伴」篩選、「数据说明」的純函數和接線測試（2026-12-19）。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { MENU, dataView, feedQuery, feedTabs, heroView, medalShelf, pickChallenge, questLine } from '../src/utils/hero.js'
import { KINDS, listQuery } from '../src/utils/community.js'

const src = (p) => readFileSync(new URL(`../src/${p}`, import.meta.url), 'utf8')
const U = { phone_masked: '199****8301' }
const H = { worn: { name: '一星' }, routes: [{ earned: 2, badges: [{ code: 'A0-1', name: '甲', color: 'green' }, { code: 'A0-2', name: '乙', color: null }] }, { earned: 1, badges: [{ code: 'B0-1', name: '丙', color: 'purple' }] }] }

test('圖標格：頁面已登記、圖標文件存在、不重複', () => {
  const pages = JSON.parse(src('pages.json')).pages.map((p) => '/' + p.path)
  for (const m of MENU) {
    assert.ok(pages.includes(m.url), m.url)
    assert.ok(existsSync(new URL(`../src/static/icon/ui-${m.icon}.webp`, import.meta.url)), m.icon)
  }
  assert.equal(new Set(MENU.map((m) => m.icon)).size, MENU.length)
  assert.equal(MENU.length % 3, 0) // 三列排滿
  const com = src('pages/community/index.vue') // 移走的入口仍然找得到
  assert.ok(com.includes('/pages/groups/index') && com.includes('/pages/mentor/index') && com.includes('challengeUrl('))
})

test('角色卡：有稱號時稱號在前；接口失敗的部分為 null，不冒充 0', () => {
  assert.equal(heroView(null, null, null), null)
  const bare = heroView(U, null, null)
  assert.deepEqual([bare.name, bare.sub, bare.level, bare.streak, bare.medals], ['199****8301', '', null, null, null])
  const v = heroView(U, { level: { level: 3, into: 10, need: 100, to_next: 90 }, today: { xp: 5, goal: 10 }, streak: { current: 4, today_done: true } }, H)
  assert.deepEqual([v.name, v.sub, v.level.title, v.today.ring, v.streak.days, v.medals], ['一星', '199****8301', 'Lv 3', 50, 4, 3])
})

test('展示架：只放已獲得的，高級別在前，限枚數', () => {
  assert.deepEqual(medalShelf(H).map((b) => b.code), ['B0-1', 'A0-1'])
  assert.equal(medalShelf(H, 1).length, 1)
  assert.deepEqual(medalShelf(null), [])
})

test('目標進度', () => {
  assert.equal(questLine(null), null)
  assert.deepEqual(questLine({ progress: { pct: 12 }, next: { name: '修图' } }), { pct: 12, next: '修图', label: '继续闯关' })
  assert.equal(questLine({ progress: { pct: 100 }, next: null }).next, '')
})

test('伙伴篩選：同一關用當前關，我的、類型各自生效', () => {
  const cur = { code: 'A0-1', name: '甲' }
  assert.ok(!feedTabs(KINDS, null).some((t) => t.id === 'same'))
  assert.equal(feedTabs(KINDS, cur)[1].id, 'same')
  assert.equal(listQuery(feedQuery('same', 'B0-1', cur, 1)), 'script=hans&page=1&skill=A0-1')
  assert.equal(listQuery(feedQuery('mine', 'B0-1', cur, 2)), 'script=hans&page=2&skill=B0-1&mine=true')
  assert.equal(listQuery(feedQuery('qa', '', cur, 1)), 'script=hans&page=1&kind=qa')
})

test('每月挑戰：進行中優先；只有已截止或沒有時不顯示', () => {
  assert.equal(pickChallenge([{ id: 1, phase: 'ended' }, { id: 2, phase: 'upcoming' }, { id: 3, phase: 'open' }]).id, 3)
  assert.equal(pickChallenge([{ id: 1, phase: 'ended' }]), null)
  assert.equal(pickChallenge(null), null)
})

test('数据说明：匯率和門檻來自接口', () => {
  const d = dataView({ collected: '2026-12-19', fx: { CNY: 1, HKD: 0.85, SGD: 5.15 }, fx_date: '2026-11-24', fx_estimated: ['SGD'], min_cell: 5, min_premium: 10,
    markets: [{ name: '中國內地', counts: { A: 3 } }] })
  assert.deepEqual(d.fx, [{ name: '港元', rate: '0.85', est: false }, { name: '新加坡元', rate: '5.15', est: true }])
  assert.equal(d.rows[0].name, '中国内地'); assert.deepEqual(d.rows[0].cells.slice(0, 2), [3, 0])
  assert.equal(d.minCell, 5); assert.equal(dataView(null), null)
})
