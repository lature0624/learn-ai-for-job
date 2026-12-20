<!-- M16 模擬題逐項講評（2026-12-13）：正式題結果頁和訓練場共用。 -->
<template>
  <view class="ck">
    <view v-for="(c, i) in checks" :key="i" class="r"><text :class="['m', { ok: c.ok }]">{{ c.ok ? '✓' : '✗' }}</text><view class="b"><text class="n">{{ c.name }}</text><text class="g">{{ c.msg }}</text></view></view>
  </view>
</template>

<script setup>
defineProps({ checks: { type: Array, default: () => [] } })
</script>

<style scoped>
.ck { padding: 4px 14px; border-radius: 14px; background: var(--panel); color: var(--text); } .r { display: flex; gap: 10px; padding: 10px 0; } .r + .r { border-top: 1px solid var(--line); }
.m { width: 24px; height: 24px; flex-shrink: 0; border-radius: 50%; display: flex; align-items: center; justify-content: center; background: #b3261e; color: #fff; font-size: 13px; } .m.ok { background: #1e7a3c; }
.b { display: flex; flex-direction: column; gap: 2px; } .n { font-size: 14px; font-weight: 700; } .g { font-size: 13px; line-height: 1.6; color: var(--mut); }
</style>
