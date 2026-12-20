// M3-2d 作答頁純函數測試（2026-12-01）：倒計時、座標換算、圈點增刪與上限、分類檢查、提交內容、結果摘要、頁面註冊。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  fmtClock, remainingAt, toRel, addMark, setCategory, removeMark, checkMarks, payload, submitText, resultView,
  testPageUrl,
} from '../src/utils/test.js'

test('倒計時格式與本地扣減', () => {
  assert.equal(fmtClock(299), '04:59')
  assert.equal(fmtClock(0), '00:00')
  assert.equal(fmtClock(-5), '00:00')
  assert.equal(remainingAt(300, 1000, 1000), 300)
  assert.equal(remainingAt(300, 1000, 62_500), 239)
  assert.equal(remainingAt(10, 0, 999_999), 0)
})

test('點擊座標 → 相對位置；畫面外與無效矩形返回 null', () => {
  const rect = { left: 10, top: 100, width: 200, height: 100 }
  assert.deepEqual(toRel({ x: 110, y: 150 }, rect), { x: 0.5, y: 0.5 })
  assert.deepEqual(toRel({ x: 10, y: 100 }, rect), { x: 0, y: 0 })
  assert.deepEqual(toRel({ x: 76.6666, y: 133.3333 }, rect), { x: 0.3333, y: 0.3333 })
  assert.equal(toRel({ x: 5, y: 150 }, rect), null)
  assert.equal(toRel({ x: 50, y: 150 }, { left: 0, top: 0, width: 0, height: 10 }), null)
})

test('圈點：新增不改原數組、上限 5、視頻帶時間、改類別、刪除', () => {
  let ms = []
  for (let i = 0; i < 5; i++) {
    const r = addMark(ms, { x: 0.1 * i, y: 0.2 })
    assert.equal(r.error, null)
    assert.notEqual(r.marks, ms)
    ms = r.marks
  }
  const full = addMark(ms, { x: 0.9, y: 0.9 })
  assert.equal(full.marks.length, 5)
  assert.match(full.error, /最多圈 5 处/)
  assert.equal(addMark([], null).marks.length, 0)
  const v = addMark([], { x: 0.5, y: 0.5 }, 5, 3.04).marks
  assert.equal(v[0].t, 3)
  ms = setCategory(ms, 1, '手部畸形')
  assert.equal(ms[1].category, '手部畸形')
  assert.equal(ms[0].category, null)
  ms = removeMark(ms, 0)
  assert.equal(ms.length, 4)
  assert.equal(ms[0].category, '手部畸形')
})

test('提交前檢查與提交內容：圖片不帶 t、視頻帶 t', () => {
  assert.deepEqual(checkMarks([]), { ok: true, msg: '' })
  assert.equal(checkMarks([{ x: 0, y: 0, category: 'a' }, { x: 1, y: 1, category: null }]).msg, '第 2 处还没选问题类型')
  const marks = [{ x: 0.1, y: 0.2, category: '文字乱码', t: 2, extra: 1 }]
  assert.deepEqual(payload(marks, 'image'), [{ x: 0.1, y: 0.2, category: '文字乱码' }])
  assert.deepEqual(payload(marks, 'video'), [{ x: 0.1, y: 0.2, category: '文字乱码', t: 2 }])
  assert.equal(submitText([], false), '这一项没问题，下一项')
  assert.equal(submitText([], true), '这一项没问题并交卷')
  assert.equal(submitText([{}, {}], false), '提交这一项（2 处）')
  assert.equal(submitText([{}], true), '提交这一项（1 处）并交卷')
})

test('結果摘要：通過、未通過、作廢、未結束', () => {
  assert.equal(resultView(null), null)
  const ok = resultView({ passed: true, precision: 0.857, recall: 1, category_accuracy: 0.5, fp: 1, fn: 0,
    thresholds: { precision: 0.8, recall: 0.8 }, by_category: { 手部畸形: { total: 2, found: 2 } } })
  assert.equal(ok.title, '通过')
  assert.equal(ok.precision, '86%')
  assert.equal(ok.recall, '100%')
  assert.equal(ok.categoryAccuracy, '50%')
  assert.deepEqual(ok.byCat, [{ name: '手部畸形', found: 2, total: 2 }])
  const bad = resultView({ passed: false, precision: 1, recall: 0.5, category_accuracy: null, fp: 0, fn: 3 })
  assert.equal(bad.title, '未通过')
  assert.equal(bad.categoryAccuracy, '—')
  assert.equal(bad.missed, 3)
  const ex = resultView({ passed: false, expired: true, reason: '超时未交卷，本次作答作废' })
  assert.equal(ex.expired, true)
  assert.match(ex.reason, /作废/)
})

