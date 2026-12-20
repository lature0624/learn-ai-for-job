<!-- 每週挑戰頁（2026-12-07 M12-5（c））：每條技能路線一個週榜，不分國家；按本週努力線 XP 排名；
     本人本週 XP、挑戰進度、名次（參與人數 < 20 只顯示百分位段）、前 50 名、上週結果。暖色，不出現實力星級符號。參數 route 可選。 -->
<template>
  <view class="wrap">
    <view class="tabs">
      <text v-for="r in routes" :key="r.route" :class="['tab', { on: r.route === route }]" @click="pick(r.route)">{{ r.name }}</text>
    </view>
    <LoadFail v-if="err" :fail="err" :back="`/pages/me/weekly?route=${route}`" @retry="load" />
    <block v-else>
      <view class="card hero">
        <text class="title">{{ view.name }} · 本周挑战</text>
        <text class="small">{{ view.week }}</text>
        <view class="bar"><view :class="['bar-in', { done: view.ch.done }]" :style="{ width: view.ch.bar + '%' }"></view></view>
        <text :class="['h', { ok: view.ch.done }]">{{ view.ch.text }}</text>
        <text class="me-line">{{ view.me }}</text>
        <text v-if="view.totalText" class="small">{{ view.totalText }}</text>
        <text class="small" v-if="view.hiddenNote">{{ view.hiddenNote }}</text>
        <text v-if="view.last" class="small">{{ view.last }}</text>
      </view>
      <view class="card">
        <text class="desc" v-if="view.note">{{ view.note }}</text>
        <view v-for="r in view.rows" :key="r.rank" :class="['row', r.cls]">
          <text :class="['rk', r.medal]">{{ r.rank }}</text>
          <text class="nm">{{ r.name }}</text>
          <text class="sc">{{ r.xp }}</text>
        </view>
      </view>
    </block>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import LoadFail from '../../components/LoadFail.vue'
import { loadFail } from '../../utils/auth.js'
import { call } from '../../utils/session.js'
import { weeklyCard, weeklyBoardView } from '../../utils/weekly.js'

const routes = ref([])
const route = ref('')
const view = ref(weeklyBoardView(null))
const err = ref(null)

/** 讀路線清單（本人本週進度）與當前路線週榜。 */
async function load() {
  try {
    if (!routes.value.length) {
      routes.value = weeklyCard(await call('GET', 'me/weekly?script=hans')).routes
      if (!route.value && routes.value.length) route.value = routes.value[0].route
    }
    if (route.value) view.value = weeklyBoardView(await call('GET', `weekly/${encodeURIComponent(route.value)}?script=hans`))
    err.value = null
  } catch (e) {
    err.value = loadFail(e)
  }
}

/** 切換路線。 */
function pick(r) {
  route.value = r
  load()
}

onLoad((q) => { if (q && q.route) route.value = q.route })
onShow(load)
</script>

<style scoped>
.wrap { padding: 32rpx; display: flex; flex-direction: column; gap: 24rpx; }
.tabs { display: flex; gap: 16rpx; flex-wrap: wrap; }
.tab { font-size: 26rpx; padding: 10rpx 28rpx; border-radius: 28rpx; background: var(--gold-soft); color: var(--gold); }
.tab.on { background: var(--gold); color: var(--ink); }
.card { background: var(--panel); border-radius: 20rpx; padding: 32rpx; display: flex; flex-direction: column; }
.hero { background: var(--gold-soft); }
.title { font-size: 34rpx; font-weight: 600; color: var(--gold); }
.desc { font-size: 26rpx; color: var(--mut); }
.small { font-size: 24rpx; color: var(--mut); margin-top: 8rpx; }
.h { font-size: 28rpx; font-weight: 600; color: var(--text); margin-top: 12rpx; }
.h.ok { color: var(--ok); }
.me-line { font-size: 30rpx; font-weight: 600; color: var(--gold); margin-top: 16rpx; }
.bar { height: 20rpx; border-radius: 10rpx; background: var(--gold-soft); overflow: hidden; margin-top: 20rpx; }
.bar-in { height: 100%; background: #ff8a1f; border-radius: 10rpx; }
.bar-in.done { background: #2e9d55; }
.row { display: flex; align-items: center; gap: 20rpx; padding: 18rpx 0; border-bottom: 1rpx solid var(--line); }
.row.me { background: var(--gold-soft); border-radius: 12rpx; padding-left: 12rpx; }
.row.hidden .nm { color: var(--mut); }
.rk { width: 64rpx; text-align: center; font-weight: 600; color: var(--text); }
.rk.gold { color: var(--gold); } .rk.silver { color: var(--mut); } .rk.bronze { color: var(--gold); }
.nm { flex: 1; font-size: 26rpx; color: var(--text); }
.sc { font-size: 24rpx; color: var(--gold); }
</style>
