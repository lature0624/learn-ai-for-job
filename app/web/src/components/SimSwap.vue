<!-- M17-8 機房換件（E0-1，2026-12-14）：看工單和遠程管理頁 → 到機櫃前核對機器 → 正面／背面／內部操作 → 登記舊件。
     每點一步就把整串操作交給服務端重演，返回現場；做不了的不記。作答中不判對錯，造成停機或損壞會直接顯示後果。 -->
<template>
  <div class="sw">
    <div :class="['msg', { bad: tone === 'bad', no: tone === 'no' }]" data-op="msg">{{ err || say }}</div>

    <div class="panel">
      <div class="dh">工单</div>
      <div class="pills"><div v-for="(o, i) in data.orders" :key="o.id" :class="['pill', { on: cur === i }]" :data-op="`order-${o.id}`" @click="cur = i; asking = false; emit('fx', 'tap')"><b>{{ o.sn }}</b><span>{{ orderNote(o, now) }}</span></div></div>
      <div class="li"><b>{{ od.what }}</b>。机柜图上的位置：{{ od.u }}U。</div>
      <div class="dh">远程管理页 · {{ od.sn }}</div>
      <div class="li">{{ page.on ? '已开机' : '已关机' }} · {{ page.busy ? '业务在运行' : '业务已迁走' }}</div>
      <div v-for="r in bad" :key="r.slot" class="warn">{{ r.name }}：{{ r.text }}</div>
      <div class="li">{{ bad.length ? '其余部件正常。' : '全部部件正常。' }}</div>
      <div class="log"><div v-for="(l, i) in od.log" :key="i"><i>{{ l[0] }}</i><span>{{ l[1] }}</span></div></div>
      <div class="li">原件规格　<span v-for="s in specs(page)" :key="s" class="sp">{{ s }}</span></div>
      <div class="grid">
        <div class="bt" data-op="check" @click="go('check', od.id)">刷新远程管理页</div><div class="bt" data-op="led" @click="go('led', od.id)">开关定位灯</div><div class="bt" data-op="notify" @click="go('notify', od.id)">请业务方迁走业务</div>
        <div class="bt" data-op="off" @click="go('off', od.id)">远程关机</div><div class="bt" data-op="on" @click="go('on', od.id)">远程开机</div><div class="bt" data-op="stop" @click="now.stops[od.id] ? go('stop', od.id) : (asking = !asking)">{{ now.stops[od.id] ? '撤回上报' : '停下，上报' }}</div>
      </div>
      <template v-if="asking && !now.stops[od.id]"><div class="li">为什么要停下？</div><div v-for="r in data.reasons" :key="r[0]" class="op" :data-op="`why-${r[0]}`" @click="asking = false; go('stop', od.id, r[0])">{{ r[1] }}</div></template>
    </div>

    <div class="panel">
      <div class="dh">机柜</div>
      <div class="rack"><div v-for="x in now.ms" :key="x.id" :class="['u', { on: m.id === x.id }]" :data-op="`m-${x.id}`" @click="pick(x.id)">
        <span class="un">{{ x.u }}U</span><span class="face"><i v-for="d in 8" :key="d" :class="['hd', x.lamp[`d${d}`]]" /></span><span :class="['pw', { off: !x.on }]">{{ x.on ? '开机' : '关机' }}</span><span v-if="x.led" class="loc">蓝灯亮</span><span class="sn">{{ x.sn || '未核对' }}</span>
      </div></div>
      <div class="li">点一台机器走过去。{{ data.hard ? '这排机器的部件指示灯坏了，只能看远程管理页。' : '' }}</div>
    </div>

    <div class="panel">
      <div class="dh">{{ m.u }}U 的机器{{ m.sn ? ` · ${m.sn}` : '' }}</div>
      <div class="grid"><div class="bt" data-op="scan" @click="go('scan', m.id)">扫机身标签</div><div :class="['bt', { set: now.strap }]" data-op="strap" @click="go('strap')">{{ now.strap ? '已戴防静电手环' : '戴防静电手环' }}</div></div>
      <div class="tabs"><div v-for="(n, k) in SIDES" :key="k" :class="['tab', { on: side === k }]" :data-op="`side-${k}`" @click="side = k; slot = ''; emit('fx', 'tap')">{{ n }}</div></div>

      <div v-if="side === 'front'" class="bay disks"><div v-for="s in DISKS" :key="s" :class="['slot', m.lamp[s], { on: slot === s }]" :data-op="`slot-${s}`" @click="tap(s)"><b>{{ slotName(s) }}</b><span><i :class="['dot', m.lamp[s]]" />{{ LAMP[m.lamp[s]] }}</span></div></div>
      <div v-else-if="side === 'back'" class="bay psus"><div v-for="s in ['p1', 'p2']" :key="s" class="pbox">
        <div :class="['slot', m.lamp[s], { on: slot === s }]" :data-op="`slot-${s}`" @click="tap(s)"><b>{{ slotName(s) }}</b><span><i :class="['dot', m.lamp[s]]" />{{ LAMP[m.lamp[s]] }}</span></div>
        <div :class="['cord', { out: !m.cords[s] }]" :data-op="`cord-${s}`" @click="go('cord', m.id, s)">{{ m.cords[s] ? '电源线插着，点一下拔下' : '电源线已拔，点一下插好' }}</div>
      </div></div>
      <template v-else>
        <div class="bt" data-op="lid" @click="go('lid', m.id)">{{ m.lid ? '盖好上盖' : '打开上盖' }}</div>
        <div v-if="m.dimm" class="board"><div v-for="c in ['A', 'B']" :key="c" class="cpu"><div class="chip">处理器 {{ c === 'A' ? 1 : 2 }}</div><div class="dimms"><div v-for="s in ORDER" :key="s" :class="['slot', 'dm', { gone: !m.dimm[c + s], on: slot === c + s }]" :data-op="`slot-${c}${s}`" @click="tap(c + s)"><b>{{ c }}{{ s }}</b><span>{{ m.dimm[c + s] ? '有内存' : '空' }}</span></div></div></div></div>
        <div v-else class="li">上盖关着，看不到内存。</div>
      </template>

      <div v-if="slot && shown" class="act">
        <div class="dh">{{ m.u }}U · {{ slotName(slot) }}</div>
        <div v-if="filled" class="bt go" data-op="pull" @click="go('pull', m.id, slot)">拔出来</div>
        <template v-else><div class="li">这个槽空着。选一个部件装进去：</div><div v-for="x in handy(data, now, slot)" :key="x.id" class="op" :data-op="`put-${x.id}`" @click="go('put', m.id, slot, x.id)">{{ x.text }}</div></template>
      </div>
    </div>

    <div v-if="now.table.length" class="panel">
      <div class="dh">拆下来的部件</div>
      <div v-for="x in now.table" :key="x.id" class="old"><div class="li">{{ x.name }}</div><div class="grid"><div v-for="d in data.dests" :key="d[0]" :class="['op', 'mid', { on: x.to === d[0] }]" :data-op="`old-${x.id}-${d[0]}`" @click="go('old', x.id, d[0])">{{ d[1] }}</div></div></div>
    </div>

    <div class="panel"><div class="fold" data-op="law" @click="rules = !rules"><span class="dh">机房规程</span><span>{{ rules ? '收起' : '展开' }}</span></div><template v-if="rules"><div v-for="s in data.law" :key="s" class="li">· {{ s }}</div><div class="dh">备件怎样才算对</div><div v-for="s in data.spare_law" :key="s" class="li">· {{ s }}</div></template></div>
    <div v-if="ans.steps.length && leftover(now)" class="li">{{ leftover(now) }}</div>
    <div class="li">已做 {{ ans.steps.length }} 步，最多 {{ data.max }} 步。做过的步骤不能撤销，和真的机房一样。</div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { LAMP, handy, issues, kindOf, leftover, orderNote, slotName, specs } from '../utils/simSwap.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, measure: { type: Function, default: null }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const SIDES = { front: '正面 · 硬盘', back: '背面 · 电源', inside: '内部 · 内存' }
