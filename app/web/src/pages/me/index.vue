<!-- 我的頁（2026-12-19 M18-4 重做）：角色卡（稱號、等級、連續天數、勳章）＋目標進度＋唯一主按鈕「继续闯关」；次要入口是圖標格（utils/hero.js MENU），
     學習小組和一對一幫扶移到「伙伴」頁。音效設置（M12-1）、退出、注銷（M10-1）在最下面。
     數據：auth/me、me/effort、me/honors、me/badges、me/journey；某個接口失敗時該塊不顯示。 -->
<template>
  <view class="page g-wide">
    <view v-if="!user" class="hero out">
      <image class="g-ic face" :src="uiIcon('hero')" />
      <text class="nm">你的角色还没创建</text>
      <view class="g-btn w" @click="goLogin">手机号登录</view>
    </view>

    <template v-else>
      <view class="hero">
        <view class="top" @click="go('/pages/me/effort')">
          <view class="fw"><image class="g-ic face" :src="uiIcon('hero')" /><text v-if="hero.level" class="lv">{{ hero.level.title }}</text></view>
          <view class="hb">
            <text class="nm">{{ hero.name }}</text>
            <text v-if="hero.sub" class="sub">{{ hero.sub }}</text>
            <text v-for="(x, i) in badges" :key="'bg' + i" class="sub id">{{ x }}</text>
            <template v-if="hero.level"><view class="bar"><view class="fill xp" :style="{ width: hero.level.bar + '%' }"></view></view><text class="sub">{{ hero.level.text }}</text></template>
          </view>
        </view>
        <view class="nums">
          <view v-if="hero.streak" class="num" @click="go('/pages/me/effort')"><image :class="['g-ic', 'ni', { off: !hero.streak.lit }]" :src="uiIcon('flame')" /><text class="n">{{ hero.streak.days }}</text><text class="sub">连续天数</text></view>
          <view v-if="hero.today" class="num" @click="go('/pages/me/effort')"><image class="g-ic ni" :src="uiIcon('train')" /><text class="n">{{ hero.today.ring }}%</text><text class="sub">今日目标</text></view>
          <view v-if="hero.medals !== null" class="num" @click="go('/pages/me/honors')"><image class="g-ic ni" :src="uiIcon('trophy')" /><text class="n">{{ hero.medals }}</text><text class="sub">勋章</text></view>
        </view>
        <view v-if="shelf.length" class="shelf">
          <view v-for="b in shelf" :key="b.code" class="md" @click="go('/pages/me/honors')"><image :class="['g-ic', 'mi', 'c-' + b.color]" :src="skillIcon(b.code)" /><text class="mn">{{ b.name }}</text></view>
        </view>
      </view>
    </template>

    <view v-if="route" class="goal">
      <view class="gr">
        <image class="g-ic gi" :src="routeIcon(route)" />
        <view class="gb"><text class="gt">{{ goal ? goalText(goal) : routeName }}</text><text class="sub">{{ goal ? goalPlace(goal) : regionName }}</text></view>
        <text v-if="quest" class="gp">{{ quest.pct }}%</text>
      </view>
      <view v-if="quest" class="bar"><view class="fill" :style="{ width: quest.pct + '%' }"></view></view>
      <text v-if="quest && quest.next" class="nx">下一关：{{ quest.next }}</text>
      <view v-if="user" class="g-btn" @click="goQuest">{{ quest ? quest.label : '继续闯关' }}</view>
    </view>
    <view v-else-if="user" class="goal"><view class="g-btn" @click="goGoal">选我的目标</view></view>

    <view class="ai" @click="go('/pages/mcp/index')"><image class="g-ic ci" :src="uiIcon('train')" /><view class="ab"><text class="at">接入我的大模型（MCP）</text><text class="as">{{ linked ? `已连接 ${linked} 个 AI 工具` : '用你自己的 AI 领题、交成果' }}</text></view><text class="ago">›</text></view>
    <view v-if="user" class="ai edu" @click="go('/pages/profile/index')"><image class="g-ic ci" :src="uiIcon('learn')" /><text class="at">个人资料</text><text class="ago">›</text></view>
    <view v-if="user" class="ai" @click="go('/pages/profile/index?only=portfolio')"><image class="g-ic ci" :src="uiIcon('trophy')" /><text class="at">我的作品</text><text class="ago">›</text></view>

    <view v-if="user" class="grid">
      <view v-for="m in MENU" :key="m.url" class="cell" @click="go(m.url)"><image class="g-ic ci" :src="uiIcon(m.icon)" /><text class="cn">{{ m.name }}</text></view>
    </view>

    <view class="set">
      <text class="sn">音效</text>
      <view class="seg"><view v-for="o in SFX_OPTIONS" :key="o.id" :class="['seg-btn', { on: sfx === o.id }]" @click="setSfx(o.id)">{{ o.name }}</view></view>
    </view>
    <view v-if="user" class="foot"><text class="fl" @click="logout">退出登录</text><text class="fl" @click="go('/pages/me/delete')">注销账号</text></view>
    <view v-else class="foot"><text class="fl" @click="go('/pages/me/data')">数据说明</text></view>
  </view>
