// 用途：M17-12b 字幕對時與混音模擬器（B0-2，2026-12-14）的純函數：讀 WAV、K 計權響度（與後端 sim_caption.levels 同公式）、混音、字幕位置和拖動換算；
//       末段的播放器需要瀏覽器的 Web Audio。時間單位＝格（50 毫秒）。讀數全部由前端對下載的聲音本身算出，服務端不另外下發答案。
const clamp = (v, a, b) => Math.min(b, Math.max(a, v))
export const TICK = 800
export const FS = 16000
export const PAD = 2
export const sec = (t) => (t / 20).toFixed(2)
const gain = (x) => 10 ** (x / 20)
export const loud = (e) => -0.691 + 10 * Math.log10(Math.max(e, 1e-12))
const mean = (a) => a.reduce((s, v) => s + v, 0) / Math.max(1, a.length)

/** 讀 16 位單聲道 WAV（自己解析，避免瀏覽器解碼時改變取樣率）。 */
export function readWav(buf) {
  const v = new DataView(buf)
  let p = 12
  while (p + 8 <= v.byteLength) {
    const id = String.fromCharCode(v.getUint8(p), v.getUint8(p + 1), v.getUint8(p + 2), v.getUint8(p + 3)), n = v.getUint32(p + 4, true)
    if (id === 'data') {
      const out = new Float32Array(Math.min(n, v.byteLength - p - 8) >> 1)
      for (let i = 0; i < out.length; i++) out[i] = v.getInt16(p + 8 + i * 2, true) / 32767
      return out
    }
    p += 8 + n + (n % 2)
  }
  throw new Error('不是有效的 WAV')
}

/** BS.1770 K 計權：高架＋高通兩級濾波。 */
function kweight(x) {
  let k = Math.tan(Math.PI * 1681.974450955533 / FS), q = 0.7071752369554196
  const vh = 10 ** (3.999843853973347 / 20), vb = vh ** 0.4996667741545416
  let a0 = 1 + k / q + k * k
  const f1 = [(vh + vb * k / q + k * k) / a0, 2 * (k * k - vh) / a0, (vh - vb * k / q + k * k) / a0, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0]
  k = Math.tan(Math.PI * 38.13547087602444 / FS); q = 0.5003270373238773; a0 = 1 + k / q + k * k
  const f2 = [1, -2, 1, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0]
  for (const [b0, b1, b2, a1, a2] of [f1, f2]) {
    const y = new Float64Array(x.length)
    let x1 = 0, x2 = 0, y1 = 0, y2 = 0
    for (let i = 0; i < x.length; i++) {
      const v = x[i], o = b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
      x2 = x1; x1 = v; y2 = y1; y1 = o; y[i] = o
    }
    x = y
  }
  return x
}

/** 每格的能量 e（K 計權）和峰值 p。 */
export function ticks(x) {
  const k = kweight(x), n = Math.floor(x.length / TICK), e = new Array(n), p = new Array(n)
  for (let t = 0; t < n; t++) {
    let s = 0, m = 0
    for (let i = t * TICK; i < (t + 1) * TICK; i++) { s += k[i] * k[i]; m = Math.max(m, Math.abs(x[i])) }
    e[t] = s / TICK; p[t] = m
  }
  return { e, p }
}

/** 按靜音切出每一句的範圍 [起, 止)；句內不超過 5 格的停頓不切。 */
export function phrases(p) {
  const out = []
  p.forEach((v, t) => { if (v < 1e-4) return; const l = out[out.length - 1]; if (l && t - l[1] <= 5) l[1] = t + 1; else out.push([t, t + 1]) })
  return out
}

/** 整段響度：400 毫秒塊、雙門限。 */
export function integrated(e) {
  let b = []
  for (let i = 0; i + 8 <= e.length; i += 2) { let s = 0; for (let j = i; j < i + 8; j++) s += e[j]; b.push(s / 8) }
  for (const r of [false, true]) { if (!b.length) return -70; const g = r ? loud(mean(b)) - 10 : -70; b = b.filter((x) => loud(x) > g) }
  return b.length ? loud(mean(b)) : -70
}

/** 載入後的素材：v 人聲、m 音樂（各含取樣、逐格能量和峰值）、at 每句範圍、low 哪些格要壓低音樂。 */
export function prepare(voice, music) {
  const v = { x: voice, ...ticks(voice) }, m = { x: music, ...ticks(music) }, at = phrases(v.p), low = new Array(v.e.length).fill(false)
  at.forEach(([s, e]) => { for (let t = Math.max(0, s - PAD); t < Math.min(low.length, e + PAD); t++) low[t] = true })
  return { v, m, at, low }
}

/** 逐格的音量倍數：人聲 gv、音樂 gm（已含總音量）；solo＝'voice'／'music' 時另一路為 0。 */
export function curves(src, a, solo = '') {
  const n = src.low.length, ms = gain(a.master), gv = new Array(n).fill(0), gm = new Array(n)
  src.at.forEach(([s, e], i) => { for (let t = s; t < e; t++) gv[t] = solo === 'music' ? 0 : ms * gain(a.clip[i] || 0) })
  for (let t = 0; t < n; t++) gm[t] = solo === 'voice' ? 0 : ms * gain(a.music - (src.low[t] ? a.duck : 0))
  return { gv, gm }
}

