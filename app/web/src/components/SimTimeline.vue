<!-- M16 口播粗剪（2026-12-13）：監看窗播放當前剪輯（配音＋人物或補充畫面＋字幕），片段可拖動排序、上移下移、刪除和恢復，
     點片段右側格子配補充畫面。作答中不提示對錯。 -->
<template>
  <div class="tl">
    <div class="mon">
      <div class="pic"><div ref="screen" class="vid" /><span v-if="!cur || !clipOf(cur.id)" class="emo">{{ curB ? icon(curB) : '🎬' }}</span><span class="cap">{{ !cur ? data.title : curB ? `画面：${curB}` : '口播出镜' }}</span></div>
      <div class="sub">{{ cur ? segOf[cur.id].text : '点播放，检查成片是否通顺' }}</div>
      <div class="bar"><i :style="{ width: pct + '%' }" /></div>
    </div>
    <div class="ctl">
      <div class="play" @click="toggle">{{ loading ? '加载中…' : playing ? '⏸ 暂停' : '▶ 播放' }}</div>
      <div class="rate" @click="rate = rate === 1 ? 2 : 1">{{ rate }}×</div>
      <div :class="['sec', { over: sec > data.max_sec }]">{{ sec }} / {{ data.max_sec }} 秒</div>
    </div>

    <div v-if="warn" class="warn">{{ warn }}</div>

    <div class="track">
      <div v-for="(id, i) in ans.order" :key="id" :data-i="i" :class="['clip', { now: cur && cur.id === id, drag: dragI === i }]">
        <div class="grip" @pointerdown.prevent="gripDown($event, i)">⠿</div>
        <div class="body"><div class="wave"><i v-for="(h, k) in waves[id]" :key="k" :style="{ height: h + '%' }" /></div>
          <div class="txt">{{ segOf[id].text }}</div><div class="dur">{{ segOf[id].dur }} 秒</div></div>
        <div v-if="data.brolls.length" :class="['slot', { on: ans.broll[id] }]" @click="bin = bin === id ? '' : id">{{ ans.broll[id] ? icon(nameOf[ans.broll[id]]) : '＋画面' }}</div>
        <div class="ops"><div @click="mv(i, -1)">▲</div><div @click="mv(i, 1)">▼</div><div class="cut" @click="cut(id)">✂</div></div>
        <div v-if="bin === id" class="bin">
          <div v-for="b in data.brolls" :key="b.id" :class="['shot', { on: ans.broll[id] === b.id }]" @click="setB(id, b.id)"><span>{{ icon(b.name) }}</span>{{ b.name }}</div>
        </div>
      </div>
      <div v-if="!ans.order.length" class="tip">时间线空了，从下面恢复片段。</div>
    </div>

    <div v-if="gone.length" class="trash"><div class="dh">已剪掉（点一下恢复）</div>
      <div v-for="id in gone" :key="id" class="g" @click="back(id)">↩ {{ segOf[id].text }}</div></div>
    <div class="spec"><div class="dh">剪辑要求</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { brollIcon as icon, moveItem, segAt, totalSec } from '../utils/sim.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const segOf = computed(() => Object.fromEntries(props.data.segs.map((s) => [s.id, s])))
const nameOf = computed(() => Object.fromEntries(props.data.brolls.map((b) => [b.id, b.name])))
const gone = computed(() => props.data.segs.map((s) => s.id).filter((id) => !props.ans.order.includes(id)))
const sec = computed(() => totalSec(props.ans.order, props.data.segs))
// 波形按文字內容生成（裝飾）：停頓類文字畫成低平
const waves = computed(() => Object.fromEntries(props.data.segs.map((s) => [s.id, Array.from({ length: 28 }, (_, i) => {
  const c = s.text.charCodeAt(i % s.text.length)
  return '……（），。？'.includes(s.text[i % s.text.length]) ? 12 : 30 + ((c * (i + 7)) % 65)
})])))
const bin = ref('')
const t = ref(0)
const playing = ref(false)
const dragI = ref(-1)
const cur = computed(() => (playing.value || t.value > 0 ? segAt(props.ans.order, props.data.segs, t.value) : null))
const curB = computed(() => (cur.value && nameOf.value[props.ans.broll[cur.value.id]]) || '')
const pct = computed(() => (sec.value ? Math.min(100, (t.value / sec.value) * 100) : 0))
// 2026-12-20：每條片段一段真實配音，畫面為口播人物或所配的補充畫面；進度跟著聲音走。文件由 tools/exam_art/timeline_build.py 生成
const src = (id, ext) => `/static/sim/timeline/${id}.${ext}`
const brollV = computed(() => Object.fromEntries(props.data.brolls.map((b) => [b.id, b.v])))
const clipOf = (id) => brollV.value[props.ans.broll[id]] || props.data.host || ''
const screen = ref(null)
const rate = ref(1)
const loading = ref(false)
const warn = ref('')
const vids = {}
let au = null, run = 0, raf = 0

