<!-- M17-12b 字幕對時與混音（B0-2，2026-12-14）：① 對時：聽聲音、看波形，拖字幕塊的頭尾，改識別錯的字；② 位置：在豎屏畫面裡拖字幕、調字號；
     ③ 混音：逐句拉平人聲、壓低音樂、調總音量，讀數由聲音實時算出，改完馬上聽得到。三步可來回切換，作答中不提示對錯。 -->
<template>
  <div class="cpt">
    <div v-if="full" class="tabs"><div v-for="(n, i) in ['① 字幕', '② 位置', '③ 混音']" :key="n" :class="['tab', { on: step === i }]" :data-op="`step-${i}`" @click="go(i)">{{ n }}</div></div>

    <div class="top">
      <div v-if="step === 0" class="mon"><div class="mp" :style="{ backgroundImage: `url(/static/sim/${data.pic}.jpg)` }"></div><div class="mt"><span v-for="i in live" :key="i">{{ text(i) }}</span></div><b class="tc">{{ sec(t) }} 秒</b></div>
      <div v-if="state !== 'ok'" class="load" data-op="load" @click="state === 'fail' && load()">{{ state === 'fail' ? '声音没加载出来，点这里重试' : '声音加载中…' }}</div>
      <template v-else-if="step !== 1">
        <div ref="bar" class="bar" data-op="bar" @pointerdown.prevent="seekDown($event, bar, 0, data.total)">
          <div v-for="(c, i) in ans.cues" :key="i" :class="['seg', { on: i === n }]" :style="span(c, 0, data.total)">{{ i + 1 }}</div>
          <div class="head" :style="{ left: `${t / data.total * 100}%` }"></div>
        </div>
        <div class="row">
          <div class="bt play" data-op="play" @click="playing ? stop() : play(t >= data.total - 1 ? 0 : t, data.total)">{{ playing ? '停止' : '播放' }}</div>
          <div class="bt" data-op="one" @click="playOne">听第 {{ n + 1 }} 句</div>
        </div>
        <div v-if="full" class="row"><div v-for="s in SOLO" :key="s[0]" :class="['bt sm', { on: solo === s[0] }]" :data-op="`solo-${s[0] || 'all'}`" @click="setSolo(s[0])">{{ s[1] }}</div></div>
      </template>
    </div>

    <template v-if="step === 0">
      <div class="panel">
        <div class="dh">第 {{ n + 1 }} 句　{{ sec(cue.s) }} – {{ sec(cue.e) }} 秒</div>
        <div ref="strip" class="strip" data-op="strip" @pointerdown.prevent="seekDown($event, strip, win[0], win[1])">
          <div v-if="data.wave" class="wave"><i v-for="(v, i) in bars" :key="i" :style="{ height: `${Math.max(3, v * 100)}%` }"></i></div>
          <div v-else class="li nowave">这一关不显示波形，靠耳朵听</div>
          <template v-for="(c, i) in ans.cues" :key="i"><div v-if="c.e > win[0] && c.s < win[1]" :class="['cue', { on: i === n }]" :style="span(c, win[0], win[1])" :data-op="`cue-${i}`" @pointerdown.stop.prevent="cueDown($event, i, 'm')">
            <template v-if="i === n"><div class="h l" data-op="h-s" @pointerdown.stop.prevent="cueDown($event, i, 's')"></div><span>{{ i + 1 }}</span><div class="h r" data-op="h-e" @pointerdown.stop.prevent="cueDown($event, i, 'e')"></div></template><span v-else>{{ i + 1 }}</span>
          </div></template>
          <div v-if="t >= win[0] && t <= win[1]" class="head" :style="{ left: `${(t - win[0]) / (win[1] - win[0]) * 100}%` }"></div>
        </div>
        <div v-for="p in [['s', '出现'], ['e', '消失']]" :key="p[0]" class="row"><span class="n">{{ p[1] }}</span><div class="bt sm" :data-op="`${p[0]}-`" @click="nudge(p[0], -1)">早 0.05</div><div class="bt sm" :data-op="`${p[0]}+`" @click="nudge(p[0], 1)">晚 0.05</div><div class="bt sm" :data-op="`${p[0]}!`" @click="toHead(p[0])">设在白线</div></div>
        <div class="li">拖字幕块的两头改时间，拖中间整块移动；点空白处把白线移过去。</div>
        <template v-if="data.edit.includes('text')"><div class="dh">这一句的文字</div><div v-for="(o, i) in data.opts[n]" :key="i" :class="['opt', { on: cue.pick === i }]" :data-op="`opt-${i}`" @click="pick(i)">{{ o }}</div></template>
      </div>
      <div class="panel">
        <div class="dh">全部字幕一起移动</div>
        <div class="row"><div v-for="d in [-10, -1, 1, 10]" :key="d" class="bt sm" :data-op="`all${d}`" @click="all(d)">{{ d < 0 ? '早' : '晚' }} {{ Math.abs(d) / 20 }}</div></div>
        <div v-for="(c, i) in ans.cues" :key="i" :class="['cl', { on: i === n }]" :data-op="`cl-${i}`" @click="choose(i)"><b>{{ i + 1 }}</b><span class="ct">{{ text(i) }}</span><span class="cs">{{ sec(c.s) }}</span></div>
      </div>
    </template>

    <template v-else-if="step === 1">
      <div ref="phone" class="phone" data-op="phone" @pointerdown.prevent="capDown"><CaptionFrame :pic="data.pic" :oy="data.oy" :ui="data.ui" :fh="data.fh" :y="ans.y" :size="ans.size" :texts="[longest]" /></div>
      <div class="li">灰色部分是平台的标题和按钮，发布后会盖住画面。这里用最长的一句来看位置。</div>
      <div class="panel">
        <div class="row"><span class="n">上下</span><div class="bt" data-op="y-" @click="setY(ans.y - 0.5)">往上</div><div class="bt" data-op="y+" @click="setY(ans.y + 0.5)">往下</div></div>
        <div class="row"><span class="n">字号 <b>{{ ans.size }}%</b></span><div class="bt" data-op="size-" @click="setSize(-0.5)">小一点</div><div class="bt" data-op="size+" @click="setSize(0.5)">大一点</div></div>
      </div>
    </template>

    <template v-else>
      <div v-if="m" class="panel">
        <div class="dh">{{ solo === 'voice' ? '读数（只有人声）' : solo === 'music' ? '读数（只有音乐）' : '读数（全部声音）' }}</div>
        <div class="big"><div><b data-op="total">{{ m.total.toFixed(1) }}</b><span>整体响度 LUFS</span></div><div><b :class="{ bad: m.peak > 0 }">{{ m.peak.toFixed(1) }}</b><span>峰值 dB</span></div><div><b>{{ m.now[Math.min(m.now.length - 1, Math.floor(t))].toFixed(0) }}</b><span>白线处响度</span></div></div>
        <div v-if="data.parts" class="li">人声平均 <b>{{ m0.voice.toFixed(1) }}</b>　音乐：说话时 <b>{{ m0.speech.toFixed(1) }}</b>，没人说话时 <b>{{ m0.gap.toFixed(1) }}</b></div>
        <div v-else class="li">想知道人声或音乐各有多响，切到“只听人声”或“只听音乐”再看读数。</div>
      </div>
      <div class="panel">
        <div class="dh">每句人声的音量</div>
        <div class="chips"><div v-for="(v, i) in ans.clip" :key="i" :class="['chip', { on: i === n }]" :data-op="`line-${i}`" @click="choose(i)"><b>{{ i + 1 }}</b><span>{{ data.parts && m0 ? m0.rows[i].toFixed(0) : sign(v) }}</span></div></div>
        <div class="li">第 {{ n + 1 }} 句 <b>{{ sign(ans.clip[n]) }}</b></div>
        <div class="row"><div v-for="d in [-3, -1, 1, 3]" :key="d" class="bt sm" :data-op="`clip${d}`" @click="bump('clip', d)">{{ sign(d) }}</div></div>
      </div>
      <div class="panel">
        <template v-for="f in [['music', '音乐'], ['duck', '说话时再压低'], ['master', '总音量']]" :key="f[0]"><div class="li">{{ f[1] }} <b>{{ f[0] === 'duck' ? ans.duck : sign(ans[f[0]]) }}</b></div>
          <div class="row"><div v-for="d in [-3, -1, 1, 3]" :key="d" class="bt sm" :data-op="`${f[0]}${d}`" @click="bump(f[0], d)">{{ sign(d) }}</div></div></template>
        <div class="li">单位是 dB。改完可以马上播放来听。响度数字越接近 0 越响，比如 -16 比 -20 响。</div>
      </div>
    </template>

    <div class="panel"><div class="dh">发布要求</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
    <div class="li dim">口播由 AI 合成，音乐为自制。没有声音时，请调高媒体音量。</div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import CaptionFrame from './CaptionFrame.vue'
