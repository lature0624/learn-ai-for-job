// 用途：M18 遊戲圖標（2026-12-19）：技能代碼 → 圖標文件。圖標由本機 codex 生成後切圖（tools/exam_art/icons_cut.py），放 static/icon/。
const SPLIT = { A: 4, B: 5, C: 5, D: 4, E: 5, F: 5, G: 4 } // 每條路線基本功的技能數；第一級接在其後編號
const iconUrl = (name) => `/static/icon/${name}.webp`
export const uiIcon = (name) => iconUrl(`ui-${name}`)

/** 技能圖標：A0-1 → a1，A1-1 → a5。未知代碼返回通用圖標。 */
export function skillIcon(code) {
  const m = /^([A-G])([01])-(\d+)$/.exec(String(code || ''))
  if (!m) return uiIcon('map')
  if (m[0] === 'D1-7') return iconUrl('d12') // d11 是路線徽章
  return iconUrl(`${m[1].toLowerCase()}${(m[2] === '1' ? SPLIT[m[1]] : 0) + Number(m[3])}`)
}

/** 路線徽章：取該路線圖標表的第 11 格。 */
export const routeIcon = (route) => (SPLIT[route] ? iconUrl(`${route.toLowerCase()}11`) : uiIcon('map'))
