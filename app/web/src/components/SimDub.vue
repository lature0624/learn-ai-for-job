<!-- M17-12b 一鍵成片把關（B1-2，2026-12-14）：① 按客戶的話選設定，一鍵成片；② 試播和逐句檢查：聽配音、看字幕和畫面，選標註重做、換字幕、換畫面，再調語速。
     作答中不提示對錯；入門關設定和畫面已配好；高手關看不到定稿文案和每句要多少秒。 -->
<template>
  <div class="dub">
    <div v-if="full" class="tabs"><div v-for="(n, i) in ['① 选设定', '② 检查成片']" :key="n" :class="['tab', { on: step === i, off: i === 1 && !ok }]" :data-op="`step-${i}`" @click="go(i)">{{ n }}</div></div>

    <div v-if="data.brief" class="panel">
      <div class="dh fold" data-op="info" @click="open = !open"><span>客户说的</span><em>{{ open ? '收起' : '展开' }}</em></div>
      <div v-if="open" class="say">{{ data.brief }}</div>
    </div>

    <template v-if="step === 0">
      <div v-for="s in data.sets" :key="s.id" class="panel">
        <div class="dh">{{ s.name }}</div>
        <div v-for="o in s.opts" :key="o.id" :class="['op', { on: ans.set[s.id] === o.id }]" :data-op="o.id" @click="setOne(s.id, o.id)">{{ o.text }}</div>
      </div>
      <div :class="['go', { dim: !ok }]" data-op="make" @click="make">{{ ok ? '一键成片' : `还有 ${data.sets.filter((s) => !ans.set[s.id]).length} 项没选` }}</div>
    </template>

    <template v-else>
      <div class="stage">
        <div class="phone"><StoryFrame v-if="frame" :pic="pic(at)" :cell="frame" :sub="subOf(at)" /><div v-else class="black" data-op="black"><span>素材放完了</span><b>{{ subOf(at) }}</b></div></div>
        <div class="side">
          <div class="nm">第 {{ at + 1 }} 句<small>{{ data.rows[at].name }}</small></div>
          <div class="bt big" data-op="one" @click="playOne">{{ mode === 'one' ? '停止' : '听这一句' }}</div>
          <div class="bt" data-op="all" @click="playAll">{{ mode === 'all' ? '停止' : '从头播放' }}</div>
          <div v-if="full" class="tot" data-op="total">一共 <b>{{ sum(secs).toFixed(1) }}</b> 秒<small>客户要 {{ data.low }}～{{ data.cap }} 秒</small></div>
        </div>
      </div>
      <div class="track"><div v-for="(s, i) in secs" :key="i" :class="{ on: at === i }" :style="{ flex: s }" :data-op="`cell-${i}`" @click="pick(i)"><i v-if="at === i && mode" :style="{ width: `${Math.min(100, clock / s * 100)}%` }"></i><span>{{ i + 1 }}</span></div></div>
      <div v-if="full" class="panel"><div class="dh">语速</div><div class="chips"><div v-for="v in data.speeds" :key="v" :class="['chip', { on: ans.speed === v }]" :data-op="`speed-${v}`" @click="setSpeed(v)">{{ v }} 倍</div></div></div>

      <div v-if="data.script.length" class="panel"><div class="dh">第 {{ at + 1 }} 句的定稿文案</div><div class="txt">{{ data.script[at] }}</div></div>
      <div class="panel">
        <div class="dh">配音</div>
        <div class="li">听出问题，就选一种朗读标注重做。括号里是读法，｜是停顿。</div>
        <div v-for="o in dubs" :key="o.id" class="pair">
          <div :class="['op', { on: ans.dub[at] === o.id }]" :data-op="o.id || 'keep'" @click="setDub(o.id)">{{ o.mark }}</div>
          <div :class="['ear', { on: trying === o.src[v] }]" :data-op="`ear-${o.id || 'keep'}`" @click="hear(o.src[v])">{{ trying === o.src[v] ? '停' : '试听' }}</div>
        </div>
      </div>
      <div class="panel">
        <div class="dh">字幕</div>
        <div v-for="o in data.rows[at].sub" :key="o.id" :class="['op pre', { on: ans.sub[at] === o.id }]" :data-op="o.id" @click="setOf('sub', o.id)">{{ o.text }}</div>
      </div>
      <div v-if="full" class="panel">
        <div class="dh">画面</div>
        <div v-if="!hard" class="li">这一句连停顿要 {{ secs[at].toFixed(1) }} 秒，素材不够长，后面会黑屏。</div>
        <div v-for="o in data.rows[at].pic" :key="o.id" :class="['op', { on: ans.pic[at] === o.id }]" :data-op="o.id" @click="setOf('pic', o.id)"><div class="mini"><StoryFrame :pic="o" :cell="o.cell" /></div><span>{{ o.text }}<small>素材 {{ o.sec }} 秒</small></span></div>
      </div>
      <div class="two"><div :class="['bt', { dim: at === 0 }]" data-op="prev" @click="pick(Math.max(0, at - 1))">上一句</div><div :class="['bt', { dim: at === 5 }]" data-op="next" @click="pick(Math.min(5, at + 1))">下一句</div></div>
      <div class="panel"><div class="dh fold" data-op="facts" @click="more = !more"><span>产品资料</span><em>{{ more ? '收起' : '展开' }}</em></div><template v-if="more"><div v-for="f in data.facts" :key="f[0]" class="kv"><span>{{ f[0] }}</span><b>{{ f[1] }}</b></div></template></div>
    </template>

    <div class="panel"><div class="dh">要求</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import StoryFrame from './StoryFrame.vue'
