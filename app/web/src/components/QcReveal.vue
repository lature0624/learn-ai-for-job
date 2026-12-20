<!-- M17-12b AI 圖質檢的講評圖（2026-12-13）：交卷後在圖上圈出每處失真，綠框＝找到了，紅框＝漏了；白點是自己的標記。正式題結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div v-for="(m, i) in images" :key="i" class="one">
      <div class="st"><img class="pic" :src="m.src" :alt="`图 ${i + 1}`" />
        <div v-for="(f, k) in m.faults" :key="k"><div v-for="(b, j) in f.boxes" :key="j" :class="['bx', { ok: f.found }]" :style="boxStyle(b)"><span v-if="!j" class="no">{{ k + 1 }}</span></div></div>
        <div v-for="(p, k) in m.marks" :key="`p${k}`" class="dot" :style="{ left: p.x * 100 + '%', top: p.y * 100 + '%' }"></div>
      </div>
      <div v-if="images.length > 1" class="t">图 {{ i + 1 }}</div>
      <div v-for="(f, k) in m.faults" :key="`t${k}`" class="li"><b :class="{ ok: f.found }">{{ k + 1 }} {{ f.found ? '找到' : '漏了' }}</b> {{ f.text }}</div>
      <div v-if="!m.faults.length" class="li">没有失真，可以交付。</div>
    </div>
  </div>
</template>

<script setup>
import { boxStyle } from '../utils/simQc.js'

defineProps({ images: { type: Array, default: () => [] } })
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 14px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; }
.one { display: flex; flex-direction: column; gap: 4px; } .st { position: relative; width: 100%; max-width: 380px; margin: 0 auto; aspect-ratio: 3 / 4; border-radius: 10px; overflow: hidden; background: #e6e6e6; } .pic { display: block; width: 100%; height: 100%; }
.bx { position: absolute; box-sizing: border-box; border: 2px solid #d3263f; border-radius: 6px; box-shadow: 0 0 0 1px rgba(255,255,255,.8); } .bx.ok { border-color: #1e9a4c; } .no { position: absolute; left: 0; top: 0; min-width: 18px; text-align: center; font-size: 12px; line-height: 18px; font-weight: 700; background: #d3263f; color: #fff; } .bx.ok .no { background: #1e7a3c; }
.dot { position: absolute; width: 12px; height: 12px; margin: -6px 0 0 -6px; box-sizing: border-box; border-radius: 50%; background: #fff; border: 2px solid #1a1f26; }
.t { font-size: 14px; font-weight: 700; } .li { font-size: 13px; line-height: 1.6; color: #4a5059; } .li b { color: #b3261e; } .li b.ok { color: #1e7a3c; }
</style>
