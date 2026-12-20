// 用途：M16 操作模擬題純函數（2026-12-13）：海報元素外框（與後端 sim_tasks.el_box 同公式）、拖動吸附、粗剪重排與時長、
//       萬用表讀數緩存鍵、作答完整度檢查、訓練連勝。不依賴 uni／Vue，便於 node:test。

import { listingMissing } from './simListing.js'
import { undone } from './simQc.js'
import { undecided } from './simShot.js'
import { captionMissing } from './simCaption.js'
import { storyMissing } from './simStory.js'
import { recapMissing } from './simRecap.js'
import { retouchMissing } from './simRetouch.js'
import { draftMissing } from './simDraft.js'
import { dubMissing } from './simDub.js'
import { motorMissing } from './simMotor.js'
import { aifwMissing } from './simAifw.js'
import { edgeMissing } from './simEdge.js'
import { apiMissing } from './simApi.js'
import { agentMissing } from './simAgent.js'
import { swapMissing } from './simSwap.js'
import { rackMissing } from './simRack.js'
import { sqlMissing } from './simSql.js'
import { dashMissing } from './simDash.js'
import { aiuiMissing } from './simAiui.js'
import { uiMissing } from './simUi.js'
import { gaugeMissing } from './simGauge.js'
import { toneMissing } from './simTone.js'

// 美術圖：static/sim/ 下 scene_bench／scene_studio／scene_edit／prod_mug／prod_lamp／prod_shoe（.jpg，單張 ≤200KB；2026-12-13 本機 codex 生成，
// 提示詞見 promo/sim-art-prompt.txt，已看圖確認無文字、人物、logo）。要退回純漸層底時改 false
export const ART_READY = true
export const PROD_EMOJI = { prod_mug: '☕', prod_lamp: '💡', prod_shoe: '👟' }
export const SCENES = { bench: 'scene_bench', studio: 'scene_studio', edit: 'scene_edit' }

/** 技能代碼 → 考場場景：A 設計工作室、B 剪輯室、C 維修台、E 機房（借用維修台）。 */
export function sceneOf(code) {
  return { A: 'studio', B: 'edit', C: 'bench', E: 'bench' }[String(code || '')[0]] || 'studio'
}

/** 場景背景樣式：圖片上疊深色漸層；圖片缺失時仍有漸層底色。 */
export function sceneStyle(scene) {
  const f = SCENES[scene] || SCENES.studio
  if (!ART_READY) return { bench: 'background-image:radial-gradient(circle at 80% 0%, #2c6a4f, #0a1020 62%)', edit: 'background-image:radial-gradient(circle at 80% 0%, #4c35b5, #0a1020 62%)' }[scene] || 'background-image:radial-gradient(circle at 80% 0%, #1d5c9e, #0a1020 62%)'
  return `background-image:linear-gradient(180deg, rgba(10,16,32,.62) 0%, rgba(10,16,32,.7) 40%, rgba(10,16,32,1) 92%),url(static/sim/${f}.jpg)`
}

/** 有操作訓練的技能 → 訓練項目。 */
export const ARENA_OF = { 'C0-1': 'bench', 'A0-2': 'poster', 'B0-1': 'timeline', 'B0-4': 'light', 'C0-2': 'pcb', 'C0-3': 'fw', 'C0-4': 'cad', 'A1-3': 'qc', 'B1-4': 'shot', 'A0-1': 'matte', 'A0-3': 'listing', 'A0-4': 'tone', 'B0-2': 'caption', 'B0-3': 'story', 'B0-5': 'recap', 'A1-2': 'retouch', 'B1-1': 'draft', 'B1-2': 'dub', 'C1-4': 'motor', 'C1-1': 'aifw', 'C1-2': 'edge', 'C1-3': 'gauge', 'D0-3': 'api', 'D1-2': 'agent', 'E0-1': 'swap', 'E0-2': 'rack', 'F0-2': 'sql', 'F0-4': 'dash', 'G0-4': 'ui', 'G1-3': 'aiui' }
export const arenaUrl = (sim) => `/pages/arena/index${sim ? `?sim=${sim}` : ''}`

// ---- 海報 ----

/** 元素外框 { x, y, w, h }（單位＝畫布寬的 1/100）。 */
export function elBox(key, text, e) {
  const s = e.size
  let n = 0
  for (const ch of text) n += ch.codePointAt(0) > 255 ? 1 : 0.6
  const pad = key === 'cta'
  return { x: e.x, y: e.y, w: n * s + (pad ? 1.6 * s : 0), h: s * 1.25 + (pad ? 0.8 * s : 0) }
}

