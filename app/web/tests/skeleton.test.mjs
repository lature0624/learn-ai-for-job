// M0-4 骨架測試（2026-11-30）：底部 4 個入口與頁面文件一致；構建產物存在（需先 npm run build:h5）
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, existsSync } from 'node:fs'

const root = new URL('../', import.meta.url)
const pages = JSON.parse(readFileSync(new URL('src/pages.json', root), 'utf8'))

test('底部 4 個入口依序為 目标、闯关、伙伴、我的', () => {
  assert.deepEqual(pages.tabBar.list.map((t) => t.text), ['目标', '闯关', '伙伴', '我的'])
})

test('每個入口頁面已註冊且有 .vue 文件', () => {
  const registered = new Set(pages.pages.map((p) => p.path))
  for (const t of pages.tabBar.list) {
    assert.ok(registered.has(t.pagePath), t.pagePath)
    assert.ok(existsSync(new URL(`src/${t.pagePath}.vue`, root)), t.pagePath)
    for (const i of [t.iconPath, t.selectedIconPath]) assert.ok(existsSync(new URL(`src/${i}`, root)), i)
  }
})

// 2026-12-12 公開推廣：首頁不再 noindex，改為檢查允許收錄
test('H5 構建產物存在且允許收錄', () => {
  const html = new URL('dist/build/h5/index.html', root)
  assert.ok(existsSync(html), '請先 npm run build:h5')
  assert.doesNotMatch(readFileSync(html, 'utf8'), /noindex/)
})
