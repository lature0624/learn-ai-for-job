<!-- M17-11③ 界面把關的講評（G0-4，2026-12-20）：逐處列出 AI 錯在哪裡、還剩什麼問題，沒做對的並排看參考改法。結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div class="h">逐处对照</div>
    <div v-for="x in m.rows" :key="x.part.kind" class="one">
      <b>{{ x.ok ? '✓' : '✗' }} {{ x.part.name }}</b>
      <p v-if="!x.was.length">AI 做的这处本来就没问题。</p>
      <template v-else><span>AI 的问题</span><p v-for="s in x.was" :key="s">· {{ s }}</p></template>
      <template v-if="x.left.length"><span>你交的还有</span><p v-for="s in x.left" :key="s" class="no">· {{ s }}</p></template>
      <template v-if="!x.ok"><span>你交的</span><div class="paper" :style="{ background: m.page }"><UiPart :p="x.part" :a="x.yours" /></div><span>可以这样改</span><div class="paper" :style="{ background: m.page }"><UiPart :p="x.part" :a="x.good" /></div><p v-for="s in diff(x)" :key="s">{{ s }}</p></template>
    </div>
  </div>
</template>

<script setup>
import UiPart from './UiPart.vue'
import { CTL, optText } from '../utils/simUi.js'

defineProps({ m: { type: Object, required: true } })
/** 參考改法和用戶交的不同之處（大小、名稱在圖上不易看出）。 */
const diff = (x) => Object.keys(x.good).filter((k) => x.good[k] !== x.yours[k]).map((k) => `${CTL[k]}：${optText(k, x.yours[k])} → ${optText(k, x.good[k])}`)
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 8px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; font-size: 13px; line-height: 1.6; } .h { font-weight: 700; font-size: 15px; }
.one { padding: 10px; border-radius: 10px; background: #f1f3f6; min-width: 0; } .one > b, .one > span { display: block; overflow-wrap: anywhere; } .one > span { margin-top: 6px; font-weight: 600; } p { margin: 0; color: #4a5059; overflow-wrap: anywhere; } .one .no { color: #b4232a; }
.paper { margin-top: 4px; padding: 10px; border-radius: 8px; max-width: 320px; box-sizing: border-box; }
</style>
