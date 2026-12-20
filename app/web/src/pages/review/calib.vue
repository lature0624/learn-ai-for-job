<!-- 校準考核（2026-12-02 M6-2 後端、M6-6 前端，PRD F-REV-1／2）：開考或續做，逐份評 5 份已知答案的作品（匿名，不看原評審和 AI 預檢），
     每份保存答卷（交卷前可回改），5 份都評完才可交卷；交卷後顯示偏差、一致數和是否通過。 -->
<template>
  <view class="wrap">
    <view class="card">
      <text class="h2">{{ name }} · 校准考核</text>
      <text v-if="v" class="small">当前状态：{{ v.status }}</text>
      <text v-if="v" class="small">{{ v.rule }}</text>
      <text v-if="v && v.last" class="small">{{ v.last }}</text>
      <text v-if="resultText" :class="['res', passed ? 'ok-t' : 'err-t']">{{ resultText }}</text>
      <text v-if="err" class="small err">{{ err }}</text>
    </view>

    <template v-if="exam">
      <view class="card">
        <text class="h2">第 {{ no }} / {{ exam.n }} 份</text>
        <view class="chips">
          <view v-for="i in exam.n" :key="i" :class="['chip', { on: i === no, done: exam.answered.includes(i) }]" @click="open(i)">
            {{ i }}{{ exam.answered.includes(i) ? ' ✓' : '' }}
          </view>
        </view>
      </view>
      <template v-if="work">
        <view v-if="work.unavailable" class="card"><text class="small">原作品已删除，材料不可查看；仍需按评分表作答。</text></view>
        <WorkMaterials v-else :d="work" />
        <ReviewForm v-if="form" :form="form" />
        <view class="actions">
          <view :class="['btn', { off: busy }]" @click="save">保存本份{{ no < exam.n ? '，下一份' : '' }}</view>
          <view :class="['btn', 'ghost', { off: busy || exam.answered.length < exam.n }]" @click="finish">交卷（已评 {{ exam.answered.length }}/{{ exam.n }}）</view>
        </view>
      </template>
    </template>
    <view v-else-if="v && !resultText" class="actions">
      <view :class="['btn', { off: busy || !v.canStart }]" @click="start">{{ v.btn }}</view>
      <text v-if="!v.canStart" class="small c">{{ v.reason }}</text>
    </view>
    <view v-if="resultText || missing" class="actions"><view class="btn ghost" @click="back">返回评审资格</view></view>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { call, requireLogin } from '../../utils/session.js'
import { CALIB_MISSING_SKILL, calibResultText, calibView, emptyForm, formBody, formErrors } from '../../utils/review.js'
import WorkMaterials from '../../components/WorkMaterials.vue'
import ReviewForm from '../../components/ReviewForm.vue'

const skill = ref('')
const name = ref('')
const v = ref(null)
const exam = ref(null)
const no = ref(1)
const work = ref(null)
const form = ref(null)
const busy = ref(false)
const err = ref('')
const resultText = ref('')
const passed = ref(false)
const missing = ref(false)

onLoad(async (q) => {
  skill.value = q.skill || ''
  name.value = q.name || skill.value
  // M10-3d：缺 skill 參數（直接打開）不請求接口，提示從評審資格頁進入
  if (!skill.value) {
    missing.value = true
    name.value = '评审'
    err.value = CALIB_MISSING_SKILL
    return
  }
  if (!requireLogin(`/pages/review/calib?skill=${encodeURIComponent(skill.value)}`)) return
  await refresh()
})

/** 讀校準狀態；有進行中的考核則打開第一份未評的。 */
async function refresh() {
  err.value = ''
  try {
    const s = await call('GET', `me/reviewer/${encodeURIComponent(skill.value)}/calibration?script=hans`)
    apply(s)
  } catch (e) {
    err.value = e.message
  }
}

