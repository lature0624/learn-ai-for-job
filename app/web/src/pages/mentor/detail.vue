<!-- 幫扶詳情（2026-12-02 M8-5，PRD 4.7 F-COM）：技能、狀態、申請說明、可做操作（接受／拒絕／撤回／結束）、雙方留言。
     數據：/api/mentorships/{id}、POST /api/mentorships/{id}/{accept|decline|cancel|end}、POST /api/mentorships/{id}/messages。 -->
<template>
  <view class="page">
    <view v-if="m" class="card">
      <view class="row"><text class="title">{{ m.skill }}</text><text :class="['tag', m.status]">{{ m.statusName }}</text></view>
      <text class="meta">{{ m.roleName }} · 申请于 {{ m.date }}<text v-if="m.menteeStage"> · 对方进度：{{ m.menteeStage }}</text></text>
      <text v-if="m.note" class="ex">申请说明：{{ m.note }}</text>
      <text v-if="m.otherGone" class="warn">对方已注销</text>
      <text v-if="m.status === 'succeeded'" class="ok">对方在帮扶期间通过了平台验证{{ m.role === 'mentor' ? `，你已获得 ${MENTOR_LIMITS.successPoints} 积分` : '' }}</text>
      <view class="acts">
        <view v-for="a in acts" :key="a" :class="['abtn', a]" @click="doAct(a)">{{ ACTION_TEXT[a].name }}</view>
      </view>
    </view>
    <text v-if="err" class="hint err">{{ err }}</text>

    <view v-if="m" class="bar"><text class="sub">留言（只有你们两人能看到）</text></view>
    <view v-for="x in msgs" :key="x.id" :class="['msg', { mine: x.mine }]">
      <text class="who">{{ x.mine ? '我' : (m.role === 'mentor' ? '对方（被帮扶者）' : '对方（帮扶者）') }} · {{ x.at.slice(0, 16).replace('T', ' ') }}</text>
      <text class="body">{{ x.body }}</text>
    </view>
    <text v-if="m && !msgs.length" class="hint">还没有留言</text>

    <view v-if="m && m.canChat" class="card">
      <textarea v-model="text" class="ta" :placeholder="`留言（${MENTOR_LIMITS.msgMax} 字内），不要留联系方式`" :maxlength="MENTOR_LIMITS.msgMax" />
      <text v-if="sendErr" class="err-t">{{ sendErr }}</text>
      <view :class="['btn', { off: busy }]" @click="send">发送</view>
    </view>
  </view>
</template>

<script setup>
import { computed, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { call, requireLogin } from '../../utils/session.js'
import { ACTION_TEXT, MENTOR_LIMITS, actions, mentorItem, validateMsg } from '../../utils/mentor.js'

let id = 0
const raw = ref(null)
const m = computed(() => (raw.value ? mentorItem(raw.value) : null))
const acts = computed(() => (raw.value ? actions(raw.value) : []))
const msgs = ref([])
const err = ref('')
const text = ref('')
const sendErr = ref('')
const busy = ref(false)

function set(d) {
  raw.value = d
  msgs.value = d.messages || []
}

async function load() {
  try {
    set((await call('GET', `mentorships/${id}?script=hans`)).mentorship)
    err.value = ''
  } catch (e) {
    raw.value = null
    err.value = e.message
  }
}

function doAct(a) {
  uni.showModal({
    title: ACTION_TEXT[a].name, content: ACTION_TEXT[a].confirm,
    success: async (r) => {
      if (!r.confirm) return
      try {
        set((await call('POST', `mentorships/${id}/${a}?script=hans`)).mentorship)
      } catch (e) {
        uni.showToast({ title: e.message, icon: 'none' })
      }
    },
  })
}

async function send() {
  if (busy.value) return
  const chk = validateMsg(text.value)
  if (!chk.ok) return (sendErr.value = chk.error)
  busy.value = true
  sendErr.value = ''
  try {
    msgs.value = (await call('POST', `mentorships/${id}/messages?script=hans`, chk.body)).messages
    text.value = ''
  } catch (e) {
    sendErr.value = e.message
  } finally {
    busy.value = false
  }
}

onLoad((q) => {
  id = Number((q && q.id) || 0)
})
onShow(() => {
  if (!requireLogin('/pages/mentor/detail?id=' + id)) return
  load()
})
</script>

<style scoped>
.page { min-height: 100vh; background: var(--bg); color: var(--text); padding: 10px 0 32px; }
.card { margin: 10px 16px 0; padding: 14px; background: var(--panel); border-radius: 12px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 8px; }
.row { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.bar { margin: 16px 16px 0; }
.title { font-size: 16px; font-weight: 600; }
.sub { font-size: 14px; font-weight: 600; }
.tag { flex-shrink: 0; font-size: 11px; padding: 1px 6px; border-radius: 8px; background: var(--sunk); color: var(--mut); }
.tag.pending { background: var(--gold-soft); color: var(--gold); }
.tag.active { background: var(--tint); color: var(--link); }
.tag.succeeded { background: var(--ok-soft); color: var(--ok); }
.meta { font-size: 12px; color: var(--mut); line-height: 1.6; }
.ex { font-size: 13px; color: var(--text); line-height: 1.6; }
.warn { font-size: 12px; color: var(--gold); }
.ok { font-size: 13px; color: var(--ok); }
.acts { display: flex; gap: 10px; flex-wrap: wrap; }
.abtn { padding: 8px 16px; border-radius: 8px; font-size: 14px; background: var(--sunk); color: var(--text); }
.abtn.accept { background: var(--gold); color: var(--ink); }
.abtn.end, .abtn.decline { color: var(--bad); }
.msg { margin: 8px 16px 0; padding: 10px 12px; background: var(--panel); border-radius: 10px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 4px; }
.msg.mine { background: var(--tint); border-color: var(--line); }
.who { font-size: 11px; color: var(--mut); }
.body { font-size: 14px; line-height: 1.6; white-space: pre-wrap; }
.ta { border: 1px solid var(--line); border-radius: 8px; padding: 8px; font-size: 14px; width: auto; height: 80px; }
.hint { display: block; margin: 16px; color: var(--mut); font-size: 13px; text-align: center; }
.hint.err, .err-t { color: var(--bad); font-size: 13px; }
.btn { min-height: 44px; border-radius: 10px; background: var(--gold); color: var(--ink); display: flex; align-items: center; justify-content: center; font-size: 15px; }
.btn.off { background: var(--off); }
</style>