/** 拖動吸附：左邊緣或中線靠近其他元素或畫布中線 0.9 以內即貼齊；返回 { x, guide }（guide 為輔助線位置或 null）。 */
export function snapX(x, w, others, canvasW = 100) {
  const T = 0.9
  let best = { x, guide: null, d: T }
  const tryAt = (nx, guide) => { const d = Math.abs(nx - x); if (d < best.d) best = { x: nx, guide, d } }
  for (const o of others) {
    tryAt(o.x, o.x)
    tryAt(o.x + o.w / 2 - w / 2, o.x + o.w / 2)
  }
  tryAt(canvasW / 2 - w / 2, canvasW / 2)
  return { x: Math.round(best.x * 100) / 100, guide: best.guide }
}

// ---- 粗剪 ----

/** 把第 from 個移到第 to 個。 */
export function moveItem(list, from, to) {
  if (from === to || from < 0 || to < 0 || from >= list.length || to >= list.length) return list
  const out = list.slice()
  out.splice(to, 0, out.splice(from, 1)[0])
  return out
}

/** 選中片段總時長（秒）。 */
export function totalSec(order, segs) {
  const d = Object.fromEntries((segs || []).map((s) => [s.id, s.dur]))
  return Math.round(order.reduce((n, id) => n + (d[id] || 0), 0) * 10) / 10
}

/** 播放到第 t 秒時所在的片段 { id, i, inner }；播完返回 null。 */
export function segAt(order, segs, t) {
  const d = Object.fromEntries((segs || []).map((s) => [s.id, s.dur]))
  let acc = 0
  for (let i = 0; i < order.length; i++) {
    if (t < acc + d[order[i]]) return { id: order[i], i, inner: (t - acc) / d[order[i]] }
    acc += d[order[i]]
  }
  return null
}

const EMOJI = [['瓜蒂', '🌱'], ['花纹', '🍉'], ['拍西瓜', '✋'], ['收银', '🛒'], ['水龙头', '🚰'], ['充电', '🔌'], ['水渍', '💧'], ['货车', '🚚'],
  ['滤纸', '☕'], ['气泡', '🫧'], ['注水', '🫖'], ['招牌', '🏪']]
/** 補充畫面的圖示。 */
export function brollIcon(name) {
  const hit = EMOJI.find(([k]) => String(name || '').includes(k))
  return hit ? hit[1] : '🎞️'
}

// ---- 萬用表 ----

/** 同一設置重複測量不重複計次。 */
export const actKey = (a) => `${a.board}|${a.mode}|${a.mode === 'R' && !a.power ? 0 : a.power ? 1 : 0}|${a.a}|${a.b}`
export const POINT_NAMES = ['GND', 'TP1', 'TP2', 'TP3', 'TP4', 'TP5', 'TP6']

// ---- 作答 ----

/** 空作答。 */
export function emptyAnswer(sim, data) {
  if (sim === 'bench') return { boards: data.boards.map(() => ({ part: '', fault: '' })) }
  if (sim === 'poster') return { els: JSON.parse(JSON.stringify(data.init)) }
  if (sim === 'light') return { lights: JSON.parse(JSON.stringify(data.init)) }
  if (sim === 'pcb') return { cap: data.cap, edges: [], vias: [] }
  if (sim === 'fw') return { pull: 'none', act: 1, deb: 0, long: data.longs[0], table: data.states.map((_, i) => data.events.map(() => i)), cmp: [0, 0], adc: 0 }
  if (sim === 'cad' || sim === 'matte' || sim === 'listing' || sim === 'tone' || sim === 'caption' || sim === 'story' || sim === 'recap' || sim === 'retouch' || sim === 'draft' || sim === 'dub' || sim === 'motor' || sim === 'aifw' || sim === 'edge' || sim === 'gauge' || sim === 'api' || sim === 'agent' || sim === 'swap' || sim === 'rack' || sim === 'sql' || sim === 'dash' || sim === 'ui' || sim === 'aiui') return JSON.parse(JSON.stringify(data.init))
  if (sim === 'qc') return { images: data.images.map(() => ({ ok: false, marks: [] })) }
  if (sim === 'shot') return { shots: data.shots.map(() => ({ marks: [], use: '', in: 0, out: data.frames - 1 })) }
  return { order: data.segs.map((s) => s.id), broll: {} }
}

