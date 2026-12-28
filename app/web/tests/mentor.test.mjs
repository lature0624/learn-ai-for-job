// M8-5 一對一幫扶前端純函數測試（2026-12-02）：限制與後端一致、帮扶码規整、申請和留言校驗、可做操作、顯示、地址。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { MENTOR_LIMITS, actions, mentorItem, mentorUrl, normCode, validateApply, validateMsg } from '../src/utils/mentor.js'

test('限制和後端一致', () => {
  const src = readFileSync(new URL('../../server/pathpilot/mentoring.py', import.meta.url), 'utf8')
  const num = (name) => Number(src.match(new RegExp(`^${name} = (\\d+)`, 'm'))[1])
  assert.equal(num('CODE_LEN'), MENTOR_LIMITS.codeLen)
  assert.equal(num('NOTE_MAX'), MENTOR_LIMITS.noteMax)
  assert.equal(num('MSG_MAX'), MENTOR_LIMITS.msgMax)
  assert.equal(num('MAX_ACTIVE_PER_MENTOR'), MENTOR_LIMITS.maxActive)
  assert.equal(num('PENDING_DAYS'), MENTOR_LIMITS.pendingDays)
  assert.equal(num('SUCCESS_POINTS'), MENTOR_LIMITS.successPoints)
})

test('帮扶码規整與申請校驗', () => {
  assert.equal(normCode(' abcd 23ef '), 'ABCD23EF')
  assert.equal(normCode('abc'), '')
  const ok = validateApply({ code: 'abcd23ef', skill_code: 'A1-3', note: ' 想学找错 ' })
  assert.deepEqual(ok.body, { code: 'ABCD23EF', skill_code: 'A1-3', note: '想学找错' })
  assert.match(validateApply({ code: 'x', skill_code: 'A1-3' }).error, /帮扶码/)
  assert.match(validateApply({ code: 'ABCD23EF', skill_code: '' }).error, /技能/)
  assert.match(validateApply({ code: 'ABCD23EF', skill_code: 'A1-3', note: '字'.repeat(201) }).error, /说明/)
})

test('留言校驗', () => {
  assert.equal(validateMsg('  你好 ').body.body, '你好')
  assert.equal(validateMsg('  ').ok, false)
  assert.equal(validateMsg('字'.repeat(501)).ok, false)
})

test('可做操作與顯示', () => {
  assert.deepEqual(actions({ status: 'pending', role: 'mentor' }), ['accept', 'decline'])
  assert.deepEqual(actions({ status: 'pending', role: 'mentee' }), ['cancel'])
  assert.deepEqual(actions({ status: 'active', role: 'mentee' }), ['end'])
  assert.deepEqual(actions({ status: 'succeeded', role: 'mentor' }), [])
  const it = mentorItem({ id: 3, role: 'mentor', role_name: '我帮扶对方', skill_code: 'A1-3', skill_name: '找错',
    status: 'active', status_name: '帮扶中', note: '', other_gone: false, mentee_stage_name: '已过 1 题',
    created_at: '2026-12-02T03:00:00+00:00' })
  assert.equal(it.skill, '找错')
  assert.equal(it.date, '2026-12-02')
  assert.equal(it.canChat, true)
  assert.equal(mentorItem({ status: 'active', other_gone: true }).canChat, false)
  assert.equal(mentorUrl(3), '/pages/mentor/detail?id=3')
})

test('M21 解鎖帮扶码：三步和下一步', async () => {
  const { unlockView } = await import('../src/utils/mentor.js')
  assert.equal(unlockView(null), null)
  assert.deepEqual([unlockView({ step: 0, code: '', name: '' }).label, unlockView({ step: 0, code: '', name: '' }).code], ['去闯第一关', ''])
  const v = unlockView({ step: 2, code: 'A1-3', name: '识别 AI 图失真' })
  assert.deepEqual(v.steps.map((s) => [s.done, s.now]), [[true, false], [true, false], [false, true]])
  assert.deepEqual([v.label, v.code], ['去交作品', 'A1-3'])
})
