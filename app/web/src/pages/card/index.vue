<!-- 我的技能卡（2026-12-02 M7-5，PRD 4.8 F-CARD、4.11 F-WYL）：我的 → 我的技能卡。
     頂部匯總（四個階段分別計數）；逐項技能：狀態、各來源分開列（失敗／待評只本人可見）、下一步、12 個月重驗提示、
     市場依據、評審要點、作品清單、可見範圍開關（對授權雇主顯示／作品開放給同行）；分享鏈接（生成、複製、撤回）；
     授權 wylao（單獨同意、授權碼、撤回）。M8-10：我的身份區（評審員類、幫扶成功、工作身份，對雇主顯示開關默認關）。 -->
<template>
  <view class="wrap">
    <view v-if="err" class="card"><text class="small err">{{ err }}</text></view>

    <view class="card">
      <text class="h2">我的技能卡</text>
      <view class="sum">
        <view v-for="s in summary" :key="s.k" class="sum-cell">
          <text class="sum-n">{{ s.n }}</text><text class="small">{{ s.name }}</text>
        </view>
      </view>
    </view>

    <view class="card">
      <text class="h2">我的身份</text>
      <text v-for="(x, i) in badge.lines" :key="'bg' + i" class="li badge">{{ x }}</text>
      <text v-if="loaded && !badge.has" class="small">{{ badge.empty }}</text>
      <view class="kv sw">
        <text class="small">对雇主显示身份（分享链接、wylao）</text>
        <switch :checked="badge.employerVisible" color="#2f6bff" @change="setBadgeVis" />
      </view>
      <text class="small">打开后，雇主能看到已验证的公司、岗位、学校和专业</text>
      <view class="kv sw">
        <text class="small">对雇主显示个人资料（作品、经历、项目、教育）</text>
        <switch :checked="!!(data && data.profile_employer_visible)" color="#2f6bff" @change="setProfileVis" />
      </view>
    </view>

    <view class="card">
      <text class="h2">分享给雇主</text>
      <text class="small">对方打开链接只能看到你设为「对雇主显示」、且已通过至少 1 道题的技能，看不到手机号和失败记录。</text>
      <template v-if="share.has">
        <text class="li mono pad share-url">{{ share.url }}</text>
        <text class="small">有效至 {{ share.expires }} · {{ share.views }}</text>
        <view class="row">
          <view class="btn half" @click="copyShare">复制链接</view>
          <view class="btn half ghost" @click="revokeShare">撤回链接</view>
        </view>
      </template>
      <view class="row pad">
        <text class="small">有效期</text>
        <text v-for="o in share.options" :key="o.days" :class="['chip', { on: days === o.days }]" @click="days = o.days">{{ o.name }}</text>
      </view>
      <view :class="['btn', { off: busy }]" @click="createShare">{{ share.has ? '重新生成（旧链接立即失效）' : '生成分享链接' }}</view>
    </view>

    <view class="card">
      <text class="h2">授权给 wylao 雇主</text>
      <template v-if="wy.granted">
        <text class="small">已授权（{{ wy.since }}）· {{ wy.reads }}</text>
        <text class="li pad">授权码：<text class="mono">{{ wy.ref }}</text></text>
        <text class="small">投递或面试时，把授权码交给雇主</text>
        <text v-if="wy.confirmed" class="small">已有 {{ wy.confirmed }} 项技能获雇主确认。</text>
        <view class="row">
          <view class="btn half" @click="copyRef">复制授权码</view>
          <view class="btn half ghost" @click="revokeWylao">撤回授权</view>
        </view>
      </template>
      <template v-else>
        <text class="small">授权后，wylao 平台的雇主可以查看你设为「对雇主显示」的技能，并回写面试核实、入职回访结果。确认的结果计入技能卡；反馈不符时请你复核，原因不公开。</text>
        <view class="agree" @click="agree = !agree">
          <text :class="['box', { on: agree }]">{{ agree ? '✓' : '' }}</text>
          <text class="small grow">{{ wy.consent }}</text>
        </view>
        <view :class="['btn', { off: busy || !agree }]" @click="grantWylao">授权 wylao</view>
      </template>
    </view>

    <view class="card">
      <text class="h2">技能（{{ groups.active.length }} 项有记录）</text>
      <text v-if="loaded && !groups.active.length" class="small">还没有技能记录</text>
      <view v-for="r in groups.active" :key="r.code" class="sub row-card skill">
        <view class="kv" @click="toggle(r.code)">
          <text class="li b">{{ r.name }}</text><text :class="['tagx', r.stage]">{{ r.stageName }}</text>
        </view>
        <text class="small">{{ r.route }} · {{ r.tier }}<text v-if="r.since"> · {{ r.since }} 达到</text></text>
        <view v-for="s in r.sources" :key="s.name" class="kv src">
          <text :class="['small', { priv: s.private }]">{{ s.name }}</text><text :class="['small', { priv: s.private }]">{{ s.text }}</text>
        </view>
        <text v-if="r.rechecked" class="small">✓ 已复核：再次测试结果一致</text>
        <text v-if="r.advanced.length" class="small">✓ 进阶技能佐证：已通过{{ r.advanced.join('、') }}</text>
        <text class="small next">{{ r.next }}</text>
        <text v-if="r.recheck" class="more" @click="goSkill(r)">去复核 ›</text>
        <text v-if="r.reverify" class="small warnt">{{ r.reverify }}</text>
        <view class="kv sw">
          <text class="small">对授权雇主显示</text>
          <switch :checked="r.employerVisible" color="#2f6bff" @change="setVis(r, 'employer_visible', $event)" />
        </view>
        <view class="kv sw">
          <text class="small">作品开放给同行</text>
          <switch :checked="r.peerVisible" color="#2f6bff" @change="setVis(r, 'works_peer_visible', $event)" />
        </view>
        <text class="more" @click="toggle(r.code)">{{ open[r.code] ? '收起详情' : '查看详情' }}</text>
        <view v-if="open[r.code]" class="detail">
          <template v-if="r.points.rubric.length">
            <text class="h3">评分要点</text>
            <text v-for="(x, i) in r.points.rubric" :key="'rb' + i" class="small">· {{ x }}</text>
          </template>
          <template v-if="r.points.last">
            <text class="h3">{{ r.points.last.title }}</text>
            <view v-for="c in r.points.last.criteria" :key="'c' + c.no" class="kv">
              <text class="small">{{ c.no }}. {{ c.name }}</text><text class="small">{{ c.level }} {{ c.levelName }}</text>
            </view>
          </template>
          <template v-if="r.works.length">
            <text class="h3">作品</text>
            <view v-for="w in r.works" :key="'w' + w.id" class="kv">
              <text class="small">{{ w.when }} · {{ w.files }} 个文件</text><text class="small">{{ w.status }}</text>
            </view>
          </template>
          <template v-if="r.collab.length">
            <text class="h3">AI 协作方式</text>
            <view v-for="(c, i) in r.collab" :key="'ai' + i" class="sub">
              <text class="small">{{ c.when }} · {{ c.tools }}<text v-if="c.rounds"> · {{ c.rounds }}</text></text>
              <text v-if="c.fix" class="small">人工修正：{{ c.fix }}</text>
            </view>
          </template>
          <text class="link" @click="goSkill(r)">去技能详情</text>
        </view>
      </view>
      <template v-if="groups.idle.length">
        <text class="more" @click="showIdle = !showIdle">{{ showIdle ? '收起' : '展开' }}未开始的 {{ groups.idle.length }} 项技能</text>
        <view v-if="showIdle">
          <view v-for="r in groups.idle" :key="r.code" class="sub row-card" @click="goSkill(r)">
            <view class="kv"><text class="li">{{ r.name }}</text><text class="tagx gray">{{ r.stageName }}</text></view>
            <text class="small">{{ r.next }}</text>
          </view>
        </view>
      </template>
    </view>
  </view>
