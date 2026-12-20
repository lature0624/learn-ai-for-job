<!-- 用途：M19-13 個人資料（2026-12-20）：工作經歷、項目、教育三段，每條標「本人填写」或「已验证」。
     添加和修改在本頁展開表單；工作經歷的驗證去工作身份頁（帶上公司和崗位），教育去教育背景頁。數據：/api/profile。 -->
<template>
  <view class="page">
    <text v-if="err" class="err">{{ err }}</text>

    <template v-if="!form">
      <view v-for="s in sections" :key="s.key" class="card">
        <view class="top"><text class="h">{{ s.name }}</text><text v-if="s.key === 'education' || s.items.length < data.max" class="act" @click="add(s.key)">{{ s.key === 'education' && s.items.length ? '管理' : '＋ 添加' }}</text></view>
        <view v-for="x in s.items" :key="x.id" class="it">
          <view class="top"><text class="nm">{{ x.title }}</text><text :class="['tag', { verified: x.verified }]">{{ x.tag }}</text></view>
          <text class="sm">{{ x.meta }}</text>
          <text v-if="x.summary" class="tx">{{ x.summary }}</text>
          <text v-if="x.host" class="sm">{{ x.host }}</text>
          <view v-if="s.key !== 'education'" class="row">
            <text v-if="s.key === 'work' && !x.verified" class="act" @click="verify(x)">去验证</text>
            <text class="act" @click="edit(x)">修改</text>
            <text class="act del" @click="remove(x)">删除</text>
          </view>
        </view>
      </view>
      <view v-if="loaded" class="card sw"><text class="nm">对雇主显示</text><switch :checked="data.employer_visible" color="#2f6bff" @change="setVis" /></view>
    </template>

    <view v-else class="card">
      <text class="h">{{ editing ? '修改' : '添加' }}{{ PROFILE_KINDS[form.kind] }}</text>
      <input v-model="form.name" class="ipt" :placeholder="work ? '公司全称' : '项目名称'" :maxlength="PROFILE_LIMITS.nameMax" />
      <input v-model="form.role" class="ipt" :placeholder="work ? '岗位' : '我的角色（选填）'" :maxlength="PROFILE_LIMITS.roleMax" />
      <view class="years">
        <picker class="pk" mode="date" fields="month" start="1950-01" :end="YM" :value="form.start_ym" @change="form.start_ym = $event.detail.value.slice(0, 7)"><view class="ipt yr">{{ form.start_ym }} 开始</view></picker>
        <picker v-if="form.end_ym" class="pk" mode="date" fields="month" :start="form.start_ym" :end="YM" :value="form.end_ym" @change="form.end_ym = $event.detail.value.slice(0, 7)"><view class="ipt yr">{{ form.end_ym }} 结束</view></picker>
      </view>
      <view class="seg"><view :class="['sb', { on: !form.end_ym }]" @click="form.end_ym = ''">至今</view><view :class="['sb', { on: form.end_ym }]" @click="form.end_ym = form.end_ym || YM">已结束</view></view>
      <textarea v-model="form.summary" class="ta" :placeholder="work ? '做了什么、结果如何（选填）' : '解决了什么问题、结果如何（选填）'" :maxlength="PROFILE_LIMITS.summaryMax" />
      <input v-if="!work" v-model="form.url" class="ipt" placeholder="项目链接（选填）" :maxlength="PROFILE_LIMITS.urlMax" />
      <text v-if="editing && editing.verified" class="sm">改公司、岗位或时间后可能要重新验证</text>
      <text v-if="msg" class="err">{{ msg }}</text>
      <view :class="['g-btn', { off: busy }]" @click="save">保存</view>
      <view class="btn" @click="form = null">取消</view>
    </view>
  </view>
</template>

<script setup>
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { call, requireLogin } from '../../utils/session.js'
import { PROFILE_KINDS, PROFILE_LIMITS, blankEntry, profileSections, thisMonth, validateEntry } from '../../utils/profile.js'

const YM = thisMonth()
const data = ref({ max: PROFILE_LIMITS.max })
const loaded = ref(false)
const err = ref('')
const msg = ref('')
const busy = ref(false)
const form = ref(null)
const editing = ref(null)
const work = computed(() => form.value && form.value.kind === 'work')
const sections = computed(() => (loaded.value ? profileSections(data.value, true) : []))
const toast = (title) => uni.showToast({ title, icon: 'none' })