const DISKS = ['d1', 'd2', 'd3', 'd4', 'd5', 'd6', 'd7', 'd8']
const ORDER = [5, 1, 6, 2, 3, 7, 4, 8] // 主板上的槽不按編號排，要看絲印
const now = ref(props.data.now)
const cur = ref(0)
const mid = ref(props.data.machines[0].id)
const side = ref('front')
const slot = ref('')
const asking = ref(false)
const rules = ref(true)
const busy = ref(false)
const err = ref('')
const say = ref('先看工单和远程管理页，再到机柜前核对机器。')
const tone = ref('')
const od = computed(() => props.data.orders[cur.value])
const page = computed(() => now.value.pages[od.value.id])
const bad = computed(() => issues(page.value))
const m = computed(() => now.value.ms.find((x) => x.id === mid.value))
const shown = computed(() => kindOf(slot.value) !== 'dimm' || !!m.value.dimm)
const filled = computed(() => (kindOf(slot.value) === 'dimm' ? m.value.dimm[slot.value] : m.value.lamp[slot.value] !== 'gone'))

function pick(id) { mid.value = id; slot.value = ''; emit('fx', 'tap') }
function tap(s) { slot.value = slot.value === s ? '' : s; emit('fx', 'tap') }
const ask = (steps) => props.measure({ op: 'do', ans: { steps } })
async function go(op, a = null, b = null, c = null) {
  if (busy.value || props.locked || !props.measure) return
  if (props.ans.steps.length >= props.data.max) { err.value = `最多做 ${props.data.max} 步，请直接交卷。`; return }
  busy.value = true
  err.value = ''
  const n = now.value.harm
  const steps = [...props.ans.steps, { op, a, b, c }]
  try {
    const r = await ask(steps)
    if (!r.blocked) props.ans.steps = steps
    now.value = r
    say.value = r.msg
    tone.value = r.blocked ? 'no' : r.harm > n ? 'bad' : ''
    emit('fx', r.blocked || r.harm > n ? 'lose' : 'snap')
  } catch (e) { err.value = `${e.message}，这一步没有做成，请再点一次。`; tone.value = 'no' } finally { busy.value = false }
}
onMounted(async () => { // 刷新頁面後接著做：重演已有的操作
  if (!props.ans.steps.length || !props.measure) return
  try { now.value = await ask(props.ans.steps); say.value = '接着刚才的步骤继续。' } catch (e) { err.value = e.message }
})
</script>

