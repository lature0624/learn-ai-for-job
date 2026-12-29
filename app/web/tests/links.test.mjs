// M5-4 學習鏈接區純函數測試（2026-12-02）：時長文字、三區整理、投票切換、表單校驗、詳情頁接入。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  durationText, linkItem, linksView, topLinks, nextVote, applyVote, applyFav, emptyForm, validateForm, REPORT_REASONS, LANG_OPTIONS,
} from '../src/utils/links.js'

const raw = (o = {}) => ({
  id: 1, url: 'https://www.bilibili.com/video/BV1xx', platform: 'bilibili', platform_name: 'B站', title: '海报排版入门',
  lang: 'zh', duration_sec: 754, is_free: true, reason: '讲清了栅格和留白', created_at: '2026-12-01T00:00:00+00:00',
  dead: false, up: 3, down: 1, views: 5, section: 'main', mine: false, my_vote: 0, reported: false, ...o,
})

test('時長文字：分鐘四捨五入、滿 60 分鐘轉小時', () => {
  assert.equal(durationText(754), '13 分钟')
  assert.equal(durationText(60), '1 分钟')
  assert.equal(durationText(3600), '1 小时')
  assert.equal(durationText(3900), '1 小时 5 分钟')
  assert.equal(durationText(0), '')
  assert.equal(durationText(null), '')
})

test('單條顯示：平台、語言、時長、免費、看過人數；付費與 0 看過', () => {
  const a = linkItem(raw())
  assert.equal(a.meta, 'B站 · 普通话 · 13 分钟 · 免费 · 5 人看过')
  assert.equal(a.myVote, 0)
  const b = linkItem(raw({ is_free: false, views: 0, lang: 'yue', my_vote: -1, mine: true, dead: true }))
  assert.equal(b.meta, 'B站 · 粤语 · 13 分钟 · 付费')
  assert.equal(b.myVote, -1)
  assert.equal(linkItem(raw({ verified_on: '2026-12-28', views: 0 })).meta, 'B站 · 普通话 · 13 分钟 · 免费 · 2026-12-28 核实') // M17-5
  assert.ok(b.mine && b.dead)
  assert.equal(a.official, false)
  assert.equal(linkItem(raw({ official: true })).official, true) // M13-4 平台初始推荐
})

test('三區整理：new→fresh、main、sunk，待審鏈接，總數；空數據安全', () => {
  const v = linksView({
    sections: { new: [raw({ id: 2 })], main: [raw(), raw({ id: 3 })], sunk: [raw({ id: 4, dead: true })] },
    mine_hidden: [{ id: 9, title: '我的', status: 'hidden', status_name: '审核中' }],
    perm: { logged_in: true, can_add: true, can_vote: false, vote_hint: '把该技能加入目标后可投票' },
  })
  assert.deepEqual([v.fresh.length, v.main.length, v.sunk.length, v.total], [1, 2, 1, 4])
  assert.deepEqual(v.hidden, [{ id: 9, title: '我的', status: '审核中' }])
  assert.equal(v.perm.can_add, true)
  const e = linksView(null)
  assert.equal(e.total, 0)
  assert.equal(e.perm.logged_in, false)
  assert.equal(linksView({}).total, 0)
})

test('投票切換：再點同一個撤回，點另一個改票；套用接口結果', () => {
  assert.equal(nextVote(0, 1), 1)
  assert.equal(nextVote(1, 1), 0)
  assert.equal(nextVote(1, -1), -1)
  assert.equal(nextVote(-1, -1), 0)
  const it = applyVote(linkItem(raw()), { up: 4, down: 1, my_vote: 1 })
  assert.deepEqual([it.up, it.down, it.myVote], [4, 1, 1])
})

test('表單校驗：與後端限制一致，時長分鐘轉秒', () => {
  const ok = { url: ' https://b23.tv/abc ', title: '海报排版', lang: 'zh', minutes: '12', is_free: false, reason: '一二三四五六七八九十' }
  const r = validateForm(ok)
  assert.equal(r.ok, true)
  assert.deepEqual(r.body, { url: 'https://b23.tv/abc', title: '海报排版', lang: 'zh', duration_sec: 720, is_free: false,
    reason: '一二三四五六七八九十' })
  assert.equal(validateForm({ ...ok, url: '' }).msg, '请粘贴视频链接')
  assert.equal(validateForm({ ...ok, url: 'www.bilibili.com/video/BV1' }).ok, true)
  assert.match(validateForm({ ...ok, title: '短' }).msg, /标题需 4–80 字/)
  assert.match(validateForm({ ...ok, title: 'x'.repeat(81) }).msg, /标题/)
  assert.equal(validateForm({ ...ok, lang: 'fr' }).msg, '请选择语言')
  assert.match(validateForm({ ...ok, minutes: '0' }).msg, /时长/)
  assert.match(validateForm({ ...ok, minutes: '1.5' }).msg, /时长/)
  assert.match(validateForm({ ...ok, minutes: '601' }).msg, /时长/)
  assert.match(validateForm({ ...ok, reason: '太短' }).msg, /推荐理由需 10–300 字/)
  assert.equal(validateForm(emptyForm()).ok, false)
})

test('舉報原因與語言選項與後端一致', () => {
  assert.deepEqual(REPORT_REASONS.map((x) => x.value), ['ad', 'dead', 'off_topic', 'other'])
  assert.deepEqual(LANG_OPTIONS.map((x) => x.value), ['zh', 'yue', 'en', 'other'])
})

test('詳情頁接入鏈接區：讀接口、投票、看過、舉報、新增、加入目標', () => {
  const src = readFileSync(new URL('../src/pages/skills/detail.vue', import.meta.url), 'utf8')
  for (const s of ['/links?script=hans', 'links/${', '/view', '/vote', '/report', 'skills/${encodeURIComponent(code.value)}/goal',
    'validateForm', '已下沉']) {
    assert.ok(src.includes(s), s)
  }
})

test('收藏（M5-5）：默認未收藏、套用接口結果、詳情頁接入', () => {
  const it = linkItem(raw())
  assert.deepEqual([it.favs, it.myFav], [0, false])
  const f = applyFav(linkItem(raw({ favs: 2, my_fav: false })), { id: 1, my_fav: true, favs: 3 })
  assert.deepEqual([f.favs, f.myFav, f.up], [3, true, 3])
  const vue = readFileSync(new URL('../src/pages/skills/detail.vue', import.meta.url), 'utf8')
  assert.match(vue, /links\/\$\{l\.id\}\/favorite/)
  assert.match(vue, /doFav\(l\)/)
})

test('只放兩條時：中文先於外文，好評在前，平台推薦按編排順序，失效不放', () => {
  const x = (id, o = {}) => ({ id, title: 't' + id, lang: 'zh', official: true, ...o })
  const ids = (s, n) => topLinks(linksView({ sections: s }), n).map((l) => l.id)
  assert.deepEqual(ids({ new: [x(5, { lang: 'en' }), x(4), x(3), x(2), x(1, { dead: true })] }), [2, 3])
  assert.deepEqual(ids({ new: [x(9, { official: false }), x(8, { official: false }), x(2), x(1)], main: [x(7), x(6)] }, 9), [7, 6, 1, 2, 9, 8])
  assert.deepEqual(ids({ new: [x(2), x(1)], main: [x(7, { lang: 'en' })] }, 9), [1, 2, 7])
  assert.deepEqual(ids({ new: [x(3, { lang: 'en' })] }), [3]) // 只有外文時照樣放
  assert.deepEqual(topLinks(linksView(null)), [])
})
