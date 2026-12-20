<!-- 我的積分頁（2026-12-02 M8-1，PRD F-PTS）：餘額、兌換規則、最近 50 條流水。兌換在技能詳情頁進行。 -->
<template>
  <view class="wrap">
    <view class="card" v-if="v">
      <text class="muted">当前积分</text>
      <text class="big">{{ v.balance }}</text>
    </view>
    <view class="card" v-if="v">
      <text class="h2">积分明细</text>
      <text v-if="!v.items.length" class="desc">还没有积分记录</text>
      <view v-for="(it, i) in v.items" :key="i" class="row">
        <view class="col"><text>{{ it.label }}</text><text class="muted">{{ it.when }}</text></view>
        <text :class="['amt', { minus: it.minus }]">{{ it.amount }}</text>
      </view>
    </view>
    <text v-if="err" class="desc pad">{{ err }}</text>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { call, requireLogin } from '../../utils/session.js'
import { pointsView } from '../../utils/points.js'

const v = ref(null)
const err = ref('')

/** 進入頁面時讀取積分；未登錄跳登錄頁。 */
onShow(async () => {
  if (!requireLogin('/pages/me/points')) return
  try {
    v.value = pointsView((await call('GET', 'me/points?script=hans')).points)
    err.value = ''
  } catch (e) {
    err.value = e.message
  }
})
</script>

<style scoped>
.wrap { padding: 32rpx; display: flex; flex-direction: column; gap: 24rpx; }
.card { background: var(--panel); border-radius: 20rpx; padding: 32rpx; display: flex; flex-direction: column; gap: 12rpx; }
.big { font-size: 64rpx; font-weight: 600; color: var(--link); }
.h2 { font-size: 32rpx; font-weight: 600; }
.desc { font-size: 26rpx; color: var(--mut); }
.muted { font-size: 24rpx; color: var(--mut); }
.pad { padding: 0 8rpx; }
.row { display: flex; justify-content: space-between; align-items: center; padding: 16rpx 0; border-bottom: 1px solid var(--line); font-size: 28rpx; }
.col { display: flex; flex-direction: column; gap: 4rpx; }
.amt { font-weight: 600; color: var(--ok); }
.amt.minus { color: var(--bad); }
</style>