/** 取得某段影片的播放元素（各建一個、預先加載，換片段時不黑屏）。 */
function vidOf(id) {
  if (!vids[id]) {
    const v = document.createElement('video')
    Object.assign(v, { src: src(id, 'mp4'), muted: true, loop: true, playsInline: true, preload: 'auto' })
    v.setAttribute('playsinline', ''); v.setAttribute('muted', '')
    v.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;object-fit:cover;visibility:hidden'
    screen.value.appendChild(v)
    vids[id] = v
  }
  return vids[id]
}
function show(id, go) {
  if (!screen.value) return
  if (id) vidOf(id)
  for (const k of Object.keys(vids)) {
    const on = k === id
    if (on && vids[k].style.visibility === 'hidden') vids[k].currentTime = 0
    vids[k].style.visibility = on ? 'visible' : 'hidden'
    if (on && go) { vids[k].playbackRate = rate.value; vids[k].play().catch(() => {}) } else vids[k].pause()
  }
}
function stop() {
  run += 1; playing.value = false; loading.value = false
  cancelAnimationFrame(raf)
  if (au) { au.onended = au.onerror = null; au.pause() }
  Object.values(vids).forEach((v) => v.pause())
}
function reset() { stop(); t.value = 0; show('', false) }
async function playAt(i, inner) {
  const me = ++run
  const id = props.ans.order[i]
  if (!id) return reset()
  const acc = totalSec(props.ans.order.slice(0, i), props.data.segs)
  t.value = acc + inner
  show(clipOf(id), true)
  cancelAnimationFrame(raf)
  au.onended = () => { if (me === run) playAt(i + 1, 0) }
  au.onerror = () => { if (me === run) { stop(); warn.value = '声音没有加载出来，请检查网络后再点播放。' } }
  au.src = src(segOf.value[id].a, 'mp3')
  loading.value = true
  try {
    if (inner) au.currentTime = inner
    au.defaultPlaybackRate = au.playbackRate = rate.value
    await au.play()
  } catch { if (me === run) au.onerror(); return }
  if (me !== run) return
  loading.value = false
  const next = segOf.value[props.ans.order[i + 1]]
  if (next) fetch(src(next.a, 'mp3')).catch(() => {}) // 先取下一句，銜接更順
  const tick = () => { if (me !== run) return; t.value = Math.min(acc + au.currentTime, acc + segOf.value[id].dur - 0.01); raf = requestAnimationFrame(tick) }
  tick()
}
function toggle() {
  if (playing.value) return stop()
  if (!props.ans.order.length) return
  if (!props.data.segs[0].a) { warn.value = '这一局没有声音素材，请重新开一局。'; return }
  warn.value = ''
  if (!au) au = new Audio()
  const c = segAt(props.ans.order, props.data.segs, t.value) || { i: 0, inner: 0, id: props.ans.order[0] }
  playing.value = true
  playAt(c.i, c.inner * segOf.value[c.id].dur)
}
watch(rate, (r) => { if (au) au.playbackRate = r; Object.values(vids).forEach((v) => { v.playbackRate = r }) })
onMounted(() => { if (props.data.host) [props.data.host, ...props.data.brolls.map((b) => b.v)].filter(Boolean).forEach(vidOf) })
function edit(order) { if (props.locked) return; reset(); props.ans.order = order; emit('fx', 'tap') }
function mv(i, d) { edit(moveItem(props.ans.order, i, i + d)) }
function cut(id) { if (bin.value === id) bin.value = ''; edit(props.ans.order.filter((x) => x !== id)); if (!props.locked) props.ans.broll[id] = '' }
function back(id) { edit([...props.ans.order, id]) }
/** 配畫面：同一畫面只能用一次；再點一次取消。 */
function setB(id, b) {
  if (props.locked) return
  const same = props.ans.broll[id] === b
  for (const k of Object.keys(props.ans.broll)) if (props.ans.broll[k] === b) props.ans.broll[k] = ''
  props.ans.broll[id] = same ? '' : b
  bin.value = ''
  emit('fx', 'snap')
}
function gripDown(ev, i) {
  if (props.locked) return
  bin.value = ''
  dragI.value = i
  window.addEventListener('pointermove', gripMove)
  window.addEventListener('pointerup', gripUp)
  window.addEventListener('pointercancel', gripUp)
}
function gripMove(ev) {
  const el = document.elementFromPoint(ev.clientX, ev.clientY)
  const c = el && el.closest && el.closest('[data-i]')
  const to = c ? Number(c.dataset.i) : -1
  if (to < 0 || to === dragI.value) return
  const r = c.getBoundingClientRect() // 越過目標中線才換位，避免高度不同時來回跳
  if (to > dragI.value ? ev.clientY < r.top + r.height / 2 : ev.clientY > r.top + r.height / 2) return
  edit(moveItem(props.ans.order, dragI.value, to))
  dragI.value = to
}
function gripUp() {
  dragI.value = -1
  window.removeEventListener('pointermove', gripMove)
  window.removeEventListener('pointerup', gripUp)
  window.removeEventListener('pointercancel', gripUp)
}
onBeforeUnmount(() => { stop(); gripUp() })
</script>

