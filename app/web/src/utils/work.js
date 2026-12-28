// 作品驗證題作答頁純函數（2026-12-01 M4-3b）：48 小時倒計時文案、文件大小、選文件前的類型與大小預檢、
// 成品清單逐項對應、草稿內容、本地機器檢查（與後端 pathpilot/uploads.py machine_check 一致）、自動保存判斷。
// 不依賴 uni／Vue，便於 node:test 單測。後端類型白名單以接口 work.limits.types 為準，這裡只做提示性預檢。

/** 擴展名 → 後端類型碼（jpeg 歸 jpg，md 歸 txt）。 */
const EXT = { jpg: 'jpg', jpeg: 'jpg', png: 'png', webp: 'webp', mp4: 'mp4', mov: 'mov', pdf: 'pdf', txt: 'txt', md: 'txt', psd: 'psd', zip: 'zip' }
const FINAL_EXT = ['jpg', 'jpeg', 'png', 'webp', 'mp4', 'mov']

/** 選文件框可選擴展名（成品只收圖片和視頻）。 */
export function acceptExt(role) {
  return (role === 'final' ? FINAL_EXT : Object.keys(EXT)).map((e) => `.${e}`)
}

/** 剩餘時間文案：≥1 小時「剩 h 小时 m 分」，否則「mm:ss」。 */
export function fmtLeft(sec) {
  const s = Math.max(0, Math.floor(Number(sec) || 0))
  if (s >= 3600) return `剩 ${Math.floor(s / 3600)} 小时 ${Math.floor((s % 3600) / 60)} 分`
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}

/** 字節數 → 「1.2MB」「35KB」。 */
export function fmtSize(bytes) {
  const b = Number(bytes) || 0
  if (b >= 1_000_000) return `${(b / 1_000_000).toFixed(1)}MB`
  return `${Math.max(1, Math.round(b / 1000))}KB`
}

/**
 * 上傳前預檢（服務端仍按文件頭再判一次）：擴展名、成品只收圖片／視頻、單個大小、每題個數、合計大小。
 * file 為 { name, size }；work 為接口 work（limits、items）。返回 { ok, msg }。
 */
export function precheck(file, role, work) {
  const lim = (work && work.limits) || {}
  const items = (work && work.items) || []
  const ext = String((file && file.name) || '').split('.').pop().toLowerCase()
  const t = EXT[ext]
  const spec = t && (lim.types || {})[t]
  if (!spec) return { ok: false, msg: '不支持的文件类型：请上传 JPG／PNG／WEBP、MP4／MOV、PDF、PSD、ZIP 或 TXT' }
  if (role === 'final' && !['image', 'video'].includes(spec.media)) return { ok: false, msg: '成品只能是图片或视频；工程文件和文档请作为过程文件上传' }
  if (items.length >= (lim.max_files || 20)) return { ok: false, msg: `每题最多上传 ${lim.max_files || 20} 个文件，请先删除不需要的` }
  const size = Number(file.size) || 0
  if (size <= 0) return { ok: false, msg: '文件是空的' }
  if (size > spec.max_mb * 1_000_000) return { ok: false, msg: `${t.toUpperCase()} 文件不能超过 ${spec.max_mb}MB` }
  if ((lim.used_bytes || 0) + size > (lim.max_total_mb || 200) * 1_000_000) return { ok: false, msg: `每题上传合计不能超过 ${lim.max_total_mb || 200}MB` }
  return { ok: true, msg: '' }
}

/** 已用空間文案：「已传 3/20 个 · 12.5MB/200MB」。 */
export function usageLine(work) {
  const lim = (work && work.limits) || {}
  const n = ((work && work.items) || []).length
  return `已传 ${n}/${lim.max_files || 20} 个 · ${fmtSize(lim.used_bytes || 0)}/${lim.max_total_mb || 200}MB`
}