import { cellSecs, dubOf, dubPlayer, frameAt, itemOf, ready, sum, voiceOf } from '../utils/simDub.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const full = computed(() => props.data.edit.includes('set'))
const hard = computed(() => props.data.level === 3)
const ok = computed(() => ready(props.data, props.ans))
const step = ref(ok.value ? 1 : 0)
const open = ref(true)
const more = ref(props.data.level === 3)
const at = ref(0)
const clock = ref(0)         // 這一句播了幾秒
const mode = ref('')         // ''、one 單句、all 從頭播放
const trying = ref('')       // 正在試聽的標註
const v = computed(() => voiceOf(props.data, props.ans))
const secs = computed(() => cellSecs(props.data, props.ans))
const pic = (i) => itemOf(props.data, props.ans, 'pic', i)
const subOf = (i) => itemOf(props.data, props.ans, 'sub', i).text
const frame = computed(() => frameAt(pic(at.value), clock.value))
const dubs = computed(() => [{ id: '', mark: '保留 AI 原来的读法', src: props.data.rows[at.value].ai.src }, ...props.data.rows[at.value].dub])
const pl = dubPlayer()
let raf = 0
let wait = null

function halt() { pl.stop(); cancelAnimationFrame(raf); clearTimeout(wait); mode.value = ''; trying.value = '' }
function fail() { halt(); uni.showToast({ title: '声音没加载出来，请再点一次', icon: 'none' }) }
/** 播第 i 句；m＝all 時播完留空再接下一句。 */
async function cell(i, m) {
  halt()
  mode.value = m; at.value = i; clock.value = 0
  if (m === 'all' && i < 5) pl.preload([dubOf(props.data, props.ans, i + 1).src[v.value]])
  let t0 = 0, done = false
  const r = await pl.play(dubOf(props.data, props.ans, i).src[v.value], props.ans.speed, () => {
    done = true
    wait = setTimeout(() => { if (m === 'all' && i < 5) cell(i + 1, m); else { halt(); clock.value = 0; if (m === 'all') at.value = 0 } }, props.data.gap * 1000)
  })
  if (r === null) return
  if (!r) { fail(); return }
  t0 = performance.now() - pl.time() / props.ans.speed * 1000
  const tick = () => { if (!mode.value) return; clock.value = done ? Math.max(clock.value, (performance.now() - t0) / 1000) : pl.time() / props.ans.speed; raf = requestAnimationFrame(tick) }
  tick()
}
function playOne() { if (mode.value === 'one') halt(); else cell(at.value, 'one') }
function playAll() { if (mode.value === 'all') halt(); else cell(0, 'all') }
async function hear(src) {
  if (trying.value === src) { halt(); return }
  halt()
  clock.value = 0; trying.value = src
  const r = await pl.play(src, props.ans.speed, () => { trying.value = '' })
  if (r === false) fail()
}
function load(i) { const r = props.data.rows[i]; pl.preload([r.ai, ...r.dub].map((o) => o.src[v.value])) }
function pick(i) { halt(); at.value = i; clock.value = 0; load(i); emit('fx', 'tap') }
function go(i) { if (i === 1 && !ok.value) return; halt(); step.value = i; emit('fx', 'tap') }
function make() { if (!ok.value) return; step.value = 1; pick(0); emit('fx', 'ok'); if (typeof window !== 'undefined') window.scrollTo(0, 0) }
function setOne(k, id) { if (props.locked) return; props.ans.set[k] = id; emit('fx', 'snap') }
function setSpeed(x) { if (props.locked) return; halt(); clock.value = 0; props.ans.speed = x; emit('fx', 'tap') }
function setDub(id) { if (props.locked) return; halt(); clock.value = 0; props.ans.dub[at.value] = id; emit('fx', 'snap') }
function setOf(k, id) { if (props.locked) return; if (k === 'pic') { halt(); clock.value = 0 } props.ans[k][at.value] = id; emit('fx', 'snap') }
if (step.value === 1) load(0)
onBeforeUnmount(() => { halt(); pl.close() })
</script>

