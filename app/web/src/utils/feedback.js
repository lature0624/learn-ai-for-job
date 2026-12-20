// 用途：M10-8 內測意見反饋前端純函數（2026-12-05）：限制（與後端 pathpilot/feedback.py 一致）、表單校驗、截圖預檢、來源頁。

export const FB_LIMITS = { bodyMin: 5, bodyMax: 1000, daily: 5, shotMb: 5, pageMax: 100 }
export const FB_CATEGORIES = [
  { code: 'bug', name: '问题' },
  { code: 'suggest', name: '建议' },
  { code: 'other', name: '其他' },
]
export const FB_SHOT_EXT = ['.jpg', '.jpeg', '.png', '.webp']
export const FB_NOTICE = `感谢反馈！请写清楚在哪个页面、做了什么、看到了什么。可附 1 张截图（请先遮挡手机号等个人信息），` +
  `截图只给运营人员查看，处理后 30 天删除。每人 24 小时最多 ${FB_LIMITS.daily} 条。`

const len = (s) => Array.from(String(s || '')).length

/** 提交校驗：類型、字數；返回 { ok, error, body }。 */
export function validateFeedback(f) {
  const body = String((f && f.body) || '').trim()
  if (!FB_CATEGORIES.some((c) => c.code === (f && f.category))) return { ok: false, error: '请选择反馈类型' }
  if (len(body) < FB_LIMITS.bodyMin) return { ok: false, error: `请至少写 ${FB_LIMITS.bodyMin} 个字，说清楚遇到的问题或建议` }
  if (len(body) > FB_LIMITS.bodyMax) return { ok: false, error: `反馈最多 ${FB_LIMITS.bodyMax} 字` }
  const page = String((f && f.page) || '').slice(0, FB_LIMITS.pageMax)
  return { ok: true, error: '', body: { category: f.category, body, page } }
}

/** 截圖預檢：類型、大小；返回 { ok, msg }。 */
export function precheckShot(file) {
  const name = String((file && file.name) || '').toLowerCase()
  if (name && !FB_SHOT_EXT.some((e) => name.endsWith(e))) return { ok: false, msg: '截图只支持 JPG、PNG、WEBP 图片' }
  if (file && file.size > FB_LIMITS.shotMb * 1e6) return { ok: false, msg: `截图不能超过 ${FB_LIMITS.shotMb}MB` }
  return { ok: true, msg: '' }
}

/** 從頁面參數取來源頁（只保留 /pages/ 開頭的路徑，去掉查詢參數，避免帶出幫扶碼等）。 */
export function fromPage(q) {
  const raw = decodeURIComponent(String((q && q.from) || ''))
  const p = raw.split('?')[0]
  return /^\/pages\/[a-z0-9_/-]+$/i.test(p) ? p.slice(0, FB_LIMITS.pageMax) : ''
}