test('作答頁已註冊、地址正確、詳情頁入口跳作答頁', () => {
  assert.equal(testPageUrl('A1-3', 'hk'), '/pages/test/index?skill=A1-3&region=hk')
  const pages = JSON.parse(readFileSync(new URL('../src/pages.json', import.meta.url)))
  assert.ok(pages.pages.some((p) => p.path === 'pages/test/index'))
  const detail = readFileSync(new URL('../src/pages/skills/detail.vue', import.meta.url), 'utf8')
  assert.match(detail, /testPageUrl\(/)
})

// ---- M3-4 結果頁 ----
import { resultPageUrl, reportView, lastAttemptText } from '../src/utils/test.js'

test('結果頁：漏掉的問題和原因、弱項、下一題時間、階梯', () => {
  const v = reportView({
    missed: [{ item_no: 1, category: '文字乱码', where: '画面中间', reason: '招牌字乱码' }],
    false_marks: [{ item_no: 2, category: '手指', where: '画面左上' }],
    weak: [{ category: '文字乱码', found: 0, total: 1, wrong_type: 0 }],
    learn: { topics: ['6 类常见失真'], links: [], note: '技能详情页有学习视频推荐' },
    next: { allowed: false, next_at: '2026-12-01T02:00:00+00:00', reason: '上次未通过' },
    stage: { code: 'passed_1', name: '已过 1 题', passed_count: 1,
      change: { before: 'not_started', before_name: '未开始', after: 'passed_1', after_name: '已过 1 题', upgraded: true } },
    stages: [{ code: 'not_started', name: '未开始' }, { code: 'passed_1', name: '已过 1 题' }],
  })
  assert.deepEqual(v.missed, [{ head: '第 1 项 · 文字乱码 · 画面中间', reason: '招牌字乱码' }])
  assert.deepEqual(v.falseMarks, ['第 2 项 · 手指 · 画面左上'])
  assert.equal(v.weak[0].text, '找到 0 / 1')
  assert.equal(v.next, '12月1日 10:00 后可做下一题（上次未通过）')
  assert.deepEqual(v.stage, { up: true, text: '状态升级：未开始 → 已过 1 题' })
  assert.deepEqual(v.ladder.map((s) => s.on), [false, true])
  const v2 = reportView({ next: { allowed: true }, stage: { code: 'not_started', name: '未开始', passed_count: 0, change: null } })
  assert.equal(v2.next, '现在就可以做下一题')
  assert.equal(v2.stage.up, false)
  assert.equal(reportView(null), null)
})

test('上次結果文案與結果頁地址', () => {
  assert.equal(lastAttemptText(null), '')
  assert.equal(lastAttemptText({ status: 'submitted', passed: true, finished_at: '2026-12-01T02:00:00Z' }), '上次测试：通过（12月1日 10:00）')
  assert.equal(lastAttemptText({ status: 'expired', passed: false }), '上次测试：已作废')
  assert.equal(resultPageUrl(7, 'A1-3', 'hk'), '/pages/test/index?skill=A1-3&region=hk&attempt=7')
})

// M10-5（2026-12-04）題圖預載：用預載 blob、選下一項、釋放已用完的項；頁面用 curMedia 顯示
import { mediaSrc, preloadTarget, staleItems } from '../src/utils/test.js'

test('M10-5 題圖預載純函數', () => {
  const cur = { item_no: 2, media_url: '/api/test/media/9/2?sig=x' }
  assert.equal(mediaSrc({}, cur), cur.media_url)
  assert.equal(mediaSrc({ 2: 'blob:abc' }, cur), 'blob:abc')
  assert.equal(mediaSrc({}, null), '')
  const att = { status: 'active', current: cur, next_media_url: '/api/test/media/9/3?sig=y' }
  assert.deepEqual(preloadTarget(att, {}, new Set()), { no: 3, url: att.next_media_url })
  assert.equal(preloadTarget(att, { 3: 'blob:z' }, new Set()), null)
  assert.equal(preloadTarget(att, {}, new Set([3])), null)
  assert.equal(preloadTarget({ ...att, next_media_url: undefined }, {}, new Set()), null) // 最後一項
  assert.equal(preloadTarget({ ...att, status: 'submitted' }, {}, new Set()), null)
  assert.deepEqual(staleItems({ 1: 'a', 2: 'b', 3: 'c' }, att), [1])
  assert.deepEqual(staleItems({ 2: 'b', 3: 'c' }, { status: 'submitted' }).sort(), [2, 3])
  const vue = readFileSync(new URL('../src/pages/test/index.vue', import.meta.url), 'utf8')
  assert.equal((vue.match(/:src="curMedia"/g) || []).length, 2)
  assert.match(vue, /preloadNext\(\)/)
  assert.match(vue, /revokeObjectURL/)
})
