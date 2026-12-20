// M8-7 工作身份驗證前端純函數測試（2026-12-02）：限制與後端一致、郵箱規整、免費／學校郵箱、表單校驗、顯示。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { IDV_LIMITS, idvItem, isFreeDomain, normEmail, validateCode, validateSend } from '../src/utils/identity.js'

test('限制和後端一致', () => {
  const src = readFileSync(new URL('../../server/pathpilot/identity.py', import.meta.url), 'utf8')
  const m = src.match(/^COMPANY_MIN, COMPANY_MAX, TITLE_MAX = (\d+), (\d+), (\d+)/m)
  assert.deepEqual(m.slice(1).map(Number), [IDV_LIMITS.companyMin, IDV_LIMITS.companyMax, IDV_LIMITS.titleMax])
  assert.equal(Number(src.match(/^MAX_IDENTITIES = (\d+)/m)[1]), IDV_LIMITS.maxIdentities)
  assert.equal(Number(src.match(/^CODE_TTL = timedelta\(minutes=(\d+)\)/m)[1]), IDV_LIMITS.codeMinutes)
  assert.equal(Number(src.match(/^RESEND_GAP = timedelta\(seconds=(\d+)\)/m)[1]), IDV_LIMITS.resendSeconds)
})

test('郵箱規整與免費郵箱', () => {
  assert.deepEqual(normEmail(' Li.Si@Corp.CN '), { email: 'li.si@corp.cn', domain: 'corp.cn' })
  assert.equal(normEmail('a..b@c.com').domain, '')
  assert.equal(normEmail('abc').domain, '')
  assert.ok(isFreeDomain('qq.com') && isFreeDomain('vip.163.com') && isFreeDomain('pku.edu.cn'))
  assert.ok(!isFreeDomain('tencent.com') && !isFreeDomain('myqq.com'))
})

test('表單校驗', () => {
  const ok = validateSend({ company: ' 示例科技 ', title: '设计师', email: 'A@Corp.cn' })
  assert.deepEqual(ok.body, { email: 'a@corp.cn', company: '示例科技', title: '设计师' })
  assert.match(validateSend({ company: '甲', title: 'x', email: 'a@corp.cn' }).error, /公司名称/)
  assert.match(validateSend({ company: '示例', title: '', email: 'a@corp.cn' }).error, /岗位/)
  assert.match(validateSend({ company: '示例', title: 'x', email: 'a@qq.com' }).error, /公司邮箱/)
  assert.equal(validateCode(' 123 456 ').code, '123456')
  assert.equal(validateCode('12a456').ok, false)
})

test('列表顯示', () => {
  assert.equal(idvItem({ id: 1, label: '已验证：甲 · 乙 · 公司邮箱 · 2026-12-02', detail: '@a.com', status: 'verified' }).label,
    '已验证：甲 · 乙 · 公司邮箱 · 2026-12-02')
  assert.match(idvItem({ id: 2, label: '', company: '甲', title: '乙', method_name: '社保/强积金', status_name: '审核中' }).label, /审核中/)
})

// ---- M8-8 社保／強積金 ----
import { PROOF_KINDS, PROOF_LIMITS, idvMeta, precheckProof, validateProof } from '../src/utils/identity.js'

test('證明限制和類型與後端一致', () => {
  const src = readFileSync(new URL('../../server/pathpilot/identity_proofs.py', import.meta.url), 'utf8')
  assert.equal(Number(src.match(/^MAX_FILES = (\d+)/m)[1]), PROOF_LIMITS.maxFiles)
  assert.equal(Number(src.match(/^MAX_FILE_MB = (\d+)/m)[1]), PROOF_LIMITS.maxFileMb)
  assert.equal(Number(src.match(/^REVIEW_DAYS = (\d+)/m)[1]), PROOF_LIMITS.reviewDays)
  for (const k of PROOF_KINDS) assert.ok(src.includes(`"${k.code}": "${k.name}"`), k.code)
})

test('證明選圖預檢與提交校驗', () => {
  assert.equal(precheckProof({ name: 'a.PNG', size: 1000 }, 0).ok, true)
  assert.match(precheckProof({ name: 'a.pdf', size: 1000 }, 0).msg, /PDF/)
  assert.match(precheckProof({ name: 'a.jpg', size: 9e6 }, 0).msg, /8MB/)
  assert.match(precheckProof({ name: 'a.jpg', size: 1 }, 3).msg, /最多 3/)
  const f = { company: ' 示例科技 ', title: '设计师', kind: 'hk_mpf', masked: true }
  assert.deepEqual(validateProof(f, 1).body, { company: '示例科技', title: '设计师', kind: 'hk_mpf', masked: true })
  assert.match(validateProof(f, 0).error, /上传/)
  assert.match(validateProof({ ...f, masked: false }, 1).error, /打码/)
  assert.match(validateProof({ ...f, kind: '' }, 1).error, /类型/)
})

test('列表說明：審核中／未通過／郵箱', () => {
  assert.match(idvMeta({ status: 'pending', detail: '香港强积金结单' }), /审核中/)
  assert.equal(idvMeta({ status: 'rejected', note: '看不清' }), '未通过：看不清')
  assert.match(idvMeta({ status: 'verified', method: 'email', detail: '@x.com' }), /只有你能看到/)
})

// ---- M8-9 作品主頁驗證碼 ----
test('作品主頁表單校驗', async () => {
  const { validatePortfolio, PORTFOLIO_PLATFORMS } = await import('../src/utils/identity.js')
  assert.equal(PORTFOLIO_PLATFORMS.length, 5)
  const ok = validatePortfolio({ platform: 'bilibili', url: ' https://space.bilibili.com/1 ', company: '自由职业', title: '剪辑' })
  assert.ok(ok.ok)
  assert.equal(ok.body.url, 'https://space.bilibili.com/1')
  assert.equal(validatePortfolio({ platform: 'x', url: 'a', company: '自由职业', title: '剪辑' }).error, '请选择平台')
  assert.match(validatePortfolio({ platform: 'douyin', url: 'https://v.douyin.com/abc', company: '自由职业', title: '剪辑' }).error, /短链接/)
  assert.match(validatePortfolio({ platform: 'douyin', url: '', company: '自由职业', title: '剪辑' }).error, /主页地址/)
  assert.match(validatePortfolio({ platform: 'zcool', url: 'zcool.com.cn/u/1', company: '我', title: '剪辑' }).error, /公司名称/)
})

test('作品主頁核對結果提示', async () => {
  const { portfolioResultMsg } = await import('../src/utils/identity.js')
  assert.equal(portfolioResultMsg('found'), '验证成功')
  assert.match(portfolioResultMsg('not_found'), /人工核对/)
  assert.match(portfolioResultMsg('whatever'), /稍后/)
})

test('作品主頁平台與後端一致', async () => {
  const { PORTFOLIO_PLATFORMS, idvMeta } = await import('../src/utils/identity.js')
  const src = readFileSync(new URL('../../server/pathpilot/identity_portfolio.py', import.meta.url), 'utf8')
  const keys = [...src.match(/^PLATFORMS = \{(.*)\}$/m)[1].matchAll(/"(\w+)": "/g)].map((m) => m[1])
  assert.deepEqual(keys, PORTFOLIO_PLATFORMS.map((p) => p.code))
  assert.match(idvMeta({ status: 'pending', method: 'portfolio', detail: 'B 站' }), /验证中/)
})
