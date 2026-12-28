<!-- 一對一幫扶頁（2026-12-02 M8-5，PRD 4.7 F-COM）：我的帮扶码（複製／重置）、憑帮扶码申請、我幫扶的、幫扶我的。
     數據：/api/mentor/mine、POST /api/mentor/code/reset、/api/mentor/preview、POST /api/mentorships。 -->
<template>
  <view class="page">
    <text v-if="err" class="hint err">{{ err }}</text>

    <view v-if="loaded" class="card">
      <text class="sub">我的帮扶码</text>
      <template v-if="me.code">
        <view class="codebox">
          <text class="code">{{ me.code }}</text>
          <text class="act" @click="copy">复制</text>
          <text class="act" @click="reset">重置</text>
        </view>
        <text class="small">可帮扶：{{ me.mentor_skills.map((s) => s.name).join('、') }}<text v-if="me.success_count"> · 已帮成 {{ me.success_count }} 人</text></text>
      </template>
      <template v-else-if="lock">
        <text class="lk">🔒 {{ lock.title }}</text>
        <view v-for="(s, i) in lock.steps" :key="i" :class="['lst', { done: s.done, now: s.now }]"><text class="ln">{{ s.done ? '✓' : i + 1 }}</text><text>{{ s.name }}</text></view>
        <view class="g-btn" @click="goUnlock">{{ lock.label }}</view>
      </template>
    </view>

    <view v-if="mentorList.length" class="bar"><text class="sub">我帮扶的</text></view>
    <view v-for="m in mentorList" :key="m.id" class="item" @click="open(m)">
      <view class="row"><text class="title">{{ m.skill }}</text><text :class="['tag', m.status]">{{ m.statusName }}</text></view>
      <text class="meta">{{ m.date }}<text v-if="m.menteeStage"> · 对方进度：{{ m.menteeStage }}</text><text v-if="m.otherGone"> · 对方已注销</text></text>
      <text v-if="m.note" class="ex">{{ m.note }}</text>
    </view>

    <view v-if="menteeList.length" class="bar"><text class="sub">帮扶我的</text></view>
    <view v-for="m in menteeList" :key="m.id" class="item" @click="open(m)">
      <view class="row"><text class="title">{{ m.skill }}</text><text :class="['tag', m.status]">{{ m.statusName }}</text></view>
      <text class="meta">{{ m.date }}<text v-if="m.otherGone"> · 对方已注销</text></text>
    </view>

    <view class="card">
      <text class="sub">凭帮扶码申请帮扶</text>
      <input v-model="form.code" class="ipt" placeholder="对方的 8 位帮扶码" :maxlength="12" />
      <template v-if="pv">
        <text class="small">对方已帮扶成功 {{ pv.success_count }} 人<text v-if="pv.full"> · 名额已满</text></text>
        <picker v-if="pv.skills.length" :range="pv.skills" range-key="name" :value="skillIdx" @change="(e) => (skillIdx = Number(e.detail.value))">
          <text class="pick">{{ skillIdx >= 0 && pv.skills[skillIdx] ? pv.skills[skillIdx].name : '选择要帮扶的技能' }} ›</text>
        </picker>
        <text v-else class="small">没有可申请的技能</text>
        <textarea v-model="form.note" class="ta" :placeholder="`说明（选填，${MENTOR_LIMITS.noteMax} 字内）：卡在哪里、想怎么交流。不要留联系方式`" :maxlength="MENTOR_LIMITS.noteMax" />
      </template>
      <text v-if="applyErr" class="err-t">{{ applyErr }}</text>
      <view :class="['btn', { off: busy }]" @click="pv ? doApply() : doPreview()">{{ pv ? '提交申请' : '查看' }}</view>
    </view>
  </view>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { call, requireLogin } from '../../utils/session.js'
import { MENTOR_LIMITS, mentorItem, mentorUrl, normCode, unlockView, validateApply } from '../../utils/mentor.js'

const me = ref({ code: null, mentor_skills: [], as_mentor: [], as_mentee: [], success_count: 0 })
const loaded = ref(false)
const lock = computed(() => unlockView(me.value.unlock))
const err = ref('')
const form = ref({ code: '', note: '' })
const pv = ref(null)
const skillIdx = ref(-1)
const applyErr = ref('')
const busy = ref(false)

const mentorList = computed(() => me.value.as_mentor.map(mentorItem))
const menteeList = computed(() => me.value.as_mentee.map(mentorItem))
watch(() => form.value.code, () => { pv.value = null; skillIdx.value = -1 })

async function load() {
  try {
    me.value = await call('GET', 'mentor/mine?script=hans')
    err.value = ''
  } catch (e) {
    err.value = e.message
  } finally {
    loaded.value = true
  }
}

