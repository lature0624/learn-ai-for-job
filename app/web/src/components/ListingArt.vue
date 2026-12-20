<!-- M17-12b 電商主圖的畫面（2026-12-14）：按固定寬度 w 像素畫出搜索主圖或白底圖；編輯區、縮略圖、講評共用。縮略圖由外層用 transform 縮小，避免瀏覽器最小字號影響。 -->
<template>
  <div class="art" :style="{ width: w + 'px', height: w + 'px', background: bg }">
    <div v-if="white && a.white.border" class="bd" :style="{ borderWidth: w * 0.025 + 'px' }"></div>
    <div v-if="!white || a.white.shadow" class="sh" :style="shadow"></div>
    <img class="pd" :src="`static/sim/listing/${d.img}.webp`" :alt="d.name" :style="at(pb)" draggable="false" />
    <template v-if="!white">
      <div v-for="t in texts" :key="t.k" :class="['tx', t.k]" :style="{ ...at(t.b), fontSize: (t.size * w) / 100 + 'px', color: d.inks[a.ink] }"><div v-for="(l, i) in t.ls" :key="i">{{ l }}</div></div>
      <template v-if="cover">
        <div :class="['bg', d.rule.badge]" :style="{ ...at(z.badge), fontSize: w * 0.042 + 'px' }">限时活动</div>
        <div class="bar" :style="{ ...at(z.bar), fontSize: w * 0.05 + 'px' }"><span>到手价 ¥39</span><span>立即购买</span></div>
      </template>
    </template>
    <div v-else-if="a.white.mark" class="mk" :style="{ fontSize: w * 0.05 + 'px' }">小满家居旗舰店</div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { lineText, prodBox, textBox, textLines, zonesOf } from '../utils/simListing.js'

const props = defineProps({ d: { type: Object, required: true }, a: { type: Object, required: true }, w: { type: Number, default: 400 }, white: { type: Boolean, default: false }, cover: { type: Boolean, default: false } })
const z = computed(() => zonesOf(props.d.rule))
const pb = computed(() => prodBox(props.d.ar, props.white ? props.a.white : props.a.prod))
const bg = computed(() => { if (props.white) return props.d.whites[props.a.white.bg]; const [x, y] = props.d.bgs[props.a.bg]; return `linear-gradient(180deg, ${x}, ${y})` })
const at = (b) => ({ left: (b.x * props.w) / 100 + 'px', top: (b.y * props.w) / 100 + 'px', width: (b.w * props.w) / 100 + 'px', height: (b.h * props.w) / 100 + 'px' })
const shadow = computed(() => ({ ...at({ x: pb.value.x + pb.value.w * 0.06, y: pb.value.y + pb.value.h * 0.91, w: pb.value.w * 0.88, h: pb.value.h * 0.14 }) }))
const texts = computed(() => [['t1', 'line'], ['t2', 'sub']].filter(([, c]) => props.a[c]).map(([k, c]) => {
  const t = lineText(props.d.lines, props.a[c]), e = props.a[k]
  return { k, size: e.size, b: textBox(t, e), ls: textLines(t, e.rows) }
}))
</script>

<style scoped>
.art { position: relative; overflow: hidden; user-select: none; -webkit-user-select: none; }
.art > div, .pd { position: absolute; pointer-events: none; }
.pd { display: block; }
.sh { border-radius: 50%; background: radial-gradient(closest-side, rgba(0,0,0,.42), rgba(0,0,0,0)); }
.tx { line-height: 1.25; white-space: nowrap; font-family: 'PingFang SC', 'Microsoft YaHei', 'Noto Sans CJK SC', sans-serif; } .t1 { font-weight: 800; } .t2 { font-weight: 500; }
.bg { display: flex; align-items: center; justify-content: center; background: #e0313f; color: #fff; font-weight: 700; white-space: nowrap; } .bg.l { border-radius: 0 0 12% 0; } .bg.r { border-radius: 0 0 0 12%; }
.bar { display: flex; align-items: center; justify-content: space-between; padding: 0 4%; box-sizing: border-box; background: #c81e2c; color: #fff; font-weight: 700; white-space: nowrap; }
.bd { inset: 0; border-style: solid; border-color: #f08c00; box-sizing: border-box; }
.mk { right: 4%; bottom: 4%; color: rgba(30,40,55,.45); font-weight: 700; white-space: nowrap; }
</style>
