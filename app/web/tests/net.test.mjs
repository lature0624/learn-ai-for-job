// App 網絡層（2026-12-20）
import test from 'node:test'
import assert from 'node:assert/strict'
import { absData, apiUrl, API_ORIGIN } from '../src/utils/net.js'

const O = 'https://x.test'
test('網頁版：地址和數據原樣', () => {
  assert.equal(API_ORIGIN, '')
  const d = { url: '/api/a' }
  assert.equal(apiUrl('/api/a'), '/api/a'); assert.equal(absData(d), d)
})
test('App：只補 /api/ 開頭的地址，嵌套也補；本機素材、外鏈、普通文字不動', () => {
  assert.equal(apiUrl('/api/a?b=1', O), O + '/api/a?b=1')
  assert.deepEqual(absData({ a: [{ u: '/api/q.jpg' }], s: '/static/x.png', e: 'https://b.cn/api/x', t: '接口 /api/x', n: null, k: 3 }, O),
    { a: [{ u: O + '/api/q.jpg' }], s: '/static/x.png', e: 'https://b.cn/api/x', t: '接口 /api/x', n: null, k: 3 })
})

test('頁面不直接寫 /api/ 相對地址：App 裡要經 apiUrl 補全', async () => {
  const { readdirSync, readFileSync } = await import('node:fs')
  const root = new URL('../src/', import.meta.url)
  const bad = readdirSync(root, { recursive: true }).filter((f) => /\.(vue|js)$/.test(f))
    .flatMap((f) => readFileSync(new URL(f, root), 'utf8').split('\n').filter((l) => /\burl: *['"`]\/api\//.test(l)).map((l) => `${f}: ${l.trim()}`))
  assert.deepEqual(bad, [])
})
