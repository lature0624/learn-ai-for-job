// M4-3b 作品驗證題作答頁純函數測試（2026-12-01）：倒計時文案、預檢、成品對應、草稿、本地機器檢查、保存狀態。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  acceptExt, fmtLeft, fmtSize, precheck, usageLine, fromDraft, draftBody, checkLinks, assign, unassign, dropId,
  delivView, localCheck, isDirty, saveText, savedGenIds, genKinds,
  aiFresh, aiSummary, useAi, overwrites, workPrompt,
} from '../src/utils/work.js'
import { resultView, lastAttemptText } from '../src/utils/test.js'

const types = { jpg: { media: 'image', max_mb: 10 }, png: { media: 'image', max_mb: 10 }, webp: { media: 'image', max_mb: 10 },
  mp4: { media: 'video', max_mb: 50 }, mov: { media: 'video', max_mb: 50 }, pdf: { media: 'doc', max_mb: 10 },
  txt: { media: 'doc', max_mb: 1 }, psd: { media: 'project', max_mb: 50 }, zip: { media: 'project', max_mb: 50 } }
const W = (items = [], used = 0) => ({
  items, limits: { max_files: 20, max_total_mb: 200, used_bytes: used, types, note_min: 20, links_max: 5 },
  deliverables: [{ no: 1, name: '主图', media: 'image', spec: '1080x1080' }, { no: 2, name: '短片', media: 'video', spec: '5 秒' }],
})
const img = (id, role = 'final') => ({ id, role, media: 'image', name: `a${id}.png`, size_bytes: 1000 })
const vid = (id) => ({ id, role: 'final', media: 'video', name: `v${id}.mp4`, size_bytes: 2_000_000 })

test('倒計時：≥1 小時顯示小時分，否則 mm:ss', () => {
  assert.equal(fmtLeft(48 * 3600), '剩 48 小时 0 分')
  assert.equal(fmtLeft(3600 + 61), '剩 1 小时 1 分')
  assert.equal(fmtLeft(59 * 60 + 5), '59:05')
  assert.equal(fmtLeft(-3), '00:00')
})

test('文件大小與用量文案', () => {
  assert.equal(fmtSize(1_250_000), '1.3MB')
  assert.equal(fmtSize(35_000), '35KB')
  assert.equal(fmtSize(10), '1KB')
  assert.equal(usageLine(W([img(1)], 12_500_000)), '已传 1/20 个 · 12.5MB/200MB')
})

test('可選擴展名：成品只有圖片視頻', () => {
  assert.ok(acceptExt('final').includes('.mov'))
  assert.ok(!acceptExt('final').includes('.zip'))
  assert.ok(acceptExt('process').includes('.zip') && acceptExt('process').includes('.md'))
})

test('預檢：類型、成品限圖片視頻、單個大小、個數、合計', () => {
  assert.equal(precheck({ name: 'x.PNG', size: 100 }, 'final', W()).ok, true)
  assert.equal(precheck({ name: 'x.jpeg', size: 100 }, 'final', W()).ok, true)
  assert.match(precheck({ name: 'x.exe', size: 100 }, 'process', W()).msg, /不支持/)
  assert.match(precheck({ name: 'x.zip', size: 100 }, 'final', W()).msg, /成品只能是图片或视频/)
  assert.equal(precheck({ name: 'x.zip', size: 100 }, 'process', W()).ok, true)
  assert.match(precheck({ name: 'x.png', size: 11_000_000 }, 'final', W()).msg, /PNG 文件不能超过 10MB/)
  assert.match(precheck({ name: 'x.txt', size: 0 }, 'process', W()).msg, /空/)
  assert.match(precheck({ name: 'x.mp4', size: 40_000_000 }, 'final', W([], 170_000_000)).msg, /合计不能超过 200MB/)
  const full = W(Array.from({ length: 20 }, (_, i) => img(i + 1)))
  assert.match(precheck({ name: 'x.png', size: 1 }, 'final', full).msg, /最多上传 20 个/)
})

test('成品對應：同一文件只對應一項、每項最多 4、取消、刪除後移除', () => {
  let d = assign({}, 1, 5)
  assert.deepEqual(d, { 1: [5] })
  d = assign(d, 2, 5)
  assert.deepEqual(d, { 1: [], 2: [5] })
  d = [6, 7, 8, 9, 10].reduce((acc, id) => assign(acc, 1, id), d)
  assert.deepEqual(d['1'], [6, 7, 8, 9])
  assert.deepEqual(unassign(d, 1, 7)['1'], [6, 8, 9])
  assert.deepEqual(dropId(d, 5)['2'], [])
})

test('成品清單顯示：已對應文件、可選文件只列類型相符且未用的成品', () => {
  const w = W([img(1), img(2), vid(3), img(4, 'process')])
  const v = delivView(w, { 1: [1] })
  assert.deepEqual(v[0].files.map((f) => f.id), [1])
  assert.deepEqual(v[0].options.map((f) => f.id), [2])
  assert.deepEqual(v[1].options.map((f) => f.id), [3])
  assert.equal(v[1].kind, '视频')
})

test('草稿：讀入與提交內容（鏈接按行拆分）、改動判斷', () => {
  const st = fromDraft({ note: 'n', record: 'r', links: ['https://a.cn', 'https://b.cn'], deliverables: { 1: [1] }, saved_at: 'x' })
  assert.equal(st.linksText, 'https://a.cn\nhttps://b.cn')
  const body = draftBody({ ...st, linksText: ' https://a.cn \n\n https://b.cn ' })
  assert.deepEqual(body, { note: 'n', record: 'r', links: ['https://a.cn', 'https://b.cn'], deliverables: { 1: [1] } })
  assert.equal(isDirty(st, draftBody(st)), false)
  assert.equal(isDirty({ ...st, note: 'm' }, draftBody(st)), true)
  assert.deepEqual(draftBody(fromDraft(null)), { note: '', record: '', links: [], deliverables: {} })
})