<style scoped>
.sw { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.msg { position: sticky; top: calc(var(--window-top, 0px) + 6px); z-index: 5; padding: 12px; border-radius: 12px; background: #17324a; border: 1px solid #38bdf8; font-size: 14px; line-height: 1.6; } .msg.no { background: #3d3414; border-color: #ffd166; } .msg.bad { background: #5a1d1d; border-color: #ff8a7a; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); display: flex; flex-direction: column; gap: 8px; } .dh { font-weight: 700; font-size: 14px; } .li { font-size: 13px; line-height: 1.7; color: #cfd8ea; overflow-wrap: anywhere; } .sp { display: inline-block; margin-right: 10px; }
.warn { padding: 8px 10px; border-radius: 8px; background: rgba(255,138,122,.18); font-size: 14px; } .log { display: flex; flex-direction: column; gap: 4px; padding: 10px; border-radius: 8px; background: #0b1220; font-size: 13px; line-height: 1.5; } .log > div { display: flex; gap: 8px; } .log i { font-style: normal; color: #9fb0cc; flex: 0 0 78px; } .log span { min-width: 0; overflow-wrap: anywhere; }
.pills { display: flex; flex-wrap: wrap; gap: 8px; } .pill { flex: 1; min-width: 92px; min-height: 48px; padding: 6px; box-sizing: border-box; display: flex; flex-direction: column; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 12px; cursor: pointer; } .pill b { font-size: 14px; } .pill.on { background: #ffd166; color: #1a1f26; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(126px, 1fr)); gap: 8px; } .bt, .op { min-height: 44px; padding: 6px 10px; box-sizing: border-box; display: flex; align-items: center; border-radius: 10px; font-size: 14px; line-height: 1.4; cursor: pointer; user-select: none; -webkit-user-select: none; } .bt { justify-content: center; text-align: center; background: rgba(255,255,255,.16); } .bt.go { background: #38bdf8; color: #06121f; font-weight: 700; } .bt.set { background: #1e7a3c; } .op { background: rgba(255,255,255,.1); border: 2px solid transparent; } .op.on { border-color: #ffd166; background: rgba(255,209,102,.18); } .op.mid { justify-content: center; text-align: center; font-size: 13px; }
.rack { display: flex; flex-direction: column; gap: 4px; padding: 8px; border-radius: 10px; background: #0b1220; border-left: 6px solid #39455c; border-right: 6px solid #39455c; } .u { min-height: 48px; display: flex; align-items: center; gap: 8px; padding: 4px 8px; box-sizing: border-box; border-radius: 6px; background: linear-gradient(180deg, #3a4354, #262d3a); border: 2px solid transparent; font-size: 12px; cursor: pointer; } .u.on { border-color: #ffd166; } .un { font-weight: 700; width: 28px; } .face { display: flex; gap: 2px; flex: 1; min-width: 0; }
.hd { flex: 1; max-width: 16px; height: 24px; border-radius: 2px; background: #111824; border-bottom: 4px solid #55607a; box-sizing: border-box; } .hd.green { border-bottom-color: #4ade80; } .hd.red { border-bottom-color: #ff6b5e; } .hd.blink { border-bottom-color: #ffd166; } .hd.gone { background: transparent; border: 1px dashed #7d8aa5; }
.pw { color: #86efac; } .pw.off { color: #ffb199; } .loc { padding: 2px 6px; border-radius: 6px; background: #2563eb; color: #fff; } .sn { min-width: 62px; text-align: right; }
.tabs { display: flex; gap: 6px; } .tab { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; text-align: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 13px; cursor: pointer; } .tab.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.bay { display: grid; gap: 6px; padding: 10px; border-radius: 10px; background: #1b2230; } .disks { grid-template-columns: repeat(4, minmax(0, 1fr)); } .psus { grid-template-columns: repeat(2, minmax(0, 1fr)); } .pbox { display: flex; flex-direction: column; gap: 6px; }
.slot { min-height: 56px; padding: 4px; box-sizing: border-box; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px; border-radius: 6px; background: #39455c; border: 2px solid transparent; font-size: 12px; cursor: pointer; } .slot b { font-size: 13px; } .slot.gone { background: transparent; border: 2px dashed #7d8aa5; } .slot.on { border: 2px solid #ffd166; }
.dot { display: inline-block; width: 8px; height: 8px; margin-right: 4px; border-radius: 50%; background: #7d8aa5; } .dot.green { background: #4ade80; } .dot.red { background: #ff6b5e; } .dot.blink { background: #ffd166; animation: bl 1s steps(2) infinite; } .dot.gone { display: none; } @keyframes bl { 50% { opacity: .2; } }
.cord { min-height: 44px; padding: 6px; box-sizing: border-box; display: flex; align-items: center; justify-content: center; text-align: center; border-radius: 8px; background: #111824; border: 2px solid #4ade80; font-size: 12px; cursor: pointer; } .cord.out { border: 2px dashed #ffb199; }
.board { display: flex; flex-direction: column; gap: 10px; padding: 10px; border-radius: 10px; background: #14352c; } .cpu { display: flex; flex-direction: column; gap: 6px; } .chip { align-self: center; padding: 8px 18px; border-radius: 6px; background: #8d96a5; color: #10151f; font-size: 12px; } .dimms { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px; } .dm { min-height: 48px; background: #1f5a49; }
.act { display: flex; flex-direction: column; gap: 8px; padding: 10px; border-radius: 10px; background: rgba(56,189,248,.14); } .old { display: flex; flex-direction: column; gap: 6px; } .fold { min-height: 44px; display: flex; align-items: center; justify-content: space-between; font-size: 13px; cursor: pointer; }
@media (prefers-reduced-motion: reduce) { .dot.blink { animation: none; } }
</style>
