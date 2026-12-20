// M11-5（c）固件題作答頁純函數測試（2026-12-06）：字節數、代碼檢查、試運行顯示、按鈕狀態、結果頁、頁面掛載。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  utf8Bytes, checkCode, initialCode, fmtMs, sampleView, runButton, draftText, isFirmwareResult, firmwareResultView,
} from '../src/utils/firmware.js'
import { resultView } from '../src/utils/test.js'

test('UTF-8 字節數與代碼檢查', () => {
  assert.equal(utf8Bytes('ab'), 2)
  assert.equal(utf8Bytes('中'), 3)
  assert.equal(utf8Bytes('😀'), 4)
  assert.equal(checkCode('  ').ok, false)
  assert.equal(checkCode('void setup(){}', 100).ok, true)
  const r = checkCode('中'.repeat(10), 20)
  assert.equal(r.ok, false)
  assert.match(r.msg, /代码过长/)
})

test('初始代碼：草稿優先，其次起始代碼', () => {
  assert.equal(initialCode({ code: 'A', starter: 'S' }), 'A')
  assert.equal(initialCode({ code: '', starter: 'S' }), 'S')
  assert.equal(initialCode(null), '')
})

test('試運行顯示：編譯錯誤／通過／未通過，串口行帶虛擬時間', () => {
  assert.equal(sampleView(null), null)
  const ce = sampleView({ compiled: false, error: 'x.ino:3: error', ok: false, lines: [] })
  assert.equal(ce.state, 'compile_error')
  assert.match(ce.detail, /error/)
  const ok = sampleView({ compiled: true, ok: true, msg: '', lines: [[1250, 'ALARM ON']] })
  assert.equal(ok.state, 'ok')
  assert.deepEqual(ok.lines, [{ t: '1.25 s', text: 'ALARM ON' }])
  const bad = sampleView({ compiled: true, ok: false, msg: '期望 ALARM ON，实际没有输出', lines: [] })
  assert.equal(bad.state, 'wrong')
  assert.match(bad.detail, /期望/)
  assert.equal(fmtMs(-3), '0.00 s')
})

test('試運行按鈕與草稿狀態文案', () => {
  assert.deepEqual(runButton(3, false, 100), { ok: true, label: '试运行（剩 3 次）' })
  assert.equal(runButton(0, false, 100).ok, false)
  assert.equal(runButton(3, true, 100).ok, false)
  assert.equal(runButton(3, false, 0).label, '已到时间')
  assert.equal(draftText('saving'), '正在保存…')
  assert.equal(draftText('???'), '')
})

test('固件題結果：逐組對錯、編譯失敗、resultView 分派', () => {
  const res = {
    passed: false, compiled: true, compile_error: '', passed_cases: 4, n_cases: 5, score: 0.8, line: 1,
    reason: '隐藏测试组通过 4/5，需全部通过',
    cases: [{ no: 1, ok: true, msg: '' }, { no: 2, ok: false, msg: '第 3 秒应输出 ALARM ON' }],
  }
  assert.equal(isFirmwareResult(res), true)
  assert.equal(isFirmwareResult({ passed: true, precision: 1 }), false)
  const v = resultView(res)
  assert.equal(v.firmware, true)
  assert.equal(v.title, '未通过')
  assert.equal(v.summary, '隐藏测试组通过 4 / 5')
  assert.equal(v.cases[1].msg, '第 3 秒应输出 ALARM ON')
  assert.equal(v.cases[0].msg, '')
  const ce = firmwareResultView({ passed: false, compiled: false, compile_error: 'err', cases: [], n_cases: 5 })
  assert.equal(ce.compileError, 'err')
  assert.match(ce.summary, /编译未通过/)
  // 作廢結果仍走原分支
  assert.equal(resultView({ expired: true, passed: false, reason: '超时' }).expired, true)
})

test('作答頁掛載固件題：接口路徑、編輯器不限 140 字、判分中輪詢', () => {
  const src = readFileSync(new URL('../src/pages/test/index.vue', import.meta.url), 'utf8')
  for (const p of ['fw-draft', 'fw-run', 'fw-submit', "a.qtype === 'firmware'", "status === 'grading'", 'maxlength="-1"']) {
    assert.ok(src.includes(p), p)
  }
})
