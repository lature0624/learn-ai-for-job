// 用途：M17-4「前沿」頁純函數測試（2026-12-29）。
import test from 'node:test'
import assert from 'node:assert/strict'
import { firmsText, frontierView, weekText } from '../src/utils/frontier.js'

test('分組：空的不顯示，可按路線篩', () => {
  const d = { as_of: '2026-12-08', groups: { fresh: [], early: [{ name: 'Veo', routes: ['B'] }], top: [{ name: 'RAG', routes: ['D', 'B'] }], retire: [] } }
  assert.deepEqual(frontierView(d).map((g) => g.name), ['刚起步', '雇主要得最多'])
  assert.deepEqual(frontierView(d, 'D').map((g) => g.items[0].name), ['RAG'])
  assert.deepEqual(frontierView(null), [])
  assert.equal(weekText(d), '12 月 8 日更新')
  assert.equal(weekText({}), '')
  assert.equal(firmsText({ on: '2026-12-24', version: '2.1.358' }), '2.1.358 · 12 月 24 日')
  assert.equal(firmsText({ on: '2026-12-04', version: '' }), '12 月 4 日')
  assert.equal(firmsText({ firms: 9, markets: 1 }), '9 家雇主')
  assert.equal(firmsText({ firms: 9, markets: 3 }), '9 家雇主 · 3 个地区')
})
