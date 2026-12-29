<!-- 闖關頁（2026-12-19 M18 重做，原「技能」頁）：目標薪水＋章節地圖＋唯一的「下一關」按鈕。沒有目標時引導去目標頁。
     關卡狀態見 utils/goal.js questMap；登錄後的下一關取 /api/me/journey。點亮動畫和音效沿用 M12-1。 -->
<template>
  <view class="page g-wide">
    <view v-if="!route" class="empty">
      <image class="g-ic big" :src="uiIcon('peak')" />
      <text class="h1">先选一座山</text>
      <view class="g-btn w" @click="goGoal">选我的目标</view>
    </view>

    <template v-else>
      <view class="goal" @click="goGoal">
        <image class="g-ic gi" :src="routeIcon(route)" />
        <view class="gb">
          <text class="gt">{{ goal ? goalText(goal) : routeName }}</text>
          <text class="gs">{{ goal ? goalPlace(goal) : regionName }}</text>
          <view class="bar"><view class="fill" :style="{ width: pct + '%' }"></view></view>
        </view>
        <text class="gp">{{ pct }}%</text>
      </view>
      <scroll-view v-if="shownRoutes.length > 1" scroll-x class="rts">
        <view v-for="r in shownRoutes" :key="r.id" :class="['rt', { on: r.id === route }]" @click="setRoute(r.id)">{{ r.name }}</view>
      </scroll-view>

      <view class="quick">
        <view class="qk" @click="goDaily"><image class="g-ic qi" :src="uiIcon('flame')" /><text>今日挑战</text></view>
        <view class="qk" @click="goArena"><image class="g-ic qi" :src="uiIcon('train')" /><text>训练场</text></view>
        <view class="qk" @click="goFrontier"><image class="g-ic qi" :src="uiIcon('peak')" /><text>前沿</text></view>
        <view class="qk" @click="goAi"><image class="g-ic qi" :src="uiIcon('hero')" /><text>接入我的 AI</text></view>
      </view>

      <view v-if="error" class="box"><text>{{ error }}</text><text class="lk" @click="loadTree">重试</text></view>
      <view v-if="loading && !map.total" class="box"><text>加载中…</text></view>

      <view v-for="c in map.chapters" :key="c.code" class="chap">
        <view class="ch"><text class="cn">{{ c.title }} · {{ c.name }}</text><text class="cc">{{ c.done }} / {{ c.total }}</text></view>
        <view v-for="n in c.nodes" :key="n.code" :id="'sk-' + n.code" :class="['node', 's-' + n.state, { flash: flashing.includes(n.code) }]" :style="{ transform: `translateX(${n.shift * 58}px)` }" @click="tapNode(n)">
          <view v-if="n.state === 'now'" class="tip">{{ started ? '继续' : '开始' }}</view>
          <view class="disc"><image class="g-ic ni" :src="skillIcon(n.code)" /><image v-if="n.state === 'lock'" class="g-ic lockp" :src="uiIcon('lock')" /></view>
          <view v-if="n.stars" class="stars"><text v-for="i in 3" :key="i" :class="['star', { on: i <= n.stars }]">★</text></view>
          <text class="nn">{{ n.name }}</text>
        </view>
      </view>

      <view v-if="map.total" class="end">
        <image class="g-ic big" :src="uiIcon('trophy')" />
        <text class="et">{{ goal ? goalText(goal) : '通关' }}</text>
      </view>

      <view v-if="map.nowNode" class="dock"><view class="g-btn" @click="openSkill(map.nowNode.code)">第 {{ map.nowNode.no }} 关：{{ map.nowNode.name }}</view></view>

      <view v-if="celebrate" class="celebrate" @click="skipCelebrate">
        <view :class="['burst', 'r-' + celebrate.rarity]"><view class="core"></view></view>
        <text class="cel-title">{{ celebrate.title }}</text>
        <text class="cel-sub">{{ celebrate.sub }}</text>
      </view>
    </template>
  </view>
