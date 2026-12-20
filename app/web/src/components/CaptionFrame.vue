<!-- M17-12b 豎屏短片畫面（B0-2，2026-12-14）：產品圖＋平台界面示意＋字幕。字幕位置、字號和後端 sim_caption.place_check 用同一套坐標（寬＝100）。
     正式題、訓練場和講評共用；寬度由外層決定。 -->
<template>
  <div ref="box" class="cf" :style="{ aspectRatio: `100 / ${fh}` }">
    <img class="pic" :src="`/static/sim/${pic}.jpg`" alt="" :style="{ top: `${oy / fh * 100}%` }" />
    <div class="ui top" :style="{ height: `${ui.top}%` }"><span>推荐</span></div>
    <div class="ui side" :style="{ left: `${ui.side_x}%`, top: `${ui.side_y}%`, height: `${ui.bottom - ui.side_y}%` }"><i></i><i></i><i></i></div>
    <div class="ui bot" :style="{ height: `${100 - ui.bottom}%` }"><b></b><b class="s"></b></div>
    <div class="cap" data-op="cap" :style="{ top: `${y}%`, fontSize: `${size / 100 * w}px` }"><span v-for="(x, i) in texts" :key="i">{{ x }}</span></div>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'

defineProps({ pic: { type: String, required: true }, oy: { type: Number, required: true }, ui: { type: Object, required: true }, fh: { type: Number, required: true },
  y: { type: Number, required: true }, size: { type: Number, required: true }, texts: { type: Array, default: () => [] } })
const box = ref(null)
const w = ref(200)
let ro = null
const fit = () => { if (box.value) w.value = box.value.clientWidth || 200 }
onMounted(() => { fit(); if (typeof ResizeObserver !== 'undefined') { ro = new ResizeObserver(fit); ro.observe(box.value) } })
onBeforeUnmount(() => { if (ro) ro.disconnect() })
</script>

<style scoped>
.cf { position: relative; width: 100%; overflow: hidden; border-radius: 10px; background: #d9dadd; user-select: none; -webkit-user-select: none; }
.pic { position: absolute; left: 0; width: 100%; display: block; pointer-events: none; }
.ui { position: absolute; background: rgba(16,20,32,.5); color: #fff; pointer-events: none; } .top { left: 0; right: 0; top: 0; display: flex; align-items: center; justify-content: center; font-size: 12px; } .bot { left: 0; right: 0; bottom: 0; padding: 4% 5%; box-sizing: border-box; display: flex; flex-direction: column; gap: 8%; } .bot b { height: 14%; width: 45%; border-radius: 4px; background: rgba(255,255,255,.75); } .bot b.s { width: 75%; background: rgba(255,255,255,.45); }
.side { right: 0; display: flex; flex-direction: column; align-items: center; justify-content: space-evenly; } .side i { width: 60%; aspect-ratio: 1; border-radius: 50%; background: rgba(255,255,255,.75); }
.cap { position: absolute; left: 50%; transform: translate(-50%, -50%); color: #fff; font-weight: 700; line-height: 1.35; white-space: nowrap; text-align: center; display: flex; flex-direction: column; text-shadow: 0 0 2px #000, 1px 1px 1px #000, -1px -1px 1px #000, 1px -1px 1px #000, -1px 1px 1px #000; }
</style>
