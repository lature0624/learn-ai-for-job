<!-- M17-8 機櫃布線的講評（E0-2，2026-12-14）：位置、每條線、水晶頭和故障，列出自己的做法和參考。正式題結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div class="h">逐项对照</div>
    <div v-for="x in m.rows" :key="x.title" class="one"><b>{{ x.ok ? '✓' : '✗' }} {{ x.title }}</b><span v-if="!x.ok">你的：<em>{{ x.yours }}</em></span><span>参考：{{ x.good }}</span><p v-if="x.note">{{ x.note }}</p></div>
    <p>真实工作要以机型手册和机房自己的规范为准，标签写法和理线方向各家不同。</p>
  </div>
</template>

<script setup>
defineProps({ m: { type: Object, required: true } })
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 8px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; font-size: 13px; line-height: 1.6; } .h { font-weight: 700; font-size: 15px; }
.one { padding: 10px; border-radius: 10px; background: #f1f3f6; } .one > b, .one > span { display: block; overflow-wrap: anywhere; } .one em { font-style: normal; font-weight: 700; color: #b4232a; } p { margin: 0; color: #4a5059; overflow-wrap: anywhere; }
</style>