</template>

<script setup>
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { call, forget, session, store } from '../../utils/session.js'
import { badgeLines } from '../../utils/card.js'
import { MENU, heroView, medalShelf, questLine } from '../../utils/hero.js'
import { goalPlace, goalText, loadGoal } from '../../utils/goal.js'
import { routeIcon, skillIcon, uiIcon } from '../../utils/icons.js'
import { REGIONS, ROUTES, loadPrefs, savePrefs } from '../../utils/skills.js'
import { SFX_OPTIONS, loadSfx, playChime, saveSfx, unlockAudio } from '../../utils/sfx.js'

const sfx = ref(loadSfx(store))
const user = ref(null)
const badges = ref([]) // M8-10 身份展示：評審員、幫扶成功、已驗證工作身份
const effort = ref(null)
const honors = ref(null)
const journey = ref(null)
const linked = ref(0) // 已連接的 AI 工具數（MCP）
const goal = ref(null)
const route = ref('')
const region = ref('mainland')
let seq = 0

const hero = computed(() => heroView(user.value, effort.value, honors.value))
const shelf = computed(() => medalShelf(honors.value))
const quest = computed(() => questLine(journey.value))
const routeName = computed(() => (ROUTES.find((r) => r.id === route.value) || {}).name || '')
const regionName = computed(() => (REGIONS.find((r) => r.id === region.value) || {}).name || '')

/** 改音效設置；選「开」時試播一次。 */
function setSfx(v) {
  sfx.value = saveSfx(store, v)
  if (v === 'on') { unlockAudio(); playChime(2) }
}

/** 目標和路線：先用本機；換了設備（本機沒有）時取服務端偏好。 */
function readGoal(p) {
  const g = loadGoal(store)
  goal.value = g
  route.value = g ? g.route : p ? p.routes[0] : ''
  region.value = p ? p.region : 'mainland'
}

const get = (path) => call('GET', path).catch(() => null)

/** 每次進入刷新登錄態；有 token 時向後端確認仍有效。 */
onShow(async () => {
  const my = ++seq
  const s = session()
  if (!s) clear()
  else user.value = s.user
  let p = loadPrefs(store)
  readGoal(p)
  if (!s) return
  try {
    const me = (await call('GET', 'auth/me')).user
    if (my !== seq) return
    user.value = me
  } catch (e) {
    if (!session()) clear() // 401 已清除
    return
  }
  if (!p) {
    const r = await get('me/prefs')
    if (my !== seq) return
    p = r && r.prefs ? savePrefs(store, r.prefs) : null
    readGoal(p)
  }
  const [b, h, e, j, m] = await Promise.all([get('me/badges?script=hans'), get('me/honors?script=hans'), get('me/effort?script=hans'),
    route.value ? get(`me/journey?route=${route.value}&region=${region.value}&script=hans`) : null, get('mcp/grants')])
  if (my !== seq) return // 等待途中已退出或重新進入
  badges.value = badgeLines(b)
  honors.value = h
  effort.value = e
  journey.value = j
  linked.value = ((m && m.grants) || []).length
})

function clear() {
  user.value = null
  badges.value = []
  effort.value = honors.value = journey.value = null
  linked.value = 0
}
function go(url) { uni.navigateTo({ url }) }
function goQuest() { uni.switchTab({ url: '/pages/skills/index' }) }
function goGoal() { uni.switchTab({ url: '/pages/opportunity/index' }) }
function goLogin() { go('/pages/login/index?redirect=' + encodeURIComponent('/pages/me/index')) }

