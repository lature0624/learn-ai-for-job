// 用途：M17-12b 外殼建模模擬器前端純函數測試（2026-12-13）。
import test from 'node:test'
import assert from 'node:assert/strict'
import { camera, drawSide, drawTop, holes0, mesh, portRect, project, volume, wallCells } from '../src/utils/simCad.js'
import { ARENA_OF, emptyAnswer, missing } from '../src/utils/sim.js'

const board = { L: 80, W: 50, T: 1.6, hole: 3.2, dx: 70.5, dy: 41, pin: 2, tall: 10, mx: { from: 'right', v: 4 }, my: { from: 'front', v: 5 } }
const data = { board, ports: [{ name: 'USB-C', f: 'back', w: 9, h: 3.2, from: 'right', v: 20 }, { name: 'S', f: 'left', w: 8, h: 5.8, from: 'front', v: 18 }] }
const ans = { L: 84, W: 54, H: 20, t: 1.6, h: 3, D: 5.5, d: 2.5, x: 7, y: 7, dx: 70.5, dy: 41, cuts: [{ f: 'back', p: 62, z: 8, w: 10, h: 4 }, { f: '', p: 20, z: 9, w: 9, h: 6 }] }

test('圖紙換算：從右邊或後邊標註', () => {
  assert.deepEqual(holes0(board), [5.5, 5])
  assert.deepEqual(portRect(board, data.ports[0]), [55.5, 43, 64.5, 50])
  assert.deepEqual(portRect(board, data.ports[1]), [0, 14, 7, 22])
})

test('用料：與後端 test_cad_volume 同一例', () => {
  const c = { L: 10, W: 10, H: 10, t: 1, h: 2, D: 3, d: 1, cuts: [{ f: 'front', p: 5, z: 5, w: 2, h: 3 }] }
  assert.ok(Math.abs(volume(c) - (1000 - 576 + 16 * Math.PI - 6)) < 1e-9)
})

test('牆開口：去掉開口後面積正確，出界的開口被裁掉', () => {
  const area = (cs) => cs.reduce((n, [a, b, c, d]) => n + (b - a) * (d - c), 0)
  assert.equal(area(wallCells(0, 20, 0, 10, [{ p: 10, z: 5, w: 4, h: 2 }])), 192)
  assert.equal(area(wallCells(0, 20, 0, 10, [{ p: 0, z: 5, w: 4, h: 2 }])), 196)
  assert.equal(area(wallCells(0, 20, 0, 10, [{ p: 50, z: 5, w: 4, h: 2 }])), 200)
})

test('網格：都是有效數，裝上電路板才有半透明面，極端尺寸不出錯', () => {
  const a = mesh(data, ans, false), b = mesh(data, ans, true)
  assert.equal(a.glass.length, 0); assert.equal(b.glass.length, 6 * 6 * 9); assert.ok(b.tri.length > a.tri.length && a.tri.length % 9 === 0 && a.line.length % 6 === 0)
  for (const x of [{}, { L: 0, W: 0, H: 0 }, { t: 100 }, { t: 0 }, { D: 0 }, { d: 9 }, { h: 0 }]) for (const k of ['tri', 'line', 'glass']) assert.ok(mesh(data, { ...ans, ...x }, true)[k].every(Number.isFinite))
})

test('相機：外形始終在畫面內，正面時 X 向右、Z 向上', () => {
  for (const asp of [0.8, 1.6]) for (const [yaw, p] of [[-0.55, 0.65], [2, 1.5], [0, 0], [1, -0.5]]) {
    const m = camera([84, 54, 20], yaw, p, asp)
    for (const q of [[0, 0, 0], [84, 54, 20], [84, 0, 20], [0, 54, 0]]) for (const v of project(m, q)) assert.ok(v > 0 && v < 100)
  }
  const m = camera([84, 54, 20], 0, 0, 1.5)
  assert.ok(project(m, [84, 0, 0])[0] > project(m, [0, 0, 0])[0] && project(m, [0, 0, 20])[1] < project(m, [0, 0, 0])[1])
  const t = camera([84, 54, 20], 0, Math.PI / 2, 1.5)
  assert.ok(project(t, [0, 54, 0])[1] < project(t, [0, 0, 0])[1])   // 俯視時後面在上，與圖紙一致
})

test('圖紙標出全部尺寸', () => {
  const top = drawTop(data), side = drawSide(data)
  const s = top.texts.map((x) => x.s), e = side.texts.map((x) => x.s)
  for (const v of ['80', '50', '70.5', '41', '4', '5', '20', '18']) assert.ok(s.includes(v), v)
  assert.ok(!s.includes('5.5'))   // 從右邊標註時不直接給左邊的距離
  for (const v of ['10', '2', '厚 1.6', '3.2', '5.8']) assert.ok(e.includes(v), v)
  for (const d of [top, side]) for (const q of [...d.shapes, ...d.texts]) for (const v of Object.values(q)) assert.ok(typeof v !== 'number' || Number.isFinite(v))
  for (const d of [top, side]) for (const q of d.texts) assert.ok(q.x > 5 && q.x < d.w - 5 && q.y > 5 && q.y < d.h - 5, JSON.stringify(q))
})

test('接入：空作答、提醒、訓練場入口', () => {
  assert.equal(ARENA_OF['C0-4'], 'cad')
  const a = emptyAnswer('cad', { init: ans })
  assert.deepEqual(a, ans); assert.notEqual(a.cuts[0], ans.cuts[0])
  assert.match(missing('cad', a), /选面/)
  a.cuts[1].f = 'left'
  assert.equal(missing('cad', a), '')
})
