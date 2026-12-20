<!-- 發帖頁（2026-12-02 M8-3，PRD 4.7 F-COM）：選技能、類型，填標題和正文；先審後發，提交後回到詳情頁顯示「審核中」。
     數據：POST /api/community/posts；技能選項來自 /api/skills/tree（A、B）。可帶 ?skill=&kind= 預選。
     M8-4：帶 ?group= 時發到學習小組（技能固定為小組的，只組員可見）。 -->
<template>
  <view class="page">
    <view class="card">
      <text v-if="group" class="muted">发到小组：{{ group.name }}（{{ group.skill }}，只有组员能看到）</text>
      <text v-if="!group" class="muted">技能</text>
      <picker v-if="!group" :range="skills" range-key="name" :value="skillIdx" @change="(e) => (skillIdx = Number(e.detail.value))">
        <text class="pick">{{ skillIdx >= 0 && skills[skillIdx] ? skills[skillIdx].name : '请选择技能' }} ›</text>
      </picker>
      <text class="muted">类型</text>
      <view class="kinds">
        <text v-for="k in KINDS" :key="k.value" :class="['chip', { on: form.kind === k.value }]" @click="form.kind = k.value">{{ k.name }}</text>
      </view>
      <text class="muted">标题</text>
      <input v-model="form.title" class="ipt" :placeholder="`${LIMITS.titleMin}–${LIMITS.titleMax} 字`" :maxlength="LIMITS.titleMax" />
      <text class="muted">正文</text>
      <textarea v-model="form.body" class="ta" :placeholder="placeholder" :maxlength="LIMITS.bodyMax" />
      <text class="small">{{ NOTICE }}</text>
      <text v-if="error" class="err-t">{{ error }}</text>
      <view :class="['btn', { off: busy }]" @click="submit">{{ busy ? '提交中…' : '提交审核' }}</view>
    </view>
  </view>
</template>

<script setup>
import { ref, computed } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { ROUTES } from '../../utils/skills.js'
import { call, requireLogin } from '../../utils/session.js'
import { KINDS, LIMITS, NOTICE, detailUrl, skillOptions, validatePost } from '../../utils/community.js'
import { groupItem, groupPostUrl } from '../../utils/groups.js'

const skills = ref([])
const skillIdx = ref(-1)
const form = ref({ kind: 'qa', title: '', body: '' })
const error = ref('')
const busy = ref(false)
const group = ref(null)
let preset = ''
let groupId = 0

const placeholder = computed(() => ({
  qa: '说清楚你遇到的问题、用的工具和已经试过的方法',
  share: '分享你的提示词、参数或模板，并说明适合什么场景',
  critique: '描述你的练习作品和想得到哪方面的点评',
}[form.value.kind] + `（${LIMITS.bodyMin}–${LIMITS.bodyMax} 字）`))

/** 讀技能選項並按 ?skill= 預選。 */
async function loadSkills() {
  try {
    const trees = await Promise.all(ROUTES.map(({ id: r }) => call('GET', `skills/tree?route=${r}&script=hans`)))
    skills.value = skillOptions(trees, false)
    skillIdx.value = skills.value.findIndex((s) => s.value === preset)
  } catch (e) {
    error.value = '技能列表加载失败：' + e.message
  }
}

/** M8-4：組內發帖，讀小組信息（技能取小組的）。 */
async function loadGroup() {
  try {
    group.value = groupItem((await call('GET', `groups/${groupId}?script=hans`)).group)
  } catch (e) {
    error.value = e.message
  }
}

/** 提交：校驗 → 發帖 → 跳到詳情（審核中）。 */
async function submit() {
  if (busy.value) return
  const sk = group.value ? group.value.skillCode : (skills.value[skillIdx.value] || {}).value || ''
  const chk = validatePost({ ...form.value, skill_code: sk })
  if (!chk.ok) return (error.value = chk.error)
  if (group.value) chk.body.group_id = groupId
  busy.value = true
  error.value = ''
  try {
    const r = await call('POST', 'community/posts?script=hans', chk.body)
    uni.showToast({ title: group.value ? '已提交，审核通过后组员可见' : '已提交，审核通过后公开', icon: 'none' })
    uni.redirectTo({ url: detailUrl(r.post.id) })
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}

onLoad((q) => {
  preset = (q && q.skill) || ''
  if (q && KINDS.some((k) => k.value === q.kind)) form.value.kind = q.kind
  if (q && q.title) { try { form.value.title = decodeURIComponent(q.title) } catch (e) { form.value.title = q.title } }
  groupId = Number((q && q.group) || 0)
  const back = groupId ? groupPostUrl(groupId) : '/pages/community/post' + (preset ? `?skill=${encodeURIComponent(preset)}` : '')
  if (!requireLogin(back)) return
  if (groupId) return loadGroup()
  loadSkills()
})
</script>

<style scoped>
.page { min-height: 100vh; background: var(--bg); color: var(--text); padding: 10px 0 32px; }
.card { margin: 0 16px; padding: 14px; background: var(--panel); border-radius: 12px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 8px; }
.muted { font-size: 13px; color: var(--mut); margin-top: 4px; }
.small { font-size: 12px; color: var(--mut); line-height: 1.6; }
.pick { font-size: 15px; color: var(--link); }
.kinds { display: flex; flex-wrap: wrap; gap: 6px; }
.chip { font-size: 13px; padding: 6px 12px; border: 1px solid var(--line); border-radius: 14px; color: var(--text); }
.chip.on { background: var(--gold); border-color: var(--gold); color: var(--ink); }
.ipt { border: 1px solid var(--line); border-radius: 8px; padding: 8px; font-size: 14px; min-height: 22px; }
.ta { border: 1px solid var(--line); border-radius: 8px; padding: 8px; font-size: 14px; width: auto; height: 180px; }
.err-t { font-size: 13px; color: var(--bad); }
.btn { margin-top: 8px; min-height: 44px; border-radius: 10px; background: var(--gold); color: var(--ink); display: flex; align-items: center; justify-content: center; font-size: 15px; }
.btn.off { background: var(--off); }
</style>
