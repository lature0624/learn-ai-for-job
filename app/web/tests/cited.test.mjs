// M13-2（b）引用題出處顯示測試（2026-12-11）
import test from 'node:test'
import assert from 'node:assert/strict'
import { citedView, safeUrl } from '../src/utils/cited.js'

test('非引用題不顯示', () => {
  assert.equal(citedView(null), null)
  assert.equal(citedView({}), null)
  assert.equal(citedView({ source: '' }), null)
})

test('引用題顯示來源、許可、原文鏈接、修改說明', () => {
  const v = citedView({ source: 'PartiPrompts', author: 'Google Research', license: 'Apache-2.0',
    url: 'https://github.com/google-research/parti', modified: '譯為中文並改為品牌簡報' })
  assert.equal(v.text, '本题改编自 PartiPrompts（Google Research）')
  assert.equal(v.license, '许可：Apache-2.0')
  assert.equal(v.url, 'https://github.com/google-research/parti')
  assert.match(v.modified, /修改说明/)
})

test('非 https 鏈接不可點', () => {
  assert.equal(safeUrl('javascript:alert(1)'), '')
  assert.equal(safeUrl('http://x.com'), '')
  assert.equal(citedView({ source: 'X', url: 'javascript:1' }).url, '')
  assert.equal(citedView({ source: 'X' }).modified, '已修改')
})
