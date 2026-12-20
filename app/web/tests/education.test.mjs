// 用途：M19-12 教育背景前端純函數測試（2026-12-20）。
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { blankEdu, eduItem, validateEdu, validateEduEmail, validateEduProof, yearOptions } from '../src/utils/education.js'

const F = { ...blankEdu(2026), school: ' 示例大学 ', major: '视觉传达' }

test('表單校驗：去空白；在讀和畢業的年份各自合理', () => {
  assert.deepEqual(validateEdu(F, 2026), { ok: true, error: '', body: { school: '示例大学', major: '视觉传达', degree: 'bachelor', studying: true, start_year: 2026, end_year: 2030 } })
  for (const bad of [{ school: '甲' }, { major: '' }, { degree: '' }, { end_year: 2025 }, { start_year: 2020, end_year: 2024 }, { studying: false }]) {
    assert.equal(validateEdu({ ...F, ...bad }, 2026).ok, false, JSON.stringify(bad))
  }
  assert.equal(validateEdu({ ...F, studying: false, start_year: 2020, end_year: 2024 }, 2026).ok, true)
})

test('年份選項：入學到今年，畢業可到十年後', () => {
  assert.equal(yearOptions('start', 2026)[0], 2026)
  assert.equal(yearOptions('end', 2026)[0], 2036)
  assert.equal(yearOptions('end', 2026).at(-1), 1950)
})

test('列表顯示：只有未驗證和未通過的可以去驗證', () => {
  const x = { id: 1, school: '示例大学', major: '设计', degree_name: '本科', studying: true, start_year: 2024, end_year: 2028, status: 'self', status_name: '本人填写' }
  const v = eduItem(x)
  assert.equal(v.title, '示例大学 · 设计')
  assert.equal(v.meta, '本科在读 · 2024–2028')
  assert.deepEqual(v.files, [])
  assert.deepEqual(['self', 'rejected', 'pending', 'verified'].map((status) => eduItem({ ...x, status }).canVerify), [true, true, false, false])
})

test('郵箱和證明提交校驗', () => {
  assert.equal(validateEduEmail(' A@PKU.edu.cn ').email, 'a@pku.edu.cn')
  assert.equal(validateEduEmail('abc').ok, false)
  assert.equal(validateEduProof('chsi', 0, true).ok, false)
  assert.equal(validateEduProof('chsi', 1, false).ok, false)
  assert.deepEqual(validateEduProof('chsi', 1, true).body, { kind: 'chsi', masked: true })
})

test('入口和頁面登記', () => {
  const src = (p) => readFileSync(new URL(`../src/${p}`, import.meta.url), 'utf8')
  assert.ok(src('pages.json').includes('"pages/education/index"'))
  assert.ok(src('pages/profile/index.vue').includes('/pages/education/index') && src('pages/identity/index.vue').includes('/pages/education/index'))
})
