// M11-6（d）H3 規格題作答頁純函數測試（2026-12-06）：上傳預檢、文件說明、交卷確認、結果頁逐項、頁面掛載。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  checkName, fmtBytes, acceptList, precheckFile, fileLine, submitConfirm, gradingText, isHwResult, hwResultView,
} from '../src/utils/hwfile.js'
import { resultView } from '../src/utils/test.js'

const CAD = { accept: '.step,.stp', max_bytes: 5 << 20, file: null, family: 'cad' }

test('擴展名列表與大小格式', () => {
  assert.deepEqual(acceptList(CAD), ['.step', '.stp'])
  assert.deepEqual(acceptList(null), [])
  assert.equal(fmtBytes(2048), '2 KB')
  assert.equal(fmtBytes(10), '1 KB')
  assert.equal(fmtBytes(5 << 20), '5.0 MB')
})

test('上傳預檢：擴展名、空文件、超大小', () => {
  assert.equal(precheckFile(null, CAD).ok, false)
  assert.equal(precheckFile({ name: 'part.STP', size: 100 }, CAD).ok, true)
  assert.match(precheckFile({ name: 'part.stl', size: 100 }, CAD).msg, /\.step 或 \.stp/)
  assert.match(precheckFile({ name: 'a.step', size: 0 }, CAD).msg, /为空/)
  assert.match(precheckFile({ name: 'a.step', size: (5 << 20) + 1 }, CAD).msg, /太大/)
  assert.equal(precheckFile({ name: 'board.kicad_pcb', size: 9 }, { accept: '.kicad_pcb' }).ok, true)
})

test('已上傳文件說明與交卷確認', () => {
  assert.equal(fileLine(CAD), '')
  const up = { ...CAD, file: { name: 'plate.step', size: 4096, at: '2026-12-06T10:00:00' } }
  assert.match(fileLine(up), /plate\.step · 4 KB/)
  assert.match(submitConfirm(CAD), /直接记为未通过/)
  assert.match(submitConfirm(up), /plate\.step/)
  assert.match(gradingText('hwfile'), /检查你上传的文件/)
  assert.match(gradingText('firmware'), /隐藏测试/)
})

test('結果頁：逐項中文名、未通過帶原因、resultView 分派', () => {
  const res = {
    passed: false, error: '', passed_checks: 1, n_checks: 2, score: 0.5, line: 1.0, measured: {},
    reason: '检查项通过 1/2，需全部通过',
    checks: [{ key: 'size', ok: true, msg: '' }, { key: 'hole_dia', ok: false, msg: '孔径不符' }],
  }
  assert.equal(isHwResult(res), true)
  assert.equal(isHwResult({ checks: [] }), false) // 寫提示詞題的 checks 沒有 n_checks
  const v = hwResultView(res)
  assert.equal(v.hwfile, true)
  assert.equal(v.title, '未通过')
  assert.equal(v.summary, '检查项通过 1 / 2')
  assert.deepEqual(v.checks.map((c) => c.name), ['外形尺寸', '孔径'])
  assert.equal(v.checks[1].msg, '孔径不符')
  assert.equal(checkName('unknown_x'), 'unknown_x')
  assert.equal(resultView(res).hwfile, true)
  // 沒上傳文件直接未通過：沒有檢查項，顯示錯誤
  const none = hwResultView({ passed: false, error: '没有上传文件', checks: [], passed_checks: 0, n_checks: 0, reason: '没有上传文件' })
  assert.equal(none.error, '没有上传文件')
  assert.equal(none.need, '')
})

test('作答頁掛載規格題分支與接口', () => {
  const page = readFileSync(new URL('../src/pages/test/index.vue', import.meta.url), 'utf8')
  assert.match(page, /a\.qtype === 'hwfile' && hw/)
  assert.match(page, /\/hw-file\?script=hans/)
  assert.match(page, /\/hw-starter/)
  assert.match(page, /\/hw-submit\?script=hans/)
  assert.match(page, /r && r\.hwfile/)
})
