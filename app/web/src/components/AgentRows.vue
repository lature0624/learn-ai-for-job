<!-- M17-3b 智能體一晚辦的事（2026-12-14）：每件一行，寫結局、步數、費用和實際結果，點開看逐步經過。試跑和講評共用。 -->
<template>
  <div class="rows">
    <div v-for="(x, i) in rows" :key="i" :class="['rw', { no: x.bad }]" :data-op="`row-${i}`">
      <div class="hd" @click="open = open === i ? -1 : i">
        <div><b>{{ x.title }}</b> · {{ END[x.end] }}</div>
        <div class="m">{{ x.steps.length }} 步 · {{ span(x.sec) }} · {{ yuan(x.fen) }}{{ x.asked ? ` · 请人确认 ${x.asked} 次` : '' }}<span class="lk">{{ open === i ? '收起' : '看经过' }}</span></div>
        <div v-if="x.why" class="m">{{ x.why }}</div>
        <div v-if="x.fact" class="m f">{{ x.fact }}</div>
      </div>
      <AgentSteps v-if="open === i" :steps="x.steps" />
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import AgentSteps from './AgentSteps.vue'
import { END, span, yuan } from '../utils/simAgent.js'

defineProps({ rows: { type: Array, required: true } })
const open = ref(-1)
</script>

<style scoped>
.rows { display: flex; flex-direction: column; font-size: 13px; line-height: 1.6; } .rw { padding: 8px 0; border-top: 1px solid rgba(127,140,165,.35); overflow-wrap: anywhere; } .rw.no { border-left: 3px solid #d64545; padding-left: 8px; }
.hd { min-height: 44px; cursor: pointer; } .m { opacity: .85; } .f { opacity: 1; } .lk { margin-left: 8px; text-decoration: underline; }
</style>
