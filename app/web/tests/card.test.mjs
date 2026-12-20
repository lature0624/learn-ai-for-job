// M7-5 技能卡前端純函數測試（2026-12-02）：匯總、來源分列與私有行、評審要點、分組、分享鏈接、wylao、公開頁、錯誤文案。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  summaryView, sourceLines, reviewPoints, skillRow, groupSkills, shareUrl, shareView, wylaoView,
  employerRow, publicView, shareErrorText, badgeLines, badgesView,
} from '../src/utils/card.js'

const item = (o = {}) => ({
  code: 'A1-1', name: '图片生成', route_name: 'AI 内容', tier_name: '入门', stage: 'platform_initial', stage_name: '平台初评',
  stage_at: '2026-12-01T02:00:00+00:00',
  sources: { platform: { micro: 1, work: 1, failed: 2, pending: 1 }, review: { admin: 1, peer: 0 },
    employer: { confirmed: 0, interview: 0, onboard: 0 } },
  review_points: { rubric: ['符合简报', '风格统一'], last: { attempt_id: 9, passed: true, reviewer_type: 'admin',
    criteria: [{ no: 1, name: '符合简报', level: 3, level_name: '合格' }] }, last_passed: null },
  market: { region: 'mainland', jd_count: 12, jd_total: 80 },
  next: '下一步：作品题经 3 位已验证同行匿名评审通过', peer_pending: null,
  reverify: { due_at: '2027-12-01T02:00:00+00:00', due: false, text: null },
  works: [{ attempt_id: 9, finished_at: '2026-12-01T01:00:00+00:00', passed: true, n_files: 2 }],
  visibility: { employer_visible: true, works_peer_visible: false }, ...o,
})

test('匯總：四格分別計數，缺省為 0', () => {
  const s = summaryView({ platform_initial: 2, practicing: 1 })
  assert.deepEqual(s.map((x) => x.n), [0, 0, 2, 1])
  assert.equal(s[3].name, '已过 1 题')
  assert.equal(summaryView(null).length, 4)
})

test('來源分開列；失敗／待評歸入「仅自己可见」；待同行優先', () => {
  const l = sourceLines(item())
  assert.equal(l[0].text, '微验证 1 道、作品验证 1 道')
  assert.equal(l[1].text, '通过 1 次')
  assert.equal(l[2].text, '暂无')
  const priv = l.find((x) => x.private)
  assert.equal(priv.text, '未通过 2 次、待评 1 份')
  const pp = sourceLines(item({ peer_pending: { text: 'x' } }))
  assert.equal(pp[2].text, '待评审')
  const emp = sourceLines(item({ sources: { platform: {}, review: {}, employer: { confirmed: 2, interview: 1, onboard: 1 } } }))
  assert.equal(emp[3].text, '2 次（面试 1、入职回访 1）')
  assert.equal(emp.some((x) => x.private), false)
})

test('評審要點', () => {
  const rp = reviewPoints(item().review_points)
  assert.deepEqual(rp.rubric, ['符合简报', '风格统一'])
  assert.match(rp.last.title, /通过，平台评审员/)
  assert.equal(reviewPoints({ rubric: [], last: null }).last, null)
})

test('技能行：可見範圍、重驗提示、作品', () => {
  const r = skillRow(item())
  assert.equal(r.employerVisible, true)
  assert.equal(r.peerVisible, false)
  assert.equal(r.reverify, '')
  assert.equal(r.works[0].status, '通过')
  const due = skillRow(item({ reverify: { due: true, text: '已超过 12 个月' }, visibility: { employer_visible: false, works_peer_visible: true } }))
  assert.equal(due.reverify, '已超过 12 个月')
  assert.equal(due.employerVisible, false)
  assert.equal(due.peerVisible, true)
})

test('分組：有記錄按階段高到低，未開始收後', () => {
  const g = groupSkills([item({ code: 'a', stage: 'passed_1' }), item({ code: 'b', stage: 'not_started', stage_at: null }),
    item({ code: 'c', stage: 'employer_confirmed' })])
  assert.deepEqual(g.active.map((x) => x.code), ['c', 'a'])
  assert.deepEqual(g.idle.map((x) => x.code), ['b'])
})

