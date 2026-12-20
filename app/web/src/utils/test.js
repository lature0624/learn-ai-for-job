// 微驗證找錯題作答頁純函數（2026-12-01 M3-2d）：倒計時、點擊座標換算為相對位置、圈點增刪與分類、
// 提交前檢查、提交內容、結果摘要。不依賴 uni／Vue，便於 node:test 單測。後端對應 pathpilot/attempts.py、finderr.py。
// M11-5（c）2026-12-06：固件題結果交給 firmware.js 的 firmwareResultView。
import { isFirmwareResult, firmwareResultView } from './firmware.js'
// M11-6（d）2026-12-06：規格題結果交給 hwfile.js 的 hwResultView。
import { isHwResult, hwResultView } from './hwfile.js'
import { resultView as practiceResultView } from './practice.js'

/** 每項最多圈點數的默認值（以接口返回的 max_marks_per_item 為準）。 */
export const DEFAULT_MAX_MARKS = 5

/** 秒數 → "mm:ss"；負數按 0。 */
export function fmtClock(sec) {
  const s = Math.max(0, Math.floor(Number(sec) || 0))
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}

/** 本地剩餘秒數：接口返回 remaining_sec 時刻為 fetchedAt（毫秒），按本機流逝時間扣減（不依賴手機時鐘準確）。 */
export function remainingAt(remainingSec, fetchedAt, now) {
  return Math.max(0, (Number(remainingSec) || 0) - Math.floor((now - fetchedAt) / 1000))
}

/** 點擊點（與 rect 同一座標系）→ 相對位置 {x,y}（0–1，保留 4 位小數）；落在畫面外返回 null。 */
export function toRel(pt, rect) {
  if (!pt || !rect || !(rect.width > 0) || !(rect.height > 0)) return null
  const x = (pt.x - rect.left) / rect.width
  const y = (pt.y - rect.top) / rect.height
  if (x < 0 || x > 1 || y < 0 || y > 1) return null
  const r = (v) => Math.round(v * 10000) / 10000
  return { x: r(x), y: r(y) }
}

/** 新增圈點（不改原數組）；滿了返回 { marks: 原數組, error }。視頻需帶時間 t（秒，保留 1 位）。 */
export function addMark(marks, rel, max = DEFAULT_MAX_MARKS, t = null) {
  if (!rel) return { marks, error: null }
  if (marks.length >= max) return { marks, error: `每项最多圈 ${max} 处` }
  const m = { x: rel.x, y: rel.y, category: null }
  if (t !== null && t !== undefined) m.t = Math.max(0, Math.round(Number(t) * 10) / 10)
  return { marks: [...marks, m], error: null }
}

/** 設置第 i 個圈點的類別。 */
export function setCategory(marks, i, cat) {
  return marks.map((m, k) => (k === i ? { ...m, category: cat } : m))
}

/** 刪除第 i 個圈點。 */
export function removeMark(marks, i) {
  return marks.filter((_, k) => k !== i)
}

/** 提交前檢查：每個圈點都要選類別。返回 { ok, msg }。 */
export function checkMarks(marks) {
  const i = marks.findIndex((m) => !m.category)
  if (i >= 0) return { ok: false, msg: `第 ${i + 1} 处还没选问题类型` }
  return { ok: true, msg: '' }
}

/** 提交內容：只帶後端接受的字段；圖片不帶 t，視頻必須帶 t。 */
export function payload(marks, mediaType) {
  return marks.map((m) => {
    const o = { x: m.x, y: m.y, category: m.category }
    if (mediaType === 'video') o.t = typeof m.t === 'number' ? m.t : 0
    return o
  })
}

/** 提交按鈕文案。 */
export function submitText(marks, isLast) {
  const tail = isLast ? '并交卷' : '，下一项'
  return marks.length ? `提交这一项（${marks.length} 处）${isLast ? '并交卷' : ''}` : `这一项没问题${tail}`
}

const pct = (v) => (typeof v === 'number' ? `${Math.round(v * 100)}%` : '—')

