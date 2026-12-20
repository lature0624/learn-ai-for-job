<!-- M17-12b 零件檢測台的小圖（C1-3，2026-12-14）：把灰度照片或二值圖畫到原生畫布上；作答和講評共用。 -->
<template><div ref="box" class="pp" :style="{ aspectRatio: size.join(' / ') }"></div></template>

<script setup>
import { onMounted, ref, watch } from 'vue'
import { mkCanvas } from '../utils/simTone.js'

// px：照片；mask：量測結果（on 二值圖、fill 找到的零件），給了就畫二值圖
const props = defineProps({ size: { type: Array, required: true }, px: { type: Object, default: null }, mask: { type: Object, default: null } })
const box = ref(null)
let el = null // 原生畫布：模板裡寫 canvas 會被 uni-app 換成自己的組件

function draw() {
  if (!el) return
  const [w, h] = props.size, g = el.getContext('2d'), im = g.createImageData(w, h), m = props.mask
  for (let p = 0; p < w * h; p++) {
    let c = [14, 22, 40]
    if (m) c = m.fill && m.fill[p] ? (m.on[p] ? [255, 209, 102] : [176, 146, 78]) : m.on[p] ? [92, 108, 140] : c
    else if (props.px) c = [props.px[p] * 4, props.px[p] * 4, props.px[p] * 4]
    im.data.set([...c, 255], p * 4)
  }
  g.putImageData(im, 0, 0)
}
onMounted(() => {
  el = mkCanvas(...props.size)
  el.style.cssText = 'display:block;width:100%;height:100%'
  box.value.appendChild(el)
  draw()
})
watch(() => [props.px, props.mask], draw)
</script>

<style scoped>
.pp { width: 100%; border-radius: 6px; overflow: hidden; background: #0e1628; }
</style>
