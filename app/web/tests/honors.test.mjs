// M12-2 實力勳章牆與稱號測試（2026-12-07）：星數文字、勳章視圖（顏色／灰／即將開放／獲得率）、整頁排序、佩戴切換、頁面接線。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { starText, badgeView, honorsView, nextTitleKey, BADGE_COLORS } from '../src/utils/honors.js'

test('starText', () => {
  assert.equal(starText(0), '')
  assert.equal(starText(2), '★★')
  assert.equal(starText(7), '★×7')
})

test('badgeView 已獲得／未獲得／即將開放', () => {
  const e = badgeView({ code: 'A1-1', name: '甲', stars: 2, color: 'blue', color_name: '验证通过', open: true,
    rarity: { rate: 2.5, text: '全站 2.5% 用户获得' } })
  assert.equal(e.earned, true)
  assert.equal(e.cls, 'b-blue')
  assert.equal(e.color, BADGE_COLORS.blue)
  assert.equal(e.stars, '★★')
  assert.equal(e.rarity, '全站 2.5% 用户获得')
  const n = badgeView({ code: 'A1-2', name: '乙', stars: 2, color: null, open: true })
  assert.equal(n.cls, 'b-none')
  assert.equal(n.label, '未获得')
  assert.equal(n.rarity, '')
  const up = badgeView({ code: 'A1-1', name: '甲', stars: 2, color: 'blue', open: true, version: '', update: { version: '2027 版', n: 3 } }) // M17-6
  assert.equal(up.update, '有新内容 · 补 3 题')
  assert.equal(up.version, '')
  assert.equal(n.update, '')
  assert.equal(badgeView({ code: 'A2-1', name: '丙', stars: 3, color: null, open: false }).label, '即将开放')
})

test('honorsView 已獲得排前、星級文案、先驅、佩戴', () => {
  const v = honorsView({
    routes: [{ route: 'A', route_name: 'AI 视觉设计', stars: 1, earned: 1, total: 3,
      pioneer: { rank: 7, of: 100 },
      badges: [{ code: 'x1', name: '一', stars: 1, color: null, open: true },
        { code: 'x2', name: '二', stars: 1, color: 'green', color_name: '平台初评', open: true, rarity: { text: '样本不足，暂不显示获得率' } }],
      super: [] }],
    titles: [{ key: 'stars:A', name: 'AI 视觉设计 · 一星' }, { key: 'pioneer:A', name: '先驱 · AI 视觉设计' }],
    worn: { key: 'stars:A', name: 'AI 视觉设计 · 一星' },
    super_note: '超级勋章（跨技能综合实操）即将开放',
  })
  assert.deepEqual(v.routes[0].badges.map((b) => b.code), ['x2', 'x1'])
  assert.match(v.routes[0].starLine, /路线 1 星/)
  assert.match(v.routes[0].pioneer, /第 7 名/)
  assert.equal(v.worn, 'AI 视觉设计 · 一星')
  assert.deepEqual(v.titles.map((t) => t.on), [true, false])
  assert.equal(nextTitleKey(v.titles, 'stars:A'), null)
  assert.equal(nextTitleKey(v.titles, 'pioneer:A'), 'pioneer:A')
  assert.match(honorsView({ routes: [{ route: 'B', route_name: 'b', stars: 0, earned: 0, total: 1, badges: [] }] }).routes[0].starLine, /还没有星级/)
  assert.deepEqual(honorsView(null).routes, [])
  assert.deepEqual(honorsView(null).renew, []) // 2026-12-13：首屏未載入時模板讀 renew.length，缺字段會報錯
})

test('頁面接線：路由、我的頁入口、接口', () => {
  const pages = JSON.parse(readFileSync(new URL('../src/pages.json', import.meta.url), 'utf8'))
  assert.ok(pages.pages.some((p) => p.path === 'pages/me/honors'))
  const me = readFileSync(new URL('../src/pages/me/index.vue', import.meta.url), 'utf8')
  assert.match(me, /pages\/me\/honors/) // 另有圖標格入口（hero.test.mjs）
  assert.match(me, /me\/honors\?script=hans/)
  const pg = readFileSync(new URL('../src/pages/me/honors.vue', import.meta.url), 'utf8')
  assert.match(pg, /me\/title\?script=hans/)
  assert.match(pg, /honorsView/)
})

test('M12-5（d）褪色與續證提示', async () => {
  const { renewList } = await import('../src/utils/honors.js')
  const f = badgeView({ code: 'A0-1', name: '甲', stars: 1, color: 'blue', color_name: '验证通过', open: true,
    renew: { state: 'faded', due_at: '2026-01-01T00:00:00+00:00', text: 'x' } })
  assert.equal(f.faded, true)
  assert.equal(f.cls, 'b-blue faded')
  assert.equal(f.color, BADGE_COLORS.blue) // 顏色不變
  assert.equal(f.renew, '已褪色 · 去续证')
  assert.equal(badgeView({ code: 'A', name: 'a', stars: 1, color: 'green', renew: { state: 'soon' } }).renew, '即将褪色 · 去续证')
  assert.equal(badgeView({ code: 'A', name: 'a', stars: 1, color: 'green', renew: { state: 'ok' } }).renew, '')
  // 未獲得的勳章即使帶 renew 也不褪色
  assert.equal(badgeView({ code: 'A', name: 'a', stars: 1, color: null, renew: { state: 'faded' } }).faded, false)
  const l = renewList([{ code: 'B', name: '乙', state: 'soon', due_at: '2027-01-01T00:00:00Z', text: 's' },
    { code: 'C 1', name: '丙', state: 'faded', due_at: '2027-02-01T00:00:00Z', text: 'f' }])
  assert.deepEqual(l.map((x) => x.code), ['C 1', 'B'])
  assert.equal(l[0].url, '/pages/skills/detail?code=C%201')
  assert.equal(l[1].due, '2027-01-01')
  const v = honorsView({ routes: [{ route: 'A', route_name: 'x', stars: 0, earned: 1, total: 2, faded: 1, renew_soon: 0, badges: [] }], renew: [] })
  assert.equal(v.routes[0].fadeLine, '1 枚已褪色')
  assert.deepEqual(v.renew, [])
  const page = readFileSync(new URL('../src/pages/me/honors.vue', import.meta.url), 'utf8')
  assert.ok(page.includes('view.renew') && page.includes('goSkill') && page.includes('.faded .medal'))
})