/** 結果摘要（作廢、通過、查準／查全率、分類正確率、按類別找到數）；未結束返回 null。 */
export function resultView(result) {
  if (!result) return null
  if (result.machine_check) return promptResultView(result)
  if (isFirmwareResult(result)) return firmwareResultView(result)
  if (isHwResult(result)) return hwResultView(result)
  if (result.void) return { expired: true, void: true, passed: false, title: '本次作答不计次数', reason: result.reason || 'AI 服务暂停' } // M15-10
  if (Array.isArray(result.checks) && result.sim) { // M16 操作模擬題
    return { sim: true, expired: false, passed: !!result.passed, title: result.passed ? '通过' : '未通过', score: result.score, checks: result.checks, summary: `${result.score} 分`, need: result.reason || '',
      reveal: result.reveal || null, shots: result.shots || null, matte: result.matte || null, listing: result.listing || null, tone: result.tone || null, caption: result.caption || null, story: result.story || null, recap: result.recap || null, retouch: result.retouch || null, draft: result.draft || null, dub: result.dub || null, motor: result.motor || null, aifw: result.aifw || null, edge: result.edge || null, gauge: result.gauge || null, api: result.api || null, agent: result.agent || null, swap: result.swap || null, rack: result.rack || null, sql: result.sql || null, dash: result.dash || null, ui: result.ui || null, aiui: result.aiui || null } // 講評圖：reveal＝AI 圖質檢，shots＝AI 鏡頭驗收，matte＝摳圖合成，listing＝電商主圖，tone＝調色與裁切，caption＝字幕對時與混音，story＝腳本與分鏡，recap＝數據復盤，retouch＝AI 初稿修圖，draft＝AI 腳本把關，dub＝一鍵成片把關，motor＝電機調參，aifw＝AI 固件把關，edge＝端側 AI 部署，gauge＝零件檢測台，api＝接口排障，agent＝智能體把關
  }
  if (result.expired) return { expired: true, passed: false, title: '本次作答已作废', reason: result.reason || '超时未交卷' }
  if (Array.isArray(result.choice_items)) { // M15-4 選擇題正式微驗證
    const v = practiceResultView({ ...result, items: result.choice_items })
    return { choice: true, expired: false, passed: !!result.passed, title: result.passed ? '通过' : '未通过',
      summary: v.summary, need: `答对 ${pct(result.pass_line ?? 0.8)} 以上通过`, items: v.items, raw: result.choice_items, passLine: result.pass_line ?? 0.8 }
  }
  const th = result.thresholds || {}
  const byCat = Object.entries(result.by_category || {}).map(([name, c]) => ({ name, found: c.found, total: c.total }))
  return {
    expired: false,
    passed: !!result.passed,
    title: result.passed ? '通过' : '未通过',
    precision: pct(result.precision),
    recall: pct(result.recall),
    categoryAccuracy: pct(result.category_accuracy),
    need: `查准率和查全率都要达到 ${pct(th.precision ?? 0.8)} / ${pct(th.recall ?? 0.8)}`,
    missed: result.fn ?? 0,
    falseMarks: result.fp ?? 0,
    byCat,
  }
}

/** M16 結算頭圖：{ tone, score, title, sub }；score 為 0–100 或 null（沒有分數的題型）。 */
export function heroView(r, status) {
  if (status === 'grading') return { tone: 'wait', score: null, title: '判分中…', sub: '' }
  if (!r) return { tone: 'wait', score: null, title: '已交卷', sub: '' }
  if (r.pending) return { tone: 'wait', score: null, title: r.title, sub: '' }
  const score = r.sim ? r.score : r.choice ? Math.round((r.raw.filter((x) => x.correct).length / Math.max(1, r.raw.length)) * 100) : null
  return { tone: r.void ? 'wait' : r.passed ? 'pass' : 'fail', score, title: r.title, sub: '' }
}

/** 作答頁地址。 */
export function testPageUrl(skillCode, region) {
  return `/pages/test/index?skill=${encodeURIComponent(skillCode)}${region ? `&region=${region}` : ''}`
}

