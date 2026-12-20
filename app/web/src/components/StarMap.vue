<!-- M16 技能星圖（2026-12-13，由技能頁 M12-1 抽出共用）：節點按稀有度點亮；current 標出「剛考完」的節點；flash 播放點亮動畫。 -->
<template>
  <view class="sky" :style="'padding-top:' + map.aspect + '%'">
    <view v-for="b in map.bands" :key="'b' + b.code" class="band" :style="bandStyle(b)"><text class="band-name">{{ b.name }}<text v-if="b.soon"> · 即将开放</text></text></view>
    <view v-for="(e, i) in map.edges" :key="'e' + i" :class="['edge', e.kind, { lit: e.lit }]" :style="edgeStyle(e, map.aspect)"></view>
    <view v-for="n in map.nodes" :key="'n' + n.code" :class="['node', 'r-' + n.rarity, { locked: n.locked, flash: flash.includes(n.code), cur: n.code === current }]"
          :style="nodeStyle(n, map.aspect)" @click="$emit('tap', n)">
      <view class="dot">{{ n.locked ? '🔒' : '' }}</view>
      <text class="node-name">{{ n.name }}</text>
    </view>
  </view>
</template>

<script setup>
import { edgeStyle, nodeStyle } from '../utils/starmap.js'

const props = defineProps({ map: { type: Object, required: true }, flash: { type: Array, default: () => [] }, current: { type: String, default: '' } })
defineEmits(['tap'])
const bandStyle = (b) => `top:${(b.top / props.map.aspect) * 100}%;height:${(b.height / props.map.aspect) * 100}%`
</script>

<style scoped>
.sky { position: relative; width: 100%; height: 0; }
.band { position: absolute; left: 0; right: 0; border-top: 1px dashed rgba(255, 255, 255, 0.08); }
.band-name { position: absolute; left: 2px; top: 2px; font-size: 11px; color: #7d89a3; }
.edge { position: absolute; height: 0; border-top: 1px solid rgba(255, 255, 255, 0.12); transform-origin: 0 0; }
.edge.req { border-top: 1px dashed rgba(255, 255, 255, 0.28); }
.edge.lit { border-top: 2px solid rgba(255, 226, 150, 0.75); }
.node { position: absolute; width: 0; height: 0; display: flex; flex-direction: column; align-items: center; }
.dot { width: 18px; height: 18px; margin-top: -9px; border-radius: 50%; background: #2a3349; border: 1px solid #4a5672;
  display: flex; align-items: center; justify-content: center; font-size: 9px; flex-shrink: 0; }
.node-name { width: 72px; margin-top: 3px; text-align: center; font-size: 10px; line-height: 1.25; color: #8c97ae; }
.node.locked .dot { opacity: 0.6; }
.r-white .dot { background: #f4f1e6; border-color: #fff; box-shadow: 0 0 8px 2px rgba(255, 250, 230, 0.6); }
.r-green .dot { background: #3ccf6e; border-color: #b6f5cb; box-shadow: 0 0 10px 3px rgba(60, 207, 110, 0.6); }
.r-blue .dot { background: #3d8bff; border-color: #c2dbff; box-shadow: 0 0 10px 3px rgba(61, 139, 255, 0.6); }
.r-purple .dot { background: #a95cff; border-color: #e3c9ff; box-shadow: 0 0 12px 4px rgba(169, 92, 255, 0.65); }
.node:not(.r-dark) .node-name { color: #e8ecf5; }
.node.flash .dot { animation: pop 0.9s ease-out 1; }
@keyframes pop { 0% { transform: scale(0.4); } 45% { transform: scale(1.8); } 100% { transform: scale(1); } }
.node.cur .dot { outline: 2px solid #ffd166; outline-offset: 4px; }
.node.cur .node-name { color: #ffd166; margin-top: 8px; }
</style>
