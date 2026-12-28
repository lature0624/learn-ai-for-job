// M11-7（b）實物現場題（qtype=live_task）作答頁與評審頁純函數（2026-12-07）：
// 視頻上傳預檢（只收 1 段 MP4／MOV，上限以接口 live.max_mb 為準）、交卷前本地檢查（與後端 live_task.machine_check 同口徑）、
// 時長文案、交卷確認文案、評審員看到的本次任務（參數、挑戰碼、讀數參考、元數據疑點）。
// 不依賴 uni／Vue，便於 node:test 單測。後端對應 pathpilot/live_task.py、uploads.py。

export const VIDEO_EXT = ['.mp4', '.mov']
// 2026-12-28：上機題（live.soft）不再錄屏，交圖片／PDF／視頻或鏈接＋說明
export const FILE_EXT = ['.jpg', '.jpeg', '.png', '.webp', '.pdf', '.mp4', '.mov']
export const SOFT_NOTE_MIN = 10 // 與後端 live_task.SOFT_NOTE_MIN 一致
export const NOTE_MIN = 2 // 與後端 live_task.NOTE_MIN 一致

/** 參數 key → 中文名（評審員看本次參數用）；未知 key 原樣顯示。 */
export const PARAM_NAMES = {
  from_gpio: '原引脚 GPIO', to_gpio: '改接到 GPIO', r: '限流电阻（Ω）', hz: '闪烁频率（Hz）',
  vin: '输入电压（V）', r1: '上电阻（Ω）', r2: '下电阻（Ω）', n: '排针针数', pin: '测试第几针', no: '材料编号',
}

/** 秒 → 「1 分 30 秒」「45 秒」。 */
export function fmtDur(sec) {
  const s = Math.max(0, Math.round(Number(sec) || 0))
  if (s < 60) return `${s} 秒`
  return s % 60 ? `${Math.floor(s / 60)} 分 ${s % 60} 秒` : `${s / 60} 分钟`
}

/** 字節 → 「12.3MB」（與作品題一致用 10^6）。 */
function mb(bytes) {
  return `${((Number(bytes) || 0) / 1_000_000).toFixed(1)}MB`
}

/** 本題已上傳的成品視頻（現場題只能 1 段）。 */
export function liveVideos(work) {
  return ((work && work.items) || []).filter((i) => i.role === 'final')
}

/**
 * 視頻上傳前預檢：file 為 uni.chooseFile 的 tempFile。返回 { ok, msg }。
 * 已有成品視頻時要求先刪除（後端同樣拒絕）。
 */
export function precheckVideo(file, live, work) {
  if (!file) return { ok: false, msg: '没有选中文件' }
  if (liveVideos(work).length) return { ok: false, msg: '只能交 1 段视频，请先删除已上传的视频再重新上传' }
  const name = String(file.name || file.path || '').toLowerCase()
  if (!VIDEO_EXT.some((e) => name.endsWith(e))) return { ok: false, msg: '请上传 MP4 或 MOV 视频' }
  const size = Number(file.size) || 0
  if (size <= 0) return { ok: false, msg: '文件是空的' }
  const max = ((live && live.max_mb) || 95) * 1_000_000
  if (size > max) return { ok: false, msg: `视频太大（${mb(size)}，上限 ${(live && live.max_mb) || 95}MB），请用 720p 重新录制` }
  return { ok: true, msg: '' }
}

