<!-- M17-12b AI 腳本把關的講評（2026-12-14）：逐處列出 AI 原稿、問題、自己的改法和參考改法。正式題結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div class="h">逐处对照</div>
    <div v-for="(r, i) in m.rows" :key="i" :class="['one', { bad: !r.ok }]">
      <b>{{ r.name }}<em>{{ r.ok ? (r.why ? '改对了' : '不用改') : '还有问题' }}</em></b>
      <div v-for="x in [['AI 原稿', r.old], ['你的改法', r.mine], ['参考', r.ref]].filter((y) => y[1])" :key="x[0]" class="ln"><i>{{ x[0] }}</i><div v-if="r.pic" class="mini"><StoryFrame :pic="x[1]" :cell="x[1].cell" /></div><span>{{ x[1].text }}</span></div>
      <div class="ln"><i>问题</i><span>{{ r.why || '原稿没有问题，保留就好' }}</span></div>
    </div>
  </div>
</template>

<script setup>
import StoryFrame from './StoryFrame.vue'

defineProps({ m: { type: Object, required: true } })
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 10px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; } .h { font-weight: 700; font-size: 15px; }
.one { padding: 10px 12px; border-radius: 10px; background: #eef8f1; display: flex; flex-direction: column; gap: 4px; } .one.bad { background: #fdf0f0; } .one > b { font-size: 14px; display: flex; justify-content: space-between; } .one em { font-style: normal; font-size: 13px; color: #1b7a43; } .one.bad em { color: #b4232a; }
.ln { display: flex; gap: 10px; align-items: flex-start; font-size: 13px; line-height: 1.6; } .ln i { width: 56px; flex-shrink: 0; font-style: normal; color: #4a5059; } .mini { width: 40px; flex-shrink: 0; }
</style>
