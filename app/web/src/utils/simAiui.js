// 用途：M17-11③ AI 頁面驗收純函數（G1-3，2026-12-20）：頁面狀態、設定名稱、按鈕文字、交卷提醒。對錯只由後端判（sim_aiui.py）。
import { changed } from './simUi.js'

export const VIEWS = { normal: '正常', long: '内容很长', empty: '没有内容', error: '加载失败' }
const CTL = { num: '数字', claim: '宣传语', wrap: '名称太长时', comp: '用哪种组件', radius: '按钮圆角', second: '第二个按钮', label: '按钮上的字', act: '点了以后', msg: '提示文字', go: '下面的按钮' }
const TXT = { wrap: { over: '不换行', cut: '末尾省略', wrap: '换行' }, comp: { radio: '单选', check: '复选', switch: '开关' }, second: { fill: '实心', line: '描边' }, act: { now: '马上生效', confirm: '先问一句', undo: '生效，10 秒内可撤销' } }

/** 設定的名稱；功能入口用功能名。 */
export const ctlName = (p, k) => (p.kind === 'menu' ? p.items[+k.slice(1)] : CTL[k])

/** 選項按鈕上的字。 */
export const optText = (k, v) => (typeof v === 'boolean' ? (v ? '放' : '不放') : TXT[k]?.[v] ?? String(v))

/** 某個狀態下看得到的元素序號；列表在正常和內容很長時都看得到。 */
export const shown = (parts, view) => parts.map((p, i) => i).filter((i) => parts[i].view === view || (view === 'normal' && parts[i].kind === 'list'))

/** 這道題要看的狀態。 */
export const viewsOf = (parts) => Object.keys(VIEWS).filter((v) => parts.some((p) => p.view === v))

/** 交卷前提醒：一處都沒改。 */
export const aiuiMissing = (ans, data) => (ans.parts.some((a, i) => changed(a, data.init.parts[i])) ? '' : '还没有改任何地方。')