test('鏈接檢查', () => {
  assert.equal(checkLinks(''), '')
  assert.equal(checkLinks('https://a.cn\nhttp://b.cn'), '')
  assert.match(checkLinks('ftp://a'), /http/)
  assert.match(checkLinks('https://a\nhttps://b\nhttps://c\nhttps://d\nhttps://e\nhttps://f'), /最多 5 条/)
})

test('本地機器檢查：與後端口徑一致', () => {
  const w = W([img(1), vid(3)])
  const long = '这是一段足够长的制作说明，超过二十个字了，用来测试。'
  let c = localCheck(w, { note: long, record: '', deliv: { 1: [1], 2: [3] } })
  assert.equal(c.ok, false)
  assert.deepEqual(c.checks.map((x) => x.ok), [true, true, false, true])
  c = localCheck(w, { note: long, record: long, deliv: { 1: [1], 2: [3] } })
  assert.equal(c.ok, true)
  c = localCheck(W([img(1), vid(3), img(9, 'process')]), { note: '短', record: '', deliv: { 1: [1] } })
  assert.deepEqual(c.checks.map((x) => x.ok), [true, false, true, false])
  assert.equal(c.checks[1].name, '成品 2「短片」已上传视频')
})

test('保存狀態文案（北京時間）', () => {
  assert.equal(saveText('saving'), '正在保存…')
  assert.equal(saveText('error'), '保存失败，稍后自动重试')
  assert.equal(saveText('saved', ''), '内容会自动保存')
  assert.equal(saveText('saved', '2026-12-01T02:05:00+00:00'), '已自动保存 10:05')
})

test('作品題結果：機器檢查＋待評分；上次結果待评分', () => {
  const r = resultView({ passed: null, pending_ai: true, machine_check: [{ name: 'a', ok: true }], reason: '已交卷' })
  assert.equal(r.title, '已交卷，待评分')
  assert.equal(resultView({ passed: false, pending_ai: false, machine_check: [{ name: 'a', ok: false }] }).title, '未通过')
  assert.equal(lastAttemptText({ status: 'submitted', passed: null }), '上次测试：待评分')
})

test('M4-3c 題內生成：算過程證據、已存為成品、可生成類型', () => {
  const w = { items: [{ id: 1, role: 'final', media: 'image', name: '题内生成-12.jpg' }, { id: 2, role: 'final', media: 'image', name: 'a.png' },
    { id: 3, role: 'process', media: 'image', name: '题内生成-13.jpg' }],
  deliverables: [{ no: 1, name: '封面', media: 'image' }], limits: { note_min: 20 } }
  const st = { note: '', record: '', deliv: {} }
  const W2 = { ...w, items: w.items.filter((i) => i.role === 'final') }
  assert.equal(localCheck(W2, st).checks[1].ok, false)
  assert.equal(localCheck(W2, st, 1).checks[1].ok, true)
  assert.equal(localCheck(W2, st, 1).checks[1].name, '提交了过程证据（过程文件、生成记录或题内生成）')
  assert.deepEqual([...savedGenIds(w)], [12])
  assert.deepEqual(genKinds({ usage: { attempt: { image: { used: 0, limit: 8 }, video: { used: 0, limit: 4 } } } }).map((k) => k.kind), ['image', 'video'])
  assert.deepEqual(genKinds({ usage: { attempt: { image: { used: 0, limit: 4 }, video: { used: 0, limit: 0 } } } }).map((k) => k.name), ['图片'])
  assert.deepEqual(genKinds(null), [])
})

test('M19-11 採用 AI 交的一版', () => {
  const w = { items: [{ id: 1 }, { id: 2 }, { id: 3 }], deliverables: [{ no: 1, name: '主图', media: 'image', spec: 'x' }], draft_ai: { n: 2, note: 'AI 说明', record: '', links: [], deliverables: { 1: [2, 9], 2: [3] } } }
  const st = { note: '我写的', record: '我的记录', linksText: 'https://a.cn', deliv: { 1: [1], 2: [2] } }
  assert.equal(aiFresh(w, 0), true)
  assert.equal(aiFresh(w, 2), false)
  assert.equal(aiFresh({}, 0), false)
  assert.deepEqual(aiSummary(w.draft_ai), { files: 3, note: 5 })
  const n = useAi(st, w)
  assert.deepEqual(n.deliv, { 1: [2], 2: [3] }) // 已刪的 9 不放
  assert.equal(n.note, 'AI 说明')
  assert.equal(n.record, '我的记录') // AI 沒寫的保留
  assert.equal(n.linksText, 'https://a.cn')
  assert.equal(draftBody(n).ai_n, 2)
  assert.equal(fromDraft(draftBody(n)).ai_n, 2)
  assert.equal(overwrites(st, w.draft_ai), true)
  assert.equal(overwrites({ note: '', record: '我的记录' }, w.draft_ai), false)
  const p = workPrompt({ title: '海报', stem: '做海报', brief: { goal: '卖货', must_not: ['人物'] }, work: w, process_required: ['提示词'] })
  assert.ok(p.includes('1. 主图（图片）：x') && p.includes('不能有：人物') && p.includes('过程证据：提示词'))
})