</template>

<script setup>
import { computed, ref } from 'vue'
import { onHide, onShow } from '@dcloudio/uni-app'
import { call, session, store } from '../../utils/session.js'
import { REGIONS, ROUTES, loadPrefs, mergePrefs, savePrefs, treeView } from '../../utils/skills.js'
import { celebrateText, loadSeen, newlyLit, prereqMap, saveSeen, starMap } from '../../utils/starmap.js'
import { goalPlace, goalText, loadGoal, questMap } from '../../utils/goal.js'
import { routeIcon, skillIcon, uiIcon } from '../../utils/icons.js'
import { arenaUrl } from '../../utils/sim.js'
import { browserEnv, loadSfx, playChime, playFx, shouldAnimate, shouldPlaySound, unlockAudio } from '../../utils/sfx.js'

const CELEBRATE_MS = 1000 // 點亮光效總時長上限（毫秒）
const prefs = ref(null)
const savedGoal = ref(null)
const route = ref('')
const raw = ref(null)
const jn = ref(null) // 登錄後的路徑進度
const loading = ref(false)
const error = ref('')
const celebrate = ref(null)
const flashing = ref([])
let celTimer = null
let seq = 0

const tree = computed(() => treeView(raw.value))
const map = computed(() => questMap(tree.value, prereqMap(raw.value), jn.value && jn.value.next ? jn.value.next.code : ''))
const pct = computed(() => (jn.value ? jn.value.progress.pct : map.value.pct))
const started = computed(() => !!jn.value && jn.value.progress.done > 0)
const goal = computed(() => (savedGoal.value && savedGoal.value.route === route.value ? savedGoal.value : null))
const shownRoutes = computed(() => ROUTES.filter((r) => prefs.value && prefs.value.routes.includes(r.id)))
const routeName = computed(() => (ROUTES.find((r) => r.id === route.value) || {}).name || '')
const regionName = computed(() => (REGIONS.find((g) => g.id === (prefs.value && prefs.value.region)) || {}).name || '')

function setRoute(id) {
  if (id === route.value) return
  route.value = id
  raw.value = null
  jn.value = null
  loadTree()
}

async function loadTree() {
  if (!route.value) return
  const my = ++seq
  const q = `route=${route.value}&region=${prefs.value.region}&script=hans`
  loading.value = true
  error.value = ''
  try {
    const [t, j] = await Promise.all([call('GET', `skills/tree?${q}`), session() ? call('GET', `me/journey?${q}`).catch(() => null) : null])
    if (my !== seq) return
    raw.value = t
    jn.value = j
    checkLit()
  } catch (e) {
    if (my === seq) error.value = e.message
  } finally {
    if (my === seq) loading.value = false
  }
}

/** M12-1：與本地記錄比較，新點亮的關卡播放光效和音效（首次只記錄；未登錄不記錄）。 */
function checkLit() {
  if (!tree.value.loggedIn) return
  const nodes = starMap(tree.value, prereqMap(raw.value)).nodes
  const lit = newlyLit(loadSeen(store, route.value), nodes)
  saveSeen(store, route.value, nodes)
  if (!lit.length) return
  const env = browserEnv()
  if (shouldPlaySound(loadSfx(store), env)) playChime(lit[0].level)
  if (!shouldAnimate(env)) return
  flashing.value = lit.map((x) => x.code)
  celebrate.value = celebrateText(lit)
  clearTimeout(celTimer)
  celTimer = setTimeout(skipCelebrate, CELEBRATE_MS)
}
function skipCelebrate() {
  clearTimeout(celTimer)
  celebrate.value = null
  flashing.value = []
}
onHide(skipCelebrate)