test('分享鏈接：hash 路由地址、有效期、訪問次數', () => {
  const link = { path: '/pages/card/share?t=abc', expires_at: '2027-01-01T00:00:00+00:00', view_count: 3, last_viewed_at: null }
  assert.equal(shareUrl(link, 'https://gohk.work/'), 'https://gohk.work/#/pages/card/share?t=abc')
  const v = shareView({ link, days_options: [7, 30, 90], default_days: 30 }, 'https://x')
  assert.equal(v.has, true)
  assert.equal(v.views, '已被打开 3 次')
  assert.equal(v.expires, '2027年1月1日 08:00')
  assert.deepEqual(v.options.map((o) => o.days), [7, 30, 90])
  assert.equal(shareView({ link: null }).has, false)
})

test('wylao 授權視圖', () => {
  const v = wylaoView({ grant: { ref: 'pp_x', created_at: '2026-12-01T00:00:00+00:00', read_count: 0 }, consent_text: '同意', confirmed_skills: 1 })
  assert.equal(v.granted, true)
  assert.equal(v.ref, 'pp_x')
  assert.equal(v.reads, '雇主已读取 0 次')
  assert.equal(v.confirmed, 1)
  assert.equal(wylaoView({ grant: null, consent_text: '同意' }).granted, false)
})

test('公開頁：正面來源、如何驗證、作品文件；錯誤文案', () => {
  const e = employerRow({ code: 'A1-1', name: '图片生成', stage_name: '雇主确认', highlight: true,
    sources: { platform: { micro: 1, work: 0 }, review: { admin: 0, peer: 3 }, employer: { confirmed: 1 } },
    how_verified: ['已有雇主确认'], review_points: { rubric: [], last: [{ no: 1, name: '符合简报', level: 4, level_name: '优秀' }] },
    works: [{ attempt_id: 1, files: [{ id: 5, url: '/api/test/upload/5/file?exp=1&sig=s', media: 'image' }] }] })
  assert.deepEqual(e.sources, ['平台微验证 1 道', '同行评审 3 次', '雇主确认 1 次'])
  assert.equal(e.highlight, true)
  assert.equal(e.points[0].levelName, '优秀')
  assert.equal(e.files[0].id, 5)
  const pv = publicView({ skills: [], summary: { passed_1: 2 }, stages: [{ code: 'passed_1', name: '已过 1 题' }, { code: 'platform_initial', name: '平台初评' }], note: 'n', expires_at: '2027-01-01T00:00:00+00:00' })
  assert.deepEqual(pv.summary, [{ name: '平台初评', n: 0 }, { name: '已过 1 题', n: 2 }])
  assert.equal(pv.expires, '2027年1月1日')
  assert.match(shareErrorText({ status: 410 }), /已失效/)
  assert.match(shareErrorText({ status: 404 }), /不存在/)
  assert.equal(shareErrorText({ status: 500, message: 'boom' }), 'boom')
})

// M8-10 身份展示
test('badgeLines：優先後端 labels，否則按評審身份、幫扶、工作身份拼', () => {
  assert.deepEqual(badgeLines(null), [])
  assert.deepEqual(badgeLines({ labels: ['评审员（图片生成）', ''] }), ['评审员（图片生成）'])
  assert.deepEqual(badgeLines({ roles: [{ name: '资深评审', skills: ['甲', '乙'] }], mentor_success: 2,
    work_identities: [{ label: '已验证：某公司 · 设计 · 公司邮箱 · 2026-12-02' }, { label: '' }] }),
  ['资深评审（甲、乙）', '帮扶成功 2 人', '已验证：某公司 · 设计 · 公司邮箱 · 2026-12-02'])
  assert.deepEqual(badgeLines({ roles: [], mentor_success: 0 }), [])
})

test('badgesView 與公開頁 badges', () => {
  const v = badgesView({ labels: ['帮扶成功 1 人'], employer_visible: true })
  assert.equal(v.has, true)
  assert.equal(v.employerVisible, true)
  const e = badgesView(undefined)
  assert.equal(e.has, false)
  assert.equal(e.employerVisible, false)
  assert.ok(e.empty.length > 0)
  assert.deepEqual(publicView({ badges: null }).badges, [])
  assert.deepEqual(publicView({ badges: { labels: ['种子评审（甲）'] } }).badges, ['种子评审（甲）'])
})
