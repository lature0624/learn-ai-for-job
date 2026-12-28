<!-- M20 離目標多遠（2026-12-28，用戶：每次考完都要看到離目標多遠、自己的進步和價值）：進度條、還差幾題和接下來三關、和上次比、招聘需求。d＝utils/goal.js distance。 -->
<template>
  <view class="db">
    <text class="h">离目标还有多远</text>
    <text class="s">{{ d.name }}</text>
    <view class="bar"><view class="fill" :style="{ width: d.pct + '%' }"><view v-if="d.pct > d.before" class="new" :style="{ width: ((d.pct - d.before) / d.pct) * 100 + '%' }" /></view></view>
    <view class="nums"><text class="n">{{ d.pct }}%</text><text class="n">{{ d.left }}</text></view>
    <view v-for="s in d.next" :key="s.code" class="st" @click="$emit('open', s.code)"><view class="bd"><text class="nm">{{ s.name }}</text><text class="s">{{ s.sub }}</text></view><text class="go">›</text></view>
    <text v-if="d.more" class="s">后面还有 {{ d.more }} 项技能</text>
    <view v-if="d.grow" class="ln"><text class="nm">我的进步</text><text :class="['tx', { up: d.up }]">{{ d.grow }}</text><text v-if="d.fixed.length" class="s">这次新做对：{{ d.fixed.join('、') }}</text></view>
    <view v-if="d.value" class="ln"><text class="nm">这项技能的需求</text><text class="tx">{{ d.value }}</text></view>
  </view>
</template>

<script setup>
defineProps({ d: { type: Object, required: true } })
defineEmits(['open'])
</script>

<style scoped>
.db { display: flex; flex-direction: column; gap: 10px; } .h { font-size: 17px; font-weight: 800; } .nm { font-size: 15px; font-weight: 700; line-height: 1.5; } .s { font-size: 13px; line-height: 1.5; color: var(--mut); }
.bar { height: 14px; border-radius: 7px; background: var(--tint); overflow: hidden; } .fill { height: 100%; border-radius: 7px; background: var(--gold); display: flex; justify-content: flex-end; } .new { height: 100%; background: var(--ok); }
.nums { display: flex; justify-content: space-between; } .n { font-size: 16px; font-weight: 800; }
.st { display: flex; align-items: center; gap: 12px; min-height: 48px; padding-top: 8px; border-top: 1px solid var(--line); } .bd { flex: 1; min-width: 0; display: flex; flex-direction: column; } .go { color: var(--mut); font-size: 20px; }
.ln { padding-top: 10px; border-top: 1px solid var(--line); display: flex; flex-direction: column; gap: 2px; } .tx { font-size: 15px; line-height: 1.5; } .tx.up { color: var(--ok); font-weight: 700; }
</style>
