// M2-1 登錄純函數測試（2026-12-01）：手機號規範與後端一致、驗證碼格式、設備標識、登錄態存取與過期、提示文案。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  REGIONS, KEYS, normalizePhone, validCode, genDeviceId, ensureDeviceId, saveLogin, loadLogin, clearLogin, multiAccountHint, sendBtnText,
} from '../src/utils/auth.js'

function memStore() {
  const m = new Map()
  return { m, get: (k) => (m.has(k) ? m.get(k) : null), set: (k, v) => m.set(k, v), remove: (k) => m.delete(k) }
}

test('手機號：與後端 normalize_phone 同一組用例', () => {
  assert.equal(normalizePhone('138 1234 5678'), '+8613812345678')
  assert.equal(normalizePhone('+86-138-1234-5678'), '+8613812345678')
  assert.equal(normalizePhone('008613812345678'), '+8613812345678')
  assert.equal(normalizePhone('91234567'), '+85291234567')
  assert.equal(normalizePhone('91234567', 'HK'), '+85291234567')
  assert.equal(normalizePhone('+852 6123 4567'), '+85261234567')
  for (const bad of ['', '12812345678', '1381234567', '31234567', '+14155550100', 'abc', '91234567x']) {
    assert.equal(normalizePhone(bad), null, bad)
  }
  assert.equal(normalizePhone('13812345678', 'HK'), null)
  assert.deepEqual(REGIONS.map((r) => r.label), ['+86', '+852'])
})

test('驗證碼格式', () => {
  assert.ok(validCode('012345'))
  assert.ok(validCode(' 123456 '))
  assert.ok(!validCode('12345'))
  assert.ok(!validCode('12345a'))
  assert.ok(!validCode(null))
})

test('設備標識：格式符合後端要求，只生成一次', () => {
  const id = genDeviceId(() => 0.5, 1700000000000)
  assert.match(id, /^[A-Za-z0-9_-]{8,64}$/)
  const s = memStore()
  const a = ensureDeviceId(s)
  assert.equal(ensureDeviceId(s), a)
  s.set(KEYS.device, 'bad id!')
  assert.notEqual(ensureDeviceId(s), 'bad id!')
})

test('登錄態：保存、讀取、過期、清除（保留設備標識）', () => {
  const s = memStore()
  ensureDeviceId(s)
  assert.equal(loadLogin(s), null)
  saveLogin(s, { token: 't1', expires_at: '2030-01-01T00:00:00+00:00', user: { id: 1, phone_masked: '138****5678' } })
  const got = loadLogin(s, Date.parse('2029-01-01'))
  assert.equal(got.token, 't1')
  assert.equal(got.user.phone_masked, '138****5678')
  assert.equal(loadLogin(s, Date.parse('2030-01-02')), null)
  clearLogin(s)
  assert.equal(loadLogin(s), null)
  assert.ok(s.get(KEYS.device))
})

test('提示文案', () => {
  assert.equal(multiAccountHint(0), null)
  assert.match(multiAccountHint(2), /2 个其他账号/)
  assert.equal(sendBtnText(0, false), '获取验证码')
  assert.equal(sendBtnText(0, true), '重新获取')
  assert.equal(sendBtnText(42, true), '42 秒后重发')
})

test('登錄頁已註冊（不在底部入口）', () => {
  const pages = JSON.parse(readFileSync(new URL('../src/pages.json', import.meta.url), 'utf8'))
  assert.ok(pages.pages.some((p) => p.path === 'pages/login/index'))
  assert.ok(!pages.tabBar.list.some((t) => t.pagePath === 'pages/login/index'))
})

// M10-0（2026-12-02）：登錄前兩項同意都必須勾選；靜態頁存在且列出關鍵信息
import { consentError, LEGAL_URLS } from '../src/utils/auth.js'
test('consentError 兩項都勾才放行', () => {
  assert.match(consentError(false, true), /用户协议/)
  assert.match(consentError(true, false), /出境/)
  assert.match(consentError(false, false), /用户协议/)
  assert.equal(consentError(true, true), '')
})
test('法律文本靜態頁存在且含必需內容', () => {
  const p = readFileSync(new URL('../src/static/legal/privacy.html', import.meta.url), 'utf8')
  for (const k of ['手机号', '设备标识', 'DeepSeek', '火山方舟', '阿里云百炼', '蒲公英', '腾讯企业邮箱', '日本东京', '14 周岁', '注销']) assert.ok(p.includes(k), k)
  const t = readFileSync(new URL('../src/static/legal/terms.html', import.meta.url), 'utf8')
  assert.ok(t.includes('用户协议') && t.includes('noindex'))
  assert.ok(LEGAL_URLS.terms.endsWith('terms.html') && LEGAL_URLS.privacy.endsWith('privacy.html'))
})
test('登錄頁不再寫「待发布」且鏈接兩份文本', () => {
  const v = readFileSync(new URL('../src/pages/login/index.vue', import.meta.url), 'utf8')
  assert.ok(!v.includes('待发布'))
  assert.ok(v.includes("openLegal('terms')") && v.includes("openLegal('privacy')"))
})

