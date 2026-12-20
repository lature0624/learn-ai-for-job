// 用途：M19-13 個人資料前端純函數（2026-12-20）：空白表單、校驗、列表顯示、僱主頁分段。限制與後端 profile.py 一致。
export const PROFILE_LIMITS = { nameMin: 2, nameMax: 60, roleMax: 30, summaryMax: 300, urlMax: 300, max: 10 }
export const PROFILE_KINDS = { work: '工作经历', project: '项目' }
const len = (s) => [...String(s || '').trim()].length
const ymText = (s) => String(s || '').replace('-', '.')

/** 當前年月 YYYY-MM。 */
export const thisMonth = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`

/** 空白表單：默認本月開始、至今。 */
export const blankEntry = (kind, ym) => ({ kind, name: '', role: '', start_ym: ym, end_ym: '', summary: '', url: '' })

/** 表單校驗：返回 { ok, error, body }。 */
export function validateEntry(f, ym) {
  const bad = (error) => ({ ok: false, error })
  const L = PROFILE_LIMITS
  const work = f.kind === 'work'
  const t = (k) => String(f[k] || '').trim()
  const body = { kind: f.kind, name: t('name'), role: t('role'), start_ym: t('start_ym'), end_ym: t('end_ym'), summary: t('summary'), url: work ? '' : t('url') }
  if (len(body.name) < L.nameMin || len(body.name) > L.nameMax) return bad(`${work ? '公司' : '项目'}名称需 ${L.nameMin}–${L.nameMax} 字`)
  if (work && !len(body.role)) return bad('请填写岗位')
  if (len(body.role) > L.roleMax) return bad(`${work ? '岗位' : '角色'}最多 ${L.roleMax} 字`)
  if (!body.start_ym || body.start_ym > ym) return bad('开始时间不正确')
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
    ...x, title: [x.name, x.role].filter(Boolean).join(' · '), meta: x.end_ym === x.start_ym ? ymText(x.start_ym) : `${ymText(x.start_ym)}–${x.end_ym ? ymText(x.end_ym) : '至今'}`,
    tag: tagOf(x), verified: x.status === 'verified', url: m ? x.url : '', host: m ? m[1] : '',
  }
}

/** 一條教育背景的顯示（編輯在教育背景頁）。 */
export function eduEntry(x) {
  return {
    ...x, title: `${x.school} · ${x.major}`, meta: `${x.degree_name}${x.studying ? '在读' : ''} · ${x.start_year}–${x.end_year}`,
    tag: x.status === 'verified' && x.method_name ? `${x.status_name} · ${x.method_name}` : x.status_name, verified: x.status === 'verified',
    summary: '', url: '', host: '',
  }
}

/** 分三段；empty 為真時連空的段也返回（本人頁要顯示添加按鈕）。 */
export function profileSections(d, empty = false) {
  if (!d) return []
  const out = Object.entries(PROFILE_KINDS).map(([key, name]) => ({ key, name, items: (d[key] || []).map(entryItem) }))
  out.push({ key: 'education', name: '教育', items: (d.education || []).map(eduEntry) })
  return empty ? out : out.filter((s) => s.items.length)
}
