<!-- M17-8 機櫃布線（E0-2，2026-12-14）：選機櫃和 U 位 → 逐條接線（端口、模塊、線材、線長、走線、標籤）→ 壓水晶頭 → 綁扎 → 測試並處理不通的光纖。
     作答中只顯示放不放得下、鏈路燈和讀數，不判對錯；測試由服務端算。 -->
<template>
  <div class="rk">
    <div class="panel">
      <div class="dh">新服务器</div>
      <div class="li">高 {{ data.new.h }}U · 重 {{ data.new.kg }} 公斤 · 最大功率 {{ data.new.w }}W · 220V 双电源</div>
      <div class="dh">布线单</div>
      <div v-for="s in data.sheet" :key="s.id" class="job"><b>{{ s.text }}</b><span v-if="s.far">对端已装模块：{{ s.far }}</span></div>
      <div class="fold" data-op="law" @click="rules = !rules"><span class="dh">机房规范</span><span>{{ rules ? '收起' : '展开' }}</span></div>
      <template v-if="rules"><div v-for="s in data.law" :key="s" class="li">· {{ s }}</div></template>
    </div>

    <div class="panel">
      <div class="dh">{{ data.fixed ? '机柜' : '一、选机柜和位置' }}</div>
      <template v-if="!data.fixed">
        <div v-for="r in data.racks" :key="r.id" :class="['op', 'rc', { on: ans.rack === r.id }]" :data-op="`rack-${r.id}`" @click="set(() => (ans.rack = r.id))"><b>{{ r.id }}</b><span>A 路 {{ r.a }}A · B 路 {{ r.b }}A · 单路上限 {{ r.cap }}A</span><span>剩余承重 {{ r.kg }} 公斤</span><span>空位 {{ gaps(r).join('、') }}</span></div>
        <div v-if="rack" class="step"><div class="bt" data-op="u-down" @click="move(-1)">往下 1U</div><b data-op="u">U{{ ans.u }}–U{{ ans.u + data.new.h - 1 }}</b><div class="bt" data-op="u-up" @click="move(1)">往上 1U</div></div>
      </template>
      <div v-if="rack" class="cab">
        <div class="pic">
          <div class="pdu a">A</div><div class="pdu b">B</div>
          <div v-for="n in 24" :key="n" class="un" :style="{ top: `${uTop(n)}px` }">{{ n }}</div>
          <div class="box">
            <div v-for="d in data.devs.filter((k) => k[2])" :key="d[0]" class="dv net" :style="{ top: `${uTop(d[2])}px`, height: '13px' }">{{ d[1] }}</div>
            <div v-for="b in rack.blocks" :key="b.u" class="dv" :style="{ top: `${uTop(b.u, b.h)}px`, height: `${b.h * 14 - 1}px` }">已有设备</div>
            <div :class="['dv', 'me', { no: !ok }]" :style="{ top: `${uTop(ans.u, data.new.h)}px`, height: `${data.new.h * 14 - 1}px` }">{{ ok ? '新服务器' : '放不下' }}</div>
          </div>
          <svg class="wires" viewBox="0 0 224 336"><path v-for="w in wires(data, ans)" :key="w.id" :d="w.d" :stroke="w.color" :stroke-width="cur === w.id ? 3 : 1.8" fill="none" stroke-linejoin="round" /></svg>
        </div>
        <div class="li">机柜背面。左侧是两条插座和左理线槽，右侧是右理线槽。{{ ok ? '' : '现在的位置放不下这台机器。' }}</div>
      </div>
    </div>

    <div class="panel">
      <div class="dh">{{ data.fixed ? '' : '二、' }}接线</div>
      <div v-if="!ok" class="li">先把机器放进空位，再接线。</div>
      <template v-else>
        <div class="pills"><div v-for="p in data.new.ports" :key="p[0]" :class="['pill', { on: cur === p[0] }]" :data-op="`link-${p[0]}`" @click="go(p[0])"><b>{{ p[1] }}</b><span>{{ lack(p[0], y0(p[0])) || '已接好' }}</span></div></div>
        <div class="li">接到哪里？</div>
        <div class="pills"><div v-for="d in devsFor(data, cur)" :key="d[0]" :class="['op', 'mid', { on: dev === d[0] }]" :data-op="`dev-${d[0]}`" @click="dev = d[0]; emit('fx', 'tap')">{{ d[1] }}</div></div>
        <div v-if="dv" class="ports"><div v-for="p in portsOf(data, ans, cur, dv)" :key="p.id" :class="['port', { busy: p.busy || p.taken, on: y.to === p.id }]" :data-op="`to-${p.id}`" @click="plug(p)"><b>{{ p.n }}</b><span>{{ y.to === p.id ? '这条线' : p.busy ? '已占用' : p.taken ? '你接的' : '空' }}</span></div></div>
        <template v-if="isFiber(cur)"><div class="li">服务器这端的模块</div><div class="two"><div v-for="k in data.mods" :key="k[0]" :class="['op', { on: y.mod === k[0] }]" :data-op="`mod-${k[0]}`" @click="set(() => (y.mod = k[0]))">{{ k[1] }}</div></div></template>
        <template v-if="!isPower(cur)">
          <div class="li">用哪种线</div><div class="two"><div v-for="k in data.cables" :key="k[0]" :class="['op', { on: y.cable === k[0] }]" :data-op="`cable-${k[0]}`" @click="set(() => (y.cable = k[0]))"><i v-if="!data.hard" class="sw" :style="{ background: COLORS[k[0]] }" />{{ k[1] }}</div></div>
          <div class="li">线长<template v-if="y.to && !data.hard">：两端走线约 {{ needLen(data, ans, cur).toFixed(2) }} 米，还没算余量</template></div><div class="lens"><div v-for="n in data.stock" :key="n" :class="['op', 'mid', { on: y.len === n }]" :data-op="`len-${n}`" @click="set(() => (y.len = n))">{{ n }} 米</div></div>
        </template>
        <div class="li">怎么走线</div><div v-for="k in data.paths" :key="k[0]" :class="['op', { on: y.path === k[0] }]" :data-op="`path-${k[0]}`" @click="set(() => (y.path = k[0]))">{{ k[1] }}</div>
        <template v-if="!isPower(cur)">
          <div class="li">怎么贴标签{{ y.to ? '' : '（先选端口）' }}</div>
          <template v-if="y.to"><div v-for="k in data.labels" :key="k" :class="['op', 'tag', { on: y.label === k }]" :data-op="`label-${k}`" @click="set(() => (y.label = k))"><span>服务器端：{{ labelText(data, ans, cur, k)[0] }}</span><span>对端：{{ labelText(data, ans, cur, k)[1] }}</span></div></template>
        </template>
      </template>
    </div>

    <div v-if="data.far_wire.length" class="panel">
      <div class="dh">三、压管理口网线的水晶头</div>
      <div class="li">对端已经压好。{{ data.flip ? '照片里卡扣朝上、线朝自己。' : '图中卡扣朝下、线朝自己，最左边是第 1 脚。' }}</div>
      <div class="plug"><div v-for="w in data.far_wire" :key="w" class="pin"><i :style="strip(w)" /><span>{{ names[w] }}</span></div></div>
      <div class="li">你这一端，卡扣朝下、线朝自己。从第 1 脚开始，按顺序点线：</div>
      <div class="plug me"><div v-for="n in 8" :key="n" class="pin"><i :style="ans.wire[n - 1] ? strip(ans.wire[n - 1]) : {}" /><span>{{ ans.wire[n - 1] ? names[ans.wire[n - 1]] : n }}</span></div></div>
      <div class="lens"><div v-for="w in data.wires" :key="w[0]" :class="['op', 'mid', { off: ans.wire.includes(w[0]) }]" :data-op="`wire-${w[0]}`" @click="crimp(w[0])"><i class="sw" :style="strip(w[0])" />{{ w[1] }}</div></div>
      <div class="two"><div class="bt" data-op="wire-back" @click="set(() => (ans.wire = ans.wire.slice(0, -1)))">退回一根</div><div class="bt" data-op="wire-clear" @click="set(() => (ans.wire = []))">剪掉重压</div></div>
    </div>

    <div class="panel">
      <div class="dh">{{ data.fixed ? '' : '四、' }}绑扎和盘线</div>
      <div v-for="k in data.ties" :key="k[0]" :class="['op', { on: ans.tie === k[0] }]" :data-op="`tie-${k[0]}`" @click="set(() => (ans.tie = k[0]))">{{ k[1] }}</div>
      <div class="li">多余的光纤盘成圈，直径 <b data-op="coil">{{ ans.coil }}</b> 毫米</div>
      <div class="coil"><i :style="{ width: `${ans.coil * 0.7}px`, height: `${ans.coil * 0.7}px` }" /></div>
      <div class="two"><div class="bt" data-op="coil-down" @click="set(() => (ans.coil = Math.max(20, ans.coil - 10)))">盘小一点</div><div class="bt" data-op="coil-up" @click="set(() => (ans.coil = Math.min(160, ans.coil + 10)))">盘大一点</div></div>
    </div>

    <div class="panel">
      <div class="dh">{{ data.fixed ? '' : '五、' }}测试链路</div>
      <div class="bt go" data-op="run" @click="test">{{ busy ? '测试中…' : '测试' }}</div>
      <div v-if="err" class="warn">{{ err }}</div>
      <div v-if="out" class="li" data-op="msg">{{ out.msg }}{{ stale ? ' 之后又改过，要重新测试。' : '' }}</div>
      <template v-if="out"><div v-for="p in data.new.ports.filter((k) => out.links[k[0]])" :key="p[0]" :class="['res', { old: stale }]" :data-op="`res-${p[0]}`">
        <div><i :class="['dot', { up: out.links[p[0]].up }]" /><b>{{ p[1] }}</b>　{{ out.links[p[0]].text }}</div>
        <div v-if="out.links[p[0]].rx">两端收光：{{ out.links[p[0]].rx }}</div>
        <div v-if="out.links[p[0]].pins">测线仪：{{ out.links[p[0]].pins.map((n, i) => `${i + 1}→${n}`).join('　') }}</div>
      </div></template>
      <template v-for="x in Object.keys(ans.fix)" :key="x"><div class="li">{{ data.new.ports.find((p) => p[0] === x)[1] }} 的光纤要怎么处理？处理后可以再测。</div><div class="two"><div v-for="k in data.fixes" :key="k[0]" :class="['op', { on: ans.fix[x] === k[0] }]" :data-op="`fix-${x}-${k[0] || 'no'}`" @click="set(() => (ans.fix[x] = k[0]))">{{ k[1] }}</div></div></template>
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { COLORS, WIRE_BG, devsFor, gaps, isFiber, isPower, labelText, lack, needLen, portsOf, rackOf, roomy, split, uTop, wires } from '../utils/simRack.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, measure: { type: Function, default: null }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const cur = ref(props.data.new.ports[0][0])
const dev = ref(props.ans.links[cur.value].to ? split(props.ans.links[cur.value].to)[0] : '')
const rules = ref(true)
const out = ref(null)
const sent = ref('')
const busy = ref(false)
const err = ref('')
const names = Object.fromEntries(props.data.wires)
const rack = computed(() => rackOf(props.data, props.ans))
const ok = computed(() => roomy(props.data, props.ans))
const y = computed(() => props.ans.links[cur.value])
const dv = computed(() => devsFor(props.data, cur.value).find((d) => d[0] === dev.value))
const stale = computed(() => !!sent.value && sent.value !== JSON.stringify(props.ans))
const y0 = (x) => props.ans.links[x]
const strip = (w) => ({ background: `repeating-linear-gradient(135deg, ${WIRE_BG[w][0]} 0 5px, ${WIRE_BG[w][1]} 5px 10px)` })