import { dragCue, loadSound, meter, mix, player, sec, shiftAll, showing, wave, windowOf } from '../utils/simCaption.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const SOLO = [['', '全部'], ['voice', '只听人声'], ['music', '只听音乐']]
const sign = (v) => (v > 0 ? `+${v}` : `${v}`)

const full = computed(() => props.data.edit.includes('mix'))
const step = ref(0)
const n = ref(0)
const t = ref(0)
const playing = ref(false)
const solo = ref(props.data.edit.includes('mix') ? 'voice' : '')
const state = ref('load')
const src = shallowRef(null)
const bar = ref(null)
const strip = ref(null)
const phone = ref(null)
const win = ref(windowOf(props.ans.cues[0], props.data.total))
const cue = computed(() => props.ans.cues[n.value])
const text = (i) => props.data.opts[i][props.ans.cues[i].pick]
const live = computed(() => showing(props.ans.cues, t.value))
const longest = computed(() => props.data.opts.map((_, i) => text(i)).reduce((a, b) => (b.length > a.length ? b : a)))
const bars = computed(() => (src.value && props.data.wave ? wave(src.value.v.x, win.value[0], win.value[1], 90).map((v) => Math.min(1, v * 2.4)) : []))
const params = computed(() => ({ clip: [...props.ans.clip], music: props.ans.music, duck: props.ans.duck, master: props.ans.master }))
const m = computed(() => (src.value && step.value === 2 ? meter(src.value, params.value, solo.value) : null))
const m0 = computed(() => (src.value && step.value === 2 ? meter(src.value, params.value) : null))
const span = (c, a, b) => ({ left: `${(c.s - a) / (b - a) * 100}%`, width: `${(c.e - c.s) / (b - a) * 100}%` })
const pl = player(() => { playing.value = false; t.value = end })
let end = 0
let raf = 0
let off = null
let wait = null
let tries = 0
let dead = false

