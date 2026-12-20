// 登錄相關純函數（2026-12-01 M2-1）：手機號校驗（與後端 pathpilot/auth.py normalize_phone 一致）、設備標識、
// 登錄態存取（通過傳入的 storage 適配器，便於 node:test 單測）、提示文案。不依賴 uni／Vue。

/** 區號選項：本期只服務中國內地和香港用戶。 */
export const REGIONS = [
  { id: 'CN', label: '+86', name: '中国内地', len: 11 },
  { id: 'HK', label: '+852', name: '中国香港', len: 8 },
]

/** 登錄可選區號：2026-12-01 用戶定暫時只開放中國內地手機號（短信為內地 106 通道）。 */
export const LOGIN_REGIONS = REGIONS.filter((r) => r.id === 'CN')

/** 本地存儲鍵名。 */
export const KEYS = { token: 'pp_token', user: 'pp_user', expires: 'pp_token_exp', device: 'pp_device_id' }

/** 把輸入規範成 E.164；不合法返回 null。 */
export function normalizePhone(raw, region) {
  if (!raw) return null
  let s = String(raw).replace(/[\s\-()]/g, '')
  if (s.startsWith('00')) s = '+' + s.slice(2)
  let num, reg
  if (s.startsWith('+86')) { num = s.slice(3); reg = 'CN' }
  else if (s.startsWith('+852')) { num = s.slice(4); reg = 'HK' }
  else if (s.startsWith('+')) return null
  else { num = s; reg = (region || '').toUpperCase() || (s.length === 11 ? 'CN' : s.length === 8 ? 'HK' : '') }
  if (reg === 'CN' && /^1[3-9]\d{9}$/.test(num)) return '+86' + num
  if (reg === 'HK' && /^[4-9]\d{7}$/.test(num)) return '+852' + num
  return null
}

/** 驗證碼格式：6 位數字。 */
export function validCode(code) {
  return /^\d{6}$/.test(String(code || '').trim())
}

/** 生成設備標識（只用於「同一設備多帳號」提示，不含個人信息）。rand 返回 [0,1) 隨機數。 */
export function genDeviceId(rand = Math.random, now = Date.now()) {
  const chars = 'abcdefghijklmnopqrstuvwxyz0123456789'
  let s = ''
  for (let i = 0; i < 24; i++) s += chars[Math.floor(rand() * chars.length)]
  return `d-${now.toString(36)}-${s}`
}

/** 取（或首次生成並保存）設備標識。storage：{ get(k), set(k, v), remove(k) }。 */
export function ensureDeviceId(storage, rand, now) {
  let id = storage.get(KEYS.device)
  if (!id || !/^[A-Za-z0-9_-]{8,64}$/.test(id)) {
    id = genDeviceId(rand, now)
    storage.set(KEYS.device, id)
  }
  return id
}

/** 保存登錄結果（/api/auth/login 的返回）。 */
export function saveLogin(storage, res) {
  storage.set(KEYS.token, res.token)
  storage.set(KEYS.expires, res.expires_at)
  storage.set(KEYS.user, JSON.stringify(res.user))
}

/** 清除登錄態（保留設備標識）。 */
export function clearLogin(storage) {
  storage.remove(KEYS.token); storage.remove(KEYS.expires); storage.remove(KEYS.user)
}

/** 讀取未過期的登錄態；無則返回 null。 */
export function loadLogin(storage, nowMs = Date.now()) {
  const token = storage.get(KEYS.token)
  const exp = storage.get(KEYS.expires)
  if (!token || !exp || Date.parse(exp) <= nowMs) return null
  let user = null
  try { user = JSON.parse(storage.get(KEYS.user) || 'null') } catch { user = null }
  return { token, user }
}

/** 同一設備多帳號提示文案；沒有其他帳號返回 null。 */
export function multiAccountHint(n) {
  if (!n || n < 1) return null
  return `这台设备上还登录过 ${n} 个其他账号。技能验证结果只属于本人账号，请确认这是你自己的手机号。`
}

