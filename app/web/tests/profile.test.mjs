// 用途：M19-13 個人資料前端純函數測試（2026-12-20）。
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { blankEntry, entryItem, profileSections, thisMonth, validateEntry } from '../src/utils/profile.js'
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
  assert.deepEqual(profileSections(d).map((s) => s.key), ['project', 'education'])
  assert.equal(profileSections(d, true).length, 3)
  assert.equal(profileSections(d)[1].items[0].meta, '本科在读 · 2024–2028')
  assert.deepEqual(publicView({ profile: null }).profile, [])
  assert.equal(publicView({ profile: d }).profile.length, 2)
})

test('入口和頁面登記', () => {
  const src = (p) => readFileSync(new URL(`../src/${p}`, import.meta.url), 'utf8')
  assert.ok(src('pages.json').includes('"pages/profile/index"'))
  assert.ok(src('pages/me/index.vue').includes('/pages/profile/index') && src('pages/profile/index.vue').includes('/pages/education/index'))
})