/** 上機題成品上傳前預檢：圖片、PDF、視頻；大小按接口 limits，視頻按 live.max_mb。 */
export function precheckDeliverable(file, live, work) {
  if (!file) return { ok: false, msg: '没有选中文件' }
  const name = String(file.name || file.path || '').toLowerCase()
  const ext = FILE_EXT.find((e) => name.endsWith(e))
  if (!ext) return { ok: false, msg: '请上传图片（JPG／PNG／WEBP）、PDF 或视频（MP4／MOV）' }
  const lim = (work && work.limits) || {}
  if (((work && work.items) || []).length >= (lim.max_files || 20)) return { ok: false, msg: `每题最多上传 ${lim.max_files || 20} 个文件，请先删除不需要的` }
  const size = Number(file.size) || 0
  if (size <= 0) return { ok: false, msg: '文件是空的' }
  const max = VIDEO_EXT.includes(ext) ? (live && live.max_mb) || 95 : 10
  if (size > max * 1_000_000) return { ok: false, msg: `文件太大（${mb(size)}，上限 ${max}MB）` }
  if ((lim.used_bytes || 0) + size > (lim.max_total_mb || 200) * 1_000_000) return { ok: false, msg: `每题上传合计不能超过 ${lim.max_total_mb || 200}MB` }
  return { ok: true, msg: '' }
}

/** 已上傳視頻說明行：文件名、大小、時長（超出範圍時提示）。 */
export function videoLine(f, live) {
  if (!f) return ''
  const lo = (live && live.min_sec) || 60
  const hi = (live && live.max_sec) || 600
  const d = Number(f.duration_sec) || 0
  let tip = ''
  if (d && d < lo) tip = `（太短，需要至少 ${fmtDur(lo)}）`
  else if (d > hi) tip = `（太长，最多 ${fmtDur(hi)}）`
  return `${f.name} · ${mb(f.size_bytes)}${d ? ` · ${fmtDur(d)}` : ''}${tip}`
}

/** 交卷前本地檢查（與後端機器檢查同口徑）：{ ok, checks:[{name, ok}] }。 */
export function liveCheck(work, note, live, linksText = '') {
  const vids = liveVideos(work)
  if (live && live.soft) {
    const checks = [
      { name: '交了成品文件或链接', ok: vids.length > 0 || !!String(linksText || '').trim() },
      { name: `写了结果和说明（不少于 ${SOFT_NOTE_MIN} 字）`, ok: String(note || '').trim().length >= SOFT_NOTE_MIN },
    ]
    return { ok: checks.every((c) => c.ok), checks }
  }
  const one = vids.length === 1 && vids[0].media === 'video'
  const lo = (live && live.min_sec) || 60
  const hi = (live && live.max_sec) || 600
  const d = one ? Number(vids[0].duration_sec) || 0 : 0
  const checks = [
    { name: '已上传 1 段现场视频', ok: one },
    { name: `视频时长 ${fmtDur(lo)}–${fmtDur(hi)}`, ok: one && d >= lo && d <= hi },
    { name: '填写了读数或测试结果', ok: String(note || '').trim().length >= NOTE_MIN },
  ]
  return { ok: checks.every((c) => c.ok), checks }
}

/** 交卷確認文案：本地檢查不過時列出缺項並說明會記未通過。 */
export function liveSubmitConfirm(chk) {
  const bad = ((chk && chk.checks) || []).filter((c) => !c.ok).map((c) => c.name)
  if (bad.length) return `还没完成：${bad.join('、')}。现在交卷会记为未通过，确定？`
  return '交卷后不能再修改和上传。先由 AI 初看，再由同行评审决定是否通过。确定交卷？'
}

/** 參數表：[{ name, value }]，按固定順序。 */
export function paramRows(params) {
  const p = params || {}
  return Object.keys(p).map((k) => ({ name: PARAM_NAMES[k] || k, value: String(p[k]) }))
}

/**
 * 評審員看到的現場題信息（review.detail / 同行任務的 live、live_flags）；不是現場題返回 null。
 * { code, statement, params:[{name,value}], expect, noteHint, flags:[] }
 */
export function reviewerLiveView(d) {
  const lv = d && d.live
  if (!lv) return null
  return {
    code: String(lv.code || ''),
    statement: String(lv.statement || ''),
    params: paramRows(lv.params),
    expect: String(lv.expect || ''),
    noteHint: String(lv.note_hint || ''),
    flags: ((d && d.live_flags) || []).map(String),
  }
}
