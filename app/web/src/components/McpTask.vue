<!-- 用途：M19 MCP 協作題作答（2026-12-20）：① 選 3 個問題問客戶 ② 用戶自己的 AI 領材料交成果（每 4 秒看一次是否交到）③ 驗收：核對另一份初稿並拿主意。
     沒有連接 AI 時可整段複製給任何 AI，再把回覆粘貼回來。
     M19-8（2026-12-21）：題目收文件時，AI 用一次性地址上傳；也可在這裡手動上傳、刪除；驗收時顯示這一版交的文件。base＝接口前綴。
     M19-9（2026-12-28）：平台按成果畫出線框、色板，或做成可點的原型給用戶驗收。 -->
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
      <view v-if="paste && pf" class="go ghost" @click="copy(fullPrompt(m))">复制任务和材料</view>
      <template v-if="paste && !pf">
        <view class="go ghost" @click="copy(fullPrompt(m))">复制任务和材料</view>
        <textarea v-model="text" class="ta" :maxlength="60000" placeholder="把 AI 的回复粘贴到这里" />
        <text v-if="bad" class="bad">{{ bad }}</text>
        <view :class="['go', 'ghost', { off: locked || !text.trim() }]" @click="sendText">交成果</view>
      </template>
      <template v-if="m.uploads">
        <text class="h">文件 {{ m.uploads.items.length }}/{{ m.uploads.max }}</text>
        <view v-for="f in m.uploads.items" :key="f.id" class="up">
          <image v-if="f.media === 'image' && f.url" class="thumb" :src="abs(f.url)" mode="aspectFill" @click="look(f)" />
          <view class="ui"><text class="un">{{ f.id }} · {{ f.name || f.ftype }}</text><text class="us">{{ f.width ? `${f.width}×${f.height} · ` : '' }}{{ sizeText(f.size_bytes) }}</text>
            <view v-if="pf" class="chips"><text v-for="o in pf.opts" :key="o" :class="['chip', { on: pairs[f.id] === o }]" @click="pairs = { ...pairs, [f.id]: pairs[f.id] === o ? '' : o }">{{ o }}</text></view></view>
          <text class="ux" @click="drop(f)">✕</text>
        </view>
        <view v-if="pf && m.uploads.items.length" :class="['go', { off: locked || !paired }]" @click="sendPairs">交这 {{ m.uploads.items.length }} 张</view>
        <view v-if="m.uploads.items.length < m.uploads.max" :class="['go', 'ghost', { off: locked || upBusy }]" @click="pick">{{ upBusy ? '上传中…' : '上传文件' }}</view>
        <text v-if="upErr" class="bad">{{ upErr }}</text>
      </template>
      <text v-if="redo" class="alt" @click="redo = false">不重做了</text>
    </template>

    <template v-if="step === 3 && !redo">
      <text class="h">你的 AI 交的第 {{ m.n_subs }} 版</text>
      <view v-if="pic" class="pic"><DashChart :card="pic.card" :a="pic.a" /></view>
      <view v-if="shots.length" class="shots"><view v-for="f in shots" :key="f.id" class="shot">
        <image v-if="f.media === 'image' && f.url" class="big" :src="abs(f.url)" mode="widthFix" @click="look(f)" />
        <video v-else-if="f.media === 'video' && f.url" class="big" :src="abs(f.url)" controls />
        <text class="un">{{ f.id }} · {{ f.name }}</text></view></view>
      <image v-if="art" class="art" :src="art" mode="widthFix" />
      <view v-if="scr" class="proto"><text class="pn">{{ scr.name }}</text><view v-for="b in scr.btns" :key="b.text" class="pb" @click="at = b.to">{{ b.text }}</view><text class="alt" @click="at = ''">从头再点一遍</text></view>
      <view class="res"><view v-for="(l, i) in lines" :key="i" class="rl"><text class="rk">{{ l.k }}</text><text :class="['rv', { code: l.v.includes('\n') }]">{{ l.v }}</text></view></view>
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
import { call, session } from '../utils/session.js'
import { absData, apiUrl } from '../utils/net.js'
import DashChart from './DashChart.vue'
import { ASK_AI, chartOf, done, drawing, fullPrompt, lastFiles, pairResult, parseResult, pickField, protoPage, resultLines, sizeText, stepOf } from '../utils/mcp.js'