<style scoped>
.tl { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.mon { border-radius: 12px; overflow: hidden; background: #05070d; box-shadow: 0 12px 30px rgba(0,0,0,.5); }
.pic { position: relative; aspect-ratio: 16 / 9; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px; background: radial-gradient(circle at 50% 30%, #274472, #0b1224 75%); }
.vid { position: absolute; inset: 0; } .cap { position: absolute; left: 8px; top: 8px; padding: 2px 8px; border-radius: 6px; background: rgba(0,0,0,.55); }
.rate { width: 52px; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 12px; background: rgba(255,255,255,.12); font-weight: 700; cursor: pointer; } .warn { font-size: 13px; color: #ffb199; }
.emo { position: relative; font-size: 56px; line-height: 1.1; } .cap { font-size: 12px; color: #b9c6e0; }
.sub { min-height: 44px; padding: 8px 12px; text-align: center; font-size: 15px; line-height: 1.45; font-weight: 600; }
.bar { height: 4px; background: #1c2438; } .bar i { display: block; height: 100%; background: #a78bfa; }
.ctl { display: flex; gap: 10px; align-items: center; }
.play { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 12px; background: #7c5cf0; font-weight: 700; font-size: 14px; cursor: pointer; }
.sec { font-size: 14px; font-variant-numeric: tabular-nums; color: #9fe8b8; } .sec.over { color: #ffb199; }
.track { display: flex; flex-direction: column; gap: 8px; }
.clip { display: flex; flex-wrap: wrap; align-items: stretch; gap: 8px; padding: 8px; border-radius: 12px; background: rgba(124,92,240,.2); border: 1px solid rgba(167,139,250,.35); }
.clip.now { border-color: #ffd166; } .clip.drag { opacity: .6; border-style: dashed; }
.grip { width: 26px; display: flex; align-items: center; justify-content: center; font-size: 20px; color: #b9a8ff; cursor: grab; touch-action: none; }
.body { flex: 1; min-width: 0; } .txt { font-size: 13px; line-height: 1.5; } .dur { font-size: 11px; color: #b9c6e0; }
.wave { display: flex; align-items: center; gap: 2px; height: 20px; } .wave i { flex: 1; background: #a78bfa; border-radius: 1px; }
.slot { width: 52px; display: flex; align-items: center; justify-content: center; text-align: center; border-radius: 8px; border: 1px dashed rgba(255,255,255,.4); font-size: 12px; cursor: pointer; } .slot.on { font-size: 26px; border-style: solid; background: rgba(255,255,255,.12); }
.ops { display: flex; flex-direction: column; justify-content: space-between; gap: 4px; } .ops div { width: 40px; min-height: 28px; display: flex; align-items: center; justify-content: center; border-radius: 6px; background: rgba(255,255,255,.12); font-size: 12px; cursor: pointer; } .ops .cut { background: #b42318; }
.bin { width: 100%; display: grid; grid-template-columns: 1fr 1fr; gap: 6px; } .shot { min-height: 42px; display: flex; align-items: center; gap: 6px; padding: 0 8px; border-radius: 8px; background: rgba(0,0,0,.35); font-size: 12px; cursor: pointer; } .shot span { font-size: 20px; } .shot.on { outline: 2px solid #ffd166; }
.trash, .spec { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.07); font-size: 13px; } .dh { font-weight: 700; margin-bottom: 6px; } .li { line-height: 1.7; color: #cfd8ea; }
.g { padding: 6px 0; color: #b9c6e0; text-decoration: line-through; cursor: pointer; line-height: 1.5; } .tip { text-align: center; color: #b9c6e0; font-size: 13px; padding: 16px; }
</style>
