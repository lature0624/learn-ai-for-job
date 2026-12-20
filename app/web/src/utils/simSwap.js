// 用途：M17-8 機房換件模擬器純函數（E0-1，2026-12-14）：遠程管理頁的摘要、可用備件、指示燈說法、交卷提醒。現場狀態由服務端重演，這裡不重複實現。

export const LAMP = { green: '绿灯', red: '红灯', blink: '黄灯闪', off: '不亮', gone: '空' }
export const KINDS = { disk: '硬盘', psu: '电源模块', dimm: '内存' }
/** 槽位代碼 → 部件種類。 */
export const kindOf = (slot) => ({ d: 'disk', p: 'psu' }[slot[0]] || 'dimm')
/** 槽位的說法。 */
export const slotName = (s) => ({ disk: `硬盘 ${s.slice(1)}`, psu: `电源 ${s.slice(1)}`, dimm: `内存 ${s}` }[kindOf(s)])

/** 遠程管理頁裡不正常的部件。 */
export const issues = (page) => page.rows.filter((r) => r.st !== 'ok')
/** 這台機器三種部件的原件規格。 */
export const specs = (page) => Object.keys(KINDS).map((k) => `${KINDS[k]}：${page.rows.find((r) => kindOf(r.slot) === k).spec}`)

/** 手邊可以裝進這個槽的部件：還在架上的同類備件，加上拆下來放在桌上的同類部件。 */
export function handy(data, now, slot) {
  const k = kindOf(slot)
  return [...data.shelf.filter((x) => x.k === k && !now.used.includes(x.id)).map((x) => ({ id: x.id, text: x.text })), ...now.table.filter((x) => x.k === k).map((x) => ({ id: x.id, text: x.name }))]
}

/** 工單處理到哪一步（只看做過的操作，不判對錯）。 */
export function orderNote(o, now) {
  if (now.stops[o.id]) return '已停下上报'
  const m = now.ms.find((x) => x.sn === o.sn)
  return m ? `已找到，在 ${m.u}U` : '还没核对机器'
}

/** 還沒收尾的事：機器沒恢復原樣、舊件沒登記；沒有返回空。 */
export function leftover(now) {
  const open = now.ms.filter((m) => !m.on || m.lid || !m.cords.p1 || !m.cords.p2).map((m) => `${m.u}U`)
  const old = now.table.filter((x) => !x.to).length
  return (open.length ? `${open.join('、')} 还没恢复原样。` : '') + (old ? `还有 ${old} 个旧件没登记去处。` : '')
}

/** 交卷前提醒：一步都沒做。 */
export const swapMissing = (ans) => (ans.steps.length ? '' : '还没有动手处理工单。')
