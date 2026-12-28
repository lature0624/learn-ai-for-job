<!-- 用途：M19-13 個人資料（2026-12-20）：工作經歷、項目、教育三段，每條標「本人填写」或「已验证」。
     添加和修改在本頁展開表單；工作經歷的驗證去工作身份頁（帶上公司和崗位），教育去教育背景頁。數據：/api/profile。
     M20（2026-12-28）：作品只填標題、鏈接、一句說明，可選對應技能；?only=portfolio 只看作品，?add=portfolio&skill= 直接打開添加。
     M21（2026-12-28）：第一期面向學生，加基本信息和四步進度；作品可發佈到伙伴頁供人點評（先審後公開），默認不署名。 -->
<template>
  <view class="page">
    <text v-if="err" class="err">{{ err }}</text>

    <template v-if="!form && !bf">
      <view v-if="loaded && !only" class="card">
        <view class="top"><text class="h">{{ data.basic.nickname || '我的资料' }}</text><text class="act" @click="editBasic">{{ hasBasic ? '修改' : '填写' }}</text></view>
        <text v-if="basicMeta(data.basic)" class="sm">{{ basicMeta(data.basic) }}</text>
        <text v-if="data.basic.intro" class="tx">{{ data.basic.intro }}</text>
        <view class="bar"><view class="fill" :style="{ width: (steps.done / steps.total) * 100 + '%' }"></view></view>
        <text class="sm">完成 {{ steps.done }} / {{ steps.total }}</text>
        <view v-if="steps.next" class="g-btn" @click="goStep(steps.next.code)">下一步：{{ steps.next.name }}</view>
      </view>
      <view v-for="s in sections" :key="s.key" class="card">
        <view class="top"><text class="h">{{ s.name }}</text><text v-if="s.key === 'education' || s.items.length < data.max" class="act" @click="add(s.key)">{{ s.key === 'education' && s.items.length ? '管理' : '＋ 添加' }}</text></view>
        <view v-for="x in s.items" :key="x.id" class="it">
          <view class="top"><text class="nm">{{ x.title }}</text><text :class="['tag', { verified: x.verified }]">{{ x.tag }}</text></view>
          <text v-if="x.meta" class="sm">{{ x.meta }}</text>
          <text v-if="x.summary" class="tx">{{ x.summary }}</text>
          <text v-if="x.host" class="act" @click="openUrl(x.url)">{{ x.host }}</text>
          <view v-if="s.key === 'portfolio'" class="pub">
            <text class="sm">{{ workState(x).text }}</text>
            <view v-if="!x.post" class="btn" @click="publish(x)">发布，请大家点评</view>
            <view v-else class="row"><text v-if="x.post.status !== 'removed'" class="act" @click="openPost(x)">查看点评</text><text class="act del" @click="unpublish(x)">取消发布</text></view>
          </view>
          <view v-if="s.key !== 'education'" class="row">
            <text v-if="s.key === 'work' && !x.verified" class="act" @click="verify(x)">去验证</text>
            <text class="act" @click="edit(x)">修改</text>
            <text class="act del" @click="remove(x)">删除</text>
          </view>
        </view>
      </view>
      <view v-if="loaded" class="card sw"><view class="swt"><text class="nm">对雇主显示</text><text class="sm">基本信息、教育、作品、项目、经历，在技能卡的分享链接里可见</text></view><switch :checked="data.employer_visible" color="#2f6bff" @change="setVis" /></view>
    </template>

    <view v-else-if="bf" class="card">
      <text class="h">基本信息</text>
      <input v-model="bf.nickname" class="ipt" placeholder="昵称" :maxlength="BASIC_LIMITS.nickname" />
      <input v-model="bf.city" class="ipt" placeholder="所在城市（选填）" :maxlength="BASIC_LIMITS.city" />
      <view class="seg wrap"><view v-for="k in data.seeking" :key="k.code" :class="['sb', { on: bf.seeking === k.code }]" @click="bf.seeking = bf.seeking === k.code ? '' : k.code">{{ k.name }}</view></view>
      <textarea v-model="bf.intro" class="ta" placeholder="自我介绍：擅长什么、想做什么（选填）" :maxlength="BASIC_LIMITS.intro" />
      <text v-if="msg" class="err">{{ msg }}</text>
      <view :class="['g-btn', { off: busy }]" @click="saveBasic">保存</view>
      <view class="btn" @click="bf = null">取消</view>
    </view>

    <view v-else class="card">
      <text class="h">{{ editing ? '修改' : '添加' }}{{ PROFILE_KINDS[form.kind] }}</text>
      <input v-model="form.name" class="ipt" :placeholder="work ? '公司全称' : works ? '作品标题' : '项目名称'" :maxlength="PROFILE_LIMITS.nameMax" />
      <input v-if="!works" v-model="form.role" class="ipt" :placeholder="work ? '岗位' : '我的角色（选填）'" :maxlength="PROFILE_LIMITS.roleMax" />
      <view v-if="!works" class="years">
        <picker class="pk" mode="date" fields="month" start="1950-01" :end="YM" :value="form.start_ym" @change="form.start_ym = $event.detail.value.slice(0, 7)"><view class="ipt yr">{{ form.start_ym }} 开始</view></picker>
        <picker v-if="form.end_ym" class="pk" mode="date" fields="month" :start="form.start_ym" :end="YM" :value="form.end_ym" @change="form.end_ym = $event.detail.value.slice(0, 7)"><view class="ipt yr">{{ form.end_ym }} 结束</view></picker>
      </view>
      <view v-if="!works" class="seg"><view :class="['sb', { on: !form.end_ym }]" @click="form.end_ym = ''">至今</view><view :class="['sb', { on: form.end_ym }]" @click="form.end_ym = form.end_ym || YM">已结束</view></view>
      <input v-if="works" v-model="form.url" class="ipt" placeholder="作品链接，https:// 开头" :maxlength="PROFILE_LIMITS.urlMax" />
      <picker v-if="works" :range="skillOpts" range-key="name" :value="Math.max(0, skillOpts.findIndex((k) => k.code === form.skill_code))" @change="form.skill_code = skillOpts[$event.detail.value].code"><view class="ipt">{{ form.skill_code ? (skillOpts.find((k) => k.code === form.skill_code) || {}).name || form.skill_code : '对应的技能 ›' }}</view></picker>
      <textarea v-model="form.summary" class="ta" :placeholder="works ? '一句话说明：你做了哪部分、用在哪里（选填）' : work ? '做了什么、结果如何（选填）' : '解决了什么问题、结果如何（选填）'" :maxlength="PROFILE_LIMITS.summaryMax" />
      <input v-if="!work && !works" v-model="form.url" class="ipt" placeholder="项目链接（选填）" :maxlength="PROFILE_LIMITS.urlMax" />
      <text v-if="editing && editing.verified" class="sm">改公司、岗位或时间后可能要重新验证</text>
      <text v-if="msg" class="err">{{ msg }}</text>
      <view :class="['g-btn', { off: busy }]" @click="save">保存</view>
      <view class="btn" @click="form = null">取消</view>
    </view>
  </view>
