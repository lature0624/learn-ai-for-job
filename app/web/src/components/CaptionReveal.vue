<!-- M17-12b 字幕與混音的講評（2026-12-14）：逐句對照自己的字幕和說話時間，畫面位置和混音可切換「你的／參考做法」並播放。正式題結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div class="two"><div v-for="(n, k) in { mine: '你的', good: '参考做法' }" :key="k" :class="['bt', { on: who === k }]" :data-op="`rv-${k}`" @click="pickWho(k)">{{ n }}</div></div>
    <div class="line"><div v-for="(c, i) in m.at" :key="`a${i}`" class="sp" :style="span(c[0], c[1])"></div><div v-for="(c, i) in m[who].cues" :key="`c${i}`" class="cu" :style="span(c.s, c.e)">{{ i + 1 }}</div><div v-if="playing" class="head" :style="{ left: `${t / m.total * 100}%` }"></div></div>
    <div class="lg">绿色是实际说话的时间，深色是字幕。</div>
    <div class="bt play" data-op="rv-play" @click="toggle">{{ busy ? '声音加载中…' : fail ? '没加载出来，点这里重试' : playing ? '停止' : `播放${who === 'mine' ? '你的' : '参考做法'}` }}</div>
    <div class="cols">
      <div v-if="m.level > 1" class="ph"><CaptionFrame :pic="m.pic" :oy="m.oy" :ui="m.ui" :fh="m.fh" :y="m[who].y" :size="m[who].size" :texts="[longest]" /></div>
      <div class="tx"><div v-for="(c, i) in m.mine.cues" :key="i" class="lg"><b>{{ i + 1 }}</b> {{ m.opts[i][m.good.cues[i].pick] }}<i v-if="c.pick !== m.good.cues[i].pick">你选的：{{ m.opts[i][c.pick] }}</i></div></div>
    </div>
    <div v-if="m.level > 1" class="lg">音乐 {{ m[who].music }} dB，说话时再压低 {{ m[who].duck }} dB，总音量 {{ m[who].master }} dB；各句人声 {{ m[who].clip.join('、') }} dB。</div>
    <div v-if="who === 'good'" class="lg">参考做法只是其中一种，符合要求的其他数值也算对。</div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import CaptionFrame from './CaptionFrame.vue'
import { loadSound, mix, player } from '../utils/simCaption.js'

const props = defineProps({ m: { type: Object, required: true } })
const who = ref('mine')
const playing = ref(false)
const busy = ref(false)
const fail = ref(false)
const t = ref(0)
const longest = computed(() => props.m[who.value].cues.map((c, i) => props.m.opts[i][c.pick]).reduce((a, b) => (b.length > a.length ? b : a)))
const span = (a, b) => ({ left: `${a / props.m.total * 100}%`, width: `${(b - a) / props.m.total * 100}%` })
const pl = player(() => { playing.value = false })
let src = null
let raf = 0
let tries = 0
let dead = false

function tick() { if (!playing.value) return; t.value = pl.pos(); raf = requestAnimationFrame(tick) }
function stop() { pl.stop(); playing.value = false; cancelAnimationFrame(raf) }
function pickWho(k) { stop(); who.value = k }
async function toggle() {
  if (busy.value) return
  if (playing.value) { stop(); return }
  busy.value = !src
  fail.value = false
  try {
    src = src || await loadSound(props.m.src, props.m.music, tries)
    if (!dead && await pl.play(mix(src, props.m[who.value]), 0, props.m.total)) { playing.value = true; tick() }
  } catch { tries += 1; fail.value = true }
  busy.value = false
}
onBeforeUnmount(() => { dead = true; stop(); pl.close() })
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 10px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; } .lg { font-size: 13px; line-height: 1.6; color: #4a5059; } .lg i { display: block; font-style: normal; color: #a32020; }
.two { display: flex; gap: 8px; } .bt { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: #edeff3; font-size: 14px; cursor: pointer; } .bt.on { background: #1a1f26; color: #fff; font-weight: 700; } .bt.play { flex: none; background: #6a48e0; color: #fff; font-weight: 700; }
.line { position: relative; height: 56px; border-radius: 8px; background: #edeff3; overflow: hidden; } .sp { position: absolute; top: 6px; height: 16px; border-radius: 4px; background: #2f9e68; } .cu { position: absolute; top: 28px; height: 22px; box-sizing: border-box; border: 1px solid #edeff3; border-radius: 4px; background: #33405f; color: #fff; font-size: 12px; display: flex; align-items: center; justify-content: center; } .head { position: absolute; top: 0; bottom: 0; width: 2px; background: #c2264b; }
.cols { display: flex; gap: 12px; align-items: flex-start; } .ph { width: 132px; flex-shrink: 0; } .tx { flex: 1; display: flex; flex-direction: column; gap: 6px; }
</style>
