// M6-6 同行評審前端純函數測試（2026-12-02）：資格行、任務行、校準視圖與結果、評審表單校驗與提交內容、圈點、申訴、待同行。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  grantRow, hoursText, taskRow, calibView, calibResultText, emptyForm, formErrors, formBody, localVerdict,
  boxAt, addPeerMark, marksOf, markStyle, materialDeliv, precheckView, appealError, appealView, peerPendingText, MARKS_MAX,
} from '../src/utils/review.js'
import { sourcesView } from '../src/utils/skills.js'

const mode = { verified: 3, need: 10, peer_open: false }
const base = { skill_code: 'A1-3', skill_name: '图片质检', stage_name: '平台初评', mode, can_review: false }

test('資格行：可申請／待校準／可接單／暫停／不可申請', () => {
  const a = grantRow({ ...base, eligible: true, reason: '', grant: null })
  assert.equal(a.action, 'apply'); assert.equal(a.status, '未申请');
  const c = grantRow({ ...base, eligible: false, grant: { status: 'calibrating', status_name: '待校准', senior: false } })
  assert.equal(c.action, 'calib'); assert.equal(c.status, '待校准')
  const t = grantRow({ ...base, can_review: true, grant: { status: 'active', status_name: '可接单', senior: true } })
  assert.equal(t.action, 'tasks'); assert.equal(t.status, '可接单 · 资深')
  const lost = grantRow({ ...base, mode: { ...mode, peer_open: true }, grant: { status: 'active', status_name: '可接单' } })
  assert.equal(lost.action, 'none'); assert.match(lost.hint, /平台验证/);
  assert.equal(grantRow({ ...base, grant: { status: 'suspended', status_name: '已暂停' } }).action, 'none')
  const no = grantRow({ ...base, eligible: false, reason: '需要该技能达到「平台初评」或以上', grant: null })
  assert.equal(no.action, 'none'); assert.match(no.hint, /平台初评/)
})

test('剩餘時間與任務行', () => {
  assert.equal(hoursText(null), '')
  assert.equal(hoursText(-1), '已超时')
  assert.equal(hoursText(0.5), '剩 30 分钟')
  assert.equal(hoursText(23.7), '剩 23 小时')
  const r = taskRow({ id: 9, skill_code: 'A1-3', skill_name: '图片质检', status: 'assigned', status_name: '待评审', hours_left: 3, due_at: '2026-12-02T10:00:00Z' })
  assert.equal(r.open, true); assert.equal(r.urgent, true); assert.match(r.when, /剩 3 小时（12月2日 18:00 前）/)
  const d = taskRow({ id: 1, skill_code: 'A1-3', status: 'submitted', status_name: '已提交', closed_at: '2026-12-01T00:00:00Z' })
  assert.equal(d.open, false); assert.equal(d.code, 'submitted'); assert.equal(d.skill, 'A1-3'); assert.equal(d.urgent, false)
})

test('校準視圖與結果文案', () => {
  const rule = { n: 5, mad_max: 0.75, agree_min: 4, retry_days: 7 }
  const v = calibView({ grant: { status_name: '待校准' }, can_start: false, reason: '校准作品还在准备中', exam: null, last: null, rule })
  assert.equal(v.canStart, false); assert.equal(v.btn, '开始校准考核'); assert.match(v.rule, /≤ 0\.75/)
  const v2 = calibView({ grant: { status_name: '待校准' }, can_start: true, exam: { id: 3, n: 5, answered: [1, 2] },
    last: { status: 'failed', mad: 1.234, agree: 3, finished_at: null }, rule })
  assert.equal(v2.btn, '继续考核（已评 2/5）'); assert.match(v2.last, /未通过（平均偏差 1\.23 级，结论一致 3 份）/)
  assert.equal(calibView(null), null)
  assert.match(calibResultText({ passed: true, mad: 0.4, agree: 5, n: 5, rule: { mad_max: 0.75, agree_min: 4 } }), /^校准通过，已可接单/)
  const f = calibResultText({ passed: false, mad: 1, agree: 3, n: 5, rule: { mad_max: 0.75, agree_min: 4 }, retry_at: '2026-12-09T00:00:00Z' })
  assert.match(f, /^校准未通过/); assert.match(f, /12月9日 08:00 后可重考/)
})

test('評審表單：回填、校驗與後端一致、提交內容', () => {
  const f = emptyForm(['构图', '色彩'], [{ no: 1, name: '主图' }], null)
  assert.equal(f.criteria.length, 2); assert.equal(f.deliverables[0].ok, null)
  const e = formErrors(f)
  assert.deepEqual(e, ['第 1 条需选择级别', '第 2 条需选择级别', '成品 1 需判断是否符合要求', '需写总评'])
  f.criteria[0].level = 3; f.criteria[1].level = 2; f.criteria[0].reason = '好'
  f.deliverables[0].ok = false; f.summary = ' 总体一般 '
  assert.deepEqual(formErrors(f), ['第 2 条需写理由', '成品 1 不符合要求时需写原因'])
  f.criteria[1].reason = '偏暗'; f.deliverables[0].reason = '尺寸不对'
  f.severe = true
  assert.deepEqual(formErrors(f), ['判定「严重不合格」需写原因'])
  assert.deepEqual(formErrors(f, false), []) // 校準考核不看嚴重不合格
  f.severeReason = '与简报无关'
  assert.deepEqual(formErrors(f), [])
  const b = formBody(f)
  assert.deepEqual(b.criteria, [{ level: 3, reason: '好' }, { level: 2, reason: '偏暗' }])
  assert.equal(b.summary, '总体一般'); assert.equal(b.severe, true); assert.equal(b.severe_reason, '与简报无关'); assert.deepEqual(b.marks, [])
  const cb = formBody(f, false)
  assert.equal('severe' in cb, false); assert.equal('marks' in cb, false)
  const back = emptyForm(['构图', '色彩'], [{ no: 1, name: '主图' }], { criteria: [{ level: 4, reason: 'x' }], deliverables: [{ ok: true }], summary: 's', severe: false, marks: [{ file_id: 1, box: [0, 0, 0.1, 0.1] }] })
  assert.equal(back.criteria[0].level, 4); assert.equal(back.criteria[1].level, 0); assert.equal(back.deliverables[0].ok, true); assert.equal(back.marks.length, 1)
})

