<!-- 用途：M19 MCP 協作題作答（2026-12-20）：① 選 3 個問題問客戶 ② 用戶自己的 AI 領材料交成果（每 4 秒看一次是否交到）③ 驗收：核對另一份初稿並拿主意。
     沒有連接 AI 時可整段複製給任何 AI，再把回覆粘貼回來。 -->
<template>
  <view class="mt">
    <view class="steps"><view v-for="(n, i) in ['问清需求', 'AI 来做', '你来验收']" :key="n" :class="['s', { on: step === i + 1, ok: step > i + 1 }]"><text class="no">{{ step > i + 1 ? '✓' : i + 1 }}</text><text>{{ n }}</text></view></view>
    <view class="boss"><text class="who">{{ m.who }}</text><text class="say">{{ m.brief }}</text></view>

    <template v-if="step === 1">
      <text class="h">只能问 {{ m.pick }} 个问题，问哪几个？</text>
      <view v-for="x in m.ask" :key="x.id" :class="['opt', { on: picked.includes(x.id) }]" @click="toggle(x.id)">{{ x.q }}</view>
      <view :class="['go', { off: locked || picked.length !== m.pick }]" @click="picked.length === m.pick && emit('run', 'ask', { ids: picked })">问客户</view>
    </template>
    <template v-else>
      <view v-for="x in m.asked" :key="x.id" class="qa"><text class="q">{{ x.q }}</text><text class="a">{{ x.a }}</text></view>
    </template>

    <template v-if="step === 2 || redo">
      <template v-if="grants === null || grants.length">
        <text class="h">把这句话发给你的 AI</text>
        <view class="line">{{ ASK_AI }}</view>
        <view class="go" @click="copy(ASK_AI)">复制</view>
        <text class="wait">{{ redo ? '等 AI 交新的一版…' : '等 AI 交成果…' }}</text>
      </template>
      <view v-else class="go" @click="toLink">连接我的 AI</view>
      <text class="alt" @click="paste = !paste">{{ paste ? '收起' : '没有连接？复制任务给任何 AI' }}</text>
      <template v-if="paste">
        <view class="go ghost" @click="copy(fullPrompt(m))">复制任务和材料</view>
        <textarea v-model="text" class="ta" :maxlength="60000" placeholder="把 AI 的回复粘贴到这里" />
        <text v-if="bad" class="bad">{{ bad }}</text>
        <view :class="['go', 'ghost', { off: locked || !text.trim() }]" @click="sendText">交成果</view>
      </template>
      <text v-if="redo" class="alt" @click="redo = false">不重做了</text>
    </template>

    <template v-if="step === 3 && !redo">
      <text class="h">你的 AI 交的第 {{ m.n_subs }} 版</text>
      <view class="res"><view v-for="(l, i) in lines" :key="i" class="rl"><text class="rk">{{ l.k }}</text><text class="rv">{{ l.v }}</text></view></view>
      <text v-if="m.last.note" class="note">{{ m.last.note }}</text>
      <text v-if="m.n_subs < m.subs_max" class="alt" @click="startRedo">哪里不对？让 AI 重做</text>
      <text class="alt" @click="files = !files">{{ files ? '收起材料' : '看材料' }}</text>
      <view v-if="files"><view v-for="(t, n) in m.files" :key="n" class="file"><text class="fn">{{ n }}</text><text class="ft" selectable>{{ t }}</text></view></view>

      <text class="h">同事的 AI 也交了一份初稿，哪些说得对？</text>
      <view v-for="r in m.review" :key="r.id" class="rvw"><text class="rt">{{ r.text }}</text>
        <view class="yn"><view :class="['b', { on: review[r.id] === true }]" @click="review = { ...review, [r.id]: true }">对</view><view :class="['b', 'n', { on: review[r.id] === false }]" @click="review = { ...review, [r.id]: false }">不对</view></view></view>
      <text class="h">{{ m.decide.q }}</text>
      <view v-for="o in m.decide.opts" :key="o.id" :class="['opt', { on: decision === o.id }]" @click="decision = o.id">{{ o.name }}</view>
      <view :class="['go', { off: locked || !done(m, review, decision) }]" @click="submit">交卷</view>
    </template>
  </view>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { call } from '../utils/session.js'
import { ASK_AI, done, fullPrompt, parseResult, resultLines, stepOf } from '../utils/mcp.js'