</template>

<script setup>
import { siteOrigin } from '../../utils/net.js'
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { call, requireLogin } from '../../utils/session.js'
import { badgesView, groupSkills, shareView, summaryView, wylaoView } from '../../utils/card.js'

const data = ref(null)
const shareData = ref(null)
const wyData = ref(null)
const loaded = ref(false)
const busy = ref(false)
const err = ref('')
const days = ref(30)
const agree = ref(false)
const open = ref({})
const showIdle = ref(false)

const origin = siteOrigin
const summary = computed(() => summaryView(data.value && data.value.summary))
const groups = computed(() => groupSkills(data.value && data.value.skills))
const share = computed(() => shareView(shareData.value, origin()))
const wy = computed(() => wylaoView(wyData.value))
const badge = computed(() => badgesView(data.value && data.value.badges))

/** 進入頁面刷新技能卡、分享鏈接和 wylao 授權。 */
onShow(async () => {
  if (!requireLogin('/pages/card/index')) return
  await load()
})

async function load() {
  err.value = ''
  try {
    const [c, s, w] = await Promise.all([
      call('GET', 'me/card?script=hans'), call('GET', 'me/card/share?script=hans'), call('GET', 'me/wylao?script=hans'),
    ])
    data.value = c
    shareData.value = s
    wyData.value = w
    if (!loaded.value) days.value = s.default_days || 30
  } catch (e) {
    err.value = e.message
  }
  loaded.value = true
}

