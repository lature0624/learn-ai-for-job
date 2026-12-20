// 用途：M8-7 工作身份驗證前端純函數（2026-12-02，PRD 4.9 F-IDV）：限制、說明、郵箱規整、免費郵箱判斷、表單校驗、列表顯示。
/** 限制（與後端 identity.py 一致）。 */
export const IDV_LIMITS = { companyMin: 2, companyMax: 60, titleMax: 30, maxIdentities: 5, codeMinutes: 15, resendSeconds: 60 }

/** 頁面說明。 */
export const IDV_NOTICE = '验证工作身份后，资料页会显示「已验证：公司 · 岗位 · 方式 · 时间」，不显示你的邮箱。' +
  '个人免费邮箱（QQ、163、Gmail 等）和学校邮箱不能用于验证。'

// 與後端 FREE_DOMAINS 保持一致的常見部分（前端只做提前提示，以後端判斷為準）
const FREE = new Set(['qq.com', 'foxmail.com', '163.com', '126.com', 'yeah.net', '188.com', 'sina.com', 'sina.cn', 'sohu.com',
  '139.com', '189.cn', 'aliyun.com', 'outlook.com', 'hotmail.com', 'live.com', 'gmail.com', 'yahoo.com', 'yahoo.com.hk',
  'icloud.com', 'me.com', 'netvigator.com'])
const EDU = ['.edu', '.edu.cn', '.edu.hk', '.edu.mo', '.edu.tw', '.ac.uk']
const EMAIL = /^[A-Za-z0-9._%+-]{1,64}@([A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})+)$/
const len = (s) => [...String(s || '').trim()].length

/** 郵箱規整：去空白、轉小寫；返回 { email, domain }，格式不對 domain 為空。 */
export function normEmail(s) {
  const email = String(s || '').replace(/\s+/g, '').toLowerCase()
  const m = email.includes('..') ? null : email.match(EMAIL)
  return { email, domain: m ? m[1] : '' }
}

/** 是否免費郵箱或學校郵箱（含子域名）。 */
export function isFreeDomain(domain) {
  const parts = String(domain || '').toLowerCase().split('.')
  for (let i = 0; i < parts.length - 1; i++) if (FREE.has(parts.slice(i).join('.'))) return true
  return EDU.some((s) => domain.endsWith(s))
}

/** 發碼表單校驗：返回 { ok, error, body }。 */
export function validateSend(f) {
  const company = String(f.company || '').trim()
  const title = String(f.title || '').trim()
  if (len(company) < IDV_LIMITS.companyMin || len(company) > IDV_LIMITS.companyMax) {
    return { ok: false, error: `公司名称需 ${IDV_LIMITS.companyMin}–${IDV_LIMITS.companyMax} 字` }
  }
  if (!len(title) || len(title) > IDV_LIMITS.titleMax) return { ok: false, error: `岗位需 1–${IDV_LIMITS.titleMax} 字` }
  const { email, domain } = normEmail(f.email)
  if (!domain) return { ok: false, error: '邮箱格式不正确' }
  if (isFreeDomain(domain)) return { ok: false, error: '请使用公司邮箱；个人免费邮箱和学校邮箱不能用于工作身份验证' }
  return { ok: true, error: '', body: { email, company, title } }
}

/** 驗證碼校驗：6 位數字。 */
export function validateCode(s) {
  const code = String(s || '').replace(/\s+/g, '')
  return /^\d{6}$/.test(code) ? { ok: true, error: '', code } : { ok: false, error: '请输入 6 位数字验证码' }
}

/** 列表顯示：只顯示 label（無則按狀態拼），本人可見郵箱域名。 */
export function idvItem(w) {
  return {
    id: w.id,
    label: w.label || `${w.company} · ${w.title} · ${w.method_name}（${w.status_name}）`,
    detail: w.detail || '',
    meta: idvMeta(w),
    status: w.status,
  }
}

// ---- M8-8（2026-12-02）：社保／強積金證明 ----
/** 證明限制（與後端 identity_proofs.py 一致）。 */
export const PROOF_LIMITS = { maxFiles: 3, maxFileMb: 8, reviewDays: 30 }
export const PROOF_KINDS = [{ code: 'cn_social', name: '内地社保缴费记录' }, { code: 'hk_mpf', name: '香港强积金结单' }]
export const PROOF_EXT = ['.jpg', '.jpeg', '.png', '.webp']

/** 打碼提示。 */
export const PROOF_NOTICE = '上传前请先打码：身份证号、社保／强积金账号、手机号、住址、金额。只需露出姓名、缴费单位和月份。' +
  `截图只给管理员核对，审核完成后立即删除原图；最长 ${PROOF_LIMITS.reviewDays} 天内出结果。`