/** 北京時間「M月D日 HH:mm」（次數解除時間顯示用；固定 UTC+8，與服務端口徑一致）。 */
export function fmtBeijing(iso) {
  const t = Date.parse(iso)
  if (Number.isNaN(t)) return ''
  const d = new Date(t + 8 * 3600 * 1000)
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getUTCMonth() + 1}月${d.getUTCDate()}日 ${p(d.getUTCHours())}:${p(d.getUTCMinutes())}`
}

/**
 * M3-3 測試入口按鈕狀態：test 為技能詳情的 test 字段（含 quota，未登錄時 quota 為 null）。
 * 返回 { canStart, label, note, usage }；usage 為「本周 a/2 · 今天 b/3 · 免费 c/6」，未登錄為空。
 * M8-1：已兌換過次數時 usage 末項為「免费+兑换 c/n」；免費和兌換次數都用完時另返回 exchange: { cost }（可用積分兌換）。
 */
export function quotaView(test) {
  if (!test || !test.available) return { canStart: false, label: '测试即将开放', note: (test && test.note) || '', usage: '' }
  const q = test.quota
  if (!q) return { canStart: true, label: '开始测试', note: test.note || '', usage: '' }
  const usage = `本周 ${q.week_used}/${q.week_limit} · 今天 ${q.day_used}/${q.day_limit} · ${q.bought ? '免费+兑换' : '免费'} ${q.free_used}/${q.free_limit}`
  if (q.resume) return { canStart: true, label: '继续作答', note: '你有一道这项技能的题还在作答中', usage }
  if (q.allowed) return { canStart: true, label: '开始测试', note: test.note || '', usage }
  const when = q.next_at ? `（${fmtBeijing(q.next_at)} 后可测）` : ''
  const v = { canStart: false, label: '暂时不能测试', note: `${q.reason || '测试次数已用完'}${when}`, usage }
  if (q.reason_code === 'free_used_up' && q.exchange_cost) v.exchange = { cost: q.exchange_cost }
  return v
}

// ---------------- M3-4 結果頁（2026-12-01） ----------------

/** 查看某次答題結果的頁面地址（作答頁帶 attempt 參數時只讀取記錄，不開新題）。 */
export function resultPageUrl(attemptId, skillCode, region) {
  return `${testPageUrl(skillCode, region)}&attempt=${encodeURIComponent(attemptId)}`
}

/**
 * 結果頁詳情（F-TST-8）：report 為接口 attempt.report。返回 { missed, falseMarks, weak, next, stage, ladder }。
 * missed 每條「第 n 项 · 类别 · 位置」＋原因；next 為下一題可做時間文案；stage 為階梯文案（升級時突出）。
 */
export function reportView(report) {
  if (!report) return null
  const missed = (report.missed || []).map((m) => ({
    head: `第 ${m.item_no} 项 · ${m.category}${m.where ? ` · ${m.where}` : ''}`,
    reason: m.reason || '',
  }))
  const falseMarks = (report.false_marks || []).map((m) => `第 ${m.item_no} 项 · ${m.category || '未分类'}${m.where ? ` · ${m.where}` : ''}`)
  const weak = (report.weak || []).map((w) => ({
    name: w.category,
    text: `找到 ${w.found} / ${w.total}${w.wrong_type ? `，类型选错 ${w.wrong_type} 处` : ''}`,
  }))
  const n = report.next || {}
  let next
  if (n.allowed) next = '现在就可以做下一题'
  else if (n.next_at) next = `${fmtBeijing(n.next_at)} 后可做下一题${n.reason ? `（${n.reason}）` : ''}`
  else next = n.reason || '暂时不能做下一题'
  const st = report.stage || {}
  const chg = st.change
  const stage = chg && chg.upgraded
    ? { up: true, text: `状态升级：${chg.before_name} → ${chg.after_name}` }
    : { up: false, text: `当前状态：${st.name || '未开始'}（已通过 ${st.passed_count || 0} 道题）` }
  const ladder = (report.stages || []).map((s) => ({ name: s.name, on: s.code === st.code }))
  return { missed, falseMarks, weak, next, stage, ladder, passedCount: st.passed_count || 0 }
}

/** 技能詳情「上次结果」文案；沒有返回空串。 */
export function lastAttemptText(last) {
  if (!last) return ''
  const r = last.status === 'expired' ? '已作废' : last.passed === null ? '待评分' : last.passed ? '通过' : '未通过'
  return `上次测试：${r}${last.finished_at ? `（${fmtBeijing(last.finished_at)}）` : ''}`
}

// ---------------- M4-1b 寫提示詞題＋題內生成面板（2026-12-01） ----------------

/** 題內生成額度文案：「本题图片 a/4 · 本月 b/40」；本題不提供的類型不顯示。 */
export function genUsageText(usage, kind = 'image') {
  if (!usage || !usage.attempt || !usage.attempt[kind] || !usage.attempt[kind].limit) return ''
  const a = usage.attempt[kind]
  const m = (usage.month || {})[kind] || {}
  const name = kind === 'image' ? '图片' : '视频'
  return `本题${name} ${a.used}/${a.limit} · 本月 ${m.used ?? 0}/${m.limit ?? '—'}`
}

/** 本題是否還能再生成：開放中、沒有進行中的、本題和本月額度未用完。返回 { ok, why }。 */
export function canGenerate(gen, kind = 'image') {
  if (!gen || !gen.open) return { ok: false, why: '题内生成已关闭' }
  if ((gen.items || []).some((i) => i.status === 'queued' || i.status === 'running')) return { ok: false, why: '上一张还在生成' }
  if (gen.paused) return { ok: false, why: '生成服务暂停，请稍后再试' } // M4-2 預算保險絲
  const a = ((gen.usage || {}).attempt || {})[kind]
  if (!a || !a.limit) return { ok: false, why: '本题不提供生成' }
  if (a.used >= a.limit) return { ok: false, why: `本题额度已用完（${a.limit}）` }
  const m = ((gen.usage || {}).month || {})[kind]
  if (m && m.used >= m.limit) return { ok: false, why: '本月额度已用完' }
  return { ok: true, why: '' }
}

/** AI 服務暫停且還沒有可交的圖片：作答頁提示文案；其他情況返回空串（M15-10）。 */
export function genOutageNote(gen) {
  if (!gen || !gen.llm_down || (gen.items || []).some((i) => i.status === 'done')) return ''
  return 'AI 服务暂停，现在不能生成图片。可以直接放弃，本次不计次数，也不影响重测。'
}

/** 是否有排隊／生成中的記錄（前端據此輪詢）。 */
export function hasPending(items) {
  return (items || []).some((i) => i.status === 'queued' || i.status === 'running')
}

const GEN_STATUS = { queued: '排队中…', running: '生成中…', done: '', rejected: '与本题无关，未生成', failed: '生成失败', deleted: '已清理' }

/** 單條生成記錄的顯示：{ id, prompt, url, selectable, note }。 */
export function genItemView(it) {
  let note = GEN_STATUS[it.status] ?? it.status
  if (it.status === 'rejected' && it.reason) note += `：${it.reason}（不计额度）`
  if (it.status === 'failed' && it.error) note = it.error
  return { id: it.id, kind: it.kind || 'image', prompt: it.prompt, url: it.url, selectable: it.status === 'done' && !!it.url, note }
}

/** 寫提示詞題交卷前檢查：最終提示詞非空且 ≤ max、已選圖。返回 { ok, msg }。 */
export function checkPromptSubmit(prompt, genId, max = 1000) {
  const p = (prompt || '').trim()
  if (!p) return { ok: false, msg: '请填写最终提示词' }
  if (p.length > max) return { ok: false, msg: `最终提示词不能超过 ${max} 字` }
  if (!genId) return { ok: false, msg: '请先选定 1 张生成的图片' }
  return { ok: true, msg: '' }
}

/** 寫提示詞題／作品題結果：機器檢查各項；通過機器檢查則「待 AI 评分」；評分後附 AI 評分（M4-4b）。
 *  M4-6 作品題：通過機器檢查＝「等待评审」（72 小時內出結果，不計未通過）；評審後附評審結果（不含評審人）。 */
export function promptResultView(result) {
  const waitReview = !!result.pending_review && result.passed !== true && result.passed !== false
  const pending = waitReview || !!result.pending_ai
  const review = !waitReview && pending && !!result.ai_stuck
  const due = waitReview && result.review_due_at ? fmtBeijing(result.review_due_at) : ''
  return {
    prompt: true, expired: false, pending, review, waitReview,
    passed: result.passed === true,
    title: waitReview ? '已交卷，等待评审' : review ? '已交卷，人工复核中' : pending ? '已交卷，待评分' : result.passed ? '通过' : '未通过',
    checks: (result.machine_check || []).map((c) => ({ name: c.name, ok: !!c.ok })),
    reason: result.reason || '',
    waitNote: waitReview ? due ? `最晚 ${due} 出结果` : '72 小时内出结果'
      : review ? '已转人工复核，结果会显示在这里'
        : pending && result.grading_paused ? '评分服务暂停中，恢复后自动评分，不需要重新交卷'
        : pending ? '评分中，几分钟内出结果' : '',
    ai: result.review ? aiView({ ...result.review, basis: 'review' }) : aiView(result.ai),
  }
}

const LEVEL_NAMES = { 1: '不合格', 2: '勉强', 3: '合格', 4: '优秀' }

/** 圖片參考檢查（M4-5 寫提示詞題）：每項符合／可能不符／未能判斷；不參與是否通過。 */
export function imageCheckView(ic) {
  if (!ic || typeof ic !== 'object') return null
  return {
    items: (ic.items || []).map((x) => ({
      name: x.name || '', note: x.note || '',
      text: x.ok === true ? '符合' : x.ok === false ? '可能不符' : '未能判断',
      cls: x.ok === true ? 'ok-t' : x.ok === false ? 'warn-t' : 'small',
    })),
  }
}

/** AI 評分明細：每項級別（x/4＋名稱、是否達標）、理由；成品逐項判斷；總評；建議；寫提示詞題另附圖片參考檢查。無評分返回 null。 */
export function aiView(ai) {
  if (!ai || !Array.isArray(ai.criteria)) return null
  const need = ai.pass_level || 3
  const byPrompt = ai.basis === 'prompt'
  const byReview = ai.basis === 'review'
  return {
    heading: byPrompt ? '提示词评分' : byReview ? '评审结果' : 'AI 评分',
    imageCheck: byPrompt ? imageCheckView(ai.image_check) : null,
    need: `${byPrompt ? '每个检查点' : '每项'}都要达到「${LEVEL_NAMES[need] || need}」（${need}/4）及以上才通过`,
    criteria: ai.criteria.map((c) => ({
      no: c.no, name: c.name, reason: c.reason || '', ok: c.level >= need,
      level: `${c.level}/4 ${c.level_name || LEVEL_NAMES[c.level] || ''}`.trim(),
    })),
    deliverables: (ai.deliverables || []).map((d) => ({
      no: d.no, name: d.name, ok: !!d.ok, reason: d.reason || '', text: d.ok ? '符合要求' : '不符合要求',
    })),
    summary: ai.summary || '',
    suggestions: (ai.suggestions || []).filter((x) => x && String(x).trim()),
  }
}

/** 結果頁是否需要繼續輪詢 AI 評分（待評分且未轉人工）。 */
export function needGradePoll(attempt) {
  const res = attempt && attempt.status === 'submitted' && attempt.result
  return !!(res && res.pending_ai && !res.ai_stuck)
}

/**
 * M10-5（2026-12-04，PRD 第 10 節「微驗證題圖片預載」）：題圖預載緩存的純函數部分。
 * cache 為 { 項號: blob 地址 }；當前項有預載好的 blob 就用它，否則用接口給的簽名鏈接。
 */
export function mediaSrc(cache, current) {
  if (!current) return ''
  return (cache && cache[current.item_no]) || current.media_url
}

/** 要預載的項：有 next_media_url、且該項尚未預載或正在預載時返回 { no, url }，否則 null。 */
export function preloadTarget(attempt, cache, inflight) {
  if (!attempt || attempt.status !== 'active' || !attempt.current || !attempt.next_media_url) return null
  const no = attempt.current.item_no + 1
  if ((cache && cache[no]) || (inflight && inflight.has(no))) return null
  return { no, url: attempt.next_media_url }
}

/** 已用完的預載項（項號小於當前項；作答結束時全部）：返回要釋放的項號。 */
export function staleItems(cache, attempt) {
  const cur = attempt && attempt.status === 'active' && attempt.current ? attempt.current.item_no : Infinity
  return Object.keys(cache || {}).map(Number).filter((no) => no < cur)
}