/** 獲取驗證碼按鈕文案。 */
export function sendBtnText(left, sentOnce) {
  if (left > 0) return `${left} 秒后重发`
  return sentOnce ? '重新获取' : '获取验证码'
}

// ---- M10-0（2026-12-02）用戶協議／隱私政策：登錄前須勾選同意協議與政策，並單獨勾選同意個人信息出境（服務器在日本東京） ----
/** 法律文本靜態頁地址（H5 hash 路由，相對站點根）。 */
export const LEGAL_URLS = { terms: './static/legal/terms.html', privacy: './static/legal/privacy.html' }

/** 檢查登錄前的兩項同意；都勾選返回 ''，否則返回提示文案。 */
export function consentError(agreeTerms, agreeXborder) {
  if (!agreeTerms) return '请先阅读并同意《用户协议》和《隐私政策》'
  if (!agreeXborder) return '请单独同意个人信息出境（服务器位于日本东京）'
  return ''
}

/** M10-1（2026-12-02）登錄請求體：帶上兩項同意（後端記錄同意的協議版本）。 */
export function loginBody(phone, code, deviceId, agreeTerms, agreeXborder) {
  return { phone, code: String(code).trim(), device_id: deviceId, agree_terms: !!agreeTerms, agree_xborder: !!agreeXborder }
}

// ---- M10-1（2026-12-02）應用內注銷帳號 ----
/** 注銷確認詞（後端校驗）。 */
export const DELETE_CONFIRM = '注销'

/** 注銷後刪除的內容（注銷頁展示，與後端 account.py 一致）。 */
export const DELETE_ITEMS = [
  '手机号和账号信息、目标路线和地区',
  '全部技能测试记录、成绩和技能状态',
  '题内生成的图片和视频、作品验证上传的文件',
  '学习链接的点赞点踩、看过记录和举报记录',
  '登录会话、设备记录和验证码发送记录',
]

/** 注銷按鈕是否可點：須勾選「已了解」且不在提交中。 */
export function canDelete(acknowledged, busy) {
  return !!acknowledged && !busy
}

/** 生成登錄頁地址；redirect 為登錄成功後返回的頁面（M10-3c，2026-12-04）。 */
export function loginUrl(redirect) {
  return '/pages/login/index' + (redirect ? `?redirect=${encodeURIComponent(redirect)}` : '')
}

/** 頁面加載失敗的展示（M15-5，2026-12-13）：未登錄＝提示登錄；其他＝原因＋可重試。 */
export function loadFail(e) {
  if (e && e.status === 401) return { login: true, text: '登录后即可查看' }
  return { login: false, text: `加载失败：${(e && e.message) || '请稍后再试'}` }
}

/** 注銷頁路徑（未登錄時「去登录」後返回此頁）。 */
export const DELETE_PAGE = '/pages/me/delete'

// ---- M10-3d（2026-12-04）接口錯誤提示中文化 ----
/** 按 HTTP 狀態碼的中文兜底提示。 */
const STATUS_TEXT = {
  400: '请求有误，请检查后重试',
  401: '登录已失效，请重新登录',
  403: '没有权限进行此操作',
  404: '内容不存在或已删除',
  405: '暂不支持此操作',
  409: '操作冲突，请刷新后重试',
  413: '文件过大，请压缩后再试',
  422: '提交的内容有误，请检查后重试',
  429: '操作太频繁，请稍后再试',
}

/** 後端 detail 轉用戶可讀提示：含中文的 detail 原樣返回；英文或缺失（如框架的 Not Found）按狀態碼給中文。 */
export function errorText(status, detail) {
  if (typeof detail === 'string' && /[一-鿿]/.test(detail)) return detail
  if (STATUS_TEXT[status]) return STATUS_TEXT[status]
  if (status >= 500) return '服务暂时不可用，请稍后再试'
  return `请求失败（${status}）`
}
