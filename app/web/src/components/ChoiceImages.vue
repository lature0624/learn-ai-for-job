<!-- M16-3 選擇題題內圖片（2026-12-13）：1 張滿寬、2–4 張兩列；放大鏡在圖下方，不遮擋圖中細節；pickable 時點圖即選（選項就是圖）；載入失敗可點重試。 -->
<template>
  <view :class="['ci', { one: images.length === 1, light }]">
    <view v-for="(m, k) in images" :key="m.url" :class="['c', { on: pickable && picked.includes(k) }]" @click="pickable ? $emit('pick', k) : zoom(k)">
      <image v-if="!bad[k]" class="im" :src="src(m, k)" mode="aspectFit" @error="bad[k] = true" />
      <view v-else class="im retry" @click.stop="again(k)"><text>图片没载入，点这里重试</text></view>
      <view class="foot"><text class="lb">{{ images.length > 1 ? imgLabel(m.label) : '' }}</text><text v-if="pickable" class="ck">{{ picked.includes(k) ? '✓ 已选' : '点选' }}</text><view class="zm" @click.stop="zoom(k)">🔍{{ images.length > 1 ? '' : ' 看大图' }}</view></view>
    </view>
  </view>
</template>

<script setup>
import { reactive } from 'vue'
import { imgLabel } from '../utils/practice.js'

const props = defineProps({ images: { type: Array, required: true }, picked: { type: Array, default: () => [] }, pickable: Boolean, light: Boolean })
defineEmits(['pick'])
const bad = reactive({})
const tries = reactive({})
const src = (m, k) => (tries[k] ? `${m.url}${m.url.includes('?') ? '&' : '?'}r=${tries[k]}` : m.url)
function again(k) { tries[k] = (tries[k] || 0) + 1; bad[k] = false }
function zoom(k) { uni.previewImage({ urls: props.images.map(src), current: src(props.images[k], k) }) }
</script>

<style scoped>
.ci { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; } .ci.one { grid-template-columns: 1fr; }
.c { position: relative; border-radius: 14px; overflow: hidden; background: rgba(255,255,255,.1); border: 2px solid rgba(255,255,255,.16); transition: transform .12s, border-color .12s; box-sizing: border-box; min-width: 0; }
.c:active { transform: scale(.985); } .c.on { border-color: #ffd166; box-shadow: 0 0 0 2px rgba(255,209,102,.4); }
.im { display: block; width: 100%; height: 38vw; max-height: 230px; } .one .im { height: 62vw; max-height: 380px; }
.retry { display: flex; align-items: center; justify-content: center; padding: 8px; box-sizing: border-box; font-size: 13px; color: #ffd166; text-align: center; }
.foot { display: flex; align-items: center; gap: 4px; min-height: 44px; padding: 0 0 0 8px; font-size: 14px; color: #fff; font-weight: 700; } .ck { white-space: nowrap; font-size: 12px; font-weight: 400; color: #cbd5ea; } .on .ck { color: #ffd166; font-weight: 700; }
.lb { flex: 1; white-space: nowrap; } .zm { min-width: 44px; height: 44px; padding: 0 8px; box-sizing: border-box; display: flex; align-items: center; justify-content: center; font-size: 13px; font-weight: 400; }
.light .c { border-color: #dfe4ea; background: #f5f6f8; } .light .foot { color: #1a1f26; } .light .ck { color: #5c6169; } .light .c.on { border-color: #1d4ea0; box-shadow: 0 0 0 2px rgba(29,78,160,.2); } .light .on .ck { color: #1d4ea0; } .light .im { height: 30vw; max-height: 180px; } .light.one .im { height: 46vw; max-height: 260px; }
</style>
