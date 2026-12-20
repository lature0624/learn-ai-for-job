// 用途：M19-12 教育背景前端純函數（2026-12-20）：年份選項、表單校驗、列表顯示、提交證明校驗。限制與後端 education.py 一致。
import { normEmail } from './identity.js'

export const EDU_LIMITS = { schoolMin: 2, schoolMax: 60, majorMax: 40, yearMin: 1950, ahead: 10 }
export const EDU_MASK = '请先打码：证件号、学号、出生日期、照片。学信网报告的在线验证码要露出来。'
const len = (s) => [...String(s || '').trim()].length

/** 空白表單：默認本科在讀。 */
export const blankEdu = (year) => ({ school: '', major: '', degree: 'bachelor', studying: true, start_year: year, end_year: year + 4 })

/** 年份選項（新的在前）。kind start 到今年；end 可到今年後 10 年。 */
export function yearOptions(kind, year) {
  const top = kind === 'start' ? year : year + EDU_LIMITS.ahead
  return Array.from({ length: top - EDU_LIMITS.yearMin + 1 }, (_, i) => top - i)
}

/** 表單校驗：返回 { ok, error, body }。 */
export function validateEdu(f, year) {
  const bad = (error) => ({ ok: false, error })
  const body = { school: String(f.school || '').trim(), major: String(f.major || '').trim(), degree: f.degree, studying: !!f.studying,
    start_year: Number(f.start_year), end_year: Number(f.end_year) }
  if (len(body.school) < EDU_LIMITS.schoolMin || len(body.school) > EDU_LIMITS.schoolMax) return bad(`学校名称需 ${EDU_LIMITS.schoolMin}–${EDU_LIMITS.schoolMax} 字`)
  if (!len(body.major) || len(body.major) > EDU_LIMITS.majorMax) return bad(`专业需 1–${EDU_LIMITS.majorMax} 字`)
  if (!body.degree) return bad('请选择学历')
  if (body.end_year < body.start_year) return bad('毕业年份不能早于入学年份')
  if (body.studying && body.end_year < year) return bad('在读的预计毕业年份不能早于今年')
  if (!body.studying && body.end_year > year) return bad('还没毕业请选「在读」')
  return { ok: true, error: '', body }
}

/** 一條教育背景的顯示。 */
export function eduItem(x) {
  return {
    ...x, title: `${x.school} · ${x.major}`,
    meta: `${x.degree_name}${x.studying ? '在读' : ''} · ${x.start_year}–${x.end_year}`,
    tag: x.status_name, cls: x.status, canVerify: x.status === 'self' || x.status === 'rejected', files: (x.draft && x.draft.files) || [],
  }
}

/** 發碼前校驗郵箱格式；是否學校郵箱以後端為準。 */
export function validateEduEmail(s) {
  const { email, domain } = normEmail(s)
  return domain ? { ok: true, error: '', email } : { ok: false, error: '邮箱格式不正确' }
}

/** 提交證明校驗。 */
export function validateEduProof(kind, nFiles, masked) {
  if (!kind) return { ok: false, error: '请选择证明类型' }
  if (!nFiles) return { ok: false, error: '请先上传截图' }
  if (!masked) return { ok: false, error: '请先打码，并勾选确认' }
  return { ok: true, error: '', body: { kind, masked: true } }
}