// ---- M10-1（2026-12-02）登錄帶同意字段、注銷帳號 ----
import { loginBody, DELETE_CONFIRM, DELETE_ITEMS, canDelete } from '../src/utils/auth.js'

test('登錄請求體帶兩項同意', () => {
  assert.deepEqual(loginBody('+8613812345678', ' 123456 ', 'dev-x', true, true),
    { phone: '+8613812345678', code: '123456', device_id: 'dev-x', agree_terms: true, agree_xborder: true })
  assert.equal(loginBody('+86', '1', 'd', 1, 0).agree_xborder, false)
})

test('注銷：確認詞、刪除清單、按鈕可點條件', () => {
  assert.equal(DELETE_CONFIRM, '注销')
  assert.ok(DELETE_ITEMS.length >= 5 && DELETE_ITEMS.some((t) => t.includes('上传')))
  assert.equal(canDelete(false, false), false)
  assert.equal(canDelete(true, true), false)
  assert.equal(canDelete(true, false), true)
  const me = readFileSync(new URL('../src/pages/me/index.vue', import.meta.url), 'utf8')
  assert.ok(me.includes("/pages/me/delete"), '「我的」須有注銷入口')
  const pages = readFileSync(new URL('../src/pages.json', import.meta.url), 'utf8')
  assert.ok(pages.includes('pages/me/delete'))
})

// M10-3c（2026-12-04）：注銷頁未登錄「去登录」帶 redirect 回注銷頁；登錄頁解碼後可回到該頁。
test('loginUrl 帶 redirect 回注銷頁', async () => {
  const { loginUrl, DELETE_PAGE } = await import('../src/utils/auth.js')
  assert.equal(loginUrl(), '/pages/login/index')
  const u = loginUrl(DELETE_PAGE)
  assert.equal(u, '/pages/login/index?redirect=%2Fpages%2Fme%2Fdelete')
  assert.equal(decodeURIComponent(u.split('redirect=')[1]), DELETE_PAGE)
  const pages = JSON.parse(readFileSync(new URL('../src/pages.json', import.meta.url), 'utf8'))
  assert.ok(pages.pages.some((p) => '/' + p.path === DELETE_PAGE))
  const vue = readFileSync(new URL('../src/pages/me/delete.vue', import.meta.url), 'utf8')
  assert.match(vue, /去登录/)
  assert.match(vue, /loginUrl\(DELETE_PAGE\)/)
})

// M10-3d（2026-12-04）：英文 detail（Not Found 等）按狀態碼顯示中文；中文 detail 原樣；校準頁缺 skill 不請求接口。
test('errorText 英文 detail 中文化', async () => {
  const { errorText } = await import('../src/utils/auth.js')
  assert.equal(errorText(404, 'Not Found'), '内容不存在或已删除')
  assert.equal(errorText(405, 'Method Not Allowed'), '暂不支持此操作')
  assert.equal(errorText(429, ''), '操作太频繁，请稍后再试')
  assert.equal(errorText(502, undefined), '服务暂时不可用，请稍后再试')
  assert.equal(errorText(418, 'teapot'), '请求失败（418）')
  assert.equal(errorText(404, '技能不存在'), '技能不存在')
  assert.equal(errorText(409, '今天已测过'), '今天已测过')
  const sess = readFileSync(new URL('../src/utils/session.js', import.meta.url), 'utf8')
  assert.match(sess, /errorText\(res\.statusCode/)
  const vue = readFileSync(new URL('../src/pages/review/calib.vue', import.meta.url), 'utf8')
  assert.match(vue, /if \(!skill\.value\)/)
  assert.ok(vue.indexOf('if (!skill.value)') < vue.indexOf('requireLogin('))
  const { CALIB_MISSING_SKILL } = await import('../src/utils/review.js')
  assert.match(CALIB_MISSING_SKILL, /评审资格页/)
})

test('M15-5 需登錄頁面加載失敗：401 給登錄入口，其他給原因和重試', async () => {
  const { loadFail } = await import('../src/utils/auth.js')
  const { readFileSync } = await import('node:fs')
  assert.deepEqual(loadFail({ status: 401, message: 'x' }), { login: true, text: '登录后即可查看' })
  assert.equal(loadFail(new Error('网络错误')).login, false)
  assert.match(loadFail(new Error('网络错误')).text, /网络错误/)
  for (const p of ['honors', 'effort', 'weekly', 'rank']) {
    const vue = readFileSync(new URL(`../src/pages/me/${p}.vue`, import.meta.url), 'utf8')
    assert.match(vue, /<LoadFail v-if="err" :fail="err"/)
    assert.ok(!vue.includes('请先登录后再试'), p)
  }
})
