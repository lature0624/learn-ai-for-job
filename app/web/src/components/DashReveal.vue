<!-- M17-9③ 看板把關的講評（F0-4，2026-12-19）：每張卡片列出 AI 錯在哪裡、還剩什麼問題，沒改對的並排看參考圖。結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div class="h">逐张对照</div>
    <div v-for="x in m.rows" :key="x.card.kind" class="one">
      <b>{{ x.ok ? '✓' : '✗' }} {{ x.card.name }}</b>
      <p v-if="!x.was.length">AI 做的这张本来就没问题。</p>
      <template v-else><span>AI 的问题</span><p v-for="s in x.was" :key="s">· {{ s }}</p></template>
      <template v-if="x.left.length"><span>你交的这张还有</span><p v-for="s in x.left" :key="s" class="no">· {{ s }}</p></template>
      <template v-if="!x.ok"><span>你交的</span><div class="paper"><DashChart :card="x.card" :a="x.yours" /></div><span>可以这样改</span><div class="paper"><DashChart :card="x.card" :a="x.good" /></div></template>
    </div>
    <p>改法不止一种，例如没过完的月份可以标明，也可以不画。</p>
  </div>
</template>

<script setup>
import DashChart from './DashChart.vue'

defineProps({ m: { type: Object, required: true } })
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 8px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; font-size: 13px; line-height: 1.6; } .h { font-weight: 700; font-size: 15px; }
.one { padding: 10px; border-radius: 10px; background: #f1f3f6; min-width: 0; } .one > b, .one > span { display: block; overflow-wrap: anywhere; } .one > span { margin-top: 6px; font-weight: 600; } p { margin: 0; color: #4a5059; overflow-wrap: anywhere; } .one .no { color: #b4232a; }
.paper { margin-top: 4px; padding: 10px; border-radius: 8px; background: #fff; }
</style>