/** 混音讀數：rows 每句人聲、voice 人聲平均、speech／gap 說話時和空檔的音樂、total 整體響度、peak 峰值、now 每格附近 400 毫秒的響度。 */
export function meter(src, a, solo = '') {
  const { gv, gm } = curves(src, a, solo), L = src.m.e.length
  const ev = src.v.e.map((e, t) => e * gv[t] ** 2), e = ev.map((x, t) => x + src.m.e[t % L] * gm[t] ** 2)
  const peak = Math.max(...src.v.p.map((p, t) => p * gv[t] + src.m.p[t % L] * gm[t]))
  const m = loud(mean(src.m.e)) + a.music + a.master
  return { rows: src.at.map(([s, t]) => loud(mean(ev.slice(s, t)))), voice: loud(mean(src.at.flatMap(([s, t]) => ev.slice(s, t)))), speech: m - a.duck, gap: m,
    total: integrated(e), peak: 20 * Math.log10(Math.max(peak, 1e-6)), now: e.map((_, t) => Math.max(-60, loud(mean(e.slice(Math.max(0, t - 4), t + 4))))) }
}

/** 按目前設置混成一段可播放的聲音；音樂音量在相鄰兩格之間漸變，避免咔嗒聲。超過滿刻度會真的削波。 */
export function mix(src, a, solo = '') {
  const { gv, gm } = curves(src, a, solo), out = new Float32Array(src.v.x.length), L = src.m.x.length
  for (let i = 0; i < out.length; i++) {
    const t = Math.min(gv.length - 1, Math.floor(i / TICK)), f = (i % TICK) / TICK, g0 = t ? gm[t - 1] : gm[t]
    out[i] = clamp(src.v.x[i] * gv[t] + src.m.x[i % L] * (g0 + (gm[t] - g0) * f), -1, 1)
  }
  return out
}

/** 波形：把 [a, b) 格分成 n 條，各取最大峰值（0～1）。 */
export function wave(x, a, b, n) {
  const step = (b - a) * TICK / n
  return Array.from({ length: n }, (_, i) => {
    let m = 0
    for (let j = Math.max(0, Math.floor(a * TICK + i * step)); j < Math.min(x.length, a * TICK + (i + 1) * step); j += 4) m = Math.max(m, Math.abs(x[j]))
    return m
  })
}

/** 對時窗口：以這句字幕為中心、寬 w 格，不超出片長。 */
export function windowOf(c, total, w = 90) { const a = clamp(Math.round((c.s + c.e) / 2 - w / 2), 0, Math.max(0, total - w)); return [a, Math.min(total, a + w)] }

/** 拖字幕塊：part＝'s' 改起點、'e' 改終點、'm' 整塊移動；d＝相對 from 的格數。最短 4 格。 */
export function dragCue(c, from, part, d, total) {
  if (part === 's') c.s = clamp(from.s + d, 0, from.e - 4)
  else if (part === 'e') c.e = clamp(from.e + d, from.s + 4, total)
  else { const k = clamp(d, -from.s, total - from.e); c.s = from.s + k; c.e = from.e + k }
}

/** 全部字幕一起移動 d 格；碰到頭尾時各自截住。 */
export function shiftAll(cues, d, total) { for (const c of cues) dragCue(c, { ...c }, 'm', d, total) }

/** 現在該顯示哪幾句字幕。 */
export const showing = (cues, t) => cues.map((c, i) => (t >= c.s && t < c.e ? i : -1)).filter((i) => i >= 0)

/** 交卷前還沒做完的提醒。 */
export function captionMissing(a, data) {
  if (!data) return ''
  const same = a.cues.every((c, i) => c.s === data.init.cues[i].s && c.e === data.init.cues[i].e), no = []
  if (same) no.push('字幕时间还没有调')
  if (data.edit.includes('mix') && a.music === data.init.music && a.duck === data.init.duck && a.master === data.init.master) no.push('声音还没有混')
  return no.length ? `${no.join('，')}。` : ''
}

// ---- 以下需要瀏覽器 ----
let ctx = null

/** 下載並準備口播和音樂。 */
export async function loadSound(voice, music, tries = 0) {
  const q = tries ? `?r=${tries}` : ''
  const [v, m] = await Promise.all([voice, music].map(async (u) => { const r = await fetch(u + q); if (!r.ok) throw new Error(String(r.status)); return readWav(await r.arrayBuffer()) }))
  return prepare(v, m)
}

/** 播放器：play(取樣, 起格, 止格)、stop()、pos() 返回目前的格（小數）；播完調用 onEnd。須在點擊時首次調用。 */
export function player(onEnd) {
  let node = null, t0 = 0, from = 0, to = 0, dead = false
  const stop = () => { if (node) { node.onended = null; try { node.stop() } catch { /* 已停 */ } node = null } }
  return {
    stop: () => stop(),
    close() { dead = true; stop() },
    pos: () => (node ? clamp(from + (ctx.currentTime - t0) * FS / TICK, from, to) : to),
    async play(x, a, b) {
      const AC = globalThis.AudioContext || globalThis.webkitAudioContext
      if (!AC) return false
      if (!ctx) ctx = new AC()
      if (ctx.state !== 'running') await ctx.resume()
      if (dead) return false
      stop()
      const buf = ctx.createBuffer(1, x.length, FS)
      buf.getChannelData(0).set(x)
      const n = ctx.createBufferSource()
      n.buffer = buf; n.connect(ctx.destination)
      n.onended = () => { if (node === n) { node = null; onEnd() } }
      from = a; to = b; t0 = ctx.currentTime
      n.start(0, a * TICK / FS, (b - a) * TICK / FS)
      node = n
      return true
    },
  }
}