/** 交卷前還沒做完的提醒；做完返回空串。 */
export function missing(sim, ans, data = null) {
  if (sim === 'bench') {
    const no = ans.boards.map((b, i) => (b.part && b.fault ? 0 : i + 1)).filter(Boolean)
    return no.length ? `第 ${no.join('、')} 块板还没给出诊断，会算未找出故障。` : ''
  }
  if (sim === 'pcb') return !ans.edges.length ? '还没有走线。' : ans.cap === null ? '去耦电容 C1 还没放。' : ''
  if (sim === 'fw') return ans.table.every((r, i) => r.every((x) => x === i)) ? '状态转移表还没填，按键不会有反应。' : ''
  if (sim === 'cad') return ans.cuts.some((c) => !c.f) ? '还有插座开口没有选面。' : ''
  if (sim === 'qc') { const no = undone(ans); return !no.length ? '' : ans.images.length > 1 ? `图 ${no.join('、')} 还没有结论。` : '还没有标出失真。' }
  if (sim === 'shot') { const no = undecided(ans); return !no.length ? '' : ans.shots.length > 1 ? `镜头 ${no.join('、')} 还没决定截取还是重做。` : '还没决定截取还是重做。' }
  if (sim === 'matte') { const c = ans.cuts[ans.photo]; return c.outer.length < 3 ? '选中的照片还没有描出轮廓。' : ans.cuts.length > 1 && c.hole.length < 3 ? '把手中间的背景还没有抠掉。' : '' }
  if (sim === 'listing') return listingMissing(ans)
  if (sim === 'tone') return toneMissing(ans)
  if (sim === 'caption') return captionMissing(ans, data)
  if (sim === 'story') return storyMissing(ans, data)
  if (sim === 'recap') return recapMissing(ans, data)
  if (sim === 'retouch') return retouchMissing(ans, data)
  if (sim === 'draft') return draftMissing(ans, data)
  if (sim === 'dub') return dubMissing(ans, data)
  if (sim === 'motor') return motorMissing(ans, data)
  if (sim === 'aifw') return aifwMissing(ans, data)
  if (sim === 'edge') return edgeMissing(ans, data)
  if (sim === 'gauge') return gaugeMissing(ans, data)
  if (sim === 'api') return apiMissing(ans, data)
  if (sim === 'agent') return agentMissing(ans, data)
  if (sim === 'swap') return swapMissing(ans)
  if (sim === 'rack') return rackMissing(ans, data)
  if (sim === 'sql') return sqlMissing(ans, data)
  if (sim === 'dash') return dashMissing(ans, data)
  if (sim === 'aiui') return aiuiMissing(ans, data)
  if (sim === 'ui') return uiMissing(ans, data)
  if (sim === 'timeline' && !Object.values(ans.broll).some(Boolean)) return '还没有配任何补充画面。'
  return ''
}

// ---- 訓練記錄（只存本地） ----

const KEY = 'pp_arena'
export function loadArena(storage) {
  try { const v = storage.get(KEY); return (typeof v === 'string' ? JSON.parse(v) : v) || {} } catch { return {} }
}
/** 已通過的最高關；分關卡之前的舊記錄過關過的算第 2 關（與後端一致）。 */
export const clearedLv = (rec) => (rec ? rec.lv ?? (rec.max > 0 ? 2 : 0) : 0)
/** 關卡列表附狀態：done 已過、open 可玩、cur 建議玩的一關（第一個沒過的，全過則為最後一關）。 */
export function levelView(levels, rec) {
  const lv = clearedLv(rec)
  return (levels || []).map((x) => ({ ...x, done: x.n <= lv, open: x.n <= lv + 1, cur: x.n === Math.min(lv + 1, levels.length) }))
}
/** 記一局：連勝、最高連勝、最好分數、局數、最高關；返回 { rec, all, best, up }（best＝刷新了最好分數，up＝首次通過更高一關）。 */
export function recordArena(storage, sim, res) {
  const all = loadArena(storage)
  const o = all[sim] || { n: 0, streak: 0, max: 0, best: 0 }
  const streak = res.passed ? o.streak + 1 : 0
  const rec = { n: o.n + 1, streak, max: Math.max(o.max, streak), best: Math.max(o.best, res.score), lv: Math.max(clearedLv(o), res.passed ? res.level || 2 : 0) }
  all[sim] = rec
  storage.set(KEY, JSON.stringify(all))
  return { rec, all, best: o.n > 0 && res.score > o.best, up: rec.lv > clearedLv(o) }
}

/** 今日挑戰卡的說明：本人結果＋全站過關人數（0 人時不顯示人數）。 */
export function dailyText(d) {
  const me = !d.mine ? '你还没做今天的挑战' : d.mine.passed ? `你今天最好 ${d.mine.score} 分` : `最好 ${d.mine.score} 分，还没过关`
  return d.cleared ? `${me} · 今天已有 ${d.cleared} 人过关` : me
}
