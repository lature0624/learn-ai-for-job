// M10-8 意見反饋前端純函數測試（2026-12-05）：限制與後端一致、表單校驗、截圖預檢、來源頁過濾。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { FB_CATEGORIES, FB_LIMITS, fromPage, precheckShot, validateFeedback } from '../src/utils/feedback.js'

test('限制和後端一致', () => {
  const src = readFileSync(new URL('../../server/pathpilot/feedback.py', import.meta.url), 'utf8')
  const m = src.match(/^BODY_MIN, BODY_MAX = (\d+), (\d+)/m)
  assert.deepEqual(m.slice(1).map(Number), [FB_LIMITS.bodyMin, FB_LIMITS.bodyMax])
  assert.equal(Number(src.match(/^DAILY_MAX = (\d+)/m)[1]), FB_LIMITS.daily)
  assert.equal(Number(src.match(/^SHOT_MB = (\d+)/m)[1]), FB_LIMITS.shotMb)
  assert.equal(Number(src.match(/^PAGE_MAX = (\d+)/m)[1]), FB_LIMITS.pageMax)
  for (const c of FB_CATEGORIES) assert.ok(src.includes(`"${c.code}": "${c.name}"`))
})

test('表單校驗', () => {
  assert.deepEqual(validateFeedback({ category: 'bug', body: ' 页面打不开了 ', page: '/pages/me/index' }).body,
    { category: 'bug', body: '页面打不开了', page: '/pages/me/index' })
  assert.match(validateFeedback({ category: '', body: '页面打不开了' }).error, /类型/)
  assert.match(validateFeedback({ category: 'bug', body: '太短' }).error, /至少/)
  assert.match(validateFeedback({ category: 'bug', body: '字'.repeat(1001) }).error, /最多/)
  assert.ok(validateFeedback({ category: 'other', body: '😀'.repeat(1000) }).ok) // 按字計，不按 UTF-16
})

test('截圖預檢與來源頁', () => {
  assert.ok(precheckShot({ name: 'a.PNG', size: 1000 }).ok)
  assert.match(precheckShot({ name: 'a.pdf', size: 10 }).msg, /JPG/)
  assert.match(precheckShot({ name: 'a.jpg', size: 6e6 }).msg, /5MB/)
  assert.equal(fromPage({ from: encodeURIComponent('/pages/skills/detail?code=A1-3') }), '/pages/skills/detail')
  assert.equal(fromPage({ from: 'https://evil.example/x' }), '')
  assert.equal(fromPage({}), '')
})
