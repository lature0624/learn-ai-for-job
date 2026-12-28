// 用途：M19-13 個人資料前端純函數（2026-12-20）：空白表單、校驗、列表顯示、僱主頁分段。限制與後端 profile.py 一致。
export const PROFILE_LIMITS = { nameMin: 2, nameMax: 60, roleMax: 30, summaryMax: 300, urlMax: 300, max: 10 }
export const PROFILE_KINDS = { portfolio: '作品', project: '项目', work: '实习／工作经历' }
export const BASIC_LIMITS = { nickname: 20, city: 20, intro: 200 }
export const WORK_NOTE_MIN = 10 // 公開發佈的作品說明最少字數
const len = (s) => [...String(s || '').trim()].length
const ymText = (s) => String(s || '').replace('-', '.')

/** 當前年月 YYYY-MM。 */
export const thisMonth = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`

/** 空白表單：默認本月開始、至今。 */
export const blankEntry = (kind, ym) => ({ kind, name: '', role: '', start_ym: ym, end_ym: '', summary: '', url: '', skill_code: '' })

/** 表單校驗：返回 { ok, error, body }。 */
export function validateEntry(f, ym) {
  const bad = (error) => ({ ok: false, error })
  const L = PROFILE_LIMITS
  const work = f.kind === 'work'
  const t = (k) => String(f[k] || '').trim()
  const body = { kind: f.kind, name: t('name'), role: t('role'), start_ym: t('start_ym'), end_ym: t('end_ym'), summary: t('summary'), url: work ? '' : t('url') }
  const mine = f.kind === 'portfolio' // 作品：只要標題、鏈接、一句說明，可選對應技能
  if (mine) Object.assign(body, { role: '', start_ym: '', end_ym: '', skill_code: t('skill_code') })
  if (len(body.name) < L.nameMin || len(body.name) > L.nameMax) return bad(`${work ? '公司' : PROFILE_KINDS[f.kind]}名称需 ${L.nameMin}–${L.nameMax} 字`)
  if (work && !len(body.role)) return bad('请填写岗位')
  if (len(body.role) > L.roleMax) return bad(`${work ? '岗位' : '角色'}最多 ${L.roleMax} 字`)
  if (mine && !body.url) return bad('请填写作品链接')
  if (!mine && !body.start_ym || body.start_ym > ym) return bad('开始时间不正确')
  if (body.end_ym && (body.end_ym < body.start_ym || body.end_ym > ym)) return bad('结束时间不正确')
  if (len(body.summary) > L.summaryMax) return bad(`介绍最多 ${L.summaryMax} 字`)
  if (body.url && !/^https?:\/\/\S+$/i.test(body.url)) return bad('链接需以 http:// 或 https:// 开头')
  return { ok: true, error: '', body }
}

/** 標籤：驗證過的帶方式，如「已验证 · 公司邮箱」。 */
const tagOf = (x) => (x.status === 'verified' && x.method_name ? `${x.status_name} · ${x.method_name}` : x.status_name)

/** 一條工作經歷或項目的顯示。 */
export function entryItem(x) {
  const m = /^https?:\/\/([^/?#]+)/i.exec(x.url || '')
  return {
    ...x, title: [x.name, x.role].filter(Boolean).join(' · '), meta: x.kind === 'portfolio' ? x.skill_name || '' : x.end_ym === x.start_ym ? ymText(x.start_ym) : `${ymText(x.start_ym)}–${x.end_ym ? ymText(x.end_ym) : '至今'}`,
    tag: tagOf(x), verified: x.status === 'verified', url: m ? x.url : '', host: m ? m[1] : '',
  }
}

/** 作品的發佈狀態和可做的操作：publish 發佈、view 看點評、cancel 取消發佈。 */
export function workState(x) {
  const p = x && x.post
  if (!p) return { text: '仅自己可见', on: false, id: 0 }
  const text = { pending: '审核中，通过后公开', active: p.replies ? `已发布 · ${p.replies} 条点评` : '已发布 · 还没有点评', hidden: '未公开，等待人工处理', removed: '已被移除' }[p.status] || p.status_name
  return { text, on: true, id: p.id }
}

/** 發佈前還缺什麼；空＝可以發佈。 */
export function publishGap(x) {
  if (!x.skill_code) return '请先选择作品对应的技能'
  return len(x.summary) < WORK_NOTE_MIN ? `请先写说明，至少 ${WORK_NOTE_MIN} 字：你做了哪部分、用在哪里` : ''
}

/** 基本信息校驗（全部選填）。 */
export function validateBasic(f) {
  const body = { nickname: '', city: '', intro: '', seeking: f.seeking || '' }
  for (const [k, name] of [['nickname', '昵称'], ['city', '城市'], ['intro', '自我介绍']]) {
    body[k] = String(f[k] || '').trim()
    if (len(body[k]) > BASIC_LIMITS[k]) return { ok: false, error: `${name}最多 ${BASIC_LIMITS[k]} 字` }
  }
  return { ok: true, error: '', body }
}

/** 完成幾步、下一步是哪一步；全部完成時 next 為 null。 */
export function stepsView(steps) {
  const s = steps || []
  return { done: s.filter((x) => x.done).length, total: s.length, next: s.find((x) => !x.done) || null }
}

/** 基本信息的一行：城市 · 在找什麼。 */
export const basicMeta = (b) => (b ? [b.city, b.seeking_name].filter(Boolean).join(' · ') : '')

/** 一條教育背景的顯示（編輯在教育背景頁）。 */
export function eduEntry(x) {
  return {
    ...x, title: `${x.school} · ${x.major}`, meta: `${x.degree_name}${x.studying ? '在读' : ''} · ${x.start_year}–${x.end_year}`,
    tag: x.status === 'verified' && x.method_name ? `${x.status_name} · ${x.method_name}` : x.status_name, verified: x.status === 'verified',
    summary: '', url: '', host: '',
  }
}

/** 按學生的順序分段：教育、作品、項目、實習；empty 為真時連空的段也返回（本人頁要顯示添加按鈕，基本信息另有卡片）。 */
export function profileSections(d, empty = false) {
  if (!d) return []
  const out = [{ key: 'education', name: '教育', items: (d.education || []).map(eduEntry) },
    ...Object.entries(PROFILE_KINDS).map(([key, name]) => ({ key, name, items: (d[key] || []).map(entryItem) }))]
  const b = d.basic
  if (!empty && b && (b.nickname || b.intro || basicMeta(b))) out.unshift({ key: 'basic', name: '基本信息', items: [{ id: 0, title: b.nickname || '基本信息', meta: basicMeta(b), summary: b.intro, tag: '本人填写', verified: false, url: '', host: '' }] })
  return empty ? out : out.filter((s) => s.items.length)
}
