// 用途：M17-12b PCB 佈線模擬器純函數（2026-12-13）：柵格路徑、邊的增刪、連通關係和飛線。判分在後端 sim_pcb.py，這裡不判對錯。
//       邊＝[x, y, 方向(0 右／1 下), 層(0 頂／1 底), 線寬序號]，長 1 格；過孔＝[x, y]。

/** 兩個柵格點之間的折線（先走長的方向），含起點和終點，每步 1 格。 */
export function steps(a, b) {
  const out = [a]
  let [x, y] = a
  const go = (k) => { while (k ? y !== b[1] : x !== b[0]) { if (k) y += Math.sign(b[1] - y); else x += Math.sign(b[0] - x); out.push([x, y]) } }
  const first = Math.abs(b[1] - a[1]) > Math.abs(b[0] - a[0]) ? 1 : 0
  go(first)
  go(1 - first)
  return out
}

/** 相鄰兩點 → 邊的位置 [x, y, 方向]。 */
const edgeAt = (a, b) => [Math.min(a[0], b[0]), Math.min(a[1], b[1]), a[0] === b[0] ? 1 : 0]
const same = (e, p, layer) => e[0] === p[0] && e[1] === p[1] && e[2] === p[2] && e[3] === layer

/** 沿路徑鋪線；已有的邊改成新線寬。返回新數組。 */
export function addPath(edges, pts, layer, w) {
  let out = edges
  for (let i = 1; i < pts.length; i++) {
    const p = edgeAt(pts[i - 1], pts[i])
    out = [...out.filter((e) => !same(e, p, layer)), [...p, layer, w]]
  }
  return out
}

/** 邊的兩個端點。 */
export const ends = (e) => [[e[0], e[1]], [e[0] + (e[2] ? 0 : 1), e[1] + (e[2] ? 1 : 0)]]

/** 擦除：去掉某層上接到這個點的線，以及這個點的過孔。 */
export function eraseAt(ans, p, layer) {
  const hit = (q) => q[0] === p[0] && q[1] === p[1]
  return { edges: ans.edges.filter((e) => e[3] !== layer || !ends(e).some(hit)), vias: ans.vias.filter((v) => !hit(v)) }
}

/** 當前焊盤（含已放的電容）。 */
export function padsOf(data, cap) {
  return cap === null || cap === undefined ? data.pads : [...data.pads, ...data.caps[cap].map((p) => ({ ...p, part: 'C1', th: false }))]
}

/** 飛線：同網絡還沒連通的焊盤組之間，取最近的一對連線（最小生成樹）；返回 [{ a, b, net }]。 */
export function airwires(data, ans) {
  const up = {}
  const find = (k) => { if (!(k in up)) up[k] = k; while (up[k] !== k) k = up[k]; return k }
  const join = (a, b) => { up[find(a)] = find(b) }
  const key = (p, z) => `${p[0]},${p[1]},${z}`
  const pads = padsOf(data, ans.cap)
  for (const e of ans.edges) { const [a, b] = ends(e); join(key(a, e[3]), key(b, e[3])) }
  for (const v of ans.vias) join(key(v, 0), key(v, 1))
  for (const p of pads) if (p.th) join(key([p.x, p.y], 0), key([p.x, p.y], 1))
  const out = []
  for (const net of data.nets) {
    const mine = pads.filter((p) => p.net === net)
    const pairs = []
    mine.forEach((a, i) => mine.slice(i + 1).forEach((b) => pairs.push({ a, b, net, d: Math.hypot(a.x - b.x, a.y - b.y) })))
    for (const q of pairs.sort((m, n) => m.d - n.d)) {
      const [m, n] = [find(key([q.a.x, q.a.y], 0)), find(key([q.b.x, q.b.y], 0))]
      if (m !== n) { up[m] = n; out.push(q) }
    }
  }
  return out
}
