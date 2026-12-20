// M4-1b 寫提示詞題＋題內生成面板純函數測試（2026-12-01）：額度文案、能否生成、輪詢判斷、記錄顯示、交卷檢查、結果、上次結果「待评分」。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  genUsageText, canGenerate, hasPending, genItemView, checkPromptSubmit, resultView, lastAttemptText, promptResultView, genOutageNote } from '../src/utils/test.js'

const usage = (used = 1, mon = 3) => ({ attempt: { image: { used, limit: 4 }, video: { used: 0, limit: 0 } },
  month: { image: { used: mon, limit: 40 }, video: { used: 0, limit: 12 } } })

test('額度文案：本題與本月；不提供的類型為空', () => {
  assert.equal(genUsageText(usage()), '本题图片 1/4 · 本月 3/40')
  assert.equal(genUsageText(usage(), 'video'), '')
  assert.equal(genUsageText(null), '')
})

test('能否生成：關閉、進行中、本題用完、本月用完', () => {
  assert.deepEqual(canGenerate({ open: true, usage: usage(), items: [] }), { ok: true, why: '' })
  assert.equal(canGenerate({ open: false, usage: usage(), items: [] }).ok, false)
  assert.equal(canGenerate({ open: true, usage: usage(), items: [{ status: 'running' }] }).why, '上一张还在生成')
  assert.match(canGenerate({ open: true, usage: usage(4), items: [] }).why, /本题额度已用完/)
  assert.equal(canGenerate({ open: true, paused: true, usage: usage(), items: [] }).why, '生成服务暂停，请稍后再试') // M4-2
  assert.equal(canGenerate({ open: true, usage: usage(1, 40), items: [] }).why, '本月额度已用完')
  assert.equal(canGenerate({ open: true, usage: usage(), items: [] }, 'video').why, '本题不提供生成')
})

test('輪詢判斷與記錄顯示', () => {
  assert.equal(hasPending([{ status: 'done' }, { status: 'queued' }]), true)
  assert.equal(hasPending([{ status: 'rejected' }]), false)
  const done = genItemView({ id: 1, prompt: 'p', status: 'done', url: '/u' })
  assert.equal(done.selectable, true)
  assert.equal(done.note, '')
  const rej = genItemView({ id: 2, prompt: 'p', status: 'rejected', reason: '与题目无关', url: null })
  assert.equal(rej.selectable, false)
  assert.match(rej.note, /与题目无关.*不计额度/)
  assert.equal(genItemView({ id: 3, prompt: 'p', status: 'failed', error: '生成失败，请稍后再试（不计额度）' }).note,
    '生成失败，请稍后再试（不计额度）')
})

test('交卷檢查：提示詞必填、長度、必須選圖', () => {
  assert.equal(checkPromptSubmit('  ', 1).ok, false)
  assert.equal(checkPromptSubmit('x'.repeat(1001), 1).ok, false)
  assert.equal(checkPromptSubmit('好的提示词', 0).msg, '请先选定 1 张生成的图片')
  assert.deepEqual(checkPromptSubmit('好的提示词', 5), { ok: true, msg: '' })
})

test('寫提示詞題結果：待评分／未通過；上次結果待评分', () => {
  const p = resultView({ passed: null, pending_ai: true, machine_check: [{ name: 'a', ok: true }], reason: '等待' })
  assert.equal(p.prompt, true)
  assert.equal(p.pending, true)
  assert.equal(p.title, '已交卷，待评分')
  const f = resultView({ passed: false, pending_ai: false, machine_check: [{ name: 'b', ok: false }], reason: '未通过机器检查：b' })
  assert.equal(f.title, '未通过')
  assert.deepEqual(f.checks, [{ name: 'b', ok: false }])
  assert.equal(lastAttemptText({ status: 'submitted', passed: null }), '上次测试：待评分')
  assert.equal(lastAttemptText({ status: 'submitted', passed: false }), '上次测试：未通过')
})

test('欠费期间：待评分说明评分暂停，恢复后照常（2026-12-13）', () => {
  const base = { passed: null, pending_ai: true, machine_check: [] }
  assert.match(promptResultView({ ...base, grading_paused: true }).waitNote, /评分服务暂停中.*不需要重新交卷/)
  assert.match(promptResultView(base).waitNote, /几分钟内/)
  assert.match(promptResultView({ ...base, ai_stuck: true, grading_paused: true }).waitNote, /人工复核/)
})

test('M15-10 AI 服務暫停：沒有圖才提示可放棄；作廢結果寫明不計次數', () => {
  assert.match(genOutageNote({ llm_down: true, items: [{ status: 'rejected' }] }), /不计次数/)
  assert.equal(genOutageNote({ llm_down: true, items: [{ status: 'done' }] }), '')
  assert.equal(genOutageNote({ llm_down: false, items: [] }), '')
  assert.equal(genOutageNote(null), '')
  const v = resultView({ passed: null, expired: true, void: true, reason: 'x' })
  assert.equal(v.expired, true)
  assert.equal(v.title, '本次作答不计次数')
})
