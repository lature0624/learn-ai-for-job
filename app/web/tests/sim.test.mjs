// 用途：M16 操作模擬、考後路徑、協作記錄適用範圍的前端純函數測試（2026-12-13）。
import test from 'node:test'
import assert from 'node:assert/strict'
import { actKey, brollIcon, clearedLv, dailyText, elBox, emptyAnswer, levelView, missing, moveItem, recordArena, sceneOf, segAt, snapX, totalSec } from '../src/utils/sim.js'
import { journeyView, nextView } from '../src/utils/journey.js'
import { heroView, resultView } from '../src/utils/test.js'
import { needsAiLog } from '../src/utils/ailog.js'

test('海報外框與後端同公式、吸附', () => {
  assert.deepEqual(elBox('title', '慢煮时光', { x: 7, y: 8, size: 10 }), { x: 7, y: 8, w: 40, h: 12.5 })
  const c = elBox('cta', '马上选杯', { x: 0, y: 0, size: 5 })
  assert.equal(c.w, 28); assert.equal(c.h, 10.25)
  assert.ok(Math.abs(elBox('price', '¥89', { x: 0, y: 0, size: 10 }).w - 18) < 1e-9)
  assert.deepEqual(snapX(7.5, 20, [{ x: 7, w: 40 }]), { x: 7, guide: 7 })
  assert.deepEqual(snapX(20, 20, [{ x: 7, w: 10 }]), { x: 20, guide: null })
  assert.equal(snapX(39.6, 20, []).x, 40)
})

test('粗剪重排、時長、播放定位', () => {
  assert.deepEqual(moveItem(['a', 'b', 'c'], 0, 2), ['b', 'c', 'a'])
  assert.deepEqual(moveItem(['a'], 0, 1), ['a'])
  const segs = [{ id: 'a', dur: 2 }, { id: 'b', dur: 3.5 }]
  assert.equal(totalSec(['b', 'a'], segs), 5.5)
  assert.equal(segAt(['b', 'a'], segs, 4).id, 'a')
  assert.equal(segAt(['b', 'a'], segs, 6), null)
  assert.equal(brollIcon('细水流画圈注水'), '🫖')
})

test('作答、測量去重、訓練記錄', () => {
  const b = emptyAnswer('bench', { boards: [{}, {}] })
  b.boards[0] = { part: 'R1', fault: 'open' }
  assert.match(missing('bench', b), /第 2 块板/)
  assert.equal(actKey({ board: 0, mode: 'V', power: true, a: 1, b: 0 }), actKey({ board: 0, mode: 'V', power: true, a: 1, b: 0, text: '9 V' }))
  assert.notEqual(actKey({ board: 0, mode: 'V', power: true, a: 1, b: 0 }), actKey({ board: 0, mode: 'V', power: true, a: 0, b: 1 }))
  const m = {}
  const st = { get: (k) => m[k], set: (k, v) => { m[k] = v } }
  recordArena(st, 'bench', { passed: true, score: 80 })
  const r = recordArena(st, 'bench', { passed: true, score: 100 })
  assert.deepEqual(r.rec, { n: 2, streak: 2, max: 2, best: 100, lv: 2 }); assert.ok(r.best)
  assert.equal(recordArena(st, 'bench', { passed: false, score: 10 }).rec.streak, 0)
  assert.equal(sceneOf('C0-1'), 'bench')
})

test('考後路徑', () => {
  const sk = (code, stage, prereqs = []) => ({ code, name: code, my: { stage, stage_name: '' }, prereqs, jd_count: 3, tools: [] })
  const d = { route_name: 'AI 视觉设计', region_name: '中国内地', skill_code: 'A0-1', tree: { logged_in: true, tiers: [{ code: 'A0', name: '基本功', skills: [sk('A0-1', 'passed_1'), sk('A0-2', 'not_started')] }] },
    goal: { custom: false, n_skills: 2, n_done: 0 }, progress: { total: 4, done: 1, before: 0, left: 3, pct: 25, pct_before: 0, min_days: 1 },
    steps: Array.from({ length: 7 }, (_, i) => ({ code: `s${i}`, name: 'x', remaining: 1, need: 2, text: '作品 1 题', jd_count: 3, locked: i === 6, needs: ['前置'] })),
    next: { kind: 'go', code: 'A0-1', name: 'x', text: '作品 1 题', allowed: true } }
  const v = journeyView(d)
  assert.equal(v.gain, 1); assert.equal(v.steps.length, 5); assert.equal(v.more, 2); assert.equal(v.map.litCount, 1)
  assert.match(journeyView(d, true).steps[6].sub, /先点亮：前置/)
  assert.deepEqual([journeyView(d, false, 3).steps.length, journeyView(d, false, 3).more], [3, 4]) // M16-7 技能頁只展開前 3 關
  assert.equal(nextView({ kind: 'retry', code: 'A', name: 'x', allowed: false, next_at: '2026-12-14T00:00:00Z' }).action, 'learn')
  assert.equal(nextView(null), null)
})

test('結果頭圖與協作記錄適用範圍', () => {
  const r = resultView({ sim: 'bench', passed: true, score: 95, checks: [] })
  assert.deepEqual([r.sim, heroView(r, 'submitted').tone, heroView(r, 'submitted').score], [true, 'pass', 95])
  assert.equal(heroView(null, 'grading').tone, 'wait')
  assert.equal(heroView(resultView({ expired: true }), 'expired').tone, 'fail')
  assert.ok(needsAiLog('work_brief') && needsAiLog('firmware') && !needsAiLog('choice') && !needsAiLog('sim_task') && !needsAiLog('find_errors'))
})

test('M16-5 今日挑戰說明', () => {
  assert.equal(dailyText({ mine: null, cleared: 0 }), '你还没做今天的挑战')
  assert.equal(dailyText({ mine: { score: 70, passed: false }, cleared: 2 }), '最好 70 分，还没过关 · 今天已有 2 人过关')
  assert.equal(dailyText({ mine: { score: 95, passed: true }, cleared: 1 }), '你今天最好 95 分 · 今天已有 1 人过关')
})

test('M16-5b 關卡解鎖', () => {
  const L = [1, 2, 3].map((n) => ({ n, name: `L${n}` }))
  const f = (rec) => levelView(L, rec).map((x) => `${+x.done}${+x.open}${+x.cur}`)
  assert.deepEqual(f(undefined), ['011', '000', '000'])
  assert.deepEqual(f({ lv: 1 }), ['110', '011', '000'])
  assert.deepEqual(f({ lv: 3 }), ['110', '110', '111'])
  assert.equal(clearedLv({ max: 1 }), 2); assert.equal(clearedLv({ max: 0 }), 0) // 分關卡前的舊記錄
  const m = {}
  const st = { get: (k) => m[k], set: (k, v) => { m[k] = v } }
  assert.equal(recordArena(st, 'poster', { passed: false, score: 50, level: 1 }).up, false)
  const a = recordArena(st, 'poster', { passed: true, score: 90, level: 1 })
  assert.deepEqual([a.up, a.rec.lv], [true, 1])
  assert.equal(recordArena(st, 'poster', { passed: true, score: 90, level: 1 }).up, false)
  assert.equal(recordArena(st, 'poster', { passed: true, score: 90, level: 3 }).rec.lv, 3)
})
