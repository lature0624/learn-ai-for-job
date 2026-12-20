// 登錄態與帶 token 的請求（2026-12-01 M2-1）：封裝 uni 存儲和 uni.request；純邏輯在 utils/auth.js。
import { absData, apiUrl } from './net.js'
import { KEYS, clearLogin, ensureDeviceId, errorText, loadLogin, loginUrl, saveLogin } from './auth.js'

/** uni 存儲適配器。 */
export const store = {
  get: (k) => uni.getStorageSync(k) || null,
  set: (k, v) => uni.setStorageSync(k, v),
  remove: (k) => uni.removeStorageSync(k),
}

/** 當前登錄態（未登錄返回 null）。 */
export const session = () => loadLogin(store)

/** 設備標識。 */
export const deviceId = () => ensureDeviceId(store)

/** 保存登錄結果。 */
export const remember = (res) => saveLogin(store, res)

/** 清除登錄態。 */
export const forget = () => clearLogin(store)

/** 調用 /api 接口；自動帶 token；401 時清除登錄態。返回 JSON，非 2xx 拋錯（message 為後端 detail）。 */
export function call(method, path, data) {
  const s = session()
  return new Promise((resolve, reject) => {
    uni.request({
      url: apiUrl(`/api/${path}`),
      method,
      data,
      header: s ? { Authorization: `Bearer ${s.token}` } : {},
      success: (res) => {
        if (res.statusCode >= 200 && res.statusCode < 300) return resolve(absData(res.data))
        if (res.statusCode === 401) forget()
        const d = res.data && res.data.detail
        // detail 可為字符串，或 { code, msg }（M5 鏈接接口）；err.code 供頁面判斷
        // 英文 detail（如 Not Found）改按狀態碼顯示中文（M10-3d）
        const msg = errorText(res.statusCode, typeof d === 'string' ? d : d && typeof d.msg === 'string' ? d.msg : '')
        const err = new Error(msg)
        err.status = res.statusCode
        if (d && d.code) err.code = d.code
        reject(err)
      },
      fail: (e) => reject(Object.assign(new Error(netText(e)), { net: true })),
    })
  })
}

/** 需要登錄的入口調用：已登錄返回 true；否則跳登錄頁並返回 false。 */
export function requireLogin(redirect) {
  if (session()) return true
  uni.navigateTo({ url: loginUrl(redirect) })
  return false
}

export { KEYS }

/** 請求沒到服務器時的提示：一律中文，不把運行時的英文 errMsg（request:fail）給用戶看。 */
export function netText(e) {
  return /timeout/i.test((e && e.errMsg) || '') ? '连接超时，请重试' : '网络不稳定，请检查后重试'
}
