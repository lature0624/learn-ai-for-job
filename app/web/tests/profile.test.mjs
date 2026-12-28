// 用途：M19-13 個人資料前端純函數測試（2026-12-20）。
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { basicMeta, blankEntry, entryItem, profileSections, publishGap, stepsView, thisMonth, validateBasic, validateEntry, workState } from '../src/utils/profile.js'
import { publicView } from '../src/utils/card.js'

const YM = '2026-12'
const W = { ...blankEntry('work', YM), name: ' 示例科技 ', role: '设计师', start_ym: '2024-03' }
const P = { ...blankEntry('project', YM), name: '校园导航', url: 'https://example.com/a' }

test('表單校驗：工作要填崗位，項目角色和鏈接選填', () => {
  assert.deepEqual(validateEntry(W, YM).body, { kind: 'work', name: '示例科技', role: '设计师', start_ym: '2024-03', end_ym: '', summary: '', url: '' })
  assert.equal(validateEntry(P, YM).ok, true)
  assert.equal(validateEntry({ ...W, url: 'https://a.cn' }, YM).body.url, '')
  for (const bad of [{ name: '甲' }, { role: '' }, { role: '字'.repeat(31) }, { start_ym: '2027-01' }, { end_ym: '2024-02' }, { end_ym: '2027-01' }, { summary: '字'.repeat(301) }]) {
    assert.equal(validateEntry({ ...W, ...bad }, YM).ok, false, JSON.stringify(bad))
  }
  assert.equal(validateEntry({ ...P, url: 'javascript:alert(1)' }, YM).ok, false)
  assert.equal(thisMonth(new Date(2026, 0, 5)), '2026-01')
})

test('列表顯示：標明本人填寫或驗證方式；非網址鏈接不顯示', () => {
  const v = entryItem({ ...W, name: '示例科技', status: 'verified', status_name: '已验证', method_name: '公司邮箱' })
  assert.deepEqual([v.title, v.meta, v.tag, v.verified], ['示例科技 · 设计师', '2024.03–至今', '已验证 · 公司邮箱', true])
  const p = entryItem({ ...P, end_ym: '2026-12', status: 'self', status_name: '本人填写', method_name: '' })
  assert.deepEqual([p.title, p.meta, p.tag, p.host], ['校园导航', '2026.12', '本人填写', 'example.com'])
  assert.equal(entryItem({ ...P, url: 'javascript:alert(1)' }).url, '')
})

test('分段：僱主頁不出空段，沒打開開關時沒有', () => {
  const d = { work: [], project: [P], education: [{ school: '示例大学', major: '设计', degree_name: '本科', studying: true, start_year: 2024, end_year: 2028, status: 'self', status_name: '本人填写' }] }
  assert.deepEqual(profileSections(d).map((s) => s.key), ['education', 'project'])
  assert.equal(profileSections(d, true).length, 4)
  assert.equal(profileSections(d)[0].items[0].meta, '本科在读 · 2024–2028')
  assert.deepEqual(publicView({ profile: null }).profile, [])
  assert.equal(publicView({ profile: d }).profile.length, 2)
})

test('入口和頁面登記', () => {
  const src = (p) => readFileSync(new URL(`../src/${p}`, import.meta.url), 'utf8')
  assert.ok(src('pages.json').includes('"pages/profile/index"'))
  assert.ok(src('pages/me/index.vue').includes('/pages/profile/index') && src('pages/profile/index.vue').includes('/pages/education/index'))
})

test('M20 作品：鏈接必填，不要時間和角色；顯示對應技能', () => {
  const w = { ...blankEntry('portfolio', YM), name: '门店海报', url: 'https://example.com/p', skill_code: 'A0-2' }
  assert.deepEqual(validateEntry(w, YM).body, { kind: 'portfolio', name: '门店海报', role: '', start_ym: '', end_ym: '', summary: '', url: 'https://example.com/p', skill_code: 'A0-2' })
  assert.equal(validateEntry({ ...w, url: '' }, YM).error, '请填写作品链接')
  assert.equal(validateEntry({ ...w, name: '字' }, YM).ok, false)
  assert.deepEqual([entryItem({ ...w, skill_name: '版式' }).meta, entryItem(w).meta], ['版式', ''])
})

test('M21 作品發佈：缺什麼、狀態顯示', () => {
  assert.match(publishGap({ skill_code: '', summary: '' }), /技能/)
  assert.match(publishGap({ skill_code: 'A1-3', summary: '太短' }), /10 字/)
  assert.equal(publishGap({ skill_code: 'A1-3', summary: '我负责排版和配色，用在社团招新' }), '')
  assert.deepEqual(workState({ post: null }), { text: '仅自己可见', on: false, id: 0 })
  assert.equal(workState({ post: { id: 3, status: 'active', replies: 2 } }).text, '已发布 · 2 条点评')
  assert.match(workState({ post: { id: 3, status: 'pending', replies: 0 } }).text, /审核中/)
})

test('M21 基本信息：校驗、四步、僱主頁', () => {
  assert.deepEqual(validateBasic({ nickname: ' 小林 ' }).body, { nickname: '小林', city: '', intro: '', seeking: '' })
  assert.equal(validateBasic({ intro: '字'.repeat(201) }).ok, false)
  const v = stepsView([{ code: 'basic', done: true }, { code: 'education', done: false }])
  assert.deepEqual([v.done, v.total, v.next.code], [1, 2, 'education'])
  assert.equal(stepsView([{ code: 'basic', done: true }]).next, null)
  const basic = { nickname: '小林', city: '广州', seeking: 'intern', seeking_name: '找实习', intro: '会做海报' }
  assert.equal(basicMeta(basic), '广州 · 找实习')
  assert.deepEqual(profileSections({ basic }).map((s) => [s.key, s.items[0].title]), [['basic', '小林']])
  assert.ok(!profileSections({ basic }, true).some((s) => s.key === 'basic')) // 本人頁另有卡片
})