<style scoped>
.dub { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.tabs { display: flex; gap: 8px; } .tab { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 15px; cursor: pointer; } .tab.on { background: #ffd166; color: #1a1f26; font-weight: 700; } .tab.off { opacity: .5; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 8px; } .dh { font-weight: 700; font-size: 14px; } .li { line-height: 1.7; color: #cfd8ea; }
.fold { display: flex; justify-content: space-between; align-items: center; min-height: 32px; cursor: pointer; } .fold em { font-style: normal; font-weight: 400; font-size: 13px; color: #ffd166; }
.say { padding: 10px 12px; border-radius: 4px 12px 12px 12px; background: #e8edf8; color: #1a1f26; font-size: 14px; line-height: 1.7; } .txt { font-size: 17px; font-weight: 700; line-height: 1.6; }
.op { min-height: 44px; display: flex; align-items: center; gap: 10px; padding: 8px 12px; box-sizing: border-box; border-radius: 10px; background: rgba(255,255,255,.1); border: 2px solid transparent; font-size: 14px; line-height: 1.5; cursor: pointer; } .op.on { border-color: #ffd166; background: rgba(255,209,102,.18); font-weight: 700; } .op small { display: block; font-size: 12px; font-weight: 400; color: #b9c6de; } .pre { white-space: pre-line; } .mini { width: 40px; flex-shrink: 0; }
.go { min-height: 48px; display: flex; align-items: center; justify-content: center; border-radius: 12px; background: #ffd166; color: #1a1f26; font-weight: 700; font-size: 16px; cursor: pointer; } .dim { opacity: .5; }
.stage { display: flex; gap: 14px; align-items: center; } .phone { width: 46%; max-width: 210px; flex-shrink: 0; box-sizing: border-box; border-radius: 16px; padding: 6px; background: #05070d; box-shadow: 0 12px 30px rgba(0,0,0,.5); }
.black { position: relative; aspect-ratio: 9 / 16; border-radius: 6px; background: #000; display: flex; align-items: center; justify-content: center; color: #7f8ba3; font-size: 13px; } .black b { position: absolute; left: 5%; right: 5%; bottom: 6%; text-align: center; color: #fff; font-size: 15px; line-height: 1.4; white-space: pre-line; }
.side { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 10px; } .nm { font-size: 18px; font-weight: 700; } .nm small { margin-left: 8px; font-size: 13px; font-weight: 400; color: #b9c6de; }
.bt { min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.16); font-size: 14px; cursor: pointer; } .bt.big { background: #ffd166; color: #1a1f26; font-weight: 700; font-size: 15px; } .tot { font-size: 14px; line-height: 1.6; } .tot b { color: #ffd166; font-size: 18px; } .tot small { display: block; font-size: 13px; color: #b9c6de; }
.track { display: flex; gap: 3px; } .track div { position: relative; min-height: 44px; min-width: 0; display: flex; align-items: center; justify-content: center; border-radius: 6px; overflow: hidden; background: rgba(255,255,255,.16); font-size: 14px; cursor: pointer; } .track .on { background: #38bdf8; color: #06121f; font-weight: 700; } .track i { position: absolute; left: 0; top: 0; bottom: 0; background: rgba(255,255,255,.45); } .track span { position: relative; }
.chips { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; } .chip { min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 22px; background: rgba(255,255,255,.14); font-size: 14px; cursor: pointer; } .chip.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.pair { display: flex; gap: 8px; } .pair .op { flex: 1; min-width: 0; } .ear { width: 60px; flex-shrink: 0; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(56,189,248,.28); font-size: 14px; cursor: pointer; } .ear.on { background: #38bdf8; color: #06121f; font-weight: 700; }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; } .kv { display: flex; justify-content: space-between; gap: 12px; line-height: 1.6; } .kv b { text-align: right; font-weight: 600; } .kv span { flex-shrink: 0; }
</style>
