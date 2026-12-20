// M12-3（b）榮耀分享與公開驗證前端測試（2026-12-07）：可分享清單、新榮耀比較、已分享表、分享層、驗證頁視圖與錯誤文案、頁面接線。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  heldHonors, loadSeenHonors, saveSeenHonors, newHonors, newHonorText, sharedMap, shareSheet, shareText,
  verifyView, verifyErrorText, dateText, SEEN_KEY,
} from '../src/utils/honorshare.js'

const raw = {
  routes: [
    { route: 'A', route_name: '设计', stars: 1, pioneer: { rank: 3, of: 100 }, badges: [
      { code: 'A0-1', name: '构图', color: 'blue', color_name: '验证通过' },
      { code: 'A0-2', name: '配色', color: 'green', color_name: '平台初评' },
      { code: 'A1-1', name: '海报', color: null },
    ] },
    { route: 'B', route_name: '视频', stars: 0, pioneer: null, badges: [{ code: 'B0-1', name: '剪辑', color: null }] },
  ],
}

function memStore() {
  const m = {}
  return { get: (k) => m[k] ?? null, set: (k, v) => { m[k] = v }, m }
}

test('heldHonors 只列已獲得，key 帶級別', () => {
  const h = heldHonors(raw)
  assert.deepEqual(h.map((x) => x.key), ['skill:A0-1:blue', 'skill:A0-2:green', 'stars:A:1', 'pioneer:A'])
  assert.equal(h[0].kind, 'skill')
  assert.equal(h[2].ref, 'A')
  assert.deepEqual(heldHonors(null), [])
})

test('新榮耀：首次只記錄；升級算新；排序先驅＞星級＞高階技能', () => {
  const s = memStore()
  const held = heldHonors(raw)
  assert.equal(loadSeenHonors(s), null)
  assert.deepEqual(newHonors(loadSeenHonors(s), held), [])
  saveSeenHonors(s, held)
  assert.deepEqual(newHonors(loadSeenHonors(s), held), [])
  const up = JSON.parse(JSON.stringify(raw))
  up.routes[0].badges[1].color = 'purple'
  up.routes[0].stars = 2
  const f = newHonors(loadSeenHonors(s), heldHonors(up))
  assert.deepEqual(f.map((x) => x.key), ['stars:A:2', 'skill:A0-2:purple'])
  assert.match(newHonorText(f), /设计 路线 2 星 等 2 项/)
  assert.equal(newHonorText([f[1]]), '获得新荣誉：配色 · 平台初评')
  assert.equal(newHonorText([]), '')
  s.set(SEEN_KEY, '{bad')
  assert.equal(loadSeenHonors(s), null)
})

test('sharedMap 與分享層', () => {
  assert.deepEqual(sharedMap({ items: [{ kind: 'skill', ref: 'A0-1', token: 't1' }] }), { 'skill:A0-1': 't1' })
  assert.deepEqual(sharedMap(null), {})
  const out = { token: 'tk', verify_url: 'https://x/#/pages/badge/verify?t=tk', ob3: '/api/badge/tk/ob3',
    image: { v: '/api/badge/tk/image?fmt=v', s: '/api/badge/tk/image?fmt=s' },
    honor: { name: '构图', color_name: '验证通过', stars: 1, rarity: '全站 2% 用户获得' } }
  const v = shareSheet(out)
  assert.equal(v.img, out.image.v)
  assert.equal(shareSheet(out, 's').img, out.image.s)
  assert.equal(v.sub, '验证通过 · ★ · 全站 2% 用户获得')
  assert.match(v.note, /匿名编号/)
  assert.equal(shareText(v), '我在 Transkill 获得「构图」，验证：https://x/#/pages/badge/verify?t=tk')
  assert.equal(shareSheet(null), null)
})

test('驗證頁視圖與錯誤文案', () => {
  const d = { valid: true, kind: 'skill', issued_at: '2026-12-06T20:00:00+00:00',
    holder: { name: 'Transkill 用户', ref: 'abc123', title: '设计一星' },
    honor: { name: '构图', color: 'blue', color_name: '验证通过', stars: 1, route_name: '设计', rarity: '' },
    criteria: '通过平台题目与 3 位同行评审', en: { name: 'Composition · Verified', level: 'Verified' },
    image: { v: '/img' }, ob3: '/ob3', issuer: { name: 'Transkill' } }
  const v = verifyView(d)
  assert.equal(v.kindName, '技能勋章')
  assert.equal(v.color, '#3d8bff')
  assert.equal(v.issued, '2026-12-07')
  assert.equal(v.holder, 'Transkill 用户 #abc123')
  assert.equal(v.stars, '★')
  assert.equal(verifyView({ ...d, kind: 'stars', honor: { ...d.honor, color: 'gold' } }).color, '#e8b100')
  assert.equal(verifyView(null), null)
  assert.equal(verifyView({ valid: false }), null)
  assert.match(verifyErrorText({ status: 404 }), /不存在/)
  assert.match(verifyErrorText({ status: 410, code: 'lapsed' }), /不满足/)
  assert.match(verifyErrorText({ status: 410, code: 'revoked' }), /撤回/)
  assert.match(verifyErrorText({ status: 500 }), /稍后/)
  assert.equal(dateText(''), '')
})

test('頁面接線：驗證頁註冊、勳章頁分享層、驗證頁不含手機號字段', () => {
  const pages = JSON.parse(readFileSync(new URL('../src/pages.json', import.meta.url), 'utf8'))
  assert.ok(pages.pages.some((p) => p.path === 'pages/badge/verify'))
  const h = readFileSync(new URL('../src/pages/me/honors.vue', import.meta.url), 'utf8')
  for (const k of ['me/honors/share?', 'me/honors/shares', 'me/honors/share/${', '撤回分享', '复制验证链接', '保存图片', 'newHonors(', '/pages/badge/verify?t=']) assert.ok(h.includes(k), k)
  const v = readFileSync(new URL('../src/pages/badge/verify.vue', import.meta.url), 'utf8')
  assert.ok(v.includes('badge/${encodeURIComponent(t)}?script=hans'))
  assert.ok(!/phone|手机号/.test(v.replace(/<!--[\s\S]*?-->/g, '')))
  // 與後端 VERIFY_PATH 一致
  const py = readFileSync(new URL('../../server/pathpilot/honor_share.py', import.meta.url), 'utf8')
  assert.ok(py.includes('VERIFY_PATH = "/pages/badge/verify?t="'))
})