function toggle(code) {
  open.value = { ...open.value, [code]: !open.value[code] }
}

/** 可見範圍開關：只改一個欄位，失敗則提示並刷新回原值。 */
async function setVis(r, key, ev) {
  const val = !!(ev && ev.detail && ev.detail.value)
  try {
    const res = await call('PUT', `me/card/${encodeURIComponent(r.code)}/visibility?script=hans`, { [key]: val })
    const it = data.value.skills.find((x) => x.code === r.code)
    if (it) it.visibility = res.visibility
    uni.showToast({ title: '已保存', icon: 'none' })
  } catch (e) {
    uni.showToast({ title: e.message, icon: 'none' })
    await load()
  }
}

/** M8-10：身份是否對雇主顯示；失敗則提示並刷新回原值。 */
async function setBadgeVis(ev) {
  const val = !!(ev && ev.detail && ev.detail.value)
  try {
    const res = await call('PUT', 'me/badges?script=hans', { employer_visible: val })
    data.value.badges = { ...data.value.badges, employer_visible: res.employer_visible }
    uni.showToast({ title: '已保存', icon: 'none' })
  } catch (e) {
    uni.showToast({ title: e.message, icon: 'none' })
    await load()
  }
}

/** M19-13：個人資料是否對雇主顯示；失敗則提示並刷新回原值。 */
async function setProfileVis(ev) {
  try {
    const res = await call('PUT', 'profile/visibility?script=hans', { employer_visible: !!(ev && ev.detail && ev.detail.value) })
    data.value.profile_employer_visible = res.employer_visible
    uni.showToast({ title: '已保存', icon: 'none' })
  } catch (e) {
    uni.showToast({ title: e.message, icon: 'none' })
    await load()
  }
}

function copy(text, tip) {
  uni.setClipboardData({ data: text, success: () => uni.showToast({ title: tip, icon: 'none' }) })
}

const copyShare = () => copy(share.value.url, '链接已复制')
const copyRef = () => copy(wy.value.ref, '授权码已复制')

function confirmModal(title, content) {
  return new Promise((resolve) => uni.showModal({ title, content, success: (r) => resolve(!!r.confirm) }))
}

/** 生成（或重新生成）分享鏈接。 */
async function createShare() {
  if (busy.value) return
  if (share.value.has && !(await confirmModal('重新生成链接', '旧链接会立即失效，确定重新生成吗？'))) return
  busy.value = true
  try {
    const r = await call('POST', 'me/card/share?script=hans', { days: days.value })
    shareData.value = { ...shareData.value, link: r.link }
    uni.showToast({ title: '已生成', icon: 'none' })
  } catch (e) {
    uni.showToast({ title: e.message, icon: 'none' })
  }
  busy.value = false
}

async function revokeShare() {
  if (!(await confirmModal('撤回链接', '撤回后对方将无法再打开这个链接。'))) return
  try {
    await call('DELETE', 'me/card/share?script=hans')
    shareData.value = { ...shareData.value, link: null }
    uni.showToast({ title: '已撤回', icon: 'none' })
  } catch (e) {
    uni.showToast({ title: e.message, icon: 'none' })
  }
}

