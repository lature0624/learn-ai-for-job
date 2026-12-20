// 用途：M17-12b 腳本與分鏡模擬器前端純函數測試（2026-12-14）：字數與後端一致、取景框邊界、景別、說話進度、試播定位、提醒。
import test from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { AR, cellAt, cellsOf, charCount, clampFrame, linesOf, needSec, resetFrame, shotName, spoken, storyMissing, totalOf, zoomFrame } from '../src/utils/simStory.js'
import { resultView } from '../src/utils/test.js'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'

test('字數、台詞、入門關自動配的畫面和後端一致', () => {
  const code = `
import json,random
from pathpilot import sim_story as s
out=[]
for lv in (1,2,3):
    for i in range(4):
        p,t=s.build(random.Random(i),lv); a=s.ref(p,t); L=s.script(p,a)
        out.append({'p':p,'a':a,'lines':L,'n':[s.chars(x) for x in L],'cells':s.clean(a,p)['cells']})
print(json.dumps(out))`
  const rows = JSON.parse(execFileSync('.venv/bin/python', ['-c', code], { cwd: new URL('../../server', import.meta.url), encoding: 'utf8' }))
  for (const { p, a, lines, n, cells } of rows) {
    assert.deepEqual(linesOf(p, a), lines)
    assert.deepEqual(lines.map(charCount), n)
    assert.deepEqual(cellsOf(p, a), cells)
    for (const c of cells) assert.deepEqual(clampFrame({ ...c }, p.size, p.frame), c)
    assert.equal(storyMissing(a, p), '')
    assert.match(missing('story', emptyAnswer('story', p), p), p.auto ? /^还没有选开头、三个卖点、结尾。$/ : /还有 6 格没有选画面/)
  }
})

test('取景框移動、縮放和景別', () => {
  const size = [160, 146], range = [24, 146]
  assert.deepEqual(clampFrame({ x: 200, y: -5, h: 80 }, size, range), { x: 115, y: 0, h: 80 })
  const c = resetFrame({ pic: 'a', sec: 2 }, size, range)
  assert.equal(c.h, 146); assert.ok(Math.abs(c.x + (c.h * AR) / 2 - 80) < 0.01)
  zoomFrame(c, 0.5, size, range)
  assert.equal(c.h, 73); assert.ok(Math.abs(c.x + (73 * AR) / 2 - 80) < 0.02 && Math.abs(c.y - 36.5) < 0.02)
  zoomFrame(c, 0.01, size, range); assert.equal(c.h, 24)
  zoomFrame(c, 99, size, range); assert.deepEqual([c.h, c.y], [146, 0])
  assert.deepEqual([160, 100, 60, 40, 20].map((h) => shotName(h, 70 + (h === 40) * 30)), ['远景', '全景', '中景', '近景', '特写'])
})

test('說話進度和試播定位', () => {
  assert.equal(needSec('甩三下，不滴水。', 3), 2)
  assert.equal(spoken('甩三下，不滴水。', 3, 1), '甩三下，')
  assert.equal(spoken('甩三下，不滴水。', 3, 9), '甩三下，不滴水。')
  assert.equal(spoken('甩三下', 3, 0), '')
  const cells = [{ sec: 2 }, { sec: 1.5 }]
  assert.equal(totalOf(cells), 3.5)
  assert.deepEqual(cellAt(cells, 2), { i: 1, t: 0 }); assert.equal(cellAt(cells, 3.5), null)
})

test('登記和結果頁放行講評', () => {
  assert.equal(ARENA_OF['B0-3'], 'story')
  assert.deepEqual(resultView({ sim: 'story', passed: true, score: 100, checks: [], story: { level: 2 } }).story, { level: 2 })
})