/** 未解鎖的關卡也能打開（前置只是建議，不攔截），先提示建議順序。 */
function tapNode(n) {
  unlockAudio()
  playFx('tap', loadSfx(store))
  if (n.state !== 'lock') return openSkill(n.code)
  const all = map.value.chapters.flatMap((c) => c.nodes)
  const need = n.needs.map((c) => (all.find((x) => x.code === c) || {}).name).filter(Boolean).join('、')
  uni.showModal({ title: n.name, content: `先过「${need}」会更顺`, confirmText: '先看看', cancelText: '按顺序来', success: (r) => { if (r.confirm) openSkill(n.code) } })
}
function openSkill(code) { uni.navigateTo({ url: `/pages/skills/detail?code=${encodeURIComponent(code)}&region=${prefs.value.region}` }) }
function goGoal() { uni.switchTab({ url: '/pages/opportunity/index' }) }
function goFrontier() { uni.navigateTo({ url: '/pages/opportunity/frontier' }) }
function goAi() { uni.navigateTo({ url: '/pages/mcp/index' }) }
function goArena() { uni.navigateTo({ url: arenaUrl() }) }
function goDaily() { uni.navigateTo({ url: arenaUrl('daily') }) }

/** 每次顯示：讀本機目標和偏好；已登錄時與服務端偏好合併。目標路線優先。 */
onShow(async () => {
  let p = loadPrefs(store)
  const g = loadGoal(store)
  if (session()) {
    try {
      const m = mergePrefs(p, (await call('GET', 'me/prefs')).prefs)
      if (m.prefs) {
        p = savePrefs(store, m.prefs)
        if (m.upload) await call('PUT', 'me/prefs', p)
      }
    } catch (e) { /* 未能同步時用本機 */ }
  }
  if (g && (!p || !p.routes.includes(g.route))) p = savePrefs(store, { routes: [...((p && p.routes) || []), g.route], region: p ? p.region : 'mainland' })
  if (!p) return
  const changed = JSON.stringify(g) !== JSON.stringify(savedGoal.value)
  prefs.value = p
  savedGoal.value = g
  const next = !p.routes.includes(route.value) || (g && changed) ? (g ? g.route : p.routes[0]) : route.value
  if (next !== route.value) { // 換了路線先清掉舊地圖，否則接口慢時新目標下面還是上一條路線的關卡
    route.value = next
    raw.value = null
    jn.value = null
  }
  loadTree()
})
</script>

