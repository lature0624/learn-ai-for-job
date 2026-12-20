<!-- 努力線頁（2026-12-07 M12-5（b））：角色等級與 XP 條、今日目標環、連勝火焰、近 7 天、日常成就、每日目標設置、最近記錄、XP 規則。
     與實力線（★、勳章、總榜）分開：本頁只用暖色，不出現 ★；XP 不計入總榜。 -->
<template>
  <view class="wrap">
    <LoadFail v-if="err" :fail="err" back="/pages/me/effort" @retry="load" />
    <block v-else-if="v">
      <view class="card hero">
        <view class="row-sb">
          <text class="lv">{{ v.level.title }}</text>
          <text class="xp-total">累计 {{ v.xp }} XP</text>
        </view>
        <view class="bar"><view class="bar-in" :style="{ width: v.level.bar + '%' }"></view></view>
        <text class="small">{{ v.level.text }}</text>
        <view class="duo">
          <view class="ring" :style="{ background: ringBg(v.goal.ring) }">
            <view class="ring-in"><text class="ring-t">{{ v.goal.ring }}%</text></view>
          </view>
          <view class="duo-txt">
            <text class="h">今日目标 {{ v.goal.text }}</text>
            <text :class="['small', { ok: v.goal.met }]">{{ v.goal.tip }}</text>
          </view>
        </view>
        <view class="duo">
          <text :class="['flame', { off: !v.streak.lit }]">🔥</text>
          <view class="duo-txt">
            <text class="h">连续 {{ v.streak.days }} 天</text>
            <text class="small">{{ v.streak.tip }} · 最长 {{ v.streak.best }} 天</text>
          </view>
        </view>
      </view>

      <view class="card" v-if="wk && wk.routes.length">
        <view class="row-sb"><text class="title">本周挑战</text><text class="small">{{ wk.week }}</text></view>
        <view v-for="r in wk.routes" :key="r.route" class="wk" @click="goWeekly(r.route)">
          <view class="row-sb"><text class="nm">{{ r.name }}</text><text :class="['small', { ok: r.done }]">{{ r.text }} ›</text></view>
          <view class="bar thin"><view class="bar-in" :style="{ width: r.bar + '%' }"></view></view>
        </view>
      </view>

      <view class="card">
        <text class="title">近 7 天</text>
        <view class="week">
          <view v-for="w in v.week" :key="w.day" class="col">
            <text class="col-xp">{{ w.xp || '' }}</text>
            <view class="col-bg"><view :class="['col-in', { met: w.met }]" :style="{ height: w.h + '%' }"></view></view>
            <text class="col-d">{{ w.label }}</text>
          </view>
        </view>
        <text class="small">达标 {{ v.goalDays }} 天</text>
      </view>

      <view class="card">
        <text class="title">每日目标</text>
        <view class="seg">
          <view v-for="g in v.goalOptions" :key="g" :class="['seg-btn', { on: g === v.goalNow }]" @click="setGoal(g)">{{ g }} XP</view>
        </view>
      </view>

      <view class="card">
        <text class="title">日常成就 {{ v.ach.done }} / {{ v.ach.total }}</text>
        <view v-for="a in v.ach.items" :key="a.code" :class="['ach', { done: a.done }]">
          <view class="ach-main">
            <text class="nm">{{ a.name }}</text>
            <text class="small">{{ a.desc }}</text>
            <view class="bar thin" v-if="!a.done"><view class="bar-in" :style="{ width: a.bar + '%' }"></view></view>
          </view>
          <text class="prog">{{ a.prog }}</text>
        </view>
      </view>

      <view class="card" v-if="v.recent.length">
        <text class="title">最近获得</text>
        <view v-for="(r, i) in v.recent" :key="'r' + i" class="line">
          <text class="nm">{{ r.label }}</text><text class="small">{{ r.at }}</text><text class="plus">{{ r.xp }}</text>
        </view>
      </view>

      <view class="card">
        <view class="row-sb" @click="showRules = !showRules"><text class="title">怎样获得 XP</text><text class="small">{{ showRules ? '收起' : '展开' }}</text></view>
        <template v-if="showRules"><view v-for="(r, i) in v.rules" :key="'u' + i" class="line">
          <text class="nm">{{ r.label }}</text><text class="plus">{{ r.xp }}</text>
        </view></template>
      </view>
    </block>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import LoadFail from '../../components/LoadFail.vue'
import { loadFail } from '../../utils/auth.js'
import { call } from '../../utils/session.js'
import { effortView, goalToast } from '../../utils/effort.js'
import { weeklyCard } from '../../utils/weekly.js'

const v = ref(null)
const err = ref(null)
const showRules = ref(false) // M18-5：規則默認收起
const wk = ref(null)

