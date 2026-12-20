// 技能頁純函數（2026-12-01 M2-3）：目標路線和地區的本地存取與合併（F-SKL-4）、技能樹／詳情的顯示整理（F-SKL-1／2）。
// 不依賴 uni／Vue，便於 node:test 單測；存儲通過 { get, set, remove } 適配器傳入。

/** 路線和地區選項（顯示用簡體）。 */
export const ROUTES = [
  { id: 'A', name: 'AI 视觉设计', desc: '海报、电商图、品牌视觉，用 AI 出初稿再人工修改' },
  { id: 'B', name: 'AI 视频内容', desc: '短视频脚本、剪辑、AI 生成镜头与质检' },
  { id: 'C', name: 'AI 硬件与端侧', desc: '原理图、PCB、嵌入式固件、3D 建模，用 AI 协同做出能跑的实物' },
  { id: 'D', name: 'AI 应用与自动化', desc: 'AI 编程、知识库问答、智能体、工作流，把 AI 接进真实业务' },
  { id: 'E', name: '算力与机房运维', desc: '服务器换件、布线、日志、告警和 GPU 检查；不教带电操作，电工作业须持证' },
  { id: 'F', name: 'AI 协同数据分析', desc: '表格清洗、SQL、指标、图表和统计，用 AI 分析并逐项核对' },
  { id: 'G', name: 'AI 协同 UI/UX', desc: '流程、线框、组件、无障碍和走查，用 AI 出稿再检查修改' },
]
export const REGIONS = [
  { id: 'mainland', name: '中国内地' },
  { id: 'hk', name: '中国香港' },
]

/** 本地存儲鍵名（未登錄時偏好只存本地）。 */
export const PREFS_KEY = 'pp_prefs'

/** 校驗並規範偏好：路線去重排序、至少 1 條；地區只能 mainland／hk。不合法返回 null。 */
export function normPrefs(p) {
  if (!p || !Array.isArray(p.routes)) return null
  const routes = [...new Set(p.routes)].filter((r) => ROUTES.some((x) => x.id === r)).sort()
  if (!routes.length || !['mainland', 'hk'].includes(p.region)) return null
  return { routes, region: p.region }
}

/** 讀本地偏好；沒有或損壞返回 null。 */
export function loadPrefs(storage) {
  try {
    const raw = storage.get(PREFS_KEY)
    return normPrefs(typeof raw === 'string' ? JSON.parse(raw) : raw)
  } catch {
    return null
  }
}

/** 保存本地偏好（先規範；不合法不保存，返回 null）。 */
export function savePrefs(storage, p) {
  const n = normPrefs(p)
  if (n) storage.set(PREFS_KEY, JSON.stringify(n))
  return n
}

/**
 * 登錄後合併偏好：服務端已有則以服務端為準（跨設備同步）；服務端沒有而本地有，則需要上傳本地。
 * 返回 { prefs, upload }。
 */
export function mergePrefs(local, server) {
  const s = normPrefs(server)
  if (s) return { prefs: s, upload: false }
  const l = normPrefs(local)
  return { prefs: l, upload: !!l }
}

/** 切換多選路線：至少保留 1 條。 */
export function toggleRoute(routes, id) {
  const has = routes.includes(id)
  if (has && routes.length === 1) return routes.slice()
  return has ? routes.filter((r) => r !== id) : [...routes, id].sort()
}

/** 狀態階梯的顏色級別（0 未開始 … 4 僱主確認）。 */
export const STAGE_ORDER = ['not_started', 'passed_1', 'platform_initial', 'platform_verified', 'employer_confirmed']
export function stageLevel(stage) {
  const i = STAGE_ORDER.indexOf(stage)
  return i < 0 ? 0 : i
}

/** 比例顯示：0.3241 → 32%；無值返回 ''。 */
export function pctText(v) {
  return v === null || v === undefined ? '' : `${Math.round(v * 100)}%`
}

/** 技能樹接口返回 → 頁面結構：每層的技能卡片（名稱、驗證說明、JD 份數文字、工具、狀態）。 */
export function treeView(d) {
  if (!d) return { tiers: [], stages: [], total: 0, loggedIn: false }
  const total = d.jd_total || 0
  const tiers = (d.tiers || []).map((t) => ({
    code: t.code,
    name: t.name,
    comingSoon: !!t.coming_soon,
    skills: (t.skills || []).map((s) => ({
      code: s.code,
      name: s.name,
      verify: s.verify,
      desktop: !!s.needs_desktop,
      tools: (s.tools || []).join('、'),
      stage: s.my ? s.my.stage : null,
      stageName: s.my ? s.my.stage_name : '',
      level: s.my ? stageLevel(s.my.stage) : 0,
    })),
  }))
  return { tiers, stages: d.stages || [], total, loggedIn: !!d.logged_in, regionName: d.region_name || '' }
}

/** 技能詳情的市場依據：每地一行（份數、比例）＋原句（譯文有才給）。 */
export function basisView(m) {
  if (!m) return { rows: [], quotes: [], more: 0, note: '' }
  const rows = (m.markets || []).map((x) => ({
    region: x.region,
    name: x.region_name,
    text: x.total ? `${x.hit} / ${x.total} 份（${pctText(x.share)}）` : '暂无样本',
    width: x.share ? Math.max(2, Math.round(x.share * 100)) : 0,
  }))
  const quotes = (m.quotes || []).map((q) => ({
    text: q.text,
    zh: q.text_zh || '',
    meta: [q.title, q.platform, q.date].filter(Boolean).join(' · '),
  }))
  return { rows, quotes, more: Math.max(0, (m.quotes_total || 0) - quotes.length), note: m.note || '' }
}

/** 狀態階梯顯示：每級是否已達到、是否當前；sources 文字。未登錄 my 為 null。 */
export function ladderView(stages, my) {
  const cur = my ? stageLevel(my.stage) : -1
  return (stages || []).map((s, i) => ({ ...s, reached: my ? i <= cur : false, current: i === cur }))
}

/** 各來源狀態文字（平台測試／同行評審／僱主確認）。 */
export function sourcesView(my) {
  if (!my) return []
  const src = my.sources || {}
  return [
    // M10-3a（2026-12-04）：無通過記錄不等於「未通過」（可能從未測過），統一顯示「暂无」
    { name: '平台测试', text: src.platform ? `已通过 ${src.platform} 题` : '暂无' },
    // M6-6：F-REV-7 停在平台初評且技能未開啟同行評審時標「待同行」
    { name: '同行评审', text: my.peer_pending ? '待评审' : src.peer == null ? '暂无' : String(src.peer) },
    { name: '雇主确认', text: src.employer == null ? '暂无' : String(src.employer) },
  ]
}
