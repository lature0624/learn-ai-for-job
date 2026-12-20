<!-- M17-12b 腳本與分鏡的講評（2026-12-14）：自己的和參考的六格分鏡對照（帶平台遮擋、台詞、秒數）。正式題結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div class="two"><div v-for="(n, k) in { mine: '你的', ref: '参考做法' }" :key="k" :class="['bt', { on: who === k }]" :data-op="`rv-${k}`" @click="who = k">{{ n }}</div></div>
    <div class="six"><div v-for="(c, i) in m[who].cells" :key="i" class="one"><StoryFrame :pic="picOf[c.pic]" :cell="c" :ui="m.rule" /><b>{{ i + 1 }} {{ m.names[i] }} · {{ c.sec }} 秒</b><span>{{ m[who].lines[i] || '没有台词' }}</span></div></div>
    <div v-if="who === 'ref'" class="lg">参考做法只是一种拍法，主体看得清、没被挡住的其他取景也算对。</div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import StoryFrame from './StoryFrame.vue'

const props = defineProps({ m: { type: Object, required: true } })
const who = ref('mine')
const picOf = computed(() => Object.fromEntries(props.m.pics.map((x) => [x.id, x])))
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 10px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; }
.two { display: flex; gap: 8px; } .bt { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: #edeff3; font-size: 14px; cursor: pointer; } .bt.on { background: #1a1f26; color: #fff; font-weight: 700; }
.six { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px 8px; } .one b, .one span { display: block; font-size: 12px; line-height: 1.5; } .one span, .lg { color: #4a5059; } .lg { font-size: 13px; line-height: 1.6; }
</style>