const props = defineProps({ aid: { type: Number, required: true }, m: { type: Object, required: true }, locked: { type: Boolean, default: false }, base: { type: String, default: '' } })
const emit = defineEmits(['run', 'refresh'])
const step = computed(() => stepOf(props.m))
const lines = computed(() => resultLines(props.m))
const pic = computed(() => chartOf(props.m))
const art = computed(() => drawing(props.m))
const at = ref('') // 可點原型現在在哪一頁
const scr = computed(() => protoPage(props.m, at.value))
const shots = computed(() => lastFiles(props.m))
const upBusy = ref(false)
const upErr = ref('')
const pf = computed(() => pickField(props.m))
const pairs = ref({})
const paired = computed(() => !!pairResult(props.m, pairs.value))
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
  const r = parseResult(text.value, props.m)
  bad.value = r ? '' : '没有找到 JSON，让 AI 只输出 JSON 再粘贴'
  if (r) emit('run', 'result', { result: r })
}
function sendPairs() {
  const r = pairResult(props.m, pairs.value)
  if (r && !props.locked) emit('run', 'result', { result: r })
}
function startRedo() { redo.value = true; text.value = '' }
function submit() {
  if (props.locked || !done(props.m, review.value, decision.value)) return
  uni.showModal({ title: '确认交卷', content: '交卷后不能修改，确定交卷？', success: (x) => { if (x.confirm) emit('run', 'submit', { review: review.value, decision: decision.value }) } })
}
// ---- M19-8 手動上傳文件 ----
const abs = (u) => apiUrl(u)
const look = (f) => uni.previewImage({ urls: [abs(f.url)] })
function pick() {
  if (props.locked || upBusy.value || !props.base) return
  uni.chooseFile({
    count: 1, type: 'all', extension: props.m.uploads.accept.split(','),
    success: (res) => {
      const f = res.tempFiles && res.tempFiles[0]
      if (!f) return
      upBusy.value = true
      upErr.value = ''
      const s = session()
      uni.uploadFile({
        // H5 的 uploadFile 需同時傳 file 和 filePath
        url: apiUrl(`/api/${props.base}/files?script=hans`), file: f, filePath: f.path, name: 'file',
        header: s ? { Authorization: `Bearer ${s.token}` } : {},
        success: (r) => {
          let d = null
          try { d = absData(typeof r.data === 'string' ? JSON.parse(r.data) : r.data) } catch (e) { d = null }
          if (r.statusCode >= 200 && r.statusCode < 300) emit('refresh')
          else upErr.value = (d && typeof d.detail === 'string' && d.detail) || (r.statusCode === 413 ? '文件太大' : `上传失败（${r.statusCode}）`)
        },
        fail: () => { upErr.value = '上传失败，请检查网络' },
        complete: () => { upBusy.value = false },
      })
    },
  })
}
function drop(f) {
  if (props.locked || upBusy.value) return
  uni.showModal({ title: '删除文件', content: `删除 ${f.name || f.id}？`, success: async (x) => {
    if (!x.confirm) return
    try { await call('DELETE', `${props.base}/files/${f.id}?script=hans`); upErr.value = ''; emit('refresh') } catch (e) { upErr.value = e.message }
  } })
}

async function loadGrants() { try { grants.value = (await call('GET', 'mcp/grants')).grants } catch (e) { /* 取不到時照常顯示複製那句話 */ } }
watch(() => props.m.n_subs, () => { redo.value = false; text.value = ''; at.value = '' })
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
.res { max-height: 320px; overflow-y: auto; padding: 6px 14px; border-radius: 14px; background: rgba(0,0,0,.35); } .rl { display: flex; flex-wrap: wrap; gap: 4px 12px; padding: 8px 0; border-bottom: 1px solid rgba(255,255,255,.08); font-size: 14px; } .rk { color: #b9c6e0; } .rv { font-weight: 600; white-space: pre-wrap; word-break: break-word; }
.rv.code { width: 100%; white-space: pre-wrap; word-break: break-all; font: 400 13px/1.6 monospace; }
.art { width: 100%; max-width: 400px; align-self: center; border-radius: 14px; }
.proto { width: 260px; min-height: 400px; align-self: center; box-sizing: border-box; padding: 20px 16px; border-radius: 28px; border: 6px solid #0b1020; background: #fff; display: flex; flex-direction: column; gap: 10px; } .pn { text-align: center; font-size: 18px; font-weight: 800; color: #1c2740; margin-bottom: 8px; }
.pb { min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 12px; background: #e6ecfb; color: #1b3f8b; font-size: 15px; } .proto .alt { margin-top: auto; color: #1b3f8b; }
.pic { padding: 12px; border-radius: 14px; background: #fff; }
.note { font-size: 14px; line-height: 1.6; color: #cfd8ea; }
.file { margin-bottom: 10px; padding: 10px 12px; border-radius: 12px; background: rgba(0,0,0,.35); display: flex; flex-direction: column; gap: 6px; max-height: 300px; overflow: auto; } .fn { font-weight: 700; font-size: 14px; } .ft { white-space: pre-wrap; word-break: break-all; font-size: 12px; line-height: 1.6; font-family: monospace; }
.up { display: flex; align-items: center; gap: 10px; padding: 8px 12px; border-radius: 12px; background: rgba(255,255,255,.07); } .thumb { width: 52px; height: 52px; border-radius: 8px; flex-shrink: 0; }
.ui { flex: 1; display: flex; flex-direction: column; gap: 2px; min-width: 0; } .un { font-size: 14px; word-break: break-all; } .us { font-size: 12px; color: #b9c6e0; } .ux { width: 40px; height: 40px; line-height: 40px; text-align: center; color: #ffb199; font-size: 16px; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 4px; } .chip { padding: 6px 10px; border-radius: 10px; background: rgba(255,255,255,.1); font-size: 13px; } .chip.on { background: var(--gold); color: var(--ink); font-weight: 700; }
.shots { display: flex; flex-direction: column; gap: 10px; } .shot { display: flex; flex-direction: column; gap: 4px; } .big { width: 100%; border-radius: 12px; background: rgba(0,0,0,.35); }
.rvw { padding: 12px 14px; border-radius: 14px; background: rgba(255,255,255,.07); display: flex; flex-direction: column; gap: 10px; } .rt { font-size: 15px; line-height: 1.55; } .yn { display: flex; gap: 10px; }
.b { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 12px; background: rgba(255,255,255,.1); font-size: 15px; } .b.on { background: var(--ok); color: var(--ink); font-weight: 800; } .b.n.on { background: #ff9b85; }
</style>
