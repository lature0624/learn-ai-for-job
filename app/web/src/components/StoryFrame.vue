<!-- M17-12b 分鏡的一格（B0-3，2026-12-14）：按取景框裁出草圖，可加平台界面示意和字幕。作答、試播和講評共用；寬度由外層決定。 -->
<template>
  <div class="sf">
    <img v-if="pic" :src="`/static/sim/story/${pic.img}.svg`" alt="" :style="pos" />
    <span v-else class="no">未选画面</span>
    <template v-if="ui">
      <div class="ui" :style="{ left: 0, right: 0, top: 0, height: `${ui.top}%` }"></div>
      <div class="ui bot" :style="{ height: `${ui.bottom}%` }"><b></b><b class="s"></b></div>
      <div class="ui side" :style="{ width: `${ui.right}%`, top: `${ui.top}%`, bottom: `${ui.bottom}%` }"><i></i><i></i><i></i></div>
    </template>
    <div v-if="sub" class="sub" :style="{ bottom: `${ui ? ui.bottom + 2 : 6}%` }">{{ sub }}</div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { AR } from '../utils/simStory.js'

const props = defineProps({ pic: { type: Object, default: null }, cell: { type: Object, required: true }, ui: { type: Object, default: null }, sub: { type: String, default: '' } })
const pos = computed(() => { const c = props.cell, w = c.h * AR; return { width: `${(160 / w) * 100}%`, left: `${(-c.x / w) * 100}%`, top: `${(-c.y / c.h) * 100}%` } })
</script>

<style scoped>
.sf { position: relative; width: 100%; aspect-ratio: 9 / 16; overflow: hidden; border-radius: 6px; background: #3a4256; user-select: none; -webkit-user-select: none; }
img { position: absolute; display: block; max-width: none; height: auto; pointer-events: none; }
.no { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; text-align: center; color: #cfd8ea; font-size: 12px; }
.ui { position: absolute; background: rgba(16,20,32,.5); pointer-events: none; } .bot { left: 0; right: 0; bottom: 0; padding: 4% 5%; box-sizing: border-box; display: flex; flex-direction: column; gap: 8%; } .bot b { height: 14%; width: 45%; border-radius: 4px; background: rgba(255,255,255,.75); } .bot b.s { width: 75%; background: rgba(255,255,255,.45); }
.side { right: 0; display: flex; flex-direction: column; align-items: center; justify-content: space-evenly; } .side i { width: 60%; aspect-ratio: 1; border-radius: 50%; background: rgba(255,255,255,.75); }
.sub { white-space: pre-line; position: absolute; left: 5%; right: 5%; text-align: center; color: #fff; font-weight: 700; font-size: 15px; line-height: 1.4; text-shadow: 0 0 2px #000, 1px 1px 1px #000, -1px -1px 1px #000, 1px -1px 1px #000, -1px 1px 1px #000; }
</style>