async function load() {
  state.value = 'load'
  try {
    const s = await loadSound(props.data.src, props.data.music, tries)
    if (!dead) { src.value = s; state.value = 'ok' }
  } catch { tries += 1; if (!dead) state.value = 'fail' }
}
function tick() { if (!playing.value) return; t.value = pl.pos(); raf = requestAnimationFrame(tick) }
async function play(a, b) {
  if (!src.value) return
  cancelAnimationFrame(raf)
  end = b
  t.value = a
  if (await pl.play(mix(src.value, params.value, solo.value), a, b)) { playing.value = true; tick() }
}
function stop() { if (playing.value) t.value = pl.pos(); pl.stop(); playing.value = false; cancelAnimationFrame(raf) }
function playOne() { play(Math.max(0, cue.value.s - 10), Math.min(props.data.total, cue.value.e + 10)) }
/** 播放中改音量：稍等再從原位置接著播新的混音。 */
function refresh() { clearTimeout(wait); if (playing.value) wait = setTimeout(() => { if (playing.value) play(pl.pos(), end) }, 150) }
function setSolo(v) { solo.value = v; emit('fx', 'tap'); refresh() }
function go(i) { stop(); step.value = i; solo.value = i === 0 ? 'voice' : ''; emit('fx', 'tap') }
function choose(i) { n.value = i; win.value = windowOf(props.ans.cues[i], props.data.total); if (!playing.value) t.value = props.ans.cues[i].s; emit('fx', 'tap') }
/** 字幕被移到窗口外時，窗口跟過去。 */
function follow() { const c = cue.value; if (c.s < win.value[0] || c.e > win.value[1]) win.value = windowOf(c, props.data.total) }
function nudge(part, d) { if (props.locked) return; dragCue(cue.value, { ...cue.value }, part, d, props.data.total); follow(); emit('fx', 'tap') }
function toHead(part) { nudge(part, Math.round(t.value) - cue.value[part]) }
function all(d) { if (props.locked) return; shiftAll(props.ans.cues, d, props.data.total); win.value = windowOf(cue.value, props.data.total); emit('fx', 'snap') }
function pick(i) { if (props.locked) return; cue.value.pick = i; emit('fx', 'snap') }
function setY(v) { if (props.locked) return; props.ans.y = Math.min(100, Math.max(0, Math.round(v * 2) / 2)) }
function setSize(d) { if (props.locked) return; props.ans.size = Math.min(12, Math.max(2, props.ans.size + d)); emit('fx', 'tap') }
function bump(k, d) {
  if (props.locked) return
  const [a, b] = props.data.range[k], v = Math.min(b, Math.max(a, (k === 'clip' ? props.ans.clip[n.value] : props.ans[k]) + d))
  if (k === 'clip') props.ans.clip[n.value] = v
  else props.ans[k] = v
}

