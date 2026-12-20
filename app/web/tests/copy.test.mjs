// 用途：M18-5 全站清文案的防回退測試（2026-12-20）：說明性語句只能出現在「数据说明」頁；必須保留的規則、確認、隱私和安全提示一條不少。
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'

const root = new URL('../src/', import.meta.url)
const read = (f) => readFileSync(new URL(f, root), 'utf8')
/** 去掉註釋，只看代碼和界面文字。 */
const code = (s) => s.replace(/<!--[\s\S]*?-->/g, '').replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|\s)\/\/.*$/gm, '')
const files = readdirSync(root, { recursive: true }).map(String).filter((f) => /\.(vue|js)$/.test(f))

const BANNED = ['不计入验证', '不计入技能验证', '不计入全站总榜', '不占每周', '不分国家', '样本不足', '份招聘提到', '仍计入总人数', '和别人的不一样',
  '不会互相评审', '积分来源', '失效或长期无人投票', '约等于完成', '敬请期待']

test('說明句只在「数据说明」頁', () => {
  for (const f of files) {
    if (f === 'pages/me/data.vue') continue
    const s = code(read(f))
    for (const k of BANNED) assert.ok(!s.includes(k), `${f} 出現說明句「${k}」`)
  }
  const d = read('pages/me/data.vue')
  for (const k of ['不计入验证', '褪色', '先驱', '不会互相评审', '不分国家']) assert.ok(d.includes(k), `数据说明缺「${k}」`)
})

test('必須保留：考試規則、確認、隱私、安全', () => {
  const keep = {
    'pages/test/index.vue': ['每题限时', '答完不能返回', '不可使用 AI', '只能交一次', '交卷后不能修改', '提交同行评审|每份作品只能申诉一次'],
    'pages/skills/detail.vue': ['兑换后不退回', 'd.test.notice', '雇主只会看到'],
    'pages/card/index.vue': ['看不到手机号和失败记录', '打开后，雇主能看到', 'wy.consent', '旧链接会立即失效'],
    'pages/me/delete.vue': ['无法恢复'],
    'pages/login/index.vue': ['日本东京'],
    'utils/challenge.js': ['占用这项技能 1 次测试次数'],
    'utils/community.js': ['请勿留联系方式'],
    'utils/groups.js': ['只有组员能看到'],
    'utils/identity.js': ['上传前请先打码'],
    'utils/skills.js': ['电工作业须持证'],
    'components/SimDub.vue|components/SimCaption.vue': ['由 AI 合成'],
  }
  for (const [f, ks] of Object.entries(keep)) {
    const s = f.split('|').map(read).join('')
    for (const k of ks) assert.ok(k.split('|').some((x) => s.includes(x)), `${f} 缺「${k}」`)
  }
})
