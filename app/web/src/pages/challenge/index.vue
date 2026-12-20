<!-- 每月挑戰列表頁（2026-12-02 M8-6，PRD 4.7 F-COM）：已發佈的挑戰（進行中、未開始、已截止），登錄時顯示自己的參加狀態。
     數據：/api/challenges（不需登錄）。 -->
<template>
  <view class="page">
    <text v-if="err" class="hint err">{{ err }}</text>
    <text v-else-if="loaded && !items.length" class="hint">本月挑战准备中</text>
    <view v-for="c in items" :key="c.id" class="item" @click="open(c)">
      <view class="row"><text class="title">{{ c.title }}</text><text :class="['tag', c.phase]">{{ c.phaseName }}</text></view>
      <text class="meta">{{ c.skill }} · {{ c.period }}</text>
      <text class="meta">{{ c.people }}<text v-if="c.stateName" class="mine"> · 我：{{ c.stateName }}</text></text>
      <text v-if="c.intro" class="ex">{{ c.intro }}</text>
    </view>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { call } from '../../utils/session.js'
import { challengeItem, challengeUrl } from '../../utils/challenge.js'

const items = ref([])
const loaded = ref(false)
const err = ref('')

async function load() {
  try {
    items.value = (await call('GET', 'challenges?script=hans')).items.map(challengeItem)
    err.value = ''
  } catch (e) {
    err.value = e.message
  } finally {
    loaded.value = true
  }
}

function open(c) {
  uni.navigateTo({ url: challengeUrl(c.id) })
}

onShow(load)
</script>

<style scoped>
.page { min-height: 100vh; background: var(--bg); color: var(--text); padding: 10px 0 32px; }
.item { margin: 10px 16px 0; padding: 12px 14px; background: var(--panel); border-radius: 12px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 4px; }
.row { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.title { font-size: 15px; font-weight: 600; }
.tag { flex-shrink: 0; font-size: 11px; padding: 1px 6px; border-radius: 8px; background: var(--sunk); color: var(--mut); }
.tag.open { background: var(--ok-soft); color: var(--ok); }
.tag.upcoming { background: var(--gold-soft); color: var(--gold); }
.meta { font-size: 12px; color: var(--mut); line-height: 1.6; }
.mine { color: var(--link); }
.ex { font-size: 13px; color: var(--text); line-height: 1.6; }
.hint { display: block; margin: 16px; color: var(--mut); font-size: 13px; text-align: center; }
.hint.err { color: var(--bad); }
</style>
