<!-- M17-12b 電商主圖的講評（2026-12-14）：自己的和參考的主圖、白底圖對照（帶平台遮擋），詳情頁列出參考順序。正式題結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div class="two"><div v-for="(n, k) in { mine: '你的', ref: '参考做法' }" :key="k" :class="['bt', { on: who === k }]" :data-op="`rv-${k}`" @click="who = k">{{ n }}</div></div>
    <div class="pics">
      <div class="one"><div class="fr"><div class="in"><ListingArt :d="m" :a="m[who]" :w="400" cover /></div></div><span>搜索主图</span></div>
      <div v-if="m.level > 1" class="one"><div class="fr"><div class="in"><ListingArt :d="m" :a="m[who]" :w="400" white /></div></div><span>白底图</span></div>
    </div>
    <template v-if="m.level > 1">
      <div class="t">详情页前三屏</div>
      <div v-for="(id, i) in m[who].page" :key="id" class="lg">{{ i + 1 }}. {{ text(id) }}</div>
      <div v-if="!m[who].page.length" class="lg">没有选。</div>
    </template>
    <div v-if="who === 'ref'" class="lg">参考做法只是一种排法，符合规范的其他位置、大小和配色也算对。</div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import ListingArt from './ListingArt.vue'

const props = defineProps({ m: { type: Object, required: true } })
const who = ref('mine')
const text = (id) => (props.m.cards.find((c) => c.id === id) || {}).text
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 10px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; }
.t { font-size: 14px; font-weight: 700; } .lg { font-size: 13px; line-height: 1.6; color: #4a5059; }
.two { display: flex; gap: 8px; } .bt { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: #edeff3; font-size: 14px; cursor: pointer; } .bt.on { background: #1a1f26; color: #fff; font-weight: 700; }
.pics { display: flex; flex-wrap: wrap; gap: 12px; justify-content: center; } .one span { display: block; text-align: center; font-size: 13px; line-height: 24px; }
.fr { position: relative; width: 240px; height: 240px; overflow: hidden; border-radius: 8px; border: 1px solid #dfe3e8; } .in { position: absolute; left: 0; top: 0; width: 400px; height: 400px; transform: scale(.6); transform-origin: 0 0; }
</style>
