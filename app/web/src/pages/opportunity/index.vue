<!-- 目標頁（2026-12-19 M18 重做，原「機會」頁）：只做一件事——用薪水選定職業目標，再進闖關地圖。
     用戶要求：高薪要有吸引力；頁面不放樣本數、匯率等說明句（數據說明統一放「我的 → 数据说明」）。四個級別固定列出，標薪職缺不足的寫「暂无薪资」。
     數據：/api/opp/meta、goals（免登錄；goals 一次返回全部路線）。目標存本機 pp_goal；路線和地區寫入 pp_prefs，登錄後同步。 -->
<template>
  <view class="page g-wide">
    <view class="hero" :style="heroBg">
      <text class="h1">你想拿多少月薪？</text>
      <text v-if="meta && meta.sample" class="smp">示例数据，不是真实薪资</text>
      <scroll-view scroll-x class="chips">
        <view v-for="m in markets" :key="m.name" :class="['chip', { on: m.name === market }]" @click="setMarket(m.name)">{{ m.label }}</view>
      </scroll-view>
    </view>

    <view v-if="goal" class="mine" @click="goQuest">
      <image class="g-ic mi" :src="routeIcon(goal.route)" />
      <view class="mb"><text class="ms">我的目标</text><text class="mt">{{ goalText(goal) }}</text><text class="ms">{{ goalPlace(goal) }}</text></view>
      <text class="mgo">继续 ›</text>
    </view>

    <view v-if="error" class="box"><text>{{ error }}</text><text class="lk" @click="loadAll">重试</text></view>
    <view v-if="loading && !cards.length" class="box"><text>加载中…</text></view>

    <view v-for="c in cards" :key="c.route" :class="['job', { open: pick.route === c.route }]" @click="openCard(c)">
      <view class="jh">
        <image class="g-ic ji" :src="routeIcon(c.route)" />
        <view class="jb">
          <text class="jn">{{ c.name }}</text>
          <view class="pay"><text v-if="c.steps.length > 1" class="from">{{ c.from }} →</text><text class="top">{{ c.top }}</text></view>
        </view>
        <text v-if="c.boost" class="boost">{{ c.boost }}</text>
      </view>
      <template v-if="pick.route === c.route">
        <view class="stairs">
          <view v-for="s in c.rungs" :key="s.level" :class="['st', { on: pick.level === s.level, off: s.off }]" @click.stop="pickStep(c, s)">
            <text class="sv">{{ s.salary }}</text>
            <view class="col" :style="{ height: s.h + 'px' }"></view>
            <text class="sl">{{ s.level }}</text>
          </view>
        </view>
        <text v-if="stepOf(c)" class="who">{{ stepOf(c).title }}</text>
        <view class="g-btn" @click.stop="setGoal(c)">就定这个目标</view>
      </template>
    </view>
  </view>
</template>

<script setup>
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { call, session, store } from '../../utils/session.js'
import { DEFAULT_MARKET, ROUTES, marketChips, marketLabel, qs } from '../../utils/opp.js'
import { goalPlace, goalRegion, goalText, loadGoal, salaryCard, saveGoal, sortCards } from '../../utils/goal.js'
import { loadPrefs, savePrefs } from '../../utils/skills.js'
import { routeIcon } from '../../utils/icons.js'
import { loadSfx, playFx } from '../../utils/sfx.js'

const heroBg = 'background-image:linear-gradient(180deg, rgba(11,18,38,.35), rgba(11,18,38,.82) 70%, #0b1226),url(/static/icon/hero-peak.jpg)'
const market = ref(DEFAULT_MARKET)
const meta = ref(null)
const cards = ref([])
const goal = ref(null)
const pick = ref({ route: '', level: '' })
const loading = ref(false)
const error = ref('')
let seq = 0

/** 至少一條路線有數據的市場才列出。 */
const markets = computed(() => {
  const seen = {}
  for (const r of ROUTES) for (const m of marketChips(meta.value, r.id)) if (!m.dim) seen[m.name] = true
  return marketChips(meta.value, 'A').filter((m) => seen[m.name])
})

async function loadAll() {
  const my = ++seq
  loading.value = true
  error.value = ''
  try {
    const [m, d] = await Promise.all([meta.value || call('GET', 'opp/meta'), call('GET', `opp/goals?${qs({ market: market.value })}`)])
    meta.value = m
    const list = ROUTES.map(({ id }) => d.routes[id] && salaryCard(id, d.routes[id].ladder, d.routes[id].premium))
    if (my !== seq) return // 途中換了市場：丟棄舊結果
    cards.value = sortCards(list)
    if (!cards.value.length) error.value = `${marketLabel(market.value)}暂时没有可选目标`
    const g = goal.value
    const c = (g && g.market === market.value && cards.value.find((x) => x.route === g.route)) || cards.value[0]
    if (c) openCard(c, g && g.route === c.route ? g.level : '', true)
  } catch (e) {
    if (my === seq) error.value = e.message
  } finally {
    if (my === seq) loading.value = false
  }
}

