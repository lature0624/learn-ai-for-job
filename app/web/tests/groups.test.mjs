// M8-4 學習小組前端純函數測試（2026-12-02）：限制與後端一致、建組校驗、邀請碼規整、顯示、地址。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { GROUP_LIMITS, groupItem, groupPostUrl, groupPostsQuery, groupUrl, normCode, validateGroup } from '../src/utils/groups.js'

test('限制和後端一致', () => {
  const src = readFileSync(new URL('../../server/pathpilot/groups.py', import.meta.url), 'utf8')
  const num = (re) => src.match(re).slice(1).map(Number)
  assert.deepEqual(num(/^MIN_SIZE, MAX_SIZE = (\d+), (\d+)/m), [GROUP_LIMITS.minSize, GROUP_LIMITS.maxSize])
  assert.deepEqual(num(/^NAME_MIN, NAME_MAX = (\d+), (\d+)/m), [GROUP_LIMITS.nameMin, GROUP_LIMITS.nameMax])
  assert.deepEqual(num(/^INTRO_MAX = (\d+)/m), [GROUP_LIMITS.introMax])
  assert.deepEqual(num(/^MAX_GROUPS_PER_USER = (\d+)/m), [GROUP_LIMITS.maxGroups])
  assert.deepEqual(num(/^CODE_LEN = (\d+)/m), [GROUP_LIMITS.codeLen])
})

test('建組校驗', () => {
  const ok = validateGroup({ skill_code: 'A1-3', name: ' 找错小队 ', intro: '' })
  assert.equal(ok.ok, true)
  assert.deepEqual(ok.body, { skill_code: 'A1-3', name: '找错小队', intro: '' })
  assert.match(validateGroup({ skill_code: '', name: '找错小队' }).error, /技能/)
  assert.match(validateGroup({ skill_code: 'A1-3', name: '甲' }).error, /组名/)
  assert.match(validateGroup({ skill_code: 'A1-3', name: '字'.repeat(21) }).error, /组名/)
  assert.match(validateGroup({ skill_code: 'A1-3', name: '找错小队', intro: '字'.repeat(201) }).error, /简介/)
})

test('邀請碼規整', () => {
  assert.equal(normCode(' abcd 23ef '), 'ABCD23EF')
  assert.equal(normCode('abc'), '')
  assert.equal(normCode(''), '')
})

test('顯示與地址', () => {
  const g = groupItem({ id: 3, name: '小队', skill_code: 'A1-3', skill_name: '找错', members: 2, max_size: 5,
    size_note: '组队中，还差 1 人', forming: true, is_owner: true, invite_code: 'ABCD23EF', posts: 4 })
  assert.equal(g.size, '2/5 人')
  assert.equal(g.role, '组长')
  assert.equal(g.code, 'ABCD23EF')
  assert.equal(groupItem({ id: 1, members: 5, max_size: 5, full: true }).role, '组员')
  assert.equal(groupUrl(3), '/pages/groups/detail?id=3')
  assert.equal(groupPostUrl(3), '/pages/community/post?group=3')
  assert.equal(groupPostsQuery(3, 2), 'script=hans&group=3&page=2')
})