<style scoped>
.page { min-height: 100vh; background: radial-gradient(circle at 50% 0, #24356b, #0b1226 520px); color: var(--text); padding-bottom: 110px; overflow-x: hidden; box-sizing: border-box; }
.empty { min-height: 70vh; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 20px; } .h1 { font-size: 26px; font-weight: 900; } .big { width: 120px; height: 120px; } .w { width: 240px; }
.goal { margin: 0 16px; padding: 14px 0 10px; display: flex; align-items: center; gap: 12px; } .gi { width: 60px; height: 60px; } .gb { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
.gt { font-size: 24px; font-weight: 900; color: var(--gold); line-height: 1.2; } .gs { font-size: 13px; color: var(--mut); } .gp { font-size: 20px; font-weight: 900; }
.bar { height: 12px; border-radius: 6px; background: rgba(0, 0, 0, .35); overflow: hidden; } .fill { height: 100%; border-radius: 6px; background: linear-gradient(90deg, #3ccf6e, #ffd166); transition: width .8s ease-out; }
.rts { white-space: nowrap; margin: 4px 16px 0; width: auto; } .rt { display: inline-flex; align-items: center; min-height: 40px; padding: 0 14px; margin-right: 8px; border-radius: 20px; background: var(--panel); border: 1px solid var(--line); font-size: 13px; } .rt.on { border-color: var(--gold); color: var(--gold); font-weight: 700; }
.quick { margin: 8px 16px 0; display: flex; flex-wrap: wrap; gap: 10px; } .qk { flex: 1 1 40%; min-height: 56px; padding: 6px 12px; border-radius: 16px; background: var(--panel); border: 1px solid var(--line); display: flex; align-items: center; gap: 10px; font-size: 15px; font-weight: 700; box-sizing: border-box; } .qi { width: 42px; height: 42px; }
.box { margin: 14px 16px 0; padding: 16px; border-radius: 16px; background: var(--panel); display: flex; justify-content: space-between; } .lk { color: var(--link); }
.chap { display: flex; flex-direction: column; align-items: center; gap: 18px; padding-top: 18px; }
.ch { align-self: stretch; margin: 0 16px 6px; padding: 12px 16px; border-radius: 16px; background: var(--tint); display: flex; justify-content: space-between; align-items: center; } .cn { font-size: 16px; font-weight: 800; } .cc { font-size: 15px; font-weight: 800; color: var(--gold); }
.node { position: relative; width: 150px; display: flex; flex-direction: column; align-items: center; gap: 4px; }
.disc { position: relative; width: 84px; height: 84px; border-radius: 50%; background: #2a3a66; padding: 5px; box-sizing: border-box; box-shadow: 0 6px 0 #141d38; } .ni { width: 74px; height: 74px; }
.lockp { position: absolute; right: -6px; bottom: -4px; width: 32px; height: 32px; }
.s-lock .ni { filter: grayscale(1) brightness(.55); } .s-lock .nn { color: var(--mut); } .s-half .disc { background: #3d8bff; box-shadow: 0 6px 0 #1c4f9e; } .s-done .disc { background: #3ccf6e; box-shadow: 0 6px 0 #1d7a40; }
.s-now .disc { background: var(--gold); box-shadow: 0 6px 0 var(--gold-edge), 0 0 0 8px rgba(255, 209, 102, .22); animation: pulse 1.8s ease-in-out infinite; }
@keyframes pulse { 50% { box-shadow: 0 6px 0 var(--gold-edge), 0 0 0 14px rgba(255, 209, 102, .1); } }
.tip { margin-bottom: 6px; padding: 5px 14px; border-radius: 12px; background: #fff; color: var(--ink); font-size: 14px; font-weight: 800; }
.stars { margin-top: 6px; display: flex; gap: 2px; } .star { font-size: 14px; color: #3a4768; } .star.on { color: var(--gold); } .nn { margin-top: 6px; font-size: 14px; font-weight: 600; text-align: center; line-height: 1.35; } .s-now .nn { color: var(--gold); font-weight: 800; }
.flash .disc { animation: pop .9s ease-out 1; } @keyframes pop { 0% { transform: scale(.5); } 45% { transform: scale(1.25); } 100% { transform: scale(1); } }
.end { padding: 30px 0 10px; display: flex; flex-direction: column; align-items: center; gap: 8px; } .et { font-size: 24px; font-weight: 900; color: var(--gold); }
.dock { position: fixed; left: 0; right: 0; bottom: var(--window-bottom, 60px); padding: 10px 16px 14px; background: linear-gradient(180deg, rgba(11, 18, 38, 0), #0b1226 38%); z-index: 20; box-sizing: border-box; }
.celebrate { position: fixed; left: 0; right: 0; top: 0; bottom: 0; z-index: 99; max-width: none !important; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; background: rgba(10, 14, 26, .7); }
.burst { width: 96px; height: 96px; border-radius: 50%; display: flex; align-items: center; justify-content: center; animation: pop .9s ease-out 1; } .core { width: 28px; height: 28px; border-radius: 50%; background: #fff; }
.burst.r-white { box-shadow: 0 0 40px 18px rgba(255, 248, 220, .8); } .burst.r-green { box-shadow: 0 0 40px 18px rgba(60, 207, 110, .8); } .burst.r-blue { box-shadow: 0 0 40px 18px rgba(61, 139, 255, .8); } .burst.r-purple { box-shadow: 0 0 44px 20px rgba(169, 92, 255, .85); }
.cel-title { font-size: 20px; font-weight: 800; } .cel-sub { font-size: 14px; color: #dfe6f5; }
@media (prefers-reduced-motion: reduce) { .s-now .disc, .flash .disc, .burst { animation: none; } .fill { transition: none; } }
</style>