async function load() {
  try {
    data.value = await call('GET', 'profile?script=hans')
    err.value = ''
    loaded.value = true
  } catch (e) { err.value = e.message }
}
function add(key) {
  if (key === 'education') return uni.navigateTo({ url: '/pages/education/index' })
  msg.value = ''
  editing.value = null
  form.value = blankEntry(key, YM)
}
function edit(x) {
  msg.value = ''
  editing.value = x
  form.value = { kind: x.kind, name: x.name, role: x.role, start_ym: x.start_ym, end_ym: x.end_ym, summary: x.summary, url: x.url }
}
async function save() {
  if (busy.value) return
  const c = validateEntry(form.value, YM)
  if (!c.ok) return (msg.value = c.error)
  busy.value = true
  msg.value = ''
  try {
    await call(editing.value ? 'PUT' : 'POST', `profile/entries${editing.value ? '/' + editing.value.id : ''}?script=hans`, c.body)
    form.value = null
    await load()
  } catch (e) { msg.value = e.message } finally { busy.value = false }
}
function verify(x) {
  uni.navigateTo({ url: `/pages/identity/index?company=${encodeURIComponent(x.name)}&title=${encodeURIComponent(x.role)}` })
}
function remove(x) {
  uni.showModal({ title: `删除${PROFILE_KINDS[x.kind]}`, content: x.title, success: async (m) => {
    if (!m.confirm) return
    try { await call('DELETE', `profile/entries/${x.id}?script=hans`); await load() } catch (e) { toast(e.message) }
  } })
}
async function setVis(ev) {
  try {
    const r = await call('PUT', 'profile/visibility?script=hans', { employer_visible: !!ev.detail.value })
    data.value.employer_visible = r.employer_visible
    toast('已保存')
  } catch (e) { toast(e.message); await load() }
}

onShow(() => { if (requireLogin('/pages/profile/index')) load() })
</script>

<style scoped>
.page { min-height: 100vh; box-sizing: border-box; padding: 16px 16px 40px; background: var(--bg); color: var(--text); display: flex; flex-direction: column; gap: 14px; }
.card { padding: 16px; border-radius: 16px; background: var(--panel); border: 1px solid var(--line); display: flex; flex-direction: column; gap: 12px; }
.card.sw { flex-direction: row; align-items: center; justify-content: space-between; }
.top { display: flex; justify-content: space-between; align-items: center; gap: 10px; } .h { font-size: 18px; font-weight: 800; } .nm { font-size: 16px; font-weight: 700; line-height: 1.4; min-width: 0; word-break: break-word; }
.it { display: flex; flex-direction: column; gap: 6px; padding-top: 12px; border-top: 1px solid var(--line); }
.tag { flex-shrink: 0; font-size: 12px; font-weight: 700; line-height: 24px; padding: 0 10px; border-radius: 12px; background: var(--tint); color: var(--mut); } .tag.verified { background: var(--gold); color: var(--ink); }
.sm { font-size: 13px; color: var(--mut); line-height: 1.6; word-break: break-word; } .tx { font-size: 14px; line-height: 1.6; white-space: pre-wrap; word-break: break-word; } .err { color: #ffb199; font-size: 14px; }
.ipt { height: 48px; line-height: 48px; box-sizing: border-box; padding: 0 12px; border: 1px solid var(--line); border-radius: 12px; font-size: 16px; background: var(--bg); color: var(--text); }
.ta { width: 100%; height: 120px; box-sizing: border-box; padding: 12px; border: 1px solid var(--line); border-radius: 12px; font-size: 16px; line-height: 1.5; background: var(--bg); color: var(--text); }
.seg { display: flex; gap: 8px; } .sb { min-height: 44px; line-height: 44px; padding: 0 14px; border-radius: 12px; border: 1px solid var(--line); font-size: 14px; box-sizing: border-box; } .sb.on { border-color: var(--gold); background: var(--tint); color: var(--link); font-weight: 700; }
.years { display: flex; gap: 10px; } .pk { flex: 1; min-width: 0; } .yr { font-size: 14px; }
.btn { min-height: 48px; display: flex; align-items: center; justify-content: center; border-radius: 14px; background: var(--tint); font-weight: 700; } .off { opacity: .5; }
.row { display: flex; gap: 18px; } .act { min-height: 44px; line-height: 44px; font-size: 14px; color: var(--link); flex-shrink: 0; } .del { margin-left: auto; color: var(--mut); }
</style>
