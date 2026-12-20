// M8-1 我的積分頁純函數測試（2026-12-02）：正負號、兌換附技能代碼、空摘要。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { ledgerItem, pointsView } from '../src/utils/points.js'

test('流水顯示', () => {
  assert.deepEqual(ledgerItem({ delta: 1, label: '学习链接被点赞', at: '2026-12-02T00:30:00Z' }),
    { amount: '+1', label: '学习链接被点赞', when: '12月2日 08:30', minus: false })
  const x = ledgerItem({ delta: -20, label: '兑换额外测试次数', skill_code: 'A1-3', at: null })
  assert.equal(x.amount, '-20'); assert.equal(x.minus, true); assert.equal(x.label, '兑换额外测试次数（A1-3）')
})

test('積分頁', () => {
  assert.equal(pointsView(null), null)
  const v = pointsView({ balance: 25, exchange_cost: 20, items: [{ delta: 8, label: '完成同行评审' }] })
  assert.equal(v.balance, 25); assert.equal(v.items[0].amount, '+8')
})