function setMarket(name) {
  if (name === market.value) return
  market.value = name
  cards.value = []
  loadAll()
}

/** 展開一張卡；默認選「资深」（新手也夠得著），沒有時選最高一級。 */
function openCard(c, level = '', quiet = false) {
  if (pick.value.route === c.route && !quiet) return
  const s = c.rungs.find((x) => x.level === level && !x.off) || c.steps.find((x) => x.level === '资深') || c.steps[c.steps.length - 1]
  pick.value = { route: c.route, level: s.level }
  if (!quiet) playFx('tap', loadSfx(store))
}
function pickStep(c, s) {
  if (s.off) return
  pick.value = { route: c.route, level: s.level }
  playFx('tap', loadSfx(store))
}
const stepOf = (c) => c.rungs.find((s) => s.level === pick.value.level)

/** 定目標：寫本機目標；該路線排到偏好首位的做法由闖關頁處理（讀 pp_goal）；已登錄時同步偏好。 */
async function setGoal(c) {
  const s = stepOf(c)
  if (!s) return
  goal.value = saveGoal(store, { route: c.route, level: s.level, market: market.value, salary: s.num, title: s.title })
  const old = loadPrefs(store)
  const p = savePrefs(store, { routes: [...((old && old.routes) || []), c.route], region: goalRegion(market.value) })
  playFx('win', loadSfx(store))
  if (session()) { try { await call('PUT', 'me/prefs', p) } catch (e) { /* 離線：本機已保存 */ } }
  goQuest()
}
function goQuest() { uni.switchTab({ url: '/pages/skills/index' }) }

onShow(() => {
  goal.value = loadGoal(store)
  if (!cards.value.length) {
    if (goal.value) market.value = goal.value.market
    loadAll()
  }
})
</script>

<style scoped>
.page { min-height: 100vh; background: var(--bg); color: var(--text); padding-bottom: 32px; }
.hero { padding: 150px 16px 8px; background-size: cover; background-position: center top; }
.smp { display: inline-block; margin-top: 8px; padding: 2px 10px; border-radius: 10px; background: var(--panel); color: var(--mut); font-size: 13px; }
.h1 { display: block; font-size: 28px; font-weight: 900; line-height: 1.25; }
.chips { white-space: nowrap; margin-top: 14px; }
.chip { display: inline-flex; align-items: center; min-height: 40px; padding: 0 14px; margin-right: 8px; border-radius: 20px; background: rgba(23, 32, 58, .9); border: 1px solid var(--line); font-size: 14px; }
.chip.on { background: var(--gold); border-color: var(--gold); color: var(--ink); font-weight: 700; }
.box { margin: 14px 16px 0; padding: 16px; border-radius: 16px; background: var(--panel); display: flex; justify-content: space-between; } .lk { color: var(--link); }
.mine { margin: 10px 16px 0; padding: 12px 14px; border-radius: 18px; border: 2px solid var(--gold); background: var(--gold-soft); display: flex; align-items: center; gap: 12px; }
.mi { width: 52px; height: 52px; } .mb { flex: 1; min-width: 0; display: flex; flex-direction: column; } .ms { font-size: 13px; color: #e4d5b0; } .mt { font-size: 20px; font-weight: 900; color: var(--gold); } .mgo { font-size: 15px; font-weight: 700; color: var(--gold); white-space: nowrap; }
.job { margin: 12px 16px 0; padding: 14px; border-radius: 20px; background: var(--panel); border: 2px solid var(--line); display: flex; flex-direction: column; gap: 14px; }
.job.open { border-color: var(--gold); }
.jh { display: flex; align-items: center; gap: 12px; } .ji { width: 60px; height: 60px; } .jb { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.jn { font-size: 15px; font-weight: 600; } .pay { display: flex; align-items: baseline; flex-wrap: wrap; gap: 6px; } .from { font-size: 13px; color: var(--mut); } .top { font-size: 25px; font-weight: 900; color: var(--gold); font-variant-numeric: tabular-nums; line-height: 1.15; }
.boost { align-self: flex-start; font-size: 12px; font-weight: 700; padding: 4px 8px; border-radius: 10px; background: var(--ok-soft); color: var(--ok); white-space: nowrap; }
.stairs { display: flex; align-items: flex-end; gap: 8px; } .st { flex: 1; min-width: 0; display: flex; flex-direction: column; align-items: center; gap: 6px; }
.col { width: 100%; border-radius: 10px 10px 4px 4px; background: var(--tint); } .st.on .col { background: linear-gradient(180deg, #ffe39a, #f3a93c); }
.sv { font-size: 13px; font-weight: 700; color: var(--mut); font-variant-numeric: tabular-nums; } .sl { font-size: 13px; color: var(--mut); } .st.on .sv, .st.on .sl { color: var(--gold); }
.st.off .col { background: none; border: 1px dashed var(--line); box-sizing: border-box; } .st.off .sv { font-size: 12px; font-weight: 400; }
.who { text-align: center; font-size: 15px; font-weight: 700; }
</style>
