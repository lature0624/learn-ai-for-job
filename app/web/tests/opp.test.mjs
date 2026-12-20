// M1-4 機會頁數據處理測試（2026-11-30）：用與 /api/opp/* 同形的樣本數據驗證顯示規則（樣本不足、≥10、簡繁對照、排序）。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { marketLabel, toSimp, yuan, pct, yearsText, marketChips, ROUTES, qs } from '../src/utils/opp.js'

const meta = {
  markets: [
    { name: '香港', counts: { A: 41, B: 18 } },
    { name: '日本', counts: { A: 23, B: 18 } },
    { name: '中國內地', counts: { A: 145, B: 86 } },
    { name: '德國', counts: { A: 4, B: 0 } },
  ],
}

test('格式化：金額、比例、年資、市場名', () => {
  assert.equal(yuan(12500), '¥12,500')
  assert.equal(yuan(null), null)
  assert.equal(pct(0.3241), '32%')
  assert.equal(yearsText(1.0), '约 1 年')
  assert.equal(yearsText(2.5), '约 2.5 年')
  assert.equal(yearsText(null), '')
  assert.equal(marketLabel('中國內地'), '中国内地')
  assert.equal(marketLabel('澳大利亞'), '澳大利亚')
  assert.equal(marketLabel('火星'), '火星')
})

test('市場列表：內地第一、其餘按樣本數、樣本不足置灰', () => {
  // M11-1：樣本 0 的市場也顯示，樣本 < 5 置灰
  assert.deepEqual(marketChips(meta, 'A').map((m) => m.label), ['中国内地', '香港', '日本', '德国'])
  assert.deepEqual(marketChips(meta, 'A').map((m) => m.dim), [false, false, false, true])
  assert.deepEqual(marketChips(meta, 'B').map((m) => m.label), ['中国内地', '香港', '日本', '德国'])
  assert.deepEqual(marketChips(meta, 'B').filter((m) => m.dim).map((m) => m.name), ['德國'])
  assert.ok(marketChips(meta, 'C').every((m) => m.dim && m.n === 0))
  assert.deepEqual(marketChips(null, 'A'), [])
})

test('查詢串：編碼中文、略過空值', () => {
  assert.equal(qs({ route: 'A', market: '中國內地', skill: '', level: null }), 'route=A&market=%E4%B8%AD%E5%9C%8B%E5%85%A7%E5%9C%B0')
})

test('說明文字繁轉簡', () => {
  assert.equal(toSimp('匯率為 2026-11-24 參考值（SGD、AUD 為估算），只用於粗略對比'), '汇率为 2026-11-24 参考值（SGD、AUD 为估算），只用于粗略对比')
  assert.equal(toSimp('只展示兩邊樣本都 ≥ 10 的格子；是招聘信息中的薪資中位，不代表學會後的收入'), '只展示两边样本都 ≥ 10 的格子；是招聘信息中的薪资中位，不代表学会后的收入')
  assert.equal(toSimp(null), '')
})

test('七條路線齊全', () => {
  assert.deepEqual(ROUTES.map((r) => r.id), ['A', 'B', 'C', 'D', 'E', 'F', 'G'])
})

test('M18 目標頁：只調 meta、goals（逐路線請求會撞限流）；不出現樣本、匯率、投遞和招聘原句', () => {
  const vue = readFileSync(new URL('../src/pages/opportunity/index.vue', import.meta.url), 'utf8')
  for (const p of ['opp/meta', 'opp/goals']) assert.ok(vue.includes(p), p)
  for (const p of ['opp/ladder', 'opp/ai-premium']) assert.ok(!vue.includes(p), p)
  assert.doesNotMatch(vue, /opp\/(quotes|compare|ai-share)/)
  const tpl = vue.slice(vue.indexOf('<template>'), vue.lastIndexOf('</template>'))
  assert.doesNotMatch(tpl, /样本|汇率|中位|投递|申请职位/)
})