/** 授權 wylao（須勾選單獨同意）。 */
async function grantWylao() {
  if (busy.value) return
  if (!agree.value) return uni.showToast({ title: '请先勾选同意', icon: 'none' })
  busy.value = true
  try {
    const r = await call('POST', 'me/wylao?script=hans', { agree: true })
    wyData.value = { ...wyData.value, grant: r.grant }
    agree.value = false
    uni.showToast({ title: '已授权', icon: 'none' })
  } catch (e) {
    uni.showToast({ title: e.message, icon: 'none' })
  }
  busy.value = false
}

async function revokeWylao() {
  if (!(await confirmModal('撤回授权', '撤回后 wylao 雇主不能再查看你的技能卡或回写结果；已回写的确认记录保留。'))) return
  try {
    await call('DELETE', 'me/wylao?script=hans')
    wyData.value = { ...wyData.value, grant: null }
    uni.showToast({ title: '已撤回', icon: 'none' })
  } catch (e) {
    uni.showToast({ title: e.message, icon: 'none' })
  }
}

function goSkill(r) {
  uni.navigateTo({ url: `/pages/skills/detail?code=${encodeURIComponent(r.code)}&region=${(data.value && data.value.region) || 'mainland'}` })
}
</script>

<style scoped>
.wrap { padding-bottom: 32px; }
.card { background: var(--panel); border-radius: 12px; padding: 14px 16px; margin: 10px 16px 0; display: flex; flex-direction: column; }
.h2 { font-size: 16px; font-weight: 600; margin-bottom: 6px; }
.h3 { font-size: 13px; font-weight: 600; margin-top: 10px; }
.li { font-size: 14px; color: var(--text); }
.badge { margin: 2px 0; }
.b { font-weight: 600; }
.small { font-size: 12px; color: var(--mut); line-height: 1.6; }
.pad { margin-top: 8px; }
.err { color: var(--bad); }
.mono { font-family: Menlo, Consolas, monospace; word-break: break-all; }
.share-url { font-size: 12px; }
.sum { display: flex; justify-content: space-between; margin-top: 6px; }
.sum-cell { flex: 1; display: flex; flex-direction: column; align-items: center; }
.sum-n { font-size: 22px; font-weight: 600; color: var(--link); }
.sub { margin-top: 10px; display: flex; flex-direction: column; }
.row-card { border-top: 1px solid var(--line); padding-top: 10px; }
.kv { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.src { margin-top: 2px; }
.sw { margin-top: 4px; }
.priv { color: var(--mut); }
.next { color: var(--link); margin-top: 4px; }
.warnt { color: var(--gold); }
.tagx { font-size: 12px; padding: 2px 8px; border-radius: 10px; background: var(--tint); color: var(--link); white-space: nowrap; }
.tagx.employer_confirmed { background: var(--gold-soft); color: var(--gold); }
.tagx.platform_verified { background: var(--ok-soft); color: var(--ok); }
.tagx.gray { background: var(--sunk); color: var(--mut); }
.row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.chip { font-size: 12px; padding: 3px 10px; border-radius: 12px; background: var(--sunk); color: var(--text); }
.chip.on { background: var(--gold); color: var(--ink); }
.btn { margin-top: 8px; height: 36px; line-height: 36px; text-align: center; border-radius: 18px; background: var(--gold); color: var(--ink); font-size: 14px; }
.btn.half { flex: 1; }
.btn.ghost { background: var(--panel); color: var(--mut); border: 1px solid var(--line); line-height: 34px; }
.btn.off { opacity: 0.5; }
.agree { display: flex; align-items: flex-start; gap: 8px; margin-top: 8px; }
.box { width: 16px; height: 16px; line-height: 16px; text-align: center; border: 1px solid #b0b5bd; border-radius: 3px; font-size: 12px; color: #fff; flex-shrink: 0; margin-top: 2px; }
.box.on { background: var(--gold); border-color: var(--gold); }
.grow { flex: 1; }
.more { font-size: 12px; color: var(--link); margin-top: 6px; }
.detail { display: flex; flex-direction: column; margin-top: 4px; padding: 8px 10px; background: var(--sunk); border-radius: 8px; }
.link { font-size: 12px; color: var(--link); margin-top: 8px; }
</style>
