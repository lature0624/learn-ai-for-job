// 技能樹星圖純函數（2026-12-07 M12-1）：把技能樹接口數據排成星圖節點和連線、前置點亮規則、
// 比較本地記錄找出「新點亮」的節點（播放點亮動畫用）。不依賴 uni／Vue，便於 node:test 單測。
//
// 坐標系：寬固定 100 單位，高 = aspect 單位（同一單位）。頁面用 padding-top 百分比撐出容器高度，
// 節點 left／top 用百分比，連線 width 用百分比（相對容器寬），角度在同一單位下計算，縮放不變形。
// 點亮口徑（保守，記待提醒）：狀態 ≥「已過 1 題」即點亮；顏色按稀有度：已過 1 題＝白、平台初評＝綠、
// 平台驗證＝藍、僱主確認＝紫。前置未全點亮＝「未解鎖」，只做提示，不攔截進入測試。

import { stageLevel } from './skills.js'

/** 每層（基本功、第一級……）在星圖中的高度（單位）。 */
// 2026-12-13：30 → 38，錯落節點的名稱換兩三行時不再壓到下一層標題
export const BAND = 38
/** 即將開放的層只畫一條窄帶。 */
export const SOON_BAND = 14
/** 稀有度顏色名（class 後綴）：0 未點亮 … 4 僱主確認。 */
export const RARITY = ['dark', 'white', 'green', 'blue', 'purple']
/** 稀有度中文（點亮彈層用）。 */
export const RARITY_NAME = ['', '已过 1 题', '平台初评', '平台验证', '雇主确认']

/** 本地記錄鍵名（按路線分開）：{ code: level }。 */
export const litKey = (route) => `pp_lit_${route}`

/** 該等級是否算點亮。 */
export const isLit = (level) => (level || 0) >= 1

function edge(a, b, kind, lit) {
  const dx = b.x - a.x
  const dy = b.y - a.y
  return {
    from: a.code, to: b.code, kind, lit,
    x: a.x, y: a.y,
    len: Math.sqrt(dx * dx + dy * dy),
    angle: (Math.atan2(dy, dx) * 180) / Math.PI,
  }
}

/**
 * treeView() 的結果 → 星圖：{ aspect, bands, nodes, edges, litCount, total }。
 * nodes：{ code, name, x, y, level, lit, rarity, locked, needs:[名稱] }；
 * edges：{ from, to, kind: 'req'（前置）| 'link'（同層星座線）, lit, x, y, len, angle }。
 * prereqs 由 raw 接口的 skills[].prereqs 提供（見 prereqMap）。
 */
export function starMap(tree, prereqs = {}) {
  const bands = []
  const nodes = []
  let y0 = 0
  for (const t of (tree && tree.tiers) || []) {
    const soon = t.comingSoon || !t.skills.length
    const h = soon ? SOON_BAND : BAND
    bands.push({ code: t.code, name: t.name, soon, top: y0, height: h })
    const n = t.skills.length
    t.skills.forEach((s, i) => {
      // 均分寬度＋上下錯落，形成星座感；只有 1 顆時居中
      const x = n === 1 ? 50 : 12 + (76 * i) / (n - 1) // 兩側留出名稱寬度
      const y = y0 + 12 + (n > 2 && i % 2 ? 9 : 0) + (n <= 2 ? 4 : 0)
      nodes.push({ code: s.code, name: s.name, x, y, level: s.level || 0, lit: isLit(s.level), rarity: RARITY[s.level || 0] })
    })
    y0 += h
  }
  const byCode = Object.fromEntries(nodes.map((x) => [x.code, x]))
  // 前置規則：任一前置未點亮 → 未解鎖（不在本路線的前置忽略）
  for (const nd of nodes) {
    const reqs = (prereqs[nd.code] || []).filter((c) => byCode[c])
    const missing = reqs.filter((c) => !byCode[c].lit)
    nd.locked = !nd.lit && missing.length > 0
    nd.needs = missing.map((c) => byCode[c].name)
  }
  const edges = []
  const reqPairs = new Set()
  for (const nd of nodes) {
    for (const c of prereqs[nd.code] || []) {
      if (!byCode[c]) continue
      reqPairs.add(`${c}>${nd.code}`)
      edges.push(edge(byCode[c], nd, 'req', byCode[c].lit && nd.lit))
    }
  }
  // 同層相鄰星座線（裝飾，已有前置線的不重複畫）
  for (const b of bands) {
    const row = nodes.filter((x) => x.code.slice(0, b.code.length) === b.code)
    for (let i = 1; i < row.length; i++) {
      const a = row[i - 1]
      const c = row[i]
      if (reqPairs.has(`${a.code}>${c.code}`) || reqPairs.has(`${c.code}>${a.code}`)) continue
      edges.push(edge(a, c, 'link', a.lit && c.lit))
    }
  }
  return { aspect: y0, bands, nodes, edges, litCount: nodes.filter((x) => x.lit).length, total: nodes.length }
}

/** 接口原始數據 → { code: [前置代碼] }。 */
export function prereqMap(raw) {
  const out = {}
  for (const t of (raw && raw.tiers) || []) for (const s of t.skills || []) out[s.code] = (s.prereqs || []).slice()
  return out
}

/** 當前各節點等級 → { code: level }（存本地用）。 */
export function levelMap(nodes) {
  return Object.fromEntries((nodes || []).map((x) => [x.code, x.level || 0]))
}

/** 讀本地記錄；沒有或損壞返回 null（首次進入只記錄、不播放）。 */
export function loadSeen(storage, route) {
  try {
    const raw = storage.get(litKey(route))
    const v = typeof raw === 'string' ? JSON.parse(raw) : raw
    return v && typeof v === 'object' && !Array.isArray(v) ? v : null
  } catch {
    return null
  }
}

/** 保存本地記錄。 */
export function saveSeen(storage, route, nodes) {
  storage.set(litKey(route), JSON.stringify(levelMap(nodes)))
}

/**
 * 找出比上次記錄等級更高、且已點亮的節點，按等級從高到低（一次最多播 1 個彈層，其餘只閃節點）。
 * prev 為 null（首次）返回 []。
 */
export function newlyLit(prev, nodes) {
  if (!prev) return []
  return (nodes || [])
    .filter((x) => x.lit && (x.level || 0) > (prev[x.code] || 0))
    .sort((a, b) => b.level - a.level)
    .map((x) => ({ code: x.code, name: x.name, level: x.level, rarity: x.rarity, rarityName: RARITY_NAME[x.level] }))
}

/** 點亮彈層文字：第一個節點的名稱和級別；多個時加「等 N 项」。 */
export function celebrateText(list) {
  if (!list || !list.length) return null
  const top = list[0]
  return {
    title: list.length > 1 ? `点亮 ${top.name} 等 ${list.length} 项` : `点亮 ${top.name}`,
    sub: top.rarityName,
    rarity: top.rarity,
  }
}

/** 點擊未解鎖節點時的提示。 */
export function lockedHint(node) {
  return node && node.locked ? `建议先点亮：${node.needs.join('、')}` : ''
}

/** 連線的樣式（百分比；寬相對容器寬，top 換算成相對容器高）。 */
export function edgeStyle(e, aspect) {
  return `left:${e.x}%;top:${(e.y / aspect) * 100}%;width:${e.len}%;transform:rotate(${e.angle}deg)`
}

/** 節點的樣式。 */
export function nodeStyle(n, aspect) {
  return `left:${n.x}%;top:${(n.y / aspect) * 100}%`
}