const props = defineProps({ aid: { type: Number, required: true }, m: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['run', 'refresh'])
const step = computed(() => stepOf(props.m))
const lines = computed(() => resultLines(props.m))
const picked = ref([])
const grants = ref(null)
const paste = ref(false)
const text = ref('')
const bad = ref('')
const redo = ref(false)
const files = ref(false)
const review = ref({})
const decision = ref('')
let timer = null

function toggle(id) {
  if (picked.value.includes(id)) picked.value = picked.value.filter((x) => x !== id)
  else if (picked.value.length < props.m.pick) picked.value = [...picked.value, id]
}
const copy = (data) => uni.setClipboardData({ data, showToast: false, success: () => uni.showToast({ title: '已复制', icon: 'none' }) })
const toLink = () => uni.navigateTo({ url: '/pages/mcp/index' })
function sendText() {
  const r = parseResult(text.value)
  bad.value = r ? '' : '没有找到 JSON，让 AI 只输出 JSON 再粘贴'
  if (r) emit('run', 'result', { result: r })
}
function startRedo() { redo.value = true; text.value = '' }
function submit() {
  if (props.locked || !done(props.m, review.value, decision.value)) return
  uni.showModal({ title: '确认交卷', content: '交卷后不能修改，确定交卷？', success: (x) => { if (x.confirm) emit('run', 'submit', { review: review.value, decision: decision.value }) } })
}
async function loadGrants() { try { grants.value = (await call('GET', 'mcp/grants')).grants } catch (e) { /* 取不到時照常顯示複製那句話 */ } }
watch(() => props.m.n_subs, () => { redo.value = false; text.value = '' })
onMounted(() => {
  loadGrants()
  timer = setInterval(() => {
    if (props.locked || document.hidden) return
    if (step.value === 2 || redo.value) { emit('refresh'); if (grants.value && !grants.value.length) loadGrants() }
  }, 4000)
})
onUnmounted(() => clearInterval(timer))
</script>

<style scoped>
.mt { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.steps { display: flex; gap: 8px; } .s { flex: 1; display: flex; align-items: center; justify-content: center; gap: 6px; min-height: 40px; border-radius: 12px; background: rgba(255,255,255,.07); font-size: 13px; color: #b9c6e0; }
.s.on { background: var(--gold); color: var(--ink); font-weight: 700; } .s.ok { color: var(--ok); } .no { font-weight: 900; }
.boss { padding: 14px; border-radius: 4px 18px 18px 18px; background: rgba(255,255,255,.1); display: flex; flex-direction: column; gap: 6px; } .who { font-size: 13px; color: #b9c6e0; } .say { font-size: 16px; line-height: 1.6; }
.h { font-size: 17px; font-weight: 800; margin-top: 8px; }
.opt { min-height: 48px; padding: 10px 14px; box-sizing: border-box; display: flex; align-items: center; border-radius: 14px; border: 2px solid rgba(255,255,255,.16); font-size: 15px; line-height: 1.45; } .opt.on { border-color: var(--gold); background: var(--gold-soft); }
.go { min-height: 50px; display: flex; align-items: center; justify-content: center; border-radius: 16px; background: var(--gold); color: var(--ink); font-size: 16px; font-weight: 800; } .go.off { opacity: .45; } .go.ghost { background: rgba(255,255,255,.12); color: #e8edf8; }
.qa { padding: 10px 14px; border-radius: 14px; background: rgba(255,255,255,.06); display: flex; flex-direction: column; gap: 4px; } .q { font-size: 13px; color: #b9c6e0; } .a { font-size: 15px; line-height: 1.5; }
.line { padding: 14px; border-radius: 14px; background: rgba(0,0,0,.35); font-size: 15px; line-height: 1.6; } .wait { text-align: center; font-size: 14px; color: #b9c6e0; }
.alt { min-height: 40px; line-height: 40px; text-align: center; font-size: 14px; color: var(--link); }
.ta { width: 100%; height: 140px; box-sizing: border-box; padding: 12px; border-radius: 14px; background: rgba(0,0,0,.35); color: #e8edf8; font-size: 14px; } .bad { font-size: 13px; color: #ffb199; }
.res { max-height: 320px; overflow-y: auto; padding: 6px 14px; border-radius: 14px; background: rgba(0,0,0,.35); } .rl { display: flex; flex-wrap: wrap; gap: 4px 12px; padding: 8px 0; border-bottom: 1px solid rgba(255,255,255,.08); font-size: 14px; } .rk { color: #b9c6e0; } .rv { font-weight: 600; }
.note { font-size: 14px; line-height: 1.6; color: #cfd8ea; }
.file { margin-bottom: 10px; padding: 10px 12px; border-radius: 12px; background: rgba(0,0,0,.35); display: flex; flex-direction: column; gap: 6px; max-height: 300px; overflow: auto; } .fn { font-weight: 700; font-size: 14px; } .ft { white-space: pre-wrap; word-break: break-all; font-size: 12px; line-height: 1.6; font-family: monospace; }
.rvw { padding: 12px 14px; border-radius: 14px; background: rgba(255,255,255,.07); display: flex; flex-direction: column; gap: 10px; } .rt { font-size: 15px; line-height: 1.55; } .yn { display: flex; gap: 10px; }
.b { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 12px; background: rgba(255,255,255,.1); font-size: 15px; } .b.on { background: var(--ok); color: var(--ink); font-weight: 800; } .b.n.on { background: #ff9b85; }
</style>
