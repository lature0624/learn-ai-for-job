// M13-2f 練習入口純函數測試（2026-12-11）
import test from 'node:test'
import assert from 'node:assert/strict'
import { emptyAnswers, letters, practiceUrl, resultView, toggle, unanswered , imgIsOption, imgLabel } from '../src/utils/practice.js'

test('練習頁地址', () => {
  assert.equal(practiceUrl('B0-4'), '/pages/practice/index?code=B0-4')
  assert.equal(practiceUrl('B0-4', 7), '/pages/practice/index?code=B0-4&qid=7')
})

test('單選、判斷替換；多選增刪排序', () => {
  assert.deepEqual(toggle('single', [1], 2), [2])
  assert.deepEqual(toggle('tf', [], 0), [0])
  assert.deepEqual(toggle('multi', [2], 0), [0, 2])
  assert.deepEqual(toggle('multi', [0, 2], 2), [0])
  assert.deepEqual(toggle('multi', undefined, 1), [1])
})

test('未作答檢查', () => {
  const a = emptyAnswers(3)
  assert.deepEqual(unanswered(a), [1, 2, 3])
  a[1] = [0]
  assert.deepEqual(unanswered(a), [1, 3])
})

test('結果視圖', () => {
  assert.equal(resultView(null), null)
  const v = resultView({ total: 2, right: 1, items: [
    { correct: true, mine: [1], answer: [1], explain: '因為' },
    { correct: false, mine: [], answer: [0, 2], explain: '' }] })
  assert.equal(v.summary, '答对 1 / 2 题（50%）')
  assert.equal(v.items[0].mark, '✓ 正确')
  assert.equal(v.items[1].mine, '你的答案：未作答')
  assert.equal(v.items[1].answer, '正确答案：A、C')
  assert.equal(letters([3]), 'D')
})

test('M15-4 選擇題正式微驗證結果視圖：逐題對錯、通過線、答案對照', async () => {
  const { resultView: rv } = await import('../src/utils/test.js')
  const v = rv({ passed: false, total: 2, right: 1, pass_line: 0.8, choice_items: [
    { correct: true, mine: [0], answer: [0], explain: '甲' }, { correct: false, mine: [], answer: [1, 2], explain: '' }] })
  assert.equal(v.choice, true)
  assert.equal(v.title, '未通过')
  assert.match(v.summary, /1 \/ 2/)
  assert.match(v.need, /80%/)
  assert.match(v.items[1].answer, /B、C/)
  assert.match(v.items[1].mine, /未作答/)
})

test('M16-3 選項就是圖片時可直接點圖；實物對照題不行', () => {
  const imgs = (ls) => ls.map((label) => ({ label, url: 'x' }))
  assert.equal(imgIsOption({ images: imgs(['1', '2']), options: ['图 1', '图 2'] }), true)
  assert.equal(imgIsOption({ images: imgs(['实物', '1', '2', '3']), options: ['图 1', '图 2', '图 3'] }), false)
  assert.equal(imgIsOption({ images: imgs(['1', '2']), options: ['换灯', '移灯'] }), false)
  assert.equal(imgIsOption({ options: ['图 1'] }), false)
  assert.equal(imgLabel('2'), '图 2')
  assert.equal(imgLabel('实物'), '实物')
})

test('題幹濾掉「不计入验证」說明，其他括號不動', async () => {
  const { stemText } = await import('../src/utils/practice.js')
  assert.equal(stemText('程序流程练习，共 5 小题（练习题，不计入验证）。'), '程序流程练习，共 5 小题。')
  assert.equal(stemText('看图（图 1）作答'), '看图（图 1）作答')
  assert.equal(stemText(undefined), '')
})