</template>

<script setup>
import { openOut } from '../../utils/net.js'
import { computed, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { call, requireLogin } from '../../utils/session.js'
import { BASIC_LIMITS, PROFILE_KINDS, PROFILE_LIMITS, basicMeta, blankEntry, profileSections, publishGap, stepsView, thisMonth, validateBasic, validateEntry, workState } from '../../utils/profile.js'
import { detailUrl, skillOptions } from '../../utils/community.js'
import { ROUTES } from '../../utils/skills.js'

const YM = thisMonth()
const data = ref({ max: PROFILE_LIMITS.max })
const loaded = ref(false)
const err = ref('')
const msg = ref('')
const busy = ref(false)
const form = ref(null)
const editing = ref(null)
const work = computed(() => form.value && form.value.kind === 'work')
const works = computed(() => form.value && form.value.kind === 'portfolio')
const only = ref('')
let want = null // 考後過關帶來的 { kind, skill }，讀到資料後打開添加
const sections = computed(() => (loaded.value ? profileSections(data.value, true).filter((s) => !only.value || s.key === only.value) : []))
const bf = ref(null) // 基本信息表單
const all = ref([]) // 全部技能；還沒過題的學生也能選
const steps = computed(() => stepsView(data.value.steps))
const hasBasic = computed(() => { const b = data.value.basic || {}; return !!(b.nickname || b.city || b.seeking || b.intro) })
const skillOpts = computed(() => {
  const own = data.value.skills || []
  const has = new Set(own.map((k) => k.code))
  return [{ code: '', name: '不选技能' }, ...own, ...all.value.filter((k) => !has.has(k.code))]
})
const toast = (title) => uni.showToast({ title, icon: 'none' })

async function load() {
  try {
    data.value = await call('GET', 'profile?script=hans')
    err.value = ''
    loaded.value = true
    if (want) {
      const w = want
      want = null
      if (data.value[w.kind].length < data.value.max) { add(w.kind); form.value.skill_code = w.skill }
    }
  } catch (e) { err.value = e.message }
}
/** 技能選項：打開作品表單時才讀，讀不到仍可選已過題的技能。 */
async function loadSkills() {
  if (all.value.length) return
  const list = await Promise.all(ROUTES.map(({ id }) => call('GET', `skills/tree?route=${id}&script=hans`).catch(() => null)))
  all.value = skillOptions(list, false).map((k) => ({ code: k.value, name: k.name }))
}
function editBasic() {
  msg.value = ''
  bf.value = { ...data.value.basic }
}
async function saveBasic() {
  if (busy.value) return
  const c = validateBasic(bf.value)
  if (!c.ok) return (msg.value = c.error)
  busy.value = true
  msg.value = ''
  try {
    await call('PUT', 'profile/basic?script=hans', c.body)
    bf.value = null
    await load()
  } catch (e) { msg.value = e.message } finally { busy.value = false }
}
function goStep(code) {
  if (code === 'basic') return editBasic()
  add(code === 'experience' ? 'project' : code)
}
/** 發佈作品：缺技能或說明時直接打開修改；填過暱稱的可選署名。 */
function publish(x) {
  const gap = publishGap(x)
  if (gap) { edit(x); msg.value = gap; return }
  const nick = data.value.basic.nickname
  uni.showActionSheet({ itemList: nick ? ['不署名发布', `署名「${nick}」发布`] : ['不署名发布'], success: async (s) => {
    try {
      await call('POST', `profile/entries/${x.id}/publish?script=hans`, { sign: s.tapIndex === 1 })
      toast('已提交，审核通过后公开')
      await load()
    } catch (e) { toast(e.message) }
  } })
}
function unpublish(x) {
  uni.showModal({ title: '取消发布', content: '别人的点评会一起删除，不能恢复。', success: async (m) => {
    if (!m.confirm) return
    try { await call('DELETE', `profile/entries/${x.id}/publish?script=hans`); await load() } catch (e) { toast(e.message) }
  } })
}
const openPost = (x) => uni.navigateTo({ url: detailUrl(x.post.id) })
function add(key) {
  if (key === 'education') return uni.navigateTo({ url: '/pages/education/index' })
  if (key === 'portfolio') loadSkills()
  msg.value = ''
  editing.value = null
  form.value = blankEntry(key, YM)
}
function edit(x) {
  if (x.kind === 'portfolio') loadSkills()
  msg.value = ''
  editing.value = x
  form.value = { kind: x.kind, name: x.name, role: x.role, start_ym: x.start_ym, end_ym: x.end_ym, summary: x.summary, url: x.url, skill_code: x.skill_code || '' }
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
function openUrl(u) {
  // #ifdef H5
  openOut(u)
  // #endif
  // #ifndef H5
  uni.setClipboardData({ data: u })
  // #endif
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

onLoad((q) => {
  if (q.only === 'portfolio' || q.add === 'portfolio') { only.value = 'portfolio'; uni.setNavigationBarTitle({ title: '我的作品' }) }
  if (q.add === 'portfolio') want = { kind: 'portfolio', skill: q.skill || '' }
})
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
.seg.wrap { flex-wrap: wrap; } .swt { display: flex; flex-direction: column; min-width: 0; }
.years { display: flex; gap: 10px; } .pk { flex: 1; min-width: 0; } .yr { font-size: 14px; }
.btn { min-height: 48px; display: flex; align-items: center; justify-content: center; border-radius: 14px; background: var(--tint); font-weight: 700; } .off { opacity: .5; }
.pub { display: flex; flex-direction: column; gap: 6px; } .bar { height: 8px; border-radius: 4px; background: var(--tint); overflow: hidden; } .fill { height: 100%; background: var(--gold); }
.row { display: flex; gap: 18px; } .act { min-height: 44px; line-height: 44px; font-size: 14px; color: var(--link); flex-shrink: 0; } .del { margin-left: auto; color: var(--mut); }
</style>
