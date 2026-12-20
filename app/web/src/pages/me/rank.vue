<!-- 全站總榜頁（2026-12-07 M12-4）：每條技能路線一個總榜，不分國家；本人名次／總人數與前 X%（人數 < 20 只顯示百分位段）；
     前 50 名（匿名編號＋路線星級，隱藏者只顯示「已隐藏」）；可隱藏自己的名次（仍計入總人數）。參數 route 可選。 -->
<template>
  <view class="wrap">
    <view class="tabs">
      <text v-for="r in routes" :key="r.route" :class="['tab', { on: r.route === route }]" @click="pick(r.route)">{{ r.route_name }}</text>
    </view>
    <LoadFail v-if="err" :fail="err" :back="`/pages/me/rank?route=${route}`" @retry="load" />
    <block v-else>
      <view class="card">
        <text class="title">{{ view.name }} · 全站总榜</text>
        <text v-if="view.totalText" class="desc">{{ view.totalText }}</text>
        <text class="me-line">{{ view.me }}</text>
        <text class="desc">我的实力分：{{ view.score }}</text>
        <view class="switch-row">
          <text class="desc">隐藏我的名次</text>
          <switch :checked="view.hidden" @change="toggle" />
        </view>
        <text class="small" v-if="view.hiddenNote">{{ view.hiddenNote }}</text>
      </view>
      <view class="card">
        <text class="desc" v-if="view.note">{{ view.note }}</text>
        <view v-for="r in view.rows" :key="r.rank" :class="['row', r.cls]">
          <text :class="['rk', r.medal]">{{ r.rank }}</text>
          <view class="who"><text class="nm">{{ r.name }}</text><text class="sub" v-if="r.sub">{{ r.sub }}</text></view>
          <text class="sc">{{ r.score }}</text>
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
import { boardView, hiddenToast } from '../../utils/rank.js'

const routes = ref([])
const route = ref('')
const view = ref(boardView(null))
const err = ref(null)

/** 讀路線清單（來自本人名次摘要）與當前路線的總榜。 */
async function load() {
  try {
    if (!routes.value.length) {
      const s = await call('GET', 'me/ranks?script=hans')
      routes.value = s.routes || []
      if (!route.value && routes.value.length) route.value = routes.value[0].route
    }
    if (route.value) view.value = boardView(await call('GET', `leaderboard/${encodeURIComponent(route.value)}?script=hans`))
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

/** 隱藏／公開本人名次。 */
async function toggle(e) {
  const hidden = !!e.detail.value
  try {
    await call('PUT', 'me/rank-hidden?script=hans', { hidden })
    uni.showToast({ title: hiddenToast(hidden), icon: 'none' })
    await load()
  } catch (x) {
    uni.showToast({ title: '操作失败', icon: 'none' })
  }
}

onLoad((q) => { if (q && q.route) route.value = q.route })
onShow(load)
</script>

<style scoped>
.wrap { padding: 32rpx; display: flex; flex-direction: column; gap: 24rpx; }
.tabs { display: flex; gap: 16rpx; flex-wrap: wrap; }
.tab { font-size: 26rpx; padding: 10rpx 28rpx; border-radius: 28rpx; background: var(--sunk); color: var(--text); }
.tab.on { background: var(--gold); color: var(--ink); }
.card { background: var(--panel); border-radius: 20rpx; padding: 32rpx; display: flex; flex-direction: column; }
.title { font-size: 34rpx; font-weight: 600; margin-bottom: 8rpx; }
.desc { font-size: 26rpx; color: var(--mut); }
.small { font-size: 24rpx; color: var(--mut); margin: 8rpx 0; }
.me-line { font-size: 32rpx; font-weight: 600; color: var(--link); margin: 12rpx 0; }
.switch-row { display: flex; justify-content: space-between; align-items: center; margin-top: 16rpx; }
.row { display: flex; align-items: center; gap: 20rpx; padding: 18rpx 0; border-bottom: 1rpx solid var(--line); }
.row.me { background: var(--gold-soft); border-radius: 12rpx; padding-left: 12rpx; }
.row.hidden .nm { color: var(--mut); }
.rk { width: 64rpx; text-align: center; font-weight: 600; color: var(--text); }
.rk.gold { color: var(--gold); } .rk.silver { color: var(--mut); } .rk.bronze { color: var(--gold); }
.who { flex: 1; display: flex; flex-direction: column; }
.nm { font-size: 26rpx; color: var(--text); }
.sub { font-size: 22rpx; color: var(--mut); }
.sc { font-size: 24rpx; color: var(--link); }
</style>
