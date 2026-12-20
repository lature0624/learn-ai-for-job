<!-- M17-12b 摳圖合成的講評（2026-12-14）：描邊對照（綠＝真實輪廓，紅＝自己的描邊），成品和參考成品可切換比較。正式題結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div class="t">描边对照</div>
    <div class="ph">
      <img class="pic" :src="m.photos[m.mine.photo].src" alt="产品照" />
      <svg class="pic" viewBox="0 0 1000 1000">
        <path v-for="(p, i) in m.real" :key="`r${i}`" :d="pathD(p)" fill="none" stroke="#12b04a" stroke-width="5" />
        <path v-for="(p, i) in m.path" :key="`p${i}`" :d="pathD(p)" fill="none" stroke="#e0313f" stroke-width="2.5" />
      </svg>
    </div>
    <div class="lg">绿线是真实边缘，红线是你描的。</div>
    <div class="t">成品对比</div>
    <div class="two"><div v-for="(n, k) in NAMES" :key="k" :class="['bt', { on: show === k }]" :data-op="`rv-${k}`" @click="show = k">{{ n }}</div></div>
    <div class="cam" :style="{ aspectRatio: `${m.w} / ${m.h}` }"><div ref="cv" class="cv"></div><div v-if="fail" class="load" @click="load">图片没加载出来，点这里重试</div></div>
    <div v-if="show === 'ref'" class="lg">参考成品只是一种摆法，放在桌面别处、大小和影子跟着配好也算对。</div>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { compose, cutout, loadImg, pathD } from '../utils/simMatte.js'

const props = defineProps({ m: { type: Object, required: true } })
const NAMES = { mine: '你的成品', ref: '参考成品' }
const show = ref('mine')
const fail = ref(false)
const cv = ref(null)
let el = null
let dead = false
let tries = 0

async function load() {
  fail.value = false
  const who = show.value, row = props.m[who]
  try {
    const [scene, photo] = await Promise.all([loadImg(props.m.scene, tries), loadImg(props.m.photos[row.photo].src, tries)])
    if (dead || who !== show.value) return
    compose(el.getContext('2d'), props.m, row, scene, cutout(photo, row.cuts[row.photo], row.temp, row.bright))
  } catch { tries += 1; fail.value = true }
}
onMounted(() => {
  el = Object.assign(document.createElement('canvas'), { width: props.m.w, height: props.m.h })
  el.style.cssText = 'display:block;width:100%;height:100%'
  cv.value.appendChild(el)
  load()
})
watch(show, load)
onBeforeUnmount(() => { dead = true })
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 10px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; }
.t { font-size: 14px; font-weight: 700; } .lg { font-size: 13px; line-height: 1.6; color: #4a5059; }
.ph { position: relative; width: 100%; max-width: 440px; align-self: center; aspect-ratio: 1; border-radius: 10px; overflow: hidden; background: #e6e6e6; } .pic { position: absolute; inset: 0; display: block; width: 100%; height: 100%; }
.cam { position: relative; width: 100%; border-radius: 10px; overflow: hidden; background: #e6e6e6; } .cv { position: absolute; inset: 0; } .load { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; font-size: 14px; background: #e6e6e6; }
.two { display: flex; gap: 8px; } .bt { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: #edeff3; font-size: 14px; cursor: pointer; } .bt.on { background: #1a1f26; color: #fff; font-weight: 700; }
</style>
