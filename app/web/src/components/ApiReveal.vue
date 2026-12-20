<!-- M17-3b 接口排障的講評（2026-12-14）：做錯的地方列出自己的和參考做法、為什麼；今晚的訂單逐單列出經過。正式題結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <template v-for="g in groups" :key="g.name">
      <div class="h">{{ g.name }}</div>
      <p v-if="!g.bad.length">全部正确。</p>
      <div v-for="x in g.bad" :key="x.name" class="one"><b>{{ x.name }}</b><span>你的：<em>{{ x.yours }}</em></span><span>参考：{{ x.good }}</span><p>{{ x.why }}</p></div>
    </template>
    <template v-if="m.night">
      <div class="h">今晚的 {{ m.night.rows.length }} 单</div>
      <p>{{ nightSum(m.night).join('，') }}。</p>
      <div v-for="x in m.night.rows" :key="x[0]" :class="['rw', { no: x[2] === 'lost' || x[2] === 'fake' || x[3] > 1 }]"><i>{{ x[0] }}</i><b>{{ trail(x[1]) }}</b><span>{{ END[x[2]] }}{{ x[3] > 1 ? `，办了 ${x[3]} 次` : '' }}</span></div>
      <p>参考做法：等 10 秒算超时；429、503 和超时都重试，次数留够 6 次，间隔逐次翻倍，有 Retry-After 就照它等；同一张单一直用同一个编号；422 转人工，401 停下来通知人。</p>
    </template>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { END, nightSum, trail } from '../utils/simApi.js'

const props = defineProps({ m: { type: Object, required: true } })
const groups = computed(() => [['请求', 'parts'], ['工具权限', 'tools'], ['校验规则', 'rules']].filter((x) => props.m[x[1]]).map(([name, k]) => ({ name, bad: props.m[k].filter((x) => !x.ok) })))
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 8px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; font-size: 13px; line-height: 1.6; } .h { font-weight: 700; font-size: 15px; margin-top: 4px; }
.one { padding: 10px; border-radius: 10px; background: #f1f3f6; } .one b, .one span { display: block; overflow-wrap: anywhere; } .one em { font-style: normal; font-weight: 700; color: #b4232a; }
.rw { display: grid; grid-template-columns: 22px minmax(0, 1fr) auto; gap: 8px; padding: 5px 0; border-top: 1px solid #e3e6eb; } .rw i { font-style: normal; color: #4a5059; } .rw b { font-weight: 400; } .rw span { color: #4a5059; } .rw.no span { color: #b4232a; font-weight: 700; }
p { margin: 0; color: #4a5059; }
</style>