/** 選圖預檢：類型、大小、張數；返回 { ok, msg }。 */
export function precheckProof(f, count) {
  if (count >= PROOF_LIMITS.maxFiles) return { ok: false, msg: `每份证明最多 ${PROOF_LIMITS.maxFiles} 张截图` }
  const name = String((f && f.name) || '').toLowerCase()
  if (name && !PROOF_EXT.some((e) => name.endsWith(e))) return { ok: false, msg: '只支持 JPG、PNG、WEBP 图片；PDF 请截图后上传' }
  if (f && f.size > PROOF_LIMITS.maxFileMb * 1e6) return { ok: false, msg: `每张图片不能超过 ${PROOF_LIMITS.maxFileMb}MB` }
  return { ok: true, msg: '' }
}

/** 提交校驗：公司、崗位、類型、已上傳、確認打碼；返回 { ok, error, body }。 */
export function validateProof(f, nFiles) {
  const company = String(f.company || '').trim()
  const title = String(f.title || '').trim()
  if (len(company) < IDV_LIMITS.companyMin || len(company) > IDV_LIMITS.companyMax) {
    return { ok: false, error: `公司名称需 ${IDV_LIMITS.companyMin}–${IDV_LIMITS.companyMax} 字` }
  }
  if (!len(title) || len(title) > IDV_LIMITS.titleMax) return { ok: false, error: `岗位需 1–${IDV_LIMITS.titleMax} 字` }
  if (!PROOF_KINDS.some((k) => k.code === f.kind)) return { ok: false, error: '请选择证明类型' }
  if (!nFiles) return { ok: false, error: '请先上传证明截图' }
  if (!f.masked) return { ok: false, error: '请先打码敏感信息，并勾选确认' }
  return { ok: true, error: '', body: { company, title, kind: f.kind, masked: true } }
}

/** 列表附加說明：審核中／未通過原因／郵箱。 */
export function idvMeta(w) {
  if (w.status === 'pending' && w.method === 'portfolio') return `${w.detail || ''} · 验证中，完成核对后显示`
  if (w.status === 'pending') return `${w.detail || ''} · 审核中，管理员确认后显示`
  if (w.status === 'rejected') return `未通过${w.note ? '：' + w.note : ''}`
  if (w.method === 'email' && w.detail) return `验证邮箱：${w.detail}（只有你能看到）`
  return w.detail || ''
}

// ---- M8-9（2026-12-02）：作品主頁驗證碼 ----
/** 支持的平台（與後端 identity_portfolio.PLATFORMS 一致）和主頁地址示例。 */
export const PORTFOLIO_PLATFORMS = [
  { code: 'zcool', name: '站酷', example: 'https://www.zcool.com.cn/u/12345678' },
  { code: 'behance', name: 'Behance', example: 'https://www.behance.net/yourname' },
  { code: 'bilibili', name: 'B 站', example: 'https://space.bilibili.com/12345678' },
  { code: 'douyin', name: '抖音', example: 'https://www.douyin.com/user/MS4wLjABAAAA…' },
  { code: 'xiaohongshu', name: '小红书', example: 'https://www.xiaohongshu.com/user/profile/…' },
]
const SHORT_HOSTS = ['v.douyin.com', 'xhslink.com', 'b23.tv']

/** 作品主頁說明。 */
export const PORTFOLIO_NOTICE = '证明这个作品主页是你的：发起后会得到一个验证码，把它加到主页简介里保存，再点「核对」。' +
  '通过后可以把验证码从简介删掉。公司一栏可填工作室或「自由职业」。'

/** 發起表單校驗：平台、主頁地址（完整地址、非短鏈接）、公司、崗位；返回 { ok, error, body }。 */
export function validatePortfolio(f) {
  const company = String(f.company || '').trim()
  const title = String(f.title || '').trim()
  const url = String(f.url || '').replace(/\s+/g, '')
  if (!PORTFOLIO_PLATFORMS.some((p) => p.code === f.platform)) return { ok: false, error: '请选择平台' }
  if (!url) return { ok: false, error: '请填写个人主页地址' }
  const host = url.replace(/^https?:\/\//i, '').split(/[/?#]/)[0].toLowerCase()
  if (SHORT_HOSTS.includes(host)) return { ok: false, error: '请在浏览器打开主页后复制完整地址，不支持短链接' }
  if (len(company) < IDV_LIMITS.companyMin || len(company) > IDV_LIMITS.companyMax) {
    return { ok: false, error: `公司名称需 ${IDV_LIMITS.companyMin}–${IDV_LIMITS.companyMax} 字` }
  }
  if (!len(title) || len(title) > IDV_LIMITS.titleMax) return { ok: false, error: `岗位需 1–${IDV_LIMITS.titleMax} 字` }
  return { ok: true, error: '', body: { platform: f.platform, url, company, title } }
}

/** 核對結果提示。 */
export function portfolioResultMsg(result) {
  return {
    found: '验证成功',
    not_found: '主页上还没找到验证码：请确认已保存到简介、主页公开；抖音、小红书等平台常拦截自动读取，可申请人工核对',
    blocked: '平台暂时拦截了自动读取，可稍后再试或申请人工核对',
    taken: '这个主页已被其他账号验证',
    skip: '这个验证已撤回',
  }[result] || '核对失败，请稍后再试'
}