/** 跟手拖動：move 收到指針事件，鬆手時調 done。 */
function track(move, done) {
  if (off) off()
  const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up); off = null; if (done) done() }
  off = up
  window.addEventListener('pointermove', move)
  window.addEventListener('pointerup', up)
  window.addEventListener('pointercancel', up)
}
function seekDown(ev, el, a, b) {
  stop()
  const r = el.getBoundingClientRect(), move = (e) => { t.value = Math.min(b, Math.max(a, a + (e.clientX - r.left) / r.width * (b - a))) }
  move(ev)
  track(move)
}
function cueDown(ev, i, part) {
  if (i !== n.value) { choose(i); return }
  if (props.locked) return
  const c = cue.value, from = { ...c }, k = (win.value[1] - win.value[0]) / strip.value.getBoundingClientRect().width
  track((e) => dragCue(c, from, part, Math.round((e.clientX - ev.clientX) * k), props.data.total), () => { follow(); emit('fx', 'snap') })
}
function capDown(ev) {
  if (props.locked) return
  const y = props.ans.y, H = phone.value.getBoundingClientRect().height
  track((e) => setY(y + (e.clientY - ev.clientY) / H * 100), () => emit('fx', 'snap'))
}
watch(params, refresh)
onMounted(load)
onBeforeUnmount(() => { dead = true; clearTimeout(wait); if (off) off(); stop(); pl.close() })
</script>