/** 目標環背景（conic-gradient）。 */
function ringBg(p) {
  return `conic-gradient(#ff8a1f ${p * 3.6}deg, #f3e6d6 0deg)`
}

/** 讀努力線總覽（後端先補記本人新事件）。 */
async function load() {
  try {
    v.value = effortView(await call('GET', 'me/effort?script=hans'))
    err.value = null
    wk.value = weeklyCard(await call('GET', 'me/weekly?script=hans').catch(() => null))
  } catch (e) {
    err.value = loadFail(e)
  }
}

/** 設置每日目標。 */
async function setGoal(g) {
  if (v.value && g === v.value.goalNow) return
  try {
    await call('PUT', 'me/daily-goal?script=hans', { goal: g })
    uni.showToast({ title: goalToast(g), icon: 'none' })
    await load()
  } catch (e) {
    uni.showToast({ title: '设置失败', icon: 'none' })
  }
}

/** 進入某路線週榜。 */
function goWeekly(r) {
  uni.navigateTo({ url: `/pages/me/weekly?route=${encodeURIComponent(r)}` })
}

onShow(load)
</script>

<style scoped>
.wrap { padding: 32rpx; display: flex; flex-direction: column; gap: 24rpx; }
.card { background: var(--panel); border-radius: 20rpx; padding: 32rpx; display: flex; flex-direction: column; }
.hero { background: var(--gold-soft); }
.row-sb { display: flex; justify-content: space-between; align-items: baseline; }
.lv { font-size: 48rpx; font-weight: 700; color: var(--gold); }
.xp-total { font-size: 26rpx; color: var(--gold); }
.title { font-size: 32rpx; font-weight: 600; margin-bottom: 16rpx; }
.desc { font-size: 26rpx; color: var(--mut); }
.small { font-size: 24rpx; color: var(--mut); margin-top: 8rpx; }
.small.ok { color: var(--ok); }
.h { font-size: 30rpx; font-weight: 600; color: var(--text); }
.bar { height: 20rpx; border-radius: 10rpx; background: var(--gold-soft); overflow: hidden; margin-top: 16rpx; }
.bar.thin { height: 10rpx; }
.bar-in { height: 100%; background: #ff8a1f; border-radius: 10rpx; }
.duo { display: flex; align-items: center; gap: 24rpx; margin-top: 28rpx; }
.duo-txt { display: flex; flex-direction: column; }
.ring { width: 112rpx; height: 112rpx; border-radius: 50%; display: flex; align-items: center; justify-content: center; }
.ring-in { width: 84rpx; height: 84rpx; border-radius: 50%; background: var(--gold-soft); display: flex; align-items: center; justify-content: center; }
.ring-t { font-size: 24rpx; font-weight: 600; color: var(--gold); }
.flame { width: 112rpx; text-align: center; font-size: 72rpx; }
.flame.off { filter: grayscale(1); opacity: 0.4; }
.week { display: flex; justify-content: space-between; align-items: flex-end; height: 220rpx; }
.col { flex: 1; display: flex; flex-direction: column; align-items: center; }
.col-xp { font-size: 20rpx; color: var(--gold); height: 28rpx; }
.col-bg { width: 36rpx; height: 140rpx; background: var(--gold-soft); border-radius: 8rpx; display: flex; align-items: flex-end; overflow: hidden; }
.col-in { width: 100%; background: #ffc58f; border-radius: 8rpx; }
.col-in.met { background: #ff8a1f; }
.col-d { font-size: 22rpx; color: var(--mut); margin-top: 8rpx; }
.seg { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10rpx; padding: 8rpx; background: var(--sunk); border-radius: 16rpx; }
.seg-btn { height: 72rpx; line-height: 72rpx; text-align: center; border-radius: 12rpx; font-size: 26rpx; color: var(--text); }
.seg-btn.on { background: var(--panel); color: var(--gold); font-weight: 600; }
.ach { display: flex; align-items: center; gap: 16rpx; padding: 18rpx 0; border-bottom: 1rpx solid var(--line); opacity: 0.7; }
.ach.done { opacity: 1; }
.ach-main { flex: 1; display: flex; flex-direction: column; }
.nm { font-size: 28rpx; color: var(--text); }
.ach.done .nm { color: var(--gold); font-weight: 600; }
.prog { font-size: 24rpx; color: var(--gold); }
.line { display: flex; align-items: center; gap: 16rpx; padding: 12rpx 0; }
.line .nm { flex: 1; font-size: 26rpx; }
.wk { padding: 14rpx 0; }
.plus { font-size: 26rpx; color: var(--gold); font-weight: 600; }
</style>
