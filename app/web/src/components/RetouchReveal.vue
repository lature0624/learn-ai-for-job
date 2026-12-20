<!-- M17-12b AI 初稿修圖的講評（2026-12-14）：修改前圈出每處瑕疵（綠＝修好了，紅＝沒修好），可切換到自己的成品和參考成品。正式題結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div class="tabs"><div v-for="(t, k) in TABS" :key="k" :class="['tab', { on: tab === k }]" :data-op="`rv-${k}`" @click="tab = k">{{ t }}</div></div>
    <div class="st"><RetouchArt :key="tab" :src="m[tab]" :a="tab === 'before' ? { ops: [] } : tab === 'mine' ? m.a : m.best" :copies="m.copies" :brand="tab === 'before' ? '' : m.brand" :inks="m.inks" :el="m.el">
      <template v-if="tab === 'before'"><div v-for="(f, i) in m.faults" :key="i" :class="['bx', { ok: f.ok }]" :style="rectStyle(f.box.map((v) => v * 1000))"><span>{{ i + 1 }}</span></div></template>
    </RetouchArt></div>
    <div v-for="(f, i) in m.faults" :key="`t${i}`" class="li"><b :class="{ ok: f.ok }">{{ i + 1 }} {{ f.ok ? '修好了' : '没修好' }}</b> {{ f.text }}。修法：{{ f.how }}</div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import RetouchArt from './RetouchArt.vue'
import { rectStyle } from '../utils/simRetouch.js'

defineProps({ m: { type: Object, required: true } })
const TABS = { before: '瑕疵位置', mine: '你的成品', good: '参考成品' }
const tab = ref('before')
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 8px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; }
.tabs { display: flex; gap: 8px; } .tab { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: #edeff3; font-size: 14px; cursor: pointer; } .tab.on { background: #1a1f26; color: #fff; font-weight: 700; }
.st { width: 100%; max-width: 380px; margin: 0 auto; border-radius: 10px; overflow: hidden; }
.bx { position: absolute; box-sizing: border-box; border: 2px solid #d3263f; border-radius: 6px; box-shadow: 0 0 0 1px rgba(255,255,255,.8); } .bx span { position: absolute; left: -2px; top: -20px; border-radius: 4px; min-width: 18px; text-align: center; font-size: 12px; line-height: 18px; font-weight: 700; background: #d3263f; color: #fff; } .bx.ok { border-color: #1e9a4c; } .bx.ok span { background: #1e7a3c; }
.li { font-size: 13px; line-height: 1.6; color: #4a5059; } .li b { color: #b3261e; } .li b.ok { color: #1e7a3c; }
</style>