/** 草稿 → 前端編輯狀態 { note, record, linksText, deliv }（deliv：{"1":[id,…]}）。 */
export function fromDraft(draft) {
  const d = draft || {}
  return { note: d.note || '', record: d.record || '', linksText: (d.links || []).join('\n'), deliv: { ...(d.deliverables || {}) }, ...(d.ai_n ? { ai_n: d.ai_n } : {}) }
}

/** 編輯狀態 → 草稿接口內容（鏈接按行拆分、去空行）。 */
export function draftBody(st) {
  const links = String(st.linksText || '').split(/\s*\n\s*/).map((x) => x.trim()).filter(Boolean)
  return { note: st.note || '', record: st.record || '', links, deliverables: st.deliv || {}, ...(st.ai_n ? { ai_n: st.ai_n } : {}) }
}

/** 鏈接預檢：≤ max 條、http(s) 開頭、每條 ≤300 字。返回錯誤文案或空串。 */
export function checkLinks(linksText, max = 5) {
  const links = String(linksText || '').split('\n').map((x) => x.trim()).filter(Boolean)
  if (links.length > max) return `外部链接最多 ${max} 条`
  if (links.some((x) => x.length > 300 || !/^https?:\/\//.test(x))) return '链接需以 http:// 或 https:// 开头'
  return ''
}

/** 把成品文件 id 對應到第 no 項（每項最多 4 個；同一文件只對應一項）。返回新的 deliv。 */
export function assign(deliv, no, id, max = 4) {
  const out = {}
  for (const [k, v] of Object.entries(deliv || {})) out[k] = v.filter((x) => x !== id)
  const k = String(no)
  out[k] = [...(out[k] || []), id].slice(0, max)
  return out
}

/** 取消第 no 項的文件 id 對應。 */
export function unassign(deliv, no, id) {
  const k = String(no)
  return { ...deliv, [k]: ((deliv || {})[k] || []).filter((x) => x !== id) }
}

/** 刪除文件後同步移除對應。 */
export function dropId(deliv, id) {
  const out = {}
  for (const [k, v] of Object.entries(deliv || {})) out[k] = v.filter((x) => x !== id)
  return out
}

/**
 * 成品清單顯示：每項 { no, name, spec, media, kind, files:[已對應文件], options:[可選的成品文件] }。
 * options 為類型相符、尚未對應到任何一項的成品文件。
 */
export function delivView(work, deliv) {
  const items = (work && work.items) || []
  const used = new Set(Object.values(deliv || {}).flat())
  const byId = Object.fromEntries(items.map((i) => [i.id, i]))
  return ((work && work.deliverables) || []).map((d) => ({
    no: d.no, name: d.name, spec: d.spec, media: d.media, kind: d.media === 'video' ? '视频' : '图片',
    files: ((deliv || {})[String(d.no)] || []).map((id) => byId[id]).filter(Boolean),
    options: items.filter((i) => i.role === 'final' && i.media === d.media && !used.has(i.id)),
  }))
}

/** 本地機器檢查（交卷前提示；口徑同後端）：每項成品有類型相符的文件、有過程證據（過程文件、生成記錄文字或
 *  已完成的題內生成 genDone 條，M4-3c）、說明 ≥ noteMin 字。 */
export function localCheck(work, st, genDone = 0) {
  const items = (work && work.items) || []
  const noteMin = ((work && work.limits) || {}).note_min || 20
  const checks = delivView(work, st.deliv).map((d) => ({
    name: `成品 ${d.no}「${d.name}」已上传${d.kind}`,
    ok: d.files.some((f) => f.role === 'final' && f.media === d.media),
  }))
  checks.push({
    name: '提交了过程证据（过程文件、生成记录或题内生成）',
    ok: items.some((i) => i.role === 'process') || genDone > 0 || String(st.record || '').trim().length >= noteMin,
  })
  checks.push({ name: `写了制作说明（不少于 ${noteMin} 字）`, ok: String(st.note || '').trim().length >= noteMin })
  return { ok: checks.every((c) => c.ok), checks }
}

/** 草稿是否有未保存改動（與上次保存的內容比較）。 */
export function isDirty(st, savedBody) {
  return JSON.stringify(draftBody(st)) !== JSON.stringify(savedBody || null)
}

/** 自動保存狀態文案。 */
export function saveText(state, savedAt) {
  if (state === 'saving') return '正在保存…'
  if (state === 'error') return '保存失败，稍后自动重试'
  if (state === 'dirty') return '有改动未保存'
  if (!savedAt) return '内容会自动保存'
  const t = Date.parse(savedAt)
  if (Number.isNaN(t)) return '已自动保存'
  const d = new Date(t + 8 * 3600 * 1000)
  const p = (n) => String(n).padStart(2, '0')
  return `已自动保存 ${p(d.getUTCHours())}:${p(d.getUTCMinutes())}`
}

/** M4-3c：已存為成品的題內生成 id 集合（後端存為成品時文件名為「题内生成-<id>.<ext>」）。 */
export function savedGenIds(work) {
  const out = new Set()
  for (const i of (work && work.items) || []) {
    const m = /^题内生成-(\d+)\./.exec(i.name || '')
    if (m && i.role === 'final') out.add(Number(m[1]))
  }
  return out
}

/** M4-3c：作品題可生成的類型 [{ kind, name }]（額度為 0 的不列）。 */
export function genKinds(gen) {
  const a = (((gen || {}).usage || {}).attempt) || {}
  return [['image', '图片'], ['video', '视频']].filter(([k]) => a[k] && a[k].limit > 0).map(([kind, name]) => ({ kind, name }))
}

// ---- M19-11 AI 經 MCP 交來的一版 ----

/** AI 交了新的一版、用戶還沒採用。 */
export const aiFresh = (work, used) => !!(work && work.draft_ai && work.draft_ai.n > (used || 0))

/** 這一版有多少成品文件、說明多少字。 */
export function aiSummary(ai) {
  const d = ai || {}
  return { files: Object.values(d.deliverables || {}).flat().length, note: String(d.note || '').trim().length }
}

/** 採用 AI 的一版 → 新的編輯狀態。AI 沒寫的說明、記錄、鏈接保留用戶原來的；成品逐項換，AI 沒交的那項不動；已刪的文件不放進去。 */
export function useAi(st, work) {
  const ai = work.draft_ai
  const have = new Set((work.items || []).map((i) => i.id))
  let deliv = { ...(st.deliv || {}) }
  for (const [no, all] of Object.entries(ai.deliverables || {})) {
    const ids = all.filter((i) => have.has(i))
    if (!ids.length) continue
    for (const id of ids) deliv = dropId(deliv, id)
    deliv[no] = ids
  }
  return { ...st, note: ai.note || st.note, record: ai.record || st.record, linksText: (ai.links || []).length ? ai.links.join('\n') : st.linksText, deliv, ai_n: ai.n }
}

/** 採用後會蓋掉用戶自己寫的內容（要先問一句）。 */
export const overwrites = (st, ai) => ['note', 'record'].some((k) => String(st[k] || '').trim() && ai[k] && st[k] !== ai[k])

/** 沒有連接時：整段複製給任何 AI 的任務。 */
export function workPrompt(a) {
  const b = a.brief || {}
  const list = (n, x) => ((x || []).length ? [`${n}：${x.join('；')}`] : [])
  return [`任务：${a.title}`, a.stem, ...(b.goal ? [`目标：${b.goal}`] : []), ...(b.brand ? [`品牌与调性：${b.brand}`] : []), ...(b.audience ? [`目标人群：${b.audience}`] : []),
    ...list('必须有', b.must_have), ...list('不能有', b.must_not), '要交的成品：',
    ...((a.work && a.work.deliverables) || []).map((d) => `${d.no}. ${d.name}（${d.media === 'video' ? '视频' : '图片'}）：${d.spec}`),
    ...list('过程证据', a.process_required),
    '先说清你打算怎么做，再逐项做出文件给我。最后写一段制作说明和一段过程记录（关键提示词、改了几版、为什么改）。需要我本人动手、拍摄或试用的部分请告诉我，不要编造。'].join('\n')
}
