<!-- M17-12b AI 初稿修圖的畫面（A1-2，2026-12-14）：底圖＋重打的文字＋品牌標誌和「AI 生成」標識；作答和講評共用。框內文字按實際寬度換算字號。 -->
<template>
  <div ref="box" class="art">
    <img class="pic" :src="src" alt="产品图" draggable="false" />
    <div v-for="(o, i) in words" :key="i" class="word" :style="[rectStyle(o.box), { fontSize: `${o.size}px` }]"><span v-for="r in o.rows" :key="r">{{ r }}</span></div>
    <template v-if="brand && w">
      <div v-for="k in ['logo', 'tag']" :key="k" :class="['el', { on: sel === k }]" :data-el="k" :style="elStyle(k)" @pointerdown.stop.prevent="$emit('grab', $event, k)"><i v-if="k === 'logo'"></i>{{ k === 'logo' ? brand : 'AI 生成' }}</div>
    </template>
    <slot />
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { copyStyle, elSize, rectStyle } from '../utils/simRetouch.js'

const props = defineProps({ src: { type: String, required: true }, a: { type: Object, required: true }, copies: { type: Array, default: () => [] }, brand: { type: String, default: '' }, inks: { type: Array, default: () => [] }, el: { type: Object, default: () => ({}) }, sel: { type: String, default: '' } })
defineEmits(['grab'])
const box = ref(null)
const w = ref(0)
const h = ref(0)
let ro = null
// 後改的蓋住先改的：被後面的修改大半蓋住的文字不再顯示
const hid = (i) => { const b = props.a.ops[i].box; return props.a.ops.slice(i + 1).some((o) => { const c = o.box, x = Math.min(b[2], c[2]) - Math.max(b[0], c[0]), y = Math.min(b[3], c[3]) - Math.max(b[1], c[1]); return x > 0 && y > 0 && x * y > 0.5 * (b[2] - b[0]) * (b[3] - b[1]) }) }
const words = computed(() => props.a.ops.map((o, i) => ({ ...o, i })).filter((o) => o.tool === 'text' && !hid(o.i)).map((o) => ({ ...o, ...copyStyle(props.copies[o.copy], ((o.box[2] - o.box[0]) / 1000) * w.value, ((o.box[3] - o.box[1]) / 1000) * h.value) })))
function elStyle(k) {
  const e = props.a[k], [bw, bh] = elSize(props.el, k, e.s), u = w.value / 100
  return { left: `${e.x * u}px`, top: `${e.y * u}px`, width: `${bw * u}px`, height: `${bh * u}px`, fontSize: `${e.s * u}px`, color: props.inks[e.ink] }
}
const fit = () => { if (box.value) { w.value = box.value.clientWidth; h.value = box.value.clientHeight } }
onMounted(() => { fit(); window.addEventListener('resize', fit); if (typeof ResizeObserver !== 'undefined') { ro = new ResizeObserver(fit); ro.observe(box.value) } })
onBeforeUnmount(() => { if (ro) ro.disconnect(); window.removeEventListener('resize', fit) })
</script>

<style scoped>
.art { position: relative; width: 100%; aspect-ratio: 3 / 4; overflow: hidden; background: #17203a; user-select: none; -webkit-user-select: none; } .pic { display: block; width: 100%; height: 100%; pointer-events: none; }
.word { position: absolute; display: flex; flex-direction: column; align-items: center; justify-content: center; color: #2f5a52; font-weight: 700; line-height: 1.15; white-space: nowrap; pointer-events: none; }
.el { position: absolute; display: flex; align-items: center; justify-content: center; font-weight: 700; line-height: 1; white-space: nowrap; touch-action: none; } .el i { width: .85em; height: .85em; margin-right: .22em; box-sizing: border-box; border-radius: 50%; border: .2em solid currentColor; flex-shrink: 0; } .el.on { cursor: grab; outline: 1.5px dashed #ffd166; outline-offset: 2px; }
</style>
