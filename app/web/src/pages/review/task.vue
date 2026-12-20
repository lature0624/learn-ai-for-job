<!-- 同行評審頁（2026-12-02 M6-4 後端、M6-6 前端，PRD F-REV-4）：匿名材料、圖上圈位置、評分表每條 4 級＋理由、成品逐項、總評、嚴重不合格；
     只能提交一次，提交後才顯示 AI 預評（僅供參考）。已提交的任務只讀回看本人答卷和 AI 預評。 -->
<template>
  <view class="wrap">
    <view v-if="err" class="card"><text class="small err">{{ err }}</text></view>
    <template v-if="d">
      <view class="card">
        <text class="h2">评审任务 · {{ d.skill_code }}</text>
        <text class="small">{{ d.status_name }}<text v-if="d.hours_left != null"> · {{ hoursText(d.hours_left) }}（{{ fmtBeijing(d.due_at) }} 前）</text></text>
        <text class="small">作品匿名。请按公开评分表独立评审，提交后才能看到 AI 预评，且不能修改。</text>
      </view>
      <WorkMaterials :d="d" :marks="form.marks" :markable="!done" @mark="onMark" />
      <ReviewForm :form="form" peer :readonly="done" />
      <view v-if="!done" class="actions">
        <view :class="['btn', { off: busy }]" @click="submit">提交评审</view>
      </view>
      <view v-if="pc" class="card">
        <text class="h2">AI 预评（仅供参考）</text>
        <view v-for="c in pc.criteria" :key="'pc' + c.no" class="sub">
          <view class="kv"><text class="li">{{ c.no }}. {{ c.name }}</text><text class="li">{{ c.level }}</text></view>
          <text class="small">{{ c.reason }}</text>
        </view>
        <template v-if="pc.doubts.length">
          <text class="h3">疑点</text>
          <text v-for="(x, i) in pc.doubts" :key="'db' + i" class="li">· {{ x }}</text>
        </template>
        <text v-if="pc.summary" class="stem">{{ pc.summary }}</text>
        <text class="small">AI 预评不决定结果，结论由评审员给出。</text>
      </view>
      <view v-else-if="done" class="card"><text class="small">本作品没有 AI 预评。</text></view>
      <view v-if="done" class="actions"><view class="btn ghost" @click="back">返回任务列表</view></view>
    </template>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { call, requireLogin } from '../../utils/session.js'
import { addPeerMark, emptyForm, formBody, formErrors, hoursText, precheckView } from '../../utils/review.js'
import { fmtBeijing } from '../../utils/test.js'
import WorkMaterials from '../../components/WorkMaterials.vue'
import ReviewForm from '../../components/ReviewForm.vue'

const id = ref(0)
const d = ref(null)
const form = ref(null)
const done = ref(false)
const pc = ref(null)
const busy = ref(false)
const err = ref('')

onLoad(async (q) => {
  id.value = parseInt(q.id, 10) || 0
  if (!requireLogin(`/pages/review/task?id=${id.value}`)) return
  try {
    const r = await call('GET', `me/review-tasks/${id.value}?script=hans`)
    form.value = emptyForm(r.rubric, r.deliverables, r.answer)
    done.value = r.status === 'submitted'
    pc.value = done.value ? precheckView(r.ai_precheck, r.rubric) : null
    d.value = r
  } catch (e) {
    err.value = e.message
  }
})

/** 材料上點擊 → 新增圈點。 */
function onMark({ fileId, rel, t }) {
  const r = addPeerMark(form.value.marks, fileId, rel, t)
  if (r.error) return uni.showToast({ title: r.error, icon: 'none' })
  form.value.marks = r.marks
}

/** 提交（二次確認）；成功後轉只讀並顯示 AI 預評。 */
function submit() {
  if (busy.value) return
  const errs = formErrors(form.value, true)
  if (errs.length) return uni.showToast({ title: errs[0], icon: 'none' })
  uni.showModal({
    title: '提交评审', content: '提交后不能修改，确定提交？',
    success: async (m) => {
      if (!m.confirm) return
      busy.value = true
      try {
        const r = await call('POST', `me/review-tasks/${id.value}?script=hans`, formBody(form.value, true))
        done.value = true
        pc.value = precheckView(r.ai_precheck, d.value.rubric)
        uni.showToast({ title: '已提交', icon: 'none' })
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
.h3 { font-size: 14px; font-weight: 600; margin-top: 8px; }
.li { font-size: 13px; line-height: 1.6; color: var(--text); }
.stem { font-size: 13px; line-height: 1.6; margin-top: 6px; }
.small { font-size: 12px; color: var(--mut); line-height: 1.5; }
.err { color: var(--bad); }
.sub { margin-top: 8px; display: flex; flex-direction: column; }
.kv { display: flex; justify-content: space-between; gap: 8px; }
.actions { margin: 16px; display: flex; flex-direction: column; gap: 10px; }
.btn { height: 42px; line-height: 42px; text-align: center; border-radius: 21px; background: var(--gold); color: var(--ink); font-size: 15px; }
.btn.ghost { background: var(--panel); color: var(--link); border: 1px solid var(--gold); }
.btn.off { opacity: 0.5; }
</style>