function apply(s) {
  v.value = calibView(s)
  exam.value = s.exam
  if (s.exam) {
    const first = Array.from({ length: s.exam.n }, (_, i) => i + 1).find((i) => !s.exam.answered.includes(i)) || 1
    open(first)
  }
}

/** 開始（或續做）考核。 */
async function start() {
  if (busy.value || !v.value.canStart) return
  busy.value = true
  try {
    apply(await call('POST', `me/reviewer/${encodeURIComponent(skill.value)}/calibration?script=hans`))
  } catch (e) {
    uni.showToast({ title: e.message, icon: 'none' })
  }
  busy.value = false
}

/** 打開第 i 份材料和本人已填答卷。 */
async function open(i) {
  no.value = i
  work.value = null
  form.value = null
  try {
    const d = await call('GET', `me/calibration/${exam.value.id}/${i}?script=hans`)
    work.value = d
    form.value = emptyForm(d.rubric, d.deliverables, d.answer)
    uni.pageScrollTo({ scrollTop: 0, duration: 0 })
  } catch (e) {
    err.value = e.message
  }
}

/** 保存本份答卷，然後跳到下一份未評的。 */
async function save() {
  if (busy.value) return
  const errs = formErrors(form.value, false)
  if (errs.length) return uni.showToast({ title: errs[0], icon: 'none' })
  busy.value = true
  try {
    const r = await call('POST', `me/calibration/${exam.value.id}/${no.value}?script=hans`, formBody(form.value, false))
    exam.value = { ...exam.value, answered: r.answered }
    const next = Array.from({ length: r.n }, (_, i) => i + 1).find((i) => !r.answered.includes(i))
    uni.showToast({ title: '已保存', icon: 'none' })
    if (next) await open(next)
  } catch (e) {
    uni.showToast({ title: e.message, icon: 'none' })
  }
  busy.value = false
}

/** 交卷：二次確認後判定。 */
function finish() {
  if (busy.value || exam.value.answered.length < exam.value.n) return
  uni.showModal({
    title: '交卷', content: '交卷后不能再修改，确定交卷？',
    success: async (m) => {
      if (!m.confirm) return
      busy.value = true
      try {
        const r = await call('POST', `me/calibration/${exam.value.id}/finish?script=hans`)
        passed.value = r.passed
        resultText.value = calibResultText(r)
        exam.value = null
        work.value = null
        uni.pageScrollTo({ scrollTop: 0, duration: 0 })
      } catch (e) {
        uni.showToast({ title: e.message, icon: 'none' })
      }
      busy.value = false
    },
  })
}

function back() {
  uni.navigateBack({ fail: () => uni.redirectTo({ url: '/pages/review/index' }) })
}
</script>

<style scoped>
.wrap { padding-bottom: 40px; }
.card { background: var(--panel); border-radius: 12px; padding: 14px 16px; margin: 10px 16px 0; display: flex; flex-direction: column; }
.h2 { font-size: 16px; font-weight: 600; margin-bottom: 6px; }
.small { font-size: 12px; color: var(--mut); line-height: 1.5; }
.c { text-align: center; margin-top: 8px; }
.err { color: var(--bad); }
.res { font-size: 14px; margin-top: 8px; line-height: 1.6; }
.ok-t { color: var(--ok); }
.err-t { color: var(--bad); }
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.chip { font-size: 13px; padding: 4px 12px; border-radius: 14px; background: var(--sunk); }
.chip.done { background: var(--ok-soft); color: var(--ok); }
.chip.on { background: var(--gold); color: var(--ink); }
.actions { margin: 16px; display: flex; flex-direction: column; gap: 10px; }
.btn { height: 42px; line-height: 42px; text-align: center; border-radius: 21px; background: var(--gold); color: var(--ink); font-size: 15px; }
.btn.ghost { background: var(--panel); color: var(--link); border: 1px solid var(--gold); }
.btn.off { opacity: 0.5; }
</style>
