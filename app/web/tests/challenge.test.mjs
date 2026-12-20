// M8-6 每月挑戰前端純函數測試（2026-12-02）：積分與後端一致、列表顯示、可做操作、作答頁地址帶 attempt（不另開新題）。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { CHALLENGE_POINTS, bjTime, challengeAction, challengeItem, challengeTestUrl, challengeUrl } from '../src/utils/challenge.js'

test('積分和後端一致', () => {
  const src = readFileSync(new URL('../../server/pathpilot/challenges.py', import.meta.url), 'utf8')
  const m = src.match(/^JOIN_POINTS, PASS_POINTS = (\d+), (\d+)/m)
  assert.deepEqual([Number(m[1]), Number(m[2])], [CHALLENGE_POINTS.join, CHALLENGE_POINTS.pass])
})

test('北京時間與列表顯示', () => {
  assert.equal(bjTime('2026-12-31T15:59:00+00:00'), '12月31日 23:59')
  const v = challengeItem({ id: 3, title: 'T', skill_name: '图片找错', skill_code: 'A1-3', phase: 'open', phase_name: '进行中',
    starts_at: '2026-12-01T00:00:00+00:00', ends_at: '2026-12-31T15:59:00+00:00', participants: 4, passed_count: 1,
    mine: { state: 'active', state_name: '作答中', attempt_id: 9, deadline_at: '2026-12-03T00:00:00+00:00' } })
  assert.equal(v.people, '4 人参加 · 1 人通过')
  assert.match(v.period, /12月31日 23:59/)
  assert.match(v.deadline, /12月3日 08:00/)
  assert.equal(challengeItem(null).state, 'none')
})

test('可做操作和地址', () => {
  assert.equal(challengeAction({ phase: 'open', mine: { state: 'none' } }), 'join')
  assert.equal(challengeAction({ phase: 'upcoming', mine: { state: 'none' } }), 'none')
  assert.equal(challengeAction({ phase: 'ended' }), 'none')
  assert.equal(challengeAction({ phase: 'ended', mine: { state: 'active' } }), 'continue')
  assert.equal(challengeAction({ phase: 'ended', mine: { state: 'pending' } }), 'result')
  assert.equal(challengeUrl(5), '/pages/challenge/detail?id=5')
  assert.equal(challengeTestUrl({ skill_code: 'A1-1', mine: { attempt_id: 7 } }), '/pages/test/index?skill=A1-1&attempt=7')
  assert.equal(challengeTestUrl({ skill_code: 'A1-1', mine: { state: 'none' } }), '')
})
