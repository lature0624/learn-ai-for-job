// M11-7（b）實物現場題作答頁／評審頁純函數測試（2026-12-07）：視頻預檢、時長文案、交卷前檢查、確認文案、評審員視圖、頁面掛載。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  fmtDur, precheckVideo, videoLine, liveCheck, liveSubmitConfirm, paramRows, reviewerLiveView, liveVideos, precheckDeliverable,
} from '../src/utils/livetask.js'

const LV = { code: 'AC7X', statement: '…', min_sec: 60, max_sec: 600, max_mb: 95, note_hint: '电流读数' }
const vid = (over = {}) => ({ id: 1, role: 'final', media: 'video', name: 'a.mp4', size_bytes: 30e6, duration_sec: 120, ...over })

test('時長文案', () => {
  assert.equal(fmtDur(45), '45 秒')
  assert.equal(fmtDur(60), '1 分钟')
  assert.equal(fmtDur(90.4), '1 分 30 秒')
  assert.equal(fmtDur(null), '0 秒')
})

test('視頻預檢：只收 MP4／MOV、非空、上限按 max_mb、已有視頻要先刪', () => {
  assert.equal(precheckVideo(null, LV, null).ok, false)
  assert.match(precheckVideo({ name: 'a.jpg', size: 10 }, LV, null).msg, /MP4 或 MOV/)
  assert.match(precheckVideo({ name: 'a.MOV', size: 0 }, LV, null).msg, /空/)
  assert.match(precheckVideo({ name: 'a.mp4', size: 96e6 }, LV, null).msg, /上限 95MB/)
  assert.equal(precheckVideo({ name: 'a.mp4', size: 94e6 }, LV, { items: [] }).ok, true) // 大於作品題 50MB 也可
  assert.match(precheckVideo({ name: 'b.mp4', size: 1e6 }, LV, { items: [vid()] }).msg, /先删除/)
  // 過程照片不算成品
  assert.equal(precheckVideo({ name: 'b.mp4', size: 1e6 }, LV, { items: [vid({ role: 'process', media: 'image' })] }).ok, true)
})

test('已上傳視頻說明行：時長超範圍給提示', () => {
  assert.match(videoLine(vid(), LV), /a\.mp4 · 30\.0MB · 2 分钟$/)
  assert.match(videoLine(vid({ duration_sec: 30 }), LV), /太短/)
  assert.match(videoLine(vid({ duration_sec: 700 }), LV), /太长/)
  assert.equal(videoLine(null, LV), '')
})

test('交卷前檢查與後端同口徑：1 段視頻、時長、讀數', () => {
  const ok = liveCheck({ items: [vid()] }, '4.2 mA', LV)
  assert.equal(ok.ok, true)
  assert.equal(ok.checks.length, 3)
  assert.equal(liveCheck({ items: [] }, '4.2', LV).checks[0].ok, false)
  assert.equal(liveCheck({ items: [vid({ duration_sec: 59 })] }, '4.2', LV).checks[1].ok, false)
  assert.equal(liveCheck({ items: [vid({ duration_sec: 600 })] }, '4.2', LV).ok, true)
  assert.equal(liveCheck({ items: [vid()] }, ' 1 ', LV).checks[2].ok, false)
  assert.equal(liveCheck({ items: [vid(), vid({ id: 2 })] }, '4.2', LV).checks[0].ok, false)
  assert.equal(liveVideos({ items: [vid(), vid({ id: 3, role: 'process' })] }).length, 1)
})

test('上機題：交文件或鏈接＋說明，不要求視頻和時長', () => {
  const S = { ...LV, soft: true, code: '' }
  const note = '四个人的结果都写在图旁边'
  assert.equal(liveCheck({ items: [vid({ media: 'image', name: 'a.png' })] }, note, S).ok, true)
  assert.equal(liveCheck({ items: [] }, note, S, 'https://a.b/c').ok, true)
  assert.equal(liveCheck({ items: [] }, note, S, ' ').ok, false)
  assert.equal(liveCheck({ items: [vid()] }, '完成', S).ok, false)
  assert.equal(precheckDeliverable({ name: 'a.PDF', size: 9e6 }, S, null).ok, true)
  assert.equal(precheckDeliverable({ name: 'a.mp4', size: 90e6 }, S, null).ok, true)
  assert.match(precheckDeliverable({ name: 'a.pdf', size: 11e6 }, S, null).msg, /上限 10MB/)
  assert.equal(precheckDeliverable({ name: 'a.zip', size: 1 }, S, null).ok, false)
  const page = readFileSync(new URL('../src/pages/test/index.vue', import.meta.url), 'utf8')
  assert.ok(!page.includes('记事本') && page.includes('v-if="!lv.soft" class="code-box"'))
})

test('交卷確認文案', () => {
  assert.match(liveSubmitConfirm(liveCheck({ items: [] }, '', LV)), /还没完成：已上传 1 段现场视频.*记为未通过/)
  assert.match(liveSubmitConfirm(liveCheck({ items: [vid()] }, '4.2 mA', LV)), /同行评审/)
})

test('評審員視圖：參數中文名、疑點；非現場題返回 null', () => {
  assert.equal(reviewerLiveView({ live: null }), null)
  const v = reviewerLiveView({ live: { code: 'K3PX', statement: 's', params: { r: 330, hz: 2, extra: 1 }, expect: '参考：…', note_hint: 'h' },
    live_flags: ['视频元数据创建时间早于发题'] })
  assert.equal(v.code, 'K3PX')
  assert.deepEqual(paramRows({ r: 330 }), [{ name: '限流电阻（Ω）', value: '330' }])
  assert.deepEqual(v.params.map((p) => p.name), ['限流电阻（Ω）', '闪烁频率（Hz）', 'extra'])
  assert.equal(v.flags.length, 1)
})

test('頁面接入：作答頁有現場題分支和挑戰碼、評審材料組件與後台頁顯示本次任務和疑點', () => {
  const rd = (p) => readFileSync(new URL(p, import.meta.url), 'utf8')
  const page = rd('../src/pages/test/index.vue')
  assert.match(page, /a\.qtype === 'live_task' && lv/)
  assert.match(page, /\{\{ lv\.code \}\}/)
  assert.match(page, /precheckVideo\(f, lv\.value, work\.value\)/)
  assert.match(page, /\['work_brief', 'live_task'\]\.includes/) // 讀數沿用草稿自動保存
  // 現場題分支要排在通用「a.current」分支前面（現場題也帶 current）
  assert.ok(page.indexOf("a.qtype === 'live_task' && lv") < page.indexOf("a.status === 'active' && a.current"))
  const wm = rd('../src/components/WorkMaterials.vue')
  assert.match(wm, /reviewerLiveView/)
  assert.match(wm, /lv\.flags/)
  const admin = rd('../../server/pathpilot/static/review.html')
  assert.match(admin, /d\.live\.code/)
  assert.match(admin, /live_flags/)
})
