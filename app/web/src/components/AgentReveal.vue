<!-- M17-3b 智能體把關的講評（2026-12-14）：每份記錄標出錯步和原因；設置只列和參考不同的；今晚每件事的實際結果，出問題的標紅。正式題結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div class="h">运行记录</div>
    <div v-for="x in m.recs" :key="x.title" class="one">
      <b>{{ x.ok ? '✓' : '✗' }} {{ x.title }}</b><span v-if="!x.ok">你的：<em>{{ x.yours }}</em></span><span>{{ x.ok ? '' : '参考：' }}{{ x.good }}</span><p>{{ x.note }}</p>
      <AgentSteps v-if="!x.ok" :steps="x.steps" :bad="x.bad === null ? -1 : x.bad" />
    </div>
    <template v-if="m.cfg">
      <div class="h">上限和权限</div>
      <p v-if="!diff.length">和参考设置一样。</p>
      <div v-for="x in diff" :key="x.name" class="one"><b>{{ x.name }}</b><span>你的：<em>{{ x.yours }}</em></span><span>参考：{{ x.good }}</span><p>{{ x.why }}</p></div>
      <div class="h">今晚的 {{ m.run.rows.length }} 件</div>
      <p>{{ runSum(m.run).join('，') }}。</p>
      <AgentRows :rows="m.run.rows" />
    </template>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import AgentRows from './AgentRows.vue'
import AgentSteps from './AgentSteps.vue'
import { runSum } from '../utils/simAgent.js'

const props = defineProps({ m: { type: Object, required: true } })
const diff = computed(() => props.m.cfg.filter((x) => !x.ok))
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 8px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; font-size: 13px; line-height: 1.6; } .h { font-weight: 700; font-size: 15px; margin-top: 4px; }
.one { padding: 10px; border-radius: 10px; background: #f1f3f6; } .one > b, .one > span { display: block; overflow-wrap: anywhere; } .one em { font-style: normal; font-weight: 700; color: #b4232a; }
p { margin: 0; color: #4a5059; }
</style>
