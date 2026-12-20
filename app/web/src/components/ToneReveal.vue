<!-- M17-12b 調色與裁切的講評（2026-12-14）：自己的和參考的封面、橫幅切換對照，旁邊放樣片。正式題結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div class="two"><div v-for="(n, k) in { mine: '你的', good: '参考做法' }" :key="k" :class="['bt', { on: who === k }]" :data-op="`rv-${k}`" @click="who = k">{{ n }}</div></div>
    <div class="pics">
      <div class="one"><div ref="c1" class="fr" :style="{ width: '180px', aspectRatio: m.cover.ar.join(' / ') }"></div><span>封面</span></div>
      <div v-if="m.level > 1" class="one"><div ref="c2" class="fr" :style="{ width: '280px', aspectRatio: m.banner.ar.join(' / ') }"><b v-if="m[who].ink >= 0" :style="{ ...zone, color: m.inks[m[who].ink] }">新品上市</b></div><span>横幅</span></div>
      <div v-if="m.level > 1" class="one"><div class="fr" style="width: 180px; aspect-ratio: 3 / 2"><img class="im" :src="m.ref" alt="样片" /></div><span>样片</span></div>
    </div>
    <div v-if="fail" class="lg" @click="load">图片没加载出来，点这里重试。</div>
    <div v-if="who === 'good'" class="lg">参考做法只是一种裁法，符合要求的其他大小和位置也算对。</div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { loadImg } from '../utils/simMatte.js'
import { mkCanvas, paint, toned } from '../utils/simTone.js'

const props = defineProps({ m: { type: Object, required: true } })
const who = ref('mine')
const fail = ref(false)
const c1 = ref(null)
const c2 = ref(null)
const zone = computed(() => { const [a, b, c, d] = props.m.banner.zone; return { left: `${a * 100}%`, top: `${b * 100}%`, width: `${(c - a) * 100}%`, height: `${(d - b) * 100}%` } })
const els = []
let tries = 0
let dead = false

async function load() {
  fail.value = false
  try {
    const img = await loadImg(props.m.src, tries)
    if (dead) return
    const a = props.m[who.value], pic = toned(img, a, img.width)
    ;[[c1, 'cover', 540], [c2, 'banner', 840]].forEach(([box, k, w], i) => {
      if (!box.value) return
      const [p, q] = props.m[k].ar
      if (!els[i]) { els[i] = mkCanvas(w, w * q / p); els[i].style.cssText = 'display:block;width:100%;height:100%'; box.value.prepend(els[i]) }
      paint(els[i].getContext('2d'), pic, a[k], a.rot, { x: 0, y: 0, w: els[i].width, h: els[i].height }, props.m.ph)
    })
  } catch { tries += 1; fail.value = true }
}
onMounted(load)
watch(who, load)
onBeforeUnmount(() => { dead = true })
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 10px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; } .lg { font-size: 13px; line-height: 1.6; color: #4a5059; }
.two { display: flex; gap: 8px; } .bt { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: #edeff3; font-size: 14px; cursor: pointer; } .bt.on { background: #1a1f26; color: #fff; font-weight: 700; }
.pics { display: flex; flex-wrap: wrap; gap: 12px; justify-content: center; align-items: flex-end; } .one { max-width: 100%; } .one span { display: block; text-align: center; font-size: 13px; line-height: 24px; }
.fr { position: relative; max-width: 100%; overflow: hidden; border-radius: 8px; background: #e6e6e6; } .fr b { position: absolute; display: flex; align-items: center; justify-content: center; font-size: 20px; white-space: nowrap; } .im { display: block; width: 100%; height: 100%; object-fit: cover; }
</style>
