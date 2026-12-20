// 用途：M17-12b 一鍵成片把關模擬器（B1-2，2026-12-14）的純函數和播放器：每句秒數、總時長、試播定位、交卷提醒、配音播放。
// 秒數算法與後端 sim_dub.cell_secs 一致。
import { apiUrl } from './net.js'

/** 現在選的聲音：0 女聲、1 男聲；還沒選時用 0。 */
export function voiceOf(data, ans) {
  const s = data.sets.find((x) => x.id === 'voice')
  return (s.opts.find((o) => o.id === ans.set.voice) || { v: 0 }).v
}

/** 第 i 句現在用的配音：重做過的用所選標註，否則用 AI 原來的。 */
export const dubOf = (data, ans, i) => data.rows[i].dub.find((o) => o.id === ans.dub[i]) || data.rows[i].ai

/** 第 i 句現在的字幕或畫面（k＝sub／pic）。 */
export const itemOf = (data, ans, k, i) => data.rows[i][k].find((o) => o.id === ans[k][i])

/** 每句在片子裡占多少秒（含句間留空）。 */
export function cellSecs(data, ans) {
  const v = voiceOf(data, ans)
  return data.rows.map((_, i) => dubOf(data, ans, i).sec[v] / ans.speed + data.gap)
}

export const sum = (xs) => xs.reduce((a, b) => a + b, 0)

/** 畫面慢慢推近：t 秒時的取景框；素材放完返回 null（黑屏）。 */
export function frameAt(pic, t) {
  if (t > pic.sec + 0.01) return null
  const c = pic.cell, k = 1 - 0.1 * Math.max(0, t) / pic.sec, h = c.h * k
  return { h, x: c.x + ((c.h - h) * 9) / 32, y: c.y + (c.h - h) / 2 }
}

/** 設定是否都選了。 */
export const ready = (data, ans) => data.sets.every((s) => ans.set[s.id])

/** 交卷前還沒做完的提醒。 */
export function dubMissing(ans, data) {
  if (!data) return ''
  if (!ready(data, ans)) return '设定还没有选完。'
  const same = ans.dub.every((x) => !x) && ['sub', 'pic'].every((k) => ans[k].every((x, i) => x === data.init[k][i]))
  return same ? '片子还没有改过。' : ''
}

/** 配音播放器：先整段下載再播（iOS 需要），同一段只下載一次。play 返回 false＝沒加載出來；被新的播放取代時返回 null。 */
export function dubPlayer() {
  const urls = {}
  let el = null, run = 0
  const get = async (src) => {
    if (!urls[src]) {
      const r = await fetch(apiUrl(`/api/sim/dub/${src}.mp3`))
      if (!r.ok) throw new Error('load')
      urls[src] = URL.createObjectURL(await r.blob())
    }
    return urls[src]
  }
  const stop = () => { run += 1; if (el) { el.onended = null; el.pause() } }
  return {
    stop,
    preload: (list) => { list.forEach((s) => get(s).catch(() => {})) },
    time: () => (el ? el.currentTime : 0),
    async play(src, speed, onEnd) {
      stop()
      const me = run
      if (!el) el = new Audio()
      try {
        const u = await get(src)
        if (me !== run) return null
        el.src = u
        el.defaultPlaybackRate = el.playbackRate = speed
        el.onended = () => { if (me === run) onEnd() }
        await el.play()
        return me === run ? true : null
      } catch { return me === run ? false : null }
    },
    close() { stop(); Object.values(urls).forEach((u) => URL.revokeObjectURL(u)) },
  }
}
