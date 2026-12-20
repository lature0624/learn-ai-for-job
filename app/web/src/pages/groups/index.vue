<!-- 學習小組頁（2026-12-02 M8-4，PRD 4.7 F-COM）：我所在的小組、建組、憑邀請碼預覽並加入。
     數據：/api/groups/mine、POST /api/groups、/api/groups/preview、POST /api/groups/join；技能選項來自 /api/skills/tree。 -->
<template>
  <view class="page">
    <text class="notice">{{ GROUP_NOTICE }}</text>

    <view v-for="g in items" :key="g.id" class="card" @click="open(g)">
      <view class="row"><text class="title">{{ g.name }}</text><text class="tag">{{ g.role }}</text></view>
      <text class="meta">{{ g.skill }} · {{ g.size }} · {{ g.sizeNote }}</text>
    </view>
    <text v-if="loaded && !items.length && !err" class="hint">你还没有加入学习小组</text>
    <text v-if="err" class="hint err">{{ err }}</text>

    <view class="card">
      <text class="sub">凭邀请码加入</text>
      <input v-model="code" class="ipt" placeholder="8 位邀请码" :maxlength="12" />
      <view v-if="preview" class="pv">
        <text class="title">{{ preview.name }}</text>
        <text class="meta">{{ preview.skill }} · {{ preview.size }} · {{ preview.sizeNote }}</text>
        <text v-if="preview.intro" class="meta">{{ preview.intro }}</text>
      </view>
      <text v-if="joinErr" class="err-t">{{ joinErr }}</text>
      <view :class="['btn', { off: busy }]" @click="preview ? doJoin() : doPreview()">{{ preview ? '确认加入' : '查看小组' }}</view>
    </view>

    <view class="card">
      <text class="sub">建一个小组</text>
      <picker :range="skills" range-key="name" :value="skillIdx" @change="(e) => (skillIdx = Number(e.detail.value))">
        <text class="pick">{{ skillIdx >= 0 && skills[skillIdx] ? skills[skillIdx].name : '请选择技能' }} ›</text>
      </picker>
      <input v-model="form.name" class="ipt" :placeholder="`组名（${GROUP_LIMITS.nameMin}–${GROUP_LIMITS.nameMax} 字）`" :maxlength="GROUP_LIMITS.nameMax" />
      <textarea v-model="form.intro" class="ta" :placeholder="`简介（选填，${GROUP_LIMITS.introMax} 字内）：一起练什么、多久交流一次`" :maxlength="GROUP_LIMITS.introMax" />
      <text v-if="mkErr" class="err-t">{{ mkErr }}</text>
      <view :class="['btn', { off: busy }]" @click="create">创建小组</view>
    </view>
  </view>
</template>

<script setup>
import { ref, watch } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { ROUTES } from '../../utils/skills.js'
import { call, requireLogin } from '../../utils/session.js'
import { skillOptions } from '../../utils/community.js'
import { GROUP_LIMITS, GROUP_NOTICE, groupItem, groupUrl, normCode, validateGroup } from '../../utils/groups.js'

const items = ref([])
const loaded = ref(false)
const err = ref('')
const skills = ref([])
const skillIdx = ref(-1)
const form = ref({ name: '', intro: '' })
const code = ref('')
const preview = ref(null)
const joinErr = ref('')
const mkErr = ref('')
const busy = ref(false)

watch(code, () => { preview.value = null })

async function load() {
  try {
    items.value = (await call('GET', 'groups/mine?script=hans')).items.map(groupItem)
    err.value = ''
  } catch (e) {
    err.value = e.message
  } finally {
    loaded.value = true
  }
}

async function loadSkills() {
  if (skills.value.length) return
  try {
    const trees = await Promise.all(ROUTES.map(({ id: r }) => call('GET', `skills/tree?route=${r}&script=hans`)))
    skills.value = skillOptions(trees, false)
  } catch (e) {
    mkErr.value = '技能列表加载失败：' + e.message
  }
}

/** 先預覽再確認加入。 */
async function doPreview() {
  const c = normCode(code.value)
  if (!c) return (joinErr.value = `请输入 ${GROUP_LIMITS.codeLen} 位邀请码`)
  joinErr.value = ''
  try {
    const g = (await call('GET', `groups/preview?script=hans&code=${c}`)).group
    if (g.joined) return uni.navigateTo({ url: groupUrl(g.id) })
    preview.value = groupItem(g)
  } catch (e) {
    joinErr.value = e.message
  }
}

async function doJoin() {
  if (busy.value) return
  busy.value = true
  try {
    const g = (await call('POST', 'groups/join?script=hans', { code: normCode(code.value) })).group
    code.value = ''
    uni.navigateTo({ url: groupUrl(g.id) })
  } catch (e) {
    joinErr.value = e.message
  } finally {
    busy.value = false
  }
}

async function create() {
  if (busy.value) return
  const chk = validateGroup({ ...form.value, skill_code: (skills.value[skillIdx.value] || {}).value || '' })
  if (!chk.ok) return (mkErr.value = chk.error)
  busy.value = true
  mkErr.value = ''
  try {
    const g = (await call('POST', 'groups?script=hans', chk.body)).group
    form.value = { name: '', intro: '' }
    uni.navigateTo({ url: groupUrl(g.id) })
  } catch (e) {
    mkErr.value = e.message
  } finally {
    busy.value = false
  }
}

function open(g) {
  uni.navigateTo({ url: groupUrl(g.id) })
}

onShow(() => {
  if (!requireLogin('/pages/groups/index')) return
  load()
  loadSkills()
})
</script>

<style scoped>
.page { min-height: 100vh; background: var(--bg); color: var(--text); padding: 10px 0 32px; }
.notice { display: block; margin: 0 16px 4px; font-size: 12px; color: var(--mut); line-height: 1.6; }
.card { margin: 10px 16px 0; padding: 14px; background: var(--panel); border-radius: 12px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 8px; }
.row { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.title { font-size: 15px; font-weight: 600; }
.sub { font-size: 14px; font-weight: 600; }
.tag { flex-shrink: 0; font-size: 11px; padding: 1px 6px; border-radius: 8px; background: var(--tint); color: var(--link); }
.meta { font-size: 12px; color: var(--mut); line-height: 1.6; }
.small { font-size: 12px; color: var(--mut); line-height: 1.6; }
.pick { font-size: 15px; color: var(--link); }
.pv { padding: 10px; background: var(--bg); border-radius: 8px; display: flex; flex-direction: column; gap: 4px; }
.ipt { border: 1px solid var(--line); border-radius: 8px; padding: 8px; font-size: 14px; min-height: 22px; }
.ta { border: 1px solid var(--line); border-radius: 8px; padding: 8px; font-size: 14px; width: auto; height: 80px; }
.hint { display: block; margin: 16px; color: var(--mut); font-size: 13px; text-align: center; }
.hint.err, .err-t { color: var(--bad); font-size: 13px; }
.btn { min-height: 44px; border-radius: 10px; background: var(--gold); color: var(--ink); display: flex; align-items: center; justify-content: center; font-size: 15px; }
.btn.off { background: var(--off); }
</style>