function copy() {
  uni.setClipboardData({ data: me.value.code })
}

function reset() {
  uni.showModal({
    title: '重置帮扶码', content: '重置后旧帮扶码立即失效，已有的帮扶不受影响。',
    success: async (m) => {
      if (!m.confirm) return
      try {
        me.value.code = (await call('POST', 'mentor/code/reset?script=hans')).code
      } catch (e) {
        uni.showToast({ title: e.message, icon: 'none' })
      }
    },
  })
}

async function doPreview() {
  const c = normCode(form.value.code)
  if (!c) return (applyErr.value = `请输入 ${MENTOR_LIMITS.codeLen} 位帮扶码`)
  applyErr.value = ''
  try {
    pv.value = await call('GET', `mentor/preview?script=hans&code=${c}`)
    skillIdx.value = pv.value.skills.length === 1 ? 0 : -1
  } catch (e) {
    applyErr.value = e.message
  }
}

async function doApply() {
  if (busy.value) return
  const chk = validateApply({ ...form.value, skill_code: (pv.value.skills[skillIdx.value] || {}).code || '' })
  if (!chk.ok) return (applyErr.value = chk.error)
  busy.value = true
  applyErr.value = ''
  try {
    const m = (await call('POST', 'mentorships?script=hans', chk.body)).mentorship
    form.value = { code: '', note: '' }
    uni.navigateTo({ url: mentorUrl(m.id) })
  } catch (e) {
    applyErr.value = e.message
  } finally {
    busy.value = false
  }
}

function open(m) {
  uni.navigateTo({ url: mentorUrl(m.id) })
}

/** 去解鎖：有進行中的技能就到那一關，沒有就到闖關地圖。 */
function goUnlock() {
  if (lock.value.code) uni.navigateTo({ url: `/pages/skills/detail?code=${encodeURIComponent(lock.value.code)}` })
  else uni.switchTab({ url: '/pages/skills/index' })
}

onShow(() => {
  if (!requireLogin('/pages/mentor/index')) return
  load()
})
</script>

<style scoped>
.page { min-height: 100vh; background: var(--bg); color: var(--text); padding: 10px 0 32px; }
.card { margin: 10px 16px 0; padding: 14px; background: var(--panel); border-radius: 12px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 8px; }
.item { margin: 8px 16px 0; padding: 12px 14px; background: var(--panel); border-radius: 12px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 4px; }
.bar { margin: 16px 16px 0; }
.row { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.title { font-size: 15px; font-weight: 600; }
.sub { font-size: 14px; font-weight: 600; }
.tag { flex-shrink: 0; font-size: 11px; padding: 1px 6px; border-radius: 8px; background: var(--sunk); color: var(--mut); }
.tag.pending { background: var(--gold-soft); color: var(--gold); }
.tag.active { background: var(--tint); color: var(--link); }
.tag.succeeded { background: var(--ok-soft); color: var(--ok); }
.meta { font-size: 12px; color: var(--mut); line-height: 1.6; }
.ex { font-size: 13px; color: var(--text); line-height: 1.6; }
.small { font-size: 12px; color: var(--mut); line-height: 1.6; }
.codebox { display: flex; align-items: center; gap: 10px; padding: 8px 10px; background: var(--bg); border-radius: 8px; }
.code { font-size: 18px; font-weight: 600; letter-spacing: 2px; font-family: monospace; flex: 1; }
.act { font-size: 14px; color: var(--link); }
.pick { font-size: 15px; color: var(--link); }
.ipt { border: 1px solid var(--line); border-radius: 8px; padding: 8px; font-size: 14px; min-height: 22px; }
.ta { border: 1px solid var(--line); border-radius: 8px; padding: 8px; font-size: 14px; width: auto; height: 80px; }
.hint { display: block; margin: 16px; color: var(--mut); font-size: 13px; text-align: center; }
.hint.err, .err-t { color: var(--bad); font-size: 13px; }
.btn { min-height: 44px; border-radius: 10px; background: var(--gold); color: var(--ink); display: flex; align-items: center; justify-content: center; font-size: 15px; }
.btn.off { background: var(--off); }
.lk { font-size: 15px; font-weight: 700; } .lst { display: flex; align-items: center; gap: 10px; font-size: 14px; line-height: 1.5; color: var(--mut); } .lst.now { color: var(--text); font-weight: 700; } .lst.done { color: var(--gold); }
.ln { width: 24px; height: 24px; line-height: 24px; border-radius: 12px; text-align: center; font-size: 13px; flex-shrink: 0; background: var(--tint); }
</style>
