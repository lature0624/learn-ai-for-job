<!-- M17-12b AI 固件試運行的波形（C1-1，2026-12-14）：輸入信號曲線、開關量、每個輸出「現在的代碼」和「AI 初稿」兩條。點一下可以看那一刻的狀態。標籤用定位的 div。 -->
<template>
  <div class="tr">
    <div v-for="ch in d.chans" :key="ch.pin" class="row">
      <div class="nm">{{ ch.name }}<em v-if="!ch.sw">{{ ch.lo }} 到 {{ ch.hi }}{{ ch.unit }}</em></div>
      <div v-if="!ch.sw" class="plot" @pointerdown.prevent="pick"><svg viewBox="0 0 320 70" preserveAspectRatio="none"><path :d="curve(ch, r.c.in[ch.pin], r.c.sec, 70)" fill="none" stroke="#ffd166" stroke-width="2" vector-effect="non-scaling-stroke" /></svg><i class="hd" :style="{ left: pos }"></i></div>
      <div v-else class="bar" @pointerdown.prevent="pick"><span class="base">{{ highs(r.c.in[ch.pin], r.c.sec).length ? '' : `一直${ch.sw[r.c.in[ch.pin][0][1]]}` }}</span><b v-for="(x, i) in highs(r.c.in[ch.pin], r.c.sec)" :key="i" class="y" :style="box(x)">{{ wide(x) ? ch.sw[1] : '' }}</b><i class="hd" :style="{ left: pos }"></i></div>
    </div>
    <div v-for="o in d.outs" :key="o.pin" class="row">
      <div class="nm">{{ o.name }}</div>
      <div class="bar" @pointerdown.prevent="pick"><b v-for="(x, i) in spans(r.now[o.pin], o.on)" :key="i" class="b" :style="box(x)">{{ wide(x) ? o.say[1] : '' }}</b><i class="hd" :style="{ left: pos }"></i></div>
      <div v-if="r.old" class="bar old"><b v-for="(x, i) in spans(r.old[o.pin], o.on)" :key="i" class="g" :style="box(x)"></b></div>
    </div>
    <div class="ax"><span>0</span><span>{{ +(r.c.sec / 2).toFixed(1) }} 秒</span><span>{{ +r.c.sec.toFixed(1) }} 秒</span></div>
    <div class="lg"><span><i class="b"></i>现在的代码</span><span v-if="r.old"><i class="g"></i>AI 初稿</span><span>点波形可以看那一刻</span></div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { curve, highs, spans } from '../utils/simAifw.js'

const props = defineProps({ d: { type: Object, required: true }, r: { type: Object, required: true }, k: { type: Number, required: true } })
const emit = defineEmits(['seek'])
const pos = computed(() => `${Math.min(100, (props.k / props.r.n) * 100)}%`)
const box = (x) => ({ left: `${(x[0] / props.r.c.sec) * 100}%`, width: `${((x[1] - x[0]) / props.r.c.sec) * 100}%` })
const wide = (x) => (x[1] - x[0]) / props.r.c.sec > 0.14
function pick(e) { const b = e.currentTarget.getBoundingClientRect(); emit('seek', Math.round(Math.min(1, Math.max(0, (e.clientX - b.left) / b.width)) * (props.r.n - 1))) }
</script>

<style scoped>
.tr { display: flex; flex-direction: column; gap: 8px; font-size: 13px; } .nm { margin-bottom: 4px; color: #cfd8ea; } .nm em { margin-left: 8px; font-style: normal; font-size: 12px; color: #9fb0cc; }
.plot, .bar { position: relative; overflow: hidden; border-radius: 6px; background: #05080f; cursor: pointer; } .plot { height: 70px; } .plot svg { display: block; width: 100%; height: 100%; } .bar { height: 28px; } .bar.old { height: 10px; margin-top: 3px; cursor: default; }
.bar b { position: absolute; top: 0; bottom: 0; min-width: 2px; display: flex; align-items: center; justify-content: center; overflow: hidden; font-size: 12px; white-space: nowrap; color: #06121f; } .b { background: #38bdf8; } .g { background: #7f8ba3; } .y { background: #ffd166; }
.base { position: absolute; left: 8px; line-height: 28px; font-size: 12px; color: #b9c6de; } .hd { position: absolute; top: 0; bottom: 0; width: 2px; margin-left: -1px; background: #fff; }
.ax { display: flex; justify-content: space-between; font-size: 12px; color: #9fb0cc; } .lg { display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 12px; color: #b9c6de; } .lg i { display: inline-block; width: 12px; height: 8px; margin-right: 5px; border-radius: 2px; }
</style>
