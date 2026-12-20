// 用途：M17-12b 端側 AI 部署模擬器（C1-2，2026-12-14）純函數：體積／內存／速度、分數表編號、報警統計、縮圖樣式、交卷提醒。
// cost()、alarmsOf()、keyOf() 必須和後端 sim_edge.py 一致（tests/sim-edge.test.mjs 有比對）。

export const COLS = 8, ROWS = 6
export const full = (d) => d.edit.includes('net')
/** 作答補上本關固定的設定。 */
export const cfgOf = (d, a) => ({ ...a, ...(d.fixed || {}) })

/** 體積 KB、內存 KB、每幀毫秒數、實際每隔多少毫秒處理一幀。 */
export function cost(d, model, prec) {
  const z = d.nets[model], b = prec === 'f32' ? 4 : 1
  const ms = d.pre + (z.mac / 1000 / d.chip.speed) * (prec === 'f32' ? d.slow : 1)
  return { flash: (z.w * b + z.b * 4) / 1024, ram: (z.peak * b) / 1024, ms, step: Math.ceil(ms / d.chip.gap) * d.chip.gap }
}
export const respond = (k, hold) => hold * k.step + k.ms

/** 模型實際看到的畫面和訓練時相比：方向反了沒有、紅藍反了沒有（0 一致、1 相反）。 */
export const relOf = (d, c) => ({ rot: +(c.flip !== d.cam.mount), order: +(!!c.swap !== (d.cam.order !== d.train)) })

/** 設定 → 分數表編號；還沒選齊返回空串。 */
export function keyOf(d, a) {
  const c = cfgOf(d, a), r = relOf(d, c)
  const p = c.prec === 'f32' ? 0 : (d.calib.find((x) => x.id === c.calib) || { p: -1 }).p
  if (!c.fit || !c.model || p < 0) return ''
  const ix = (t, k) => t.findIndex((x) => x[0] === k)
  return `${d.ver}${r.rot}${r.order}${ix(d.norms, c.norm)}${ix(d.fits, c.fit)}${ix(d.models, c.model)}${p}`
}

/** 燒錄結果：'' 可以跑，否則是設備報的錯。 */
export function bootError(d, a) {
  const c = cfgOf(d, a)
  if (!c.fit) return '先选画面怎么裁切'
  if (!c.model) return '先选模型'
  if (c.prec === 'i8' && !c.calib) return '先选校准用的照片'
  const k = cost(d, c.model, c.prec)
  if (k.flash > d.chip.flash) return `烧录失败：模型 ${k.flash.toFixed(1)} KB，剩余 Flash 只有 ${d.chip.flash} KB`
  if (k.ram > d.chip.ram) return `启动失败：内存不足，要 ${k.ram.toFixed(1)} KB，只剩 ${d.chip.ram} KB`
  return ''
}

/** 一段片子連續 hold 幀都達到的最高分；門檻不高於它就報警。 */
export function levelOf(s, hold) {
  let m = 0
  for (let i = 0; i + hold <= s.length; i++) m = Math.max(m, Math.min(...s.slice(i, i + hold)))
  return m
}
/** 每段片子：分數、有沒有報警、對不對。 */
export function alarmsOf(d, a, scores) {
  const c = cfgOf(d, a)
  return d.clips.map((x) => { const s = scores[x.i], hit = levelOf(s, c.hold) >= c.thr; return { ...x, s, hit, ok: hit === !!x.on } })
}
/** 漏報、誤報：總數和白天、夜裡分開。 */
export function tally(list) {
  const n = (on, ng) => list.filter((x) => !x.ok && !!x.on === on && (ng === undefined || x.night === ng)).length
  return { miss: n(true), fa: n(false), day: [n(true, 0), n(false, 0)], night: [n(true, 1), n(false, 1)] }
}
/** 每一幀都排隊時，開機 1 分鐘後落後幾秒。 */
export const lagOf = (d, k) => Math.max(0, 60 * (1 - d.chip.gap / k.ms))

const at = (i) => ({ backgroundSize: `${COLS * 100}% ${ROWS * 100}%`, backgroundPosition: `${((i % COLS) / (COLS - 1)) * 100}% ${(Math.floor(i / COLS) / (ROWS - 1)) * 100}%` })
/** 攝像頭原圖的縮圖。 */
export const photo = (dev, i, flip = 0) => ({ backgroundImage: `url(/static/sim/edge/${dev}.jpg)`, ...at(i), transform: flip ? 'rotate(180deg)' : 'none' })
/** 模型看到的畫面；r 見 relOf，fit 為裁切編號。 */
export const seen = (d, i, r, fit) => ({ backgroundImage: `url(/static/sim/edge/${d.dev}_${r.order}${d.fits.findIndex((x) => x[0] === fit)}.png)`, ...at(i), transform: r.rot ? 'rotate(180deg)' : 'none' })

/** 交卷前還沒做完的提醒。 */
export function edgeMissing(a, d) {
  if (!d) return ''
  const no = []
  if (!a.fit) no.push('画面裁切')
  if (full(d)) {
    if (!a.model) no.push('模型')
    if (a.prec === 'i8' && !a.calib) no.push('校准照片')
    if (!a.queue) no.push('来不及的帧')
  }
  return no.length ? `${no.join('、')}还没有选。` : ''
}
