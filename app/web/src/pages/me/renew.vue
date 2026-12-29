<!-- 勳章補新（M17-6，2026-12-29）：技能內容有變化時，答幾道只考新增部分的題，全對後勳章標新版本。數據 /api/me/renewals/{code}。 -->
<template>
  <view class="page g-wide">
    <LoadFail v-if="err" :fail="err" back="/pages/me/honors" @retry="load" />
    <template v-if="d">
      <view class="card"><text class="h1">{{ d.version }}新增了什么</text><text class="p">{{ d.note }}</text></view>
      <view v-for="(q, i) in d.questions" :key="i" class="card">
        <text class="q">{{ i + 1 }}. {{ q.q }}</text>
        <view v-for="(o, k) in q.options" :key="k" :class="['o', { on: ans[i] === k }]" @click="pick(i, k)">{{ o }}</view>
        <text v-if="wrong.includes(i)" class="bad">这题不对，再想想</text>
        <text v-if="why[i]" class="p">{{ why[i] }}</text>
      </view>
      <text v-if="msg" class="msg">{{ msg }}</text>
      <button v-if="!done" class="btn" :disabled="busy || ans.length < d.questions.length || ans.includes(undefined)" @click="send">交答案</button>
      <button v-else class="btn" @click="back">看我的勋章</button>
    </template>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import LoadFail from '../../components/LoadFail.vue'
import { call } from '../../utils/session.js'
import { loadFail } from '../../utils/auth.js'

const d = ref(null)
const err = ref(null)
const ans = ref([])
const wrong = ref([])
const why = ref([])
const msg = ref('')
const done = ref(false)
const busy = ref(false)
let code = ''

async function load() {
  try { d.value = await call('GET', `me/renewals/${encodeURIComponent(code)}?script=hans`); ans.value = Array(d.value.questions.length).fill(undefined); err.value = null } catch (e) { err.value = loadFail(e) }
}
function pick(i, k) {
  if (done.value) return
  ans.value[i] = k
  wrong.value = wrong.value.filter((x) => x !== i)
}
async function send() {
  busy.value = true
  try {
    const r = await call('POST', `me/renewals/${encodeURIComponent(code)}?script=hans`, { answers: ans.value })
    done.value = r.passed
    wrong.value = r.wrong
    why.value = r.why
    msg.value = r.passed ? `补新完成，勋章已标「${r.version}」` : `还有 ${r.wrong.length} 题不对，改好再交`
  } catch (e) { msg.value = e.message } finally { busy.value = false }
}
const back = () => uni.redirectTo({ url: '/pages/me/honors' })
onLoad((q) => { code = (q && q.code) || ''; load() })
</script>

<style scoped>
.page { min-height: 100vh; background: var(--bg); color: var(--text); padding: 1px 0 32px; box-sizing: border-box; }
.card { margin: 14px 16px 0; padding: 14px 16px; border-radius: 16px; background: var(--panel); border: 1px solid var(--line); display: flex; flex-direction: column; gap: 10px; }
.h1 { font-size: 20px; font-weight: 800; } .p { font-size: 14px; line-height: 1.6; color: var(--mut); } .q { font-size: 16px; font-weight: 700; line-height: 1.5; }
.o { min-height: 44px; padding: 10px 14px; box-sizing: border-box; border-radius: 12px; border: 1px solid var(--line); font-size: 15px; line-height: 1.5; } .o.on { border-color: var(--gold); background: rgba(255, 210, 90, .12); }
.bad { font-size: 14px; color: var(--bad, #ff8a8a); } .msg { display: block; margin: 14px 16px 0; font-size: 15px; }
.btn { margin: 16px 16px 0; min-height: 48px; line-height: 48px; border-radius: 24px; background: var(--gold); color: var(--ink); font-size: 16px; font-weight: 800; } .btn[disabled] { opacity: .5; }
</style>
