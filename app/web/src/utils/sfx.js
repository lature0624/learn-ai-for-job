// 音效與動畫偏好（2026-12-07 M12-1）：點亮技能的短音效用 Web Audio 程序合成（自製，無第三方素材、無需許可），
// 時長 < 1 秒。設置三檔：跟隨系統（默認）／開／關，只存本地。
// 「跟隨系統」：網頁讀不到手機靜音鍵；iOS Safari 的 Web Audio 本身受靜音鍵控制，Android 跟隨媒體音量；
// 系統開啟「減少動態效果」時不播動畫、不播音效。純函數部分可單測，播放部分在無 AudioContext 環境下靜默跳過。

export const SFX_KEY = 'pp_sfx'
export const SFX_OPTIONS = [
  { id: 'follow', name: '跟随系统' },
  { id: 'on', name: '开' },
  { id: 'off', name: '关' },
]

/** 讀偏好；不合法回 follow。 */
export function loadSfx(storage) {
  const v = storage.get(SFX_KEY)
  return SFX_OPTIONS.some((o) => o.id === v) ? v : 'follow'
}

/** 存偏好；不合法不存，返回實際值。 */
export function saveSfx(storage, v) {
  if (!SFX_OPTIONS.some((o) => o.id === v)) return loadSfx(storage)
  storage.set(SFX_KEY, v)
  return v
}

/** 是否播放音效：關 → 否；開 → 是；跟隨系統 → 系統未要求減少動態效果時是（實際靜音由系統決定）。 */
export function shouldPlaySound(pref, env = {}) {
  if (pref === 'off') return false
  if (pref === 'on') return true
  return !env.reducedMotion
}

/** 是否播放動畫：系統要求減少動態效果時不播。 */
export function shouldAnimate(env = {}) {
  return !env.reducedMotion
}

/** 點亮音效的音符：按稀有度升高最後一個音（白→紫），總時長 ≤ 0.9 秒。返回 [{ f, t, d }]。 */
export function chimeNotes(level = 1) {
  const base = [523.25, 659.25, 783.99] // C5 E5 G5
  const top = [1046.5, 1174.66, 1318.51, 1567.98][Math.max(0, Math.min(3, (level || 1) - 1))]
  return [...base.map((f, i) => ({ f, t: i * 0.08, d: 0.25 })), { f: top, t: 0.26, d: 0.6 }]
}

/** 當前瀏覽器環境（無 window 時給默認值）。 */
export function browserEnv() {
  try {
    return { reducedMotion: !!(globalThis.matchMedia && globalThis.matchMedia('(prefers-reduced-motion: reduce)').matches) }
  } catch {
    return { reducedMotion: false }
  }
}

let ctx = null

/** 在用戶點擊時調用，解鎖瀏覽器的自動播放限制。 */
export function unlockAudio() {
  try {
    const AC = globalThis.AudioContext || globalThis.webkitAudioContext
    if (!AC) return
    if (!ctx) ctx = new AC()
    if (ctx.state === 'suspended') ctx.resume()
  } catch { /* 不支持時靜默 */ }
}

/** 播放點亮音效；剛解鎖（resume 進行中）時等恢復後再播；不支持或被瀏覽器限制時靜默跳過。 */
export function playChime(level = 1) {
  try {
    unlockAudio()
    if (!ctx) return false
    if (ctx.state === 'suspended' && ctx.resume) {
      const at = Date.now() // 未經點擊時 resume 可能拖到下次點擊才完成；超過 1 秒就不補播
      ctx.resume().then(() => Date.now() - at < 1000 && schedule(level)).catch(() => {})
      return true
    }
    return ctx.state === 'running' ? schedule(level) : false
  } catch {
    return false
  }
}

function schedule(level) {
  if (!ctx || ctx.state !== 'running') return false
  const now = ctx.currentTime
  for (const n of chimeNotes(level)) {
    const o = ctx.createOscillator()
    const g = ctx.createGain()
    o.type = 'sine'
    o.frequency.value = n.f
    g.gain.setValueAtTime(0.0001, now + n.t)
    g.gain.exponentialRampToValueAtTime(0.18, now + n.t + 0.02)
    g.gain.exponentialRampToValueAtTime(0.0001, now + n.t + n.d)
    o.connect(g).connect(ctx.destination)
    o.start(now + n.t)
    o.stop(now + n.t + n.d + 0.02)
  }
  return true
}

// ---- M16（2026-12-13）考試與訓練的操作音：點選、吸附、錯誤、過關、未過 ----
const FX = {
  tap: [{ f: 660, t: 0, d: 0.06, v: 0.06 }],
  snap: [{ f: 980, t: 0, d: 0.05, v: 0.07 }],
  beep: [{ f: 1200, t: 0, d: 0.09, v: 0.08 }],
  warn: [{ f: 190, t: 0, d: 0.16, v: 0.16 }, { f: 150, t: 0.18, d: 0.22, v: 0.16 }],
  win: [{ f: 523, t: 0, d: 0.2, v: 0.14 }, { f: 659, t: 0.1, d: 0.2, v: 0.14 }, { f: 784, t: 0.2, d: 0.2, v: 0.14 }, { f: 1047, t: 0.32, d: 0.5, v: 0.16 }],
  lose: [{ f: 392, t: 0, d: 0.25, v: 0.1 }, { f: 330, t: 0.2, d: 0.4, v: 0.1 }],
}

/** 播放操作音；pref 為音效設置（loadSfx 的值）。不支持或關閉時靜默，返回是否播放。 */
export function playFx(name, pref = 'follow') {
  if (!FX[name] || !shouldPlaySound(pref, browserEnv())) return false
  try {
    unlockAudio()
    if (!ctx || ctx.state !== 'running') return false
    const now = ctx.currentTime
    for (const n of FX[name]) {
      const o = ctx.createOscillator()
      const g = ctx.createGain()
      o.type = name === 'warn' ? 'square' : 'sine'
      o.frequency.value = n.f
      g.gain.setValueAtTime(0.0001, now + n.t)
      g.gain.exponentialRampToValueAtTime(n.v, now + n.t + 0.01)
      g.gain.exponentialRampToValueAtTime(0.0001, now + n.t + n.d)
      o.connect(g).connect(ctx.destination)
      o.start(now + n.t)
      o.stop(now + n.t + n.d + 0.02)
    }
    return true
  } catch { return false }
}