function set(f) { if (props.locked) return; f(); emit('fx', 'tap') }
function move(n) { set(() => (props.ans.u = Math.min(20 - props.data.new.h, Math.max(1, props.ans.u + n)))) }
function go(x) { cur.value = x; dev.value = y0(x).to ? split(y0(x).to)[0] : ''; emit('fx', 'tap') }
function plug(p) {
  if (props.locked || p.busy || p.taken) return
  y.value.to = y.value.to === p.id ? '' : p.id
  emit('fx', 'snap')
}
function crimp(w) { if (!props.ans.wire.includes(w)) set(() => (props.ans.wire = [...props.ans.wire, w])) }
async function test() {
  if (busy.value || props.locked || !props.measure) return
  busy.value = true
  err.value = ''
  const now = JSON.stringify(props.ans)
  try {
    out.value = await props.measure({ op: 'run', ans: JSON.parse(now) })
    sent.value = now
    emit('fx', 'snap')
  } catch (e) { err.value = `${e.message}，没有测成，请再点一次。` } finally { busy.value = false }
}
</script>

<style scoped>
.rk { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); display: flex; flex-direction: column; gap: 8px; } .dh { font-weight: 700; font-size: 14px; } .li { font-size: 13px; line-height: 1.7; color: #cfd8ea; overflow-wrap: anywhere; }
.job { padding: 8px 10px; border-radius: 8px; background: #0b1220; font-size: 13px; line-height: 1.6; } .job b, .job span { display: block; } .job span { color: #b9c6de; }
.fold { min-height: 44px; display: flex; align-items: center; justify-content: space-between; font-size: 13px; cursor: pointer; } .warn { padding: 8px 10px; border-radius: 8px; background: rgba(255,138,122,.18); font-size: 14px; }
.bt, .op { min-height: 44px; padding: 6px 10px; box-sizing: border-box; display: flex; align-items: center; border-radius: 10px; font-size: 14px; line-height: 1.4; cursor: pointer; user-select: none; -webkit-user-select: none; } .bt { justify-content: center; text-align: center; background: rgba(255,255,255,.16); } .bt.go { background: #38bdf8; color: #06121f; font-weight: 700; }
.op { background: rgba(255,255,255,.1); border: 2px solid transparent; min-width: 0; overflow-wrap: anywhere; } .op.on { border-color: #ffd166; background: rgba(255,209,102,.18); } .op.mid { justify-content: center; text-align: center; font-size: 13px; } .op.off { opacity: .35; } .op.rc, .op.tag { flex-direction: column; align-items: flex-start; gap: 2px; font-size: 13px; }
.two { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; } .lens { display: grid; grid-template-columns: repeat(auto-fill, minmax(78px, 1fr)); gap: 8px; } .step { display: flex; align-items: center; justify-content: space-between; gap: 8px; } .step .bt { flex: 1; } .step b { min-width: 84px; text-align: center; }
.pills { display: flex; flex-wrap: wrap; gap: 8px; } .pills > * { flex: 1; min-width: 84px; } .pill { min-height: 48px; padding: 6px; box-sizing: border-box; display: flex; flex-direction: column; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 12px; cursor: pointer; } .pill b { font-size: 14px; } .pill.on { background: #ffd166; color: #1a1f26; }
.ports { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px; padding: 10px; border-radius: 10px; background: #0b1220; } .port { min-height: 48px; display: flex; flex-direction: column; align-items: center; justify-content: center; border-radius: 6px; background: #39455c; border: 2px solid transparent; font-size: 12px; cursor: pointer; } .port.busy { background: #1b2230; color: #8e9ab3; } .port.on { border-color: #ffd166; }
.sw { flex: 0 0 16px; width: 16px; height: 16px; margin-right: 6px; border-radius: 4px; border: 1px solid rgba(255,255,255,.4); box-sizing: border-box; }
.cab { display: flex; flex-direction: column; align-items: center; gap: 6px; } .pic { position: relative; width: 224px; height: 336px; border-radius: 8px; background: #0b1220; } .wires { position: absolute; left: 0; top: 0; width: 224px; height: 336px; pointer-events: none; }
.pdu { position: absolute; top: 50px; width: 7px; height: 240px; border-radius: 3px; background: #55607a; font-size: 9px; line-height: 14px; text-align: center; } .pdu.a { left: 1px; } .pdu.b { left: 10px; }
.un { position: absolute; left: 26px; width: 14px; height: 14px; font-size: 9px; line-height: 14px; text-align: right; color: #9fb0cc; } .box { position: absolute; left: 44px; width: 156px; top: 0; height: 336px; border-left: 2px solid #39455c; border-right: 2px solid #39455c; box-sizing: border-box; }
.dv { position: absolute; left: 1px; right: 1px; display: flex; align-items: center; justify-content: center; border-radius: 2px; background: #333d50; color: #a9b4c8; font-size: 10px; line-height: 1; } .dv.net { background: #1f5a49; color: #d7f5ea; } .dv.me { background: #2563eb; color: #fff; font-size: 12px; font-weight: 700; opacity: .92; } .dv.me.no { background: #b4232a; }
.plug { display: grid; grid-template-columns: repeat(8, minmax(0, 1fr)); gap: 3px; padding: 8px 6px; border-radius: 8px; background: #d7deea; color: #1a1f26; } .pin { display: flex; flex-direction: column; align-items: center; gap: 3px; font-size: 11px; white-space: nowrap; } .pin i { width: 100%; height: 34px; border-radius: 3px; background: #aab4c6; box-shadow: inset 0 0 0 1px rgba(0,0,0,.25); }
.coil { height: 116px; display: flex; align-items: center; justify-content: center; } .coil i { border: 4px double #3fd6d0; border-radius: 50%; box-sizing: border-box; }
.res { padding: 8px 10px; border-radius: 8px; background: #0b1220; font-size: 13px; line-height: 1.7; overflow-wrap: anywhere; } .res.old { opacity: .55; } .dot { display: inline-block; width: 10px; height: 10px; margin-right: 6px; border-radius: 50%; background: #55607a; } .dot.up { background: #4ade80; }
</style>