/** 退出：通知後端撤銷會話，本地清除。 */
async function logout() {
  seq++
  try { await call('POST', 'auth/logout') } catch (e) { /* 會話已失效也照樣清除 */ }
  forget()
  clear()
}
</script>

<style scoped>
.ai { margin: 12px 16px 0; min-height: 60px; padding: 6px 14px; display: flex; align-items: center; gap: 12px; border-radius: 18px; border: 2px solid var(--gold); background: var(--gold-soft); } .at { flex: 1; font-size: 17px; font-weight: 800; color: var(--gold); } .ago { font-size: 22px; color: var(--gold); } .ab { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; } .as { font-size: 13px; color: var(--mut); }
.page { min-height: 100vh; background: radial-gradient(circle at 50% 0, #24356b, #0b1226 520px); color: var(--text); padding: 1px 0 32px; box-sizing: border-box; }
.hero, .goal, .set { margin: 14px 16px 0; padding: 16px; border-radius: 20px; background: var(--panel); border: 1px solid var(--line); display: flex; flex-direction: column; gap: 14px; }
.hero { border-color: var(--gold-edge); } .out { align-items: center; padding: 32px 16px; } .w { width: 240px; max-width: 100%; }
.top { display: flex; align-items: center; gap: 16px; } .fw { position: relative; flex-shrink: 0; } .face { width: 92px; height: 92px; }
.lv { position: absolute; left: 50%; bottom: -6px; transform: translateX(-50%); padding: 2px 12px; border-radius: 12px; background: var(--gold); color: var(--ink); font-size: 14px; font-weight: 900; white-space: nowrap; }
.hb, .gb { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; } .nm { font-size: 22px; font-weight: 900; line-height: 1.3; } .sub { font-size: 13px; color: var(--mut); line-height: 1.4; } .id { color: var(--link); }
.bar { height: 12px; border-radius: 6px; background: rgba(0, 0, 0, .35); overflow: hidden; } .fill { height: 100%; border-radius: 6px; background: linear-gradient(90deg, #3ccf6e, #ffd166); } .xp { background: #ff8a1f; }
.nums { display: flex; gap: 8px; } .num { flex: 1; min-width: 0; padding: 10px 4px; border-radius: 14px; background: var(--sunk); display: flex; flex-direction: column; align-items: center; gap: 2px; } .ni { width: 40px; height: 40px; } .ni.off { filter: grayscale(1); opacity: .5; } .n { font-size: 20px; font-weight: 900; }
.shelf { display: flex; gap: 8px; } .md { width: 25%; min-width: 0; display: flex; flex-direction: column; align-items: center; gap: 6px; } .mi { width: 54px; height: 54px; box-shadow: 0 0 0 3px #3ccf6e; } .mi.c-blue { box-shadow: 0 0 0 3px #3d8bff; } .mi.c-purple { box-shadow: 0 0 0 3px #a95cff; } .mn { font-size: 12px; text-align: center; line-height: 1.35; }
.gr { display: flex; align-items: center; gap: 12px; } .gi { width: 56px; height: 56px; } .gt { font-size: 22px; font-weight: 900; color: var(--gold); line-height: 1.2; } .gp { font-size: 20px; font-weight: 900; } .nx { font-size: 15px; font-weight: 700; }
.ai.edu { background: var(--panel); border: 1px solid var(--line); } .ai.edu .at, .ai.edu .ago { color: var(--text); }
.grid { margin: 14px 16px 0; display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; } .cell { min-height: 96px; padding: 10px 4px; border-radius: 16px; background: var(--panel); border: 1px solid var(--line); display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px; box-sizing: border-box; } .cell:active { transform: translateY(2px); } .ci { width: 52px; height: 52px; } .cn { font-size: 14px; font-weight: 700; }
.set { flex-direction: row; align-items: center; } .sn { font-size: 15px; font-weight: 700; } .seg { flex: 1; display: grid; grid-template-columns: repeat(3, 1fr); gap: 4px; padding: 4px; background: var(--sunk); border-radius: 12px; } .seg-btn { min-height: 40px; display: flex; align-items: center; justify-content: center; border-radius: 9px; font-size: 13px; color: var(--mut); } .seg-btn.on { background: var(--tint); color: var(--text); font-weight: 700; }
.foot { margin: 10px 16px 0; display: flex; justify-content: center; gap: 32px; } .fl { min-height: 44px; line-height: 44px; font-size: 14px; color: var(--mut); }
</style>