test('本人結論提示', () => {
  const f = emptyForm(['a'], [{ no: 1 }])
  assert.equal(localVerdict(f), '')
  f.criteria[0].level = 3; f.deliverables[0].ok = true
  assert.equal(localVerdict(f), '通过')
  f.criteria[0].level = 2
  assert.equal(localVerdict(f), '不通过')
  f.severe = true
  assert.equal(localVerdict(f), '不通过（严重不合格）')
})

test('圈點：框在 0–1 內、上限、按文件篩選、樣式', () => {
  assert.deepEqual(boxAt({ x: 0.5, y: 0.5 }), [0.42, 0.42, 0.16, 0.16])
  assert.deepEqual(boxAt({ x: 0.01, y: 0.99 }), [0, 0.84, 0.16, 0.16])
  let marks = []
  let r = addPeerMark(marks, 7, { x: 0.5, y: 0.5 })
  assert.equal(r.error, ''); marks = r.marks
  r = addPeerMark(marks, 8, { x: 0.5, y: 0.5 }, 3.14)
  marks = r.marks
  assert.equal(marks[1].t, 3.1)
  assert.deepEqual(marksOf(marks, 8).map((m) => m.idx), [2])
  assert.equal(markStyle(marks[0]), 'left:42%;top:42%;width:16%;height:16%;')
  const full = Array.from({ length: MARKS_MAX }, () => marks[0])
  assert.match(addPeerMark(full, 7, { x: 0.5, y: 0.5 }).error, /最多 20 处/)
  const body = formBody({ criteria: [], deliverables: [], summary: 's', severe: false, marks: [{ ...marks[0], criterion: 2, note: 'n' }] })
  assert.deepEqual(body.marks[0], { file_id: 7, box: [0.42, 0.42, 0.16, 0.16], t: null, criterion: 2, note: 'n' })
})

test('材料成品對應文件、AI 預評視圖', () => {
  const d = { files: [{ id: 1, name: 'a.png' }, { id: 2, name: 'b.mp4' }], draft: { deliverables: { 1: [1, 9], 2: [] } },
    deliverables: [{ no: 1, name: '主图', spec: '1080' }, { no: 2, name: '短片' }] }
  const m = materialDeliv(d)
  assert.deepEqual(m[0].files.map((f) => f.name), ['a.png']); assert.equal(m[1].files.length, 0)
  assert.equal(precheckView(null), null)
  assert.equal(precheckView({ state: 'none' }), null)
  const p = precheckView({ criteria: [{ no: 1, name: '构图', level: 3, reason: 'r' }], doubts: ['疑似素材'], summary: 's' })
  assert.equal(p.criteria[0].level, '3/4'); assert.deepEqual(p.doubts, ['疑似素材'])
  assert.equal(precheckView({ criteria: [{ no: 2, level: 3 }] }, ['甲', '乙']).criteria[0].name, '乙')
})

test('申訴：理由長度、可申訴／已申訴／仲裁結果', () => {
  assert.match(appealError('太短'), /至少 10/)
  assert.equal(appealError('这是一个足够长的申诉理由文字'), '')
  assert.match(appealError('字'.repeat(1001)), /不能超过/)
  const can = appealView({ can: true, deadline: '2026-12-09T00:00:00Z' }, { passed: false })
  assert.equal(can.show, true); assert.equal(can.can, true); assert.match(can.text, /12月9日 08:00 前申诉一次/)
  assert.equal(appealView({ can: false, reason: '只有同行评审判定未通过的作品可以申诉' }, {}).show, false)
  assert.equal(appealView(undefined, null).show, false)
  const open = appealView({ can: false }, { appeal: { state: 'open' } })
  assert.equal(open.can, false); assert.equal(open.text, '已申诉，等待平台仲裁')
  const up = appealView({ can: false }, { appeal: { state: 'upheld', reply: '评审有误' } })
  assert.equal(up.text, '申诉成立，已改判为通过'); assert.equal(up.reply, '评审有误')
  assert.equal(appealView(null, { appeal: { state: 'rejected' } }).text, '申诉未成立，维持原结论')
})

test('待同行標示', () => {
  assert.equal(peerPendingText(null), '')
  assert.match(peerPendingText({ text: '待同行：该技能已验证者满 10 人后开启同行评审并补评（目前 3 人）' }), /^待同行/)
  const s = sourcesView({ sources: { platform: 2, peer: null }, peer_pending: { text: 'x' } })
  assert.equal(s[1].text, '待评审')
  assert.equal(sourcesView({ sources: { platform: 2, peer: null }, peer_pending: null })[1].text, '暂无')
})