<style scoped>
.cpt { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.tabs, .row { display: flex; gap: 8px; align-items: center; }
.tab { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 15px; cursor: pointer; } .tab.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.top { position: sticky; top: var(--window-top, 0px); z-index: 5; display: flex; flex-direction: column; gap: 8px; padding-bottom: 8px; background: #0b1224; border-radius: 10px; }
.mon { position: relative; height: 104px; border-radius: 10px; overflow: hidden; background: #d9dadd; } .mp { position: absolute; inset: 0; background-size: 150px; background-position: center 35%; background-repeat: no-repeat; opacity: .75; }
.mt { position: absolute; left: 0; right: 0; bottom: 10px; display: flex; flex-direction: column; align-items: center; color: #fff; font-size: 19px; line-height: 26px; font-weight: 700; white-space: nowrap; text-shadow: 0 0 3px #000, 1px 1px 1px #000, -1px -1px 1px #000, 1px -1px 1px #000, -1px 1px 1px #000; } .tc { position: absolute; left: 8px; top: 8px; padding: 2px 8px; border-radius: 6px; background: rgba(10,16,32,.72); color: #fff; font-size: 12px; font-weight: 400; font-variant-numeric: tabular-nums; }
.load { min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; font-size: 14px; color: #cfd8ea; background: #17203a; }
.bar, .strip { position: relative; touch-action: none; cursor: pointer; user-select: none; -webkit-user-select: none; border-radius: 8px; background: #17203a; overflow: hidden; } .bar { height: 44px; } .strip { height: 132px; }
.seg { position: absolute; top: 10px; height: 24px; box-sizing: border-box; border: 1px solid #0b1224; border-radius: 5px; background: #4a5a86; font-size: 12px; display: flex; align-items: center; justify-content: center; } .seg.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.head { position: absolute; top: 0; bottom: 0; width: 2px; margin-left: -1px; background: #fff; pointer-events: none; }
.wave { position: absolute; left: 0; right: 0; top: 4px; height: 70px; display: flex; align-items: center; pointer-events: none; } .wave i { flex: 1; margin: 0 .5px; border-radius: 1px; background: #7fe0ae; } .nowave { position: absolute; left: 0; right: 0; top: 24px; text-align: center; pointer-events: none; }
.cue { position: absolute; top: 80px; height: 46px; box-sizing: border-box; border: 1px solid #0b1224; border-radius: 8px; background: #4a5a86; display: flex; align-items: center; justify-content: center; font-size: 13px; overflow: hidden; } .cue.on { background: #ffd166; color: #1a1f26; font-weight: 700; justify-content: space-between; z-index: 2; cursor: grab; } .h { width: min(34px, 36%); height: 100%; background: rgba(26,31,38,.28); cursor: ew-resize; position: relative; } .h::after { content: ''; position: absolute; left: 50%; top: 14px; bottom: 14px; width: 2px; background: #1a1f26; }
.bt { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.16); font-size: 14px; cursor: pointer; user-select: none; -webkit-user-select: none; white-space: nowrap; } .bt.sm { font-size: 13px; } .bt.on { background: #ffd166; color: #1a1f26; font-weight: 700; } .bt.play { background: #7c5cf0; font-weight: 700; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 8px; } .dh { font-weight: 700; font-size: 14px; } .li { line-height: 1.7; color: #cfd8ea; font-size: 13px; } .li b { color: #ffd166; } .dim { font-size: 12px; }
.n { width: 40px; flex-shrink: 0; font-size: 13px; } .n b { color: #ffd166; } .phone + .li + .panel .n { width: 84px; }
.opt, .cl { min-height: 44px; box-sizing: border-box; padding: 8px 12px; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 15px; display: flex; align-items: center; cursor: pointer; } .opt.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.cl { gap: 10px; font-size: 13px; } .cl.on { outline: 2px solid #ffd166; } .cl b { color: #ffd166; } .ct { flex: 1; } .cs { font-variant-numeric: tabular-nums; color: #cfd8ea; }
.phone { width: min(100%, 32vh); min-width: 200px; align-self: center; touch-action: none; cursor: grab; }
.big { display: flex; gap: 8px; } .big div { flex: 1; padding: 8px 4px; border-radius: 10px; background: rgba(0,0,0,.28); display: flex; flex-direction: column; align-items: center; } .big b { font-size: 22px; font-variant-numeric: tabular-nums; } .big b.bad { color: #ffb199; } .big span { font-size: 12px; color: #cfd8ea; }
.chips { display: flex; gap: 6px; } .chip { flex: 1; min-height: 48px; border-radius: 10px; background: rgba(255,255,255,.12); display: flex; flex-direction: column; align-items: center; justify-content: center; cursor: pointer; } .chip span { font-size: 12px; } .chip.on { background: #ffd166; color: #1a1f26; }
@media (max-width: 350px) { .mt { font-size: 17px; } .bt { font-size: 13px; } .bt.sm { font-size: 12px; } .row { gap: 6px; } }
</style>
